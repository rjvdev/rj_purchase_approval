from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PurchaseApprovalCommon


@tagged("post_install", "-at_install")
class TestChangesAfterConfirmation(PurchaseApprovalCommon):
    """A confirmed order stays confirmed; a large change must be approved."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.rule = cls.env["purchase.approval.rule"].create({
            "name": "From 1000",
            "company_id": cls.company.id,
            "currency_id": cls.currency.id,
            "amount_min": 1000,
            "step_ids": [(0, 0, {"approver_type": "manager"})],
        })

    def _approved_order(self, price=1000):
        order = self._create_order(price=price)
        self._confirm(order)
        self._decide(order, self.manager, "approve")
        self.assertEqual(order.state, "purchase")
        return order

    def test_decrease_needs_no_approval(self):
        order = self._approved_order()
        order.with_user(self.buyer).order_line.price_unit = 800
        self.assertEqual(order.approval_state, "approved")

    def test_increase_within_tolerance(self):
        order = self._approved_order()
        order.with_user(self.buyer).order_line.price_unit = 1050
        self.assertEqual(order.approval_state, "approved")

    def test_increase_beyond_tolerance(self):
        order = self._approved_order()
        order.with_user(self.buyer).order_line.price_unit = 1051
        self.assertEqual(order.state, "purchase", "The order stays confirmed")
        self.assertEqual(order.approval_state, "change_pending")
        review = self._pending(order)
        self.assertEqual(review.kind, "change")
        self.assertEqual(review.user_id, self.manager)
        self.assertTrue(order.approval_change_summary, "The approver sees the change")

        with self.assertRaises(UserError):
            order.with_user(self.buyer).action_create_invoice()

        self._decide(order, self.manager, "approve")
        self.assertEqual(order.approval_state, "approved")
        self.assertEqual(order.approved_amount, 1051)
        order.with_user(self.buyer).action_create_invoice()
        self.assertTrue(order.invoice_ids)

    def test_small_increases_add_up(self):
        order = self._approved_order()
        order.with_user(self.buyer).order_line.price_unit = 1040
        self.assertEqual(order.approval_state, "approved")
        order.with_user(self.buyer).order_line.price_unit = 1080
        self.assertEqual(order.approval_state, "change_pending",
                         "Measured from the last approved amount, not from the previous change")

    def test_new_product_needs_approval(self):
        order = self._approved_order()
        order.with_user(self.buyer).write({"order_line": [(0, 0, {
            "product_id": self.service.id, "product_qty": 1, "price_unit": 1, "tax_ids": [(5, 0, 0)],
        })]})
        self.assertEqual(order.approval_state, "change_pending")

    def test_back_within_tolerance_releases_order(self):
        order = self._approved_order()
        order.with_user(self.buyer).order_line.price_unit = 1500
        self.assertEqual(order.approval_state, "change_pending")
        order.with_user(self.buyer).order_line.price_unit = 1000
        self.assertEqual(order.approval_state, "approved")
        self.assertFalse(self._pending(order))

    def test_change_refused_then_resubmitted(self):
        order = self._approved_order()
        order.with_user(self.buyer).order_line.price_unit = 1500
        self._decide(order, self.manager, "refuse", reason=self.reason)
        self.assertEqual(order.state, "purchase")
        self.assertEqual(order.approval_state, "change_refused")
        with self.assertRaises(UserError):
            order.with_user(self.buyer).action_create_invoice()
        order.with_user(self.buyer).action_approval_submit_change()
        self.assertEqual(order.approval_state, "change_pending")
        self._decide(order, self.manager, "approve")
        self.assertEqual(order.approval_state, "approved")

    def test_change_below_any_rule_is_accepted(self):
        order = self._create_order(price=100)
        self._confirm(order)
        self.assertEqual(order.approval_state, "not_required")
        order.with_user(self.buyer).order_line.price_unit = 500
        self.assertEqual(order.approval_state, "not_required", "500 is still below every rule")
        self.assertEqual(order.approved_amount, 500)
        order.with_user(self.buyer).order_line.price_unit = 2000
        self.assertEqual(order.approval_state, "change_pending")

    def test_button_approve_does_not_hide_a_change(self):
        """Calling the native approval on a confirmed order must not record its new amount."""
        order = self._approved_order()
        order.with_user(self.buyer).order_line.price_unit = 1500
        self.assertEqual(order.approval_state, "change_pending")
        order.with_user(self.buyer).button_approve()
        self.assertEqual(order.approved_amount, 1000)
        self.assertEqual(order.approval_state, "change_pending")
        order.with_user(self.buyer).order_line.price_unit = 1490
        self.assertEqual(order.approval_state, "change_pending")

    def test_replaced_product_needs_approval(self):
        """Replacing the product of an approved line (through the API) is a new product."""
        order = self._approved_order()
        other = self.env["product.product"].create({"name": "Other desk", "purchase_method": "purchase"})
        order.order_line.with_user(self.buyer).write({"product_id": other.id, "price_unit": 1000})
        self.assertEqual(order.approval_state, "change_pending")

    def test_line_without_quantity_is_not_a_new_product(self):
        """A product received without being ordered adds a line at 0: no approval."""
        order = self._approved_order()
        order.with_user(self.buyer).write({"order_line": [(0, 0, {
            "product_id": self.service.id, "product_qty": 0, "price_unit": 10, "tax_ids": [(5, 0, 0)],
        })]})
        self.assertEqual(order.approval_state, "approved")

    def test_order_confirmed_while_module_disabled(self):
        self.company.po_approval_enabled = False
        order = self._create_order(price=500)
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        self.company.po_approval_enabled = True
        order.with_user(self.buyer).order_line.price_unit = 2000
        self.assertEqual(order.approval_state, "change_pending", "Measured from the amount at confirmation")

    def test_bill_blocked_while_change_pending(self):
        order = self._approved_order()
        order.with_user(self.buyer).action_create_invoice()
        bill = order.invoice_ids
        bill.invoice_date = bill.date
        order.with_user(self.buyer).order_line.price_unit = 1500
        with self.assertRaises(UserError):
            bill.action_post()
