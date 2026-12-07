from odoo import Command
from odoo.tests import TransactionCase, new_test_user


class PurchaseApprovalCommon(TransactionCase):
    """Buyer -> manager -> director -> CEO, plus a finance group and an external approver."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=False, mail_create_nolog=True))
        cls.company = cls.env.company
        cls.company.write({
            "po_approval_enabled": True,
            "po_approval_amount_basis": "untaxed",
            "po_approval_exemption_amount": 0.0,
            "po_approval_email": True,
            "po_approval_auto_confirm": True,
            "po_approval_close_on_refusal": False,
            "po_approval_change_tolerance": 5.0,
            "po_double_validation": "one_step",
        })
        cls.currency = cls.company.currency_id
        # Rules from demo data or from the migration must not interfere.
        cls.env["purchase.approval.rule"].search([]).active = False

        def user(login, groups="base.group_user,purchase.group_purchase_user"):
            return new_test_user(cls.env, login=login, groups=groups, email=f"{login}@example.com",
                                 company_id=cls.company.id, company_ids=[cls.company.id])

        cls.buyer = user("pa_buyer")
        cls.manager = user("pa_manager")
        cls.director = user("pa_director")
        cls.ceo = user("pa_ceo")
        cls.finance1 = user("pa_finance1")
        cls.finance2 = user("pa_finance2")
        cls.finance3 = user("pa_finance3")
        cls.purchase_admin = user("pa_admin", groups="base.group_user,purchase.group_purchase_manager")
        cls.finance_group = cls.env["res.groups"].create({
            "name": "Approval test finance",
            "user_ids": [Command.set((cls.finance1 | cls.finance2 | cls.finance3).ids)],
        })

        Employee = cls.env["hr.employee"]
        cls.job_director = cls.env["hr.job"].create({"name": "Approval test director"})
        cls.emp_ceo = Employee.create({"name": "CEO", "user_id": cls.ceo.id, "company_id": cls.company.id})
        cls.emp_director = Employee.create({
            "name": "Director", "user_id": cls.director.id, "parent_id": cls.emp_ceo.id,
            "job_id": cls.job_director.id, "company_id": cls.company.id,
        })
        cls.emp_manager = Employee.create({
            "name": "Manager", "user_id": cls.manager.id, "parent_id": cls.emp_director.id,
            "company_id": cls.company.id,
        })
        cls.department = cls.env["hr.department"].create({
            "name": "Logistics (approval test)", "manager_id": cls.emp_director.id, "company_id": cls.company.id,
        })
        cls.other_department = cls.env["hr.department"].create({
            "name": "Sales (approval test)", "company_id": cls.company.id,
        })
        cls.emp_buyer = Employee.create({
            "name": "Buyer", "user_id": cls.buyer.id, "parent_id": cls.emp_manager.id,
            "department_id": cls.department.id, "company_id": cls.company.id,
        })

        cls.vendor = cls.env["res.partner"].create({"name": "Approval Vendor", "email": "vendor@example.com"})
        cls.external = cls.env["res.partner"].create({"name": "Board Member", "email": "board@example.com"})
        cls.category = cls.env["product.category"].create({"name": "Approval test equipment"})
        cls.product = cls.env["product.product"].create({
            "name": "Approval desk", "type": "consu", "categ_id": cls.category.id,
            "standard_price": 100.0, "taxes_id": False, "supplier_taxes_id": False,
            "purchase_method": "purchase",
        })
        cls.service = cls.env["product.product"].create({
            "name": "Approval consulting", "type": "service", "supplier_taxes_id": False,
        })
        cls.reason = cls.env.ref("rj_purchase_approval.refusal_reason_price")
        cls.reason_other = cls.env.ref("rj_purchase_approval.refusal_reason_other")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _create_rule(self, steps=None, **values):
        vals = {"name": "Test rule", "company_id": self.company.id, "currency_id": self.currency.id}
        vals.update(values)
        vals["step_ids"] = [Command.create(step) for step in (steps or [])]
        return self.env["purchase.approval.rule"].create(vals)

    def _create_order(self, price=100.0, qty=1.0, product=None, partner=None, user=None):
        user = user or self.buyer
        return self.env["purchase.order"].with_user(user).create({
            "partner_id": (partner or self.vendor).id,
            "user_id": user.id,
            "order_line": [Command.create({
                "product_id": (product or self.product).id,
                "product_qty": qty,
                "price_unit": price,
                "tax_ids": [Command.clear()],
            })],
        }).with_user(self.env.user)

    def _confirm(self, order, user=None):
        order.with_user(user or self.buyer).button_confirm()
        order.invalidate_recordset()

    def _pending(self, order):
        return order.approval_current_review_ids.filtered(lambda r: r.state == "pending")

    def _decide(self, order, user, decision, comment=False, reason=False):
        wizard = self.env["purchase.approval.decision.wizard"].with_user(user).create({
            "order_id": order.id,
            "decision": decision,
            "comment": comment,
            "refusal_reason_id": reason.id if reason else False,
        })
        wizard.action_confirm()
        order.invalidate_recordset()
