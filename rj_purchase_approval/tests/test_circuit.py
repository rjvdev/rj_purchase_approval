from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import PurchaseApprovalCommon


@tagged("post_install", "-at_install")
class TestCircuit(PurchaseApprovalCommon):
    """How an order goes through its approval steps."""

    def test_single_step_approve_confirms(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        review = self._pending(order)
        self.assertTrue(review.activity_id, "The approver gets an activity")
        self.assertEqual(review.activity_id.user_id, self.manager)
        self.assertTrue(order.with_user(self.manager).approval_can_review)
        self.assertFalse(order.with_user(self.buyer).approval_can_review)
        self.assertIn(order, self.env["purchase.order"].with_user(self.manager).search(
            [("approval_can_review", "=", True)]))

        self._decide(order, self.manager, "approve", comment="OK for me")
        self.assertEqual(order.state, "purchase")
        self.assertEqual(order.approval_state, "approved")
        self.assertEqual(review.state, "approved")
        self.assertEqual(review.channel, "odoo")
        self.assertEqual(review.comment, "OK for me")
        self.assertFalse(review.activity_id.exists() and review.activity_id.active,
                         "The activity is marked as done")
        self.assertEqual(order.approved_amount, 100)

    def test_manual_confirmation_after_approval(self):
        self.company.po_approval_auto_confirm = False
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        self._decide(order, self.manager, "approve")
        self.assertEqual(order.state, "to approve")
        self.assertEqual(order.approval_state, "approved")
        order.with_user(self.buyer).button_approve()
        self.assertEqual(order.state, "purchase")

    def test_only_the_approver_can_decide(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        with self.assertRaises(UserError):
            self._decide(order, self.director, "approve")
        with self.assertRaises(UserError):
            self._decide(order, self.buyer, "approve")

    def test_sequential_steps(self):
        self._create_rule(steps=[
            {"approver_type": "manager", "sequence": 1},
            {"approver_type": "user", "user_ids": [self.ceo.id], "sequence": 2},
        ])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(self._pending(order).user_id, self.manager)
        ceo_review = order.approval_current_review_ids.filtered(lambda r: r.user_id == self.ceo)
        self.assertEqual(ceo_review.state, "waiting")
        self._decide(order, self.manager, "approve")
        self.assertEqual(order.state, "to approve")
        self.assertEqual(self._pending(order).user_id, self.ceo)
        self._decide(order, self.ceo, "approve")
        self.assertEqual(order.state, "purchase")

    def test_parallel_steps(self):
        self._create_rule(steps=[
            {"approver_type": "manager", "sequence": 1},
            {"approver_type": "user", "user_ids": [self.ceo.id], "sequence": 2, "parallel": True},
        ])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(self._pending(order).user_id, self.manager | self.ceo)
        self._decide(order, self.ceo, "approve")
        self.assertEqual(order.state, "to approve")
        self._decide(order, self.manager, "approve")
        self.assertEqual(order.state, "purchase")

    def test_minimum_approvals(self):
        self._create_rule(steps=[{"approver_type": "group", "group_id": self.finance_group.id, "min_approvals": 2}])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(len(self._pending(order)), 3)
        self._decide(order, self.finance1, "approve")
        self.assertEqual(order.state, "to approve")
        self._decide(order, self.finance3, "approve")
        self.assertEqual(order.state, "purchase")
        finance2_review = order.approval_current_review_ids.filtered(lambda r: r.user_id == self.finance2)
        self.assertEqual(finance2_review.state, "cancelled")
        self.assertFalse(finance2_review.activity_id.exists())

    def test_all_approvals_required(self):
        self._create_rule(steps=[{"approver_type": "group", "group_id": self.finance_group.id, "min_approvals": 0}])
        order = self._create_order()
        self._confirm(order)
        self._decide(order, self.finance1, "approve")
        self._decide(order, self.finance2, "approve")
        self.assertEqual(order.state, "to approve")
        self._decide(order, self.finance3, "approve")
        self.assertEqual(order.state, "purchase")

    def test_skip_if_already_approved(self):
        self._create_rule(steps=[
            {"approver_type": "department_manager", "sequence": 1},
            {"approver_type": "signing_limit", "sequence": 2, "skip_if_approved": True},
        ])
        self.env["purchase.approval.limit"].create({
            "employee_id": self.emp_director.id, "approval_limit": 10000, "currency_id": self.currency.id,
        })
        order = self._create_order(price=5000)
        self._confirm(order)
        self.assertEqual(self._pending(order).user_id, self.director)
        self._decide(order, self.director, "approve")
        self.assertEqual(order.state, "purchase", "The director is not asked twice")
        skipped = order.approval_current_review_ids.filtered(lambda r: r.channel == "auto")
        self.assertEqual(skipped.state, "approved")

    def test_refuse_requires_reason(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        with self.assertRaises(UserError):
            self._decide(order, self.manager, "refuse")
        with self.assertRaises(UserError):
            self._decide(order, self.manager, "refuse", reason=self.reason_other)

    def test_refuse_sets_back_to_draft(self):
        self._create_rule(steps=[
            {"approver_type": "manager", "sequence": 1},
            {"approver_type": "user", "user_ids": [self.ceo.id], "sequence": 2},
        ])
        order = self._create_order()
        self._confirm(order)
        self._decide(order, self.manager, "refuse", comment="Too expensive", reason=self.reason)
        self.assertEqual(order.state, "draft")
        self.assertEqual(order.approval_state, "refused")
        reviews = order.approval_current_review_ids
        self.assertEqual(reviews.filtered(lambda r: r.user_id == self.manager).refusal_reason_id, self.reason)
        self.assertEqual(reviews.filtered(lambda r: r.user_id == self.ceo).state, "cancelled")
        self.assertTrue(any(self.reason.name in (message.body or "") for message in order.message_ids))

    def test_refuse_cancels_when_configured(self):
        self.company.po_approval_close_on_refusal = True
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        self._decide(order, self.manager, "refuse", reason=self.reason)
        self.assertEqual(order.state, "cancel")

    def test_correction_and_new_cycle(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        with self.assertRaises(UserError):
            self._decide(order, self.manager, "correction")
        self._decide(order, self.manager, "correction", comment="Ask for two more quotes")
        self.assertEqual(order.state, "draft")
        self.assertEqual(order.approval_state, "to_correct")
        self.assertEqual(order.approval_cycle, 1)

        order.with_user(self.buyer).order_line.price_unit = 90
        self._confirm(order)
        self.assertEqual(order.approval_cycle, 2)
        self.assertEqual(order.approval_state, "pending")
        self._decide(order, self.manager, "approve")
        self.assertEqual(order.state, "purchase")
        self.assertEqual(len(order.approval_review_ids), 2, "The first cycle stays in the history")

    def test_change_during_circuit_restarts_it(self):
        self._create_rule(steps=[
            {"approver_type": "manager", "sequence": 1},
            {"approver_type": "user", "user_ids": [self.ceo.id], "sequence": 2},
        ])
        order = self._create_order()
        self._confirm(order)
        self._decide(order, self.manager, "approve")
        self.assertEqual(self._pending(order).user_id, self.ceo)
        order.with_user(self.buyer).order_line.product_qty = 3
        self.assertEqual(order.approval_cycle, 2)
        self.assertEqual(self._pending(order).user_id, self.manager, "The circuit starts again")
        first_cycle = order.approval_review_ids.filtered(lambda r: r.cycle == 1)
        self.assertEqual(first_cycle.filtered(lambda r: r.user_id == self.ceo).state, "cancelled")

    def test_batch_approval(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        orders = self._create_order() | self._create_order()
        for order in orders:
            self._confirm(order)
        orders.with_user(self.manager).action_approval_approve_batch()
        orders.invalidate_recordset()
        self.assertEqual(set(orders.mapped("state")), {"purchase"})
        with self.assertRaises(UserError):
            orders.with_user(self.manager).action_approval_approve_batch()

    def test_reset_to_draft_cancels_circuit(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        order.with_user(self.buyer).button_cancel()
        self.assertFalse(self._pending(order))
        self.assertEqual(order.approval_state, "none")
        order.with_user(self.buyer).button_draft()
        self.assertEqual(order.approval_state, "none")

    def test_change_after_approval_before_manual_confirmation(self):
        """With manual confirmation, an order changed after its approval is approved again."""
        self.company.po_approval_auto_confirm = False
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        self._decide(order, self.manager, "approve")
        self.assertEqual(order.approval_state, "approved")
        order.with_user(self.buyer).order_line.price_unit = 1000
        self.assertEqual(order.approval_state, "pending")
        self.assertEqual(order.approval_cycle, 2)
        order.with_user(self.buyer).button_approve()
        self.assertEqual(order.state, "to approve", "The new amount is not approved yet")

    def test_one_restart_per_save(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        order.with_user(self.buyer).write({"order_line": [(0, 0, {
            "product_id": self.service.id, "product_qty": 1, "price_unit": 50, "tax_ids": [(5, 0, 0)],
        })]})
        self._confirm(order)
        self.assertEqual(order.approval_cycle, 1)
        order.with_user(self.buyer).write({
            "order_line": [(1, line.id, {"product_qty": 2}) for line in order.order_line],
        })
        self.assertEqual(order.approval_cycle, 2, "Two lines changed in one save: one restart")
        self.assertEqual(len(self._pending(order)), 1)

    def test_submitter_cannot_approve(self):
        """A purchase administrator who submits the buyer's order is not one of its approvers."""
        self._create_rule(steps=[{"approver_type": "group",
                                  "group_id": self.env.ref("purchase.group_purchase_manager").id}])
        order = self._create_order()
        self._confirm(order, user=self.purchase_admin)
        self.assertEqual(order.approval_requester_id, self.purchase_admin)
        self.assertTrue(self._pending(order))
        self.assertNotIn(self.purchase_admin, self._pending(order).user_id)

    def test_approval_fields_not_writable_by_users(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        with self.assertRaises(AccessError):
            order.with_user(self.buyer).write({"approval_state": "approved"})
        with self.assertRaises(AccessError):
            order.order_line.with_user(self.buyer).write({"approved": True})
        # The internal flags are ignored when sent by a client: the change still restarts the circuit.
        order.with_user(self.buyer).with_context(purchase_approval_no_check=True).order_line.product_qty = 5
        self.assertEqual(order.approval_cycle, 2)
        order.with_user(self.buyer).with_context(purchase_approval_defer=True).order_line.product_qty = 6
        self.assertEqual(order.approval_cycle, 3)
