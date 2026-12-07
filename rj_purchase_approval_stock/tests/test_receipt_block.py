from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.rj_purchase_approval.tests.common import PurchaseApprovalCommon


@tagged("post_install", "-at_install")
class TestReceiptBlock(PurchaseApprovalCommon):
    def test_receipt_blocked_until_change_approved(self):
        self.product.is_storable = True
        self._create_rule(amount_min=1000, steps=[{"approver_type": "user", "user_ids": [self.manager.id]}])
        order = self._create_order(price=500)
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        self.assertEqual(order.approval_state, "not_required")

        order.with_user(self.buyer).order_line.product_qty = 4
        self.assertEqual(order.approval_state, "change_pending")
        picking = order.picking_ids
        self.assertTrue(picking)
        with self.assertRaises(UserError):
            picking.button_validate()

        self._decide(order, self.manager, "approve")
        self.assertEqual(order.approval_state, "approved")
        picking.move_ids.quantity = 4
        picking.button_validate()
        self.assertEqual(picking.state, "done")
