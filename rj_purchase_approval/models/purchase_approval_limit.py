from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PurchaseApprovalLimit(models.Model):
    """Signing limits of an employee or a job position.

    A limit set on the employee replaces the limits of their job position.
    """

    _name = "purchase.approval.limit"
    _description = "Purchase Signing Limit"
    _order = "company_id, employee_id, job_id, currency_id"
    _check_company_auto = True

    employee_id = fields.Many2one(
        "hr.employee", string="Employee", index=True, check_company=True
    )
    job_id = fields.Many2one(
        "hr.job", string="Job Position", index=True, check_company=True
    )
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    currency_id = fields.Many2one(
        "res.currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    document_type = fields.Selection(
        [("purchase_order", "Purchase Order")],
        required=True,
        default="purchase_order",
    )
    purchase_limit = fields.Monetary(
        string="Purchase Without Approval Up To",
        help="Orders of this buyer up to this amount need no approval. 0 = none.",
    )
    approval_limit = fields.Monetary(
        string="Can Approve Up To",
        help="Highest amount this person can approve. 0 = none.",
    )

    @api.constrains("employee_id", "job_id")
    def _check_employee_or_job(self):
        for limit in self:
            if bool(limit.employee_id) == bool(limit.job_id):
                raise ValidationError(
                    self.env._("A signing limit applies either to an employee or to a job position.")
                )

    @api.depends("employee_id", "job_id", "currency_id")
    def _compute_display_name(self):
        for limit in self:
            holder = limit.employee_id.name or limit.job_id.name or ""
            limit.display_name = f"{holder} ({limit.currency_id.name or ''})"

    @api.model
    def _get_limits(self, employee, company, document_type="purchase_order"):
        """Limits that apply to ``employee`` in ``company``."""
        if not employee:
            return self.browse()
        limits = self.sudo().search([
            ("company_id", "=", company.id),
            ("document_type", "=", document_type),
            ("employee_id", "=", employee.id),
        ])
        if not limits and employee.job_id:
            limits = self.sudo().search([
                ("company_id", "=", company.id),
                ("document_type", "=", document_type),
                ("job_id", "=", employee.job_id.id),
            ])
        return limits

    def _covers(self, field_name, amount, currency, company, date):
        """Whether one of these limits covers ``amount`` (expressed in ``currency``)."""
        for limit in self:
            limit_value = limit[field_name]
            if limit_value <= 0:
                continue
            converted = currency._convert(amount, limit.currency_id, company, date)
            if limit.currency_id.compare_amounts(converted, limit_value) <= 0:
                return True
        return False
