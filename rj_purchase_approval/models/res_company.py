from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    po_approval_enabled = fields.Boolean(
        string="Purchase Approval Rules",
        default=True,
        help="Replace the native double validation with approval rules.",
    )
    po_approval_amount_basis = fields.Selection(
        [("untaxed", "Untaxed amount"), ("total", "Total amount")],
        string="Approval Amount Basis",
        default="untaxed",
        required=True,
    )
    po_approval_exemption_amount = fields.Monetary(
        string="Approval Exemption Threshold",
        currency_field="currency_id",
        help="Orders below this amount are approved automatically. 0 disables the threshold.",
    )
    po_approval_email = fields.Boolean(
        string="Approval by Email",
        default=True,
        help="Send each approver an email with Approve and Refuse buttons.",
    )
    po_approval_link_days = fields.Integer(
        string="Approval Link Validity (days)",
        default=7,
    )
    po_approval_auto_confirm = fields.Boolean(
        string="Confirm After Last Approval",
        default=True,
        help="Confirm the order as soon as the last approval is given. "
        "Otherwise the buyer confirms it.",
    )
    po_approval_close_on_refusal = fields.Boolean(
        string="Cancel Refused Orders",
        help="Cancel a refused order instead of setting it back to draft.",
    )
    po_approval_migrated = fields.Boolean(
        string="Native Double Validation Replaced",
        help="The native double validation was switched off when the approval rules were installed. "
        "It is switched on again if the module is uninstalled.",
    )
    po_approval_change_tolerance = fields.Float(
        string="Change Tolerance (%)",
        default=5.0,
        help="A confirmed order can increase by this percentage of its last approved "
        "amount without a new approval.",
    )
