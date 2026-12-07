from odoo import fields, models


class PurchaseApprovalRefusalReason(models.Model):
    _name = "purchase.approval.refusal.reason"
    _description = "Purchase Approval Refusal Reason"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    comment_required = fields.Boolean(
        help="The approver must explain the refusal in a comment."
    )
