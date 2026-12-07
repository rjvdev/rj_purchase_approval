from odoo import api, fields, models
from odoo.exceptions import UserError


class PurchaseApprovalDecisionWizard(models.TransientModel):
    _name = "purchase.approval.decision.wizard"
    _description = "Purchase Approval Decision"

    order_id = fields.Many2one("purchase.order", required=True)
    decision = fields.Selection(
        [("approve", "Approve"), ("refuse", "Refuse"), ("correction", "Send Back for Correction")],
        required=True,
        default="approve",
    )
    comment = fields.Text()
    refusal_reason_id = fields.Many2one("purchase.approval.refusal.reason", string="Reason")
    comment_required = fields.Boolean(compute="_compute_comment_required")
    change_summary = fields.Html(related="order_id.approval_change_summary")
    approval_state = fields.Selection(related="order_id.approval_state")

    @api.depends("decision", "refusal_reason_id")
    def _compute_comment_required(self):
        for wizard in self:
            wizard.comment_required = wizard.decision == "correction" or (
                wizard.decision == "refuse" and wizard.refusal_reason_id.comment_required
            )

    def action_confirm(self):
        self.ensure_one()
        review = self.env["purchase.approval.review"].sudo().search([
            ("order_id", "=", self.order_id.id),
            ("state", "=", "pending"),
            ("cycle", "=", self.order_id.approval_cycle),
            ("user_id", "=", self.env.uid),
        ], limit=1)
        if not review:
            raise UserError(self.env._("This order is not waiting for your approval."))
        review.with_user(self.env.user)._check_can_decide()
        review._decide(
            self.decision,
            comment=self.comment,
            refusal_reason=self.refusal_reason_id,
            channel="odoo",
        )
        return {"type": "ir.actions.act_window_close"}
