from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from ..hooks import post_init_hook, uninstall_hook
from .common import PurchaseApprovalCommon


@tagged("post_install", "-at_install")
class TestRules(PurchaseApprovalCommon):
    """When must an order be approved, and who approves it."""

    def _manager_rule(self, **values):
        return self._create_rule(steps=[{"approver_type": "manager"}], **values)

    def test_no_rule_confirms_directly(self):
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        self.assertEqual(order.approval_state, "not_required")

    def test_rule_below_minimum_does_not_apply(self):
        self._manager_rule(amount_min=1000)
        order = self._create_order(price=999)
        self._confirm(order)
        self.assertEqual(order.state, "purchase")

    def test_rule_applies_from_minimum(self):
        self._manager_rule(amount_min=1000)
        order = self._create_order(price=1000)
        self._confirm(order)
        self.assertEqual(order.state, "to approve")
        self.assertEqual(order.approval_state, "pending")
        self.assertEqual(self._pending(order).user_id, self.manager)

    def test_rule_maximum_is_excluded(self):
        self._manager_rule(amount_max=1000)
        order = self._create_order(price=1000)
        self._confirm(order)
        self.assertEqual(order.state, "purchase")

    def test_rule_without_steps_approves_automatically(self):
        self._create_rule(amount_min=0)
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "purchase")

    def test_first_rule_by_priority_applies(self):
        self._create_rule(name="Second", sequence=20, steps=[{"approver_type": "user", "user_ids": [self.ceo.id]}])
        first = self._create_rule(name="First", sequence=10, steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.approval_rule_id, first)
        self.assertEqual(self._pending(order).user_id, self.manager)

    def test_exemption_threshold(self):
        self._manager_rule()
        self.company.po_approval_exemption_amount = 500
        order = self._create_order(price=499)
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        order = self._create_order(price=500)
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_amount_basis_total(self):
        tax = self.env["account.tax"].create({
            "name": "Approval tax 20", "amount": 20, "type_tax_use": "purchase", "company_id": self.company.id,
        })
        self._manager_rule(amount_min=1100)
        order = self._create_order(price=1000)
        order.order_line.tax_ids = tax
        self._confirm(order)
        self.assertEqual(order.state, "purchase", "Untaxed 1000 is below 1100")

        self.company.po_approval_amount_basis = "total"
        order = self._create_order(price=1000)
        order.order_line.tax_ids = tax
        self._confirm(order)
        self.assertEqual(order.state, "to approve", "Total 1200 reaches 1100")

    def test_rule_in_another_currency(self):
        other = self.env.ref("base.EUR") if self.currency != self.env.ref("base.EUR") else self.env.ref("base.USD")
        other.active = True
        self.env["res.currency.rate"].create({
            "currency_id": other.id, "rate": 2.0, "company_id": self.company.id,
            "name": fields.Date.today(),
        })
        # 1 company currency = 2 other: an order of 600 is 1200 in the rule currency.
        self._manager_rule(amount_min=1000, currency_id=other.id)
        order = self._create_order(price=600)
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_buyer_purchase_limit(self):
        self._manager_rule()
        self.env["purchase.approval.limit"].create({
            "employee_id": self.emp_buyer.id, "purchase_limit": 300, "currency_id": self.currency.id,
        })
        order = self._create_order(price=300)
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        order = self._create_order(price=301)
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_criteria_department(self):
        self._manager_rule(department_ids=[self.other_department.id])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        self._manager_rule(department_ids=[self.department.id])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_criteria_product_category_includes_children(self):
        child = self.env["product.category"].create({"name": "Child", "parent_id": self.category.id})
        self.product.categ_id = child
        self._manager_rule(product_category_ids=[self.category.id])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_criteria_vendor(self):
        other_vendor = self.env["res.partner"].create({"name": "Other vendor"})
        self._manager_rule(partner_ids=[other_vendor.id])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        order = self._create_order(partner=other_vendor)
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_criteria_new_vendor(self):
        new_vendor = self.env["res.partner"].create({"name": "Brand new vendor"})
        self._manager_rule(new_vendor=True)
        order = self._create_order(partner=new_vendor)
        self._confirm(order)
        self.assertEqual(order.state, "to approve")
        self._decide(order, self.manager, "approve")
        self.assertEqual(order.state, "purchase")
        second = self._create_order(partner=new_vendor)
        self._confirm(second)
        self.assertEqual(second.state, "purchase", "The vendor has a confirmed order now")

    def test_criteria_purchase_type(self):
        self._manager_rule(purchase_type="services")
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        order = self._create_order(product=self.service)
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_criteria_investment(self):
        self._manager_rule(purchase_type="investment")
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        self.category.purchase_approval_investment = True
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_criteria_analytic_account(self):
        plan = self.env["account.analytic.plan"].create({"name": "Approval projects"})
        account = self.env["account.analytic.account"].create({"name": "Project X", "plan_id": plan.id})
        self._manager_rule(analytic_account_ids=[account.id])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "purchase")
        order = self._create_order()
        order.order_line.analytic_distribution = {str(account.id): 100}
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_criteria_expert_domain(self):
        self._manager_rule(domain=f"[('partner_id.name', '=', '{self.vendor.name}')]")
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "to approve")

    def test_invalid_expert_domain(self):
        with self.assertRaises(ValidationError):
            self._manager_rule(domain="[('no_such_field', '=', 1)]")

    def test_invalid_amounts(self):
        with self.assertRaises(ValidationError):
            self._manager_rule(amount_min=1000, amount_max=500)

    # ------------------------------------------------------------------
    # Approver types
    # ------------------------------------------------------------------

    def test_approver_group(self):
        self._create_rule(steps=[{"approver_type": "group", "group_id": self.finance_group.id}])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(self._pending(order).user_id, self.finance1 | self.finance2 | self.finance3)

    def test_approver_department_manager(self):
        self._create_rule(steps=[{"approver_type": "department_manager"}])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(self._pending(order).user_id, self.director)

    def test_approver_signing_limit_climbs_hierarchy(self):
        Limit = self.env["purchase.approval.limit"]
        Limit.create({"employee_id": self.emp_manager.id, "approval_limit": 1000, "currency_id": self.currency.id})
        Limit.create({"job_id": self.job_director.id, "approval_limit": 10000, "currency_id": self.currency.id})
        Limit.create({"employee_id": self.emp_ceo.id, "approval_limit": 1000000, "currency_id": self.currency.id})
        self._create_rule(steps=[{"approver_type": "signing_limit"}])
        cases = [(800, self.manager), (5000, self.director), (50000, self.ceo)]
        for price, approver in cases:
            order = self._create_order(price=price)
            self._confirm(order)
            self.assertEqual(self._pending(order).user_id, approver, f"Approver of {price}")

    def test_signing_limit_nobody_blocks_submission(self):
        self._create_rule(steps=[{"approver_type": "signing_limit"}])
        order = self._create_order(price=5000)
        with self.assertRaises(UserError):
            self._confirm(order)

    def test_separation_of_duties(self):
        self._create_rule(steps=[{"approver_type": "user", "user_ids": [self.buyer.id]}])
        order = self._create_order()
        with self.assertRaises(UserError):
            self._confirm(order)

    def test_separation_of_duties_removes_requester_from_group(self):
        self.finance_group.user_ids = [(4, self.buyer.id)]
        self._create_rule(steps=[{"approver_type": "group", "group_id": self.finance_group.id}])
        order = self._create_order()
        self._confirm(order)
        self.assertNotIn(self.buyer, self._pending(order).user_id)

    def test_external_requires_email_approval(self):
        self.company.po_approval_email = False
        self._create_rule(steps=[{"approver_type": "external", "partner_ids": [self.external.id]}])
        order = self._create_order()
        with self.assertRaises(UserError):
            self._confirm(order)

    def test_summary_in_plain_language(self):
        rule = self._create_rule(
            amount_min=5000,
            department_ids=[self.department.id],
            steps=[
                {"approver_type": "manager"},
                {"approver_type": "user", "user_ids": [self.ceo.id], "name": "CEO"},
            ],
        )
        summary = rule.with_context(lang="en_US").summary
        self.assertIn("If the untaxed amount reaches", summary)
        self.assertIn("the department is Logistics (approval test)", summary)
        self.assertIn("the buyer's manager approves, then", summary)
        self.assertIn(self.ceo.name, summary)

    # ------------------------------------------------------------------
    # Native double validation
    # ------------------------------------------------------------------

    def test_native_manager_cannot_bypass(self):
        self._create_rule(steps=[{"approver_type": "user", "user_ids": [self.ceo.id]}])
        order = self._create_order()
        self._confirm(order)
        order.with_user(self.purchase_admin).button_approve()
        self.assertEqual(order.state, "to approve")

    def test_migration_of_native_setting(self):
        self.company.write({"po_double_validation": "two_step", "po_double_validation_amount": 2000})
        post_init_hook(self.env)
        self.assertEqual(self.company.po_double_validation, "one_step")
        self.assertEqual(self.company.po_approval_amount_basis, "total")
        rule = self.env["purchase.approval.rule"].search([("company_id", "=", self.company.id)])
        self.assertEqual(len(rule), 1)
        self.assertEqual(rule.amount_min, 2000)
        self.assertEqual(rule.step_ids.group_id, self.env.ref("purchase.group_purchase_manager"))
        order = self._create_order(price=2500)
        self._confirm(order)
        self.assertEqual(order.state, "to approve")
        self.assertIn(self.purchase_admin, self._pending(order).user_id)

        uninstall_hook(self.env)
        self.assertEqual(self.company.po_double_validation, "two_step")
        self.assertEqual(self.company.po_double_validation_amount, 2000)

    def _native_waiting_order(self, price):
        self.company.write({
            "po_approval_enabled": False, "po_double_validation": "two_step", "po_double_validation_amount": 100,
        })
        order = self._create_order(price=price)
        self._confirm(order)
        self.assertEqual(order.state, "to approve")
        self.company.po_approval_enabled = True
        return order

    def test_migration_moves_waiting_orders_to_the_circuit(self):
        order = self._native_waiting_order(500)
        post_init_hook(self.env)
        order.invalidate_recordset()
        self.assertEqual(order.approval_state, "pending")
        self.assertIn(self.purchase_admin, self._pending(order).user_id)

    def test_migration_confirms_orders_needing_no_approval(self):
        order = self._native_waiting_order(500)
        self.company.po_approval_exemption_amount = 1000
        post_init_hook(self.env)
        order.invalidate_recordset()
        self.assertEqual(order.state, "purchase")

    def test_migration_records_confirmed_orders(self):
        self._create_rule(amount_min=1000, steps=[{"approver_type": "manager"}])
        self.company.po_approval_enabled = False
        order = self._create_order(price=500)
        self._confirm(order)
        self.company.po_approval_enabled = True
        order.sudo()._approval_write({"approved_amount": 0})
        post_init_hook(self.env)
        self.assertEqual(order.approved_amount, 500)
        self.assertEqual(order.approval_state, "approved")
