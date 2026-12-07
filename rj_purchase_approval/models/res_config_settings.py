from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    po_approval_enabled = fields.Boolean(
        related="company_id.po_approval_enabled", readonly=False
    )
    po_approval_amount_basis = fields.Selection(
        related="company_id.po_approval_amount_basis", readonly=False
    )
    po_approval_exemption_amount = fields.Monetary(
        related="company_id.po_approval_exemption_amount",
        currency_field="company_currency_id",
        readonly=False,
    )
    po_approval_email = fields.Boolean(
        related="company_id.po_approval_email", readonly=False
    )
    po_approval_link_days = fields.Integer(
        related="company_id.po_approval_link_days", readonly=False
    )
    po_approval_auto_confirm = fields.Boolean(
        related="company_id.po_approval_auto_confirm", readonly=False
    )
    po_approval_close_on_refusal = fields.Boolean(
        related="company_id.po_approval_close_on_refusal", readonly=False
    )
    po_approval_change_tolerance = fields.Float(
        related="company_id.po_approval_change_tolerance", readonly=False
    )
    group_purchase_approval_advanced = fields.Boolean(
        string="Advanced Approval Rules",
        implied_group="rj_purchase_approval.group_purchase_approval_advanced",
        help="Show the advanced criteria and options of approval rules.",
    )
