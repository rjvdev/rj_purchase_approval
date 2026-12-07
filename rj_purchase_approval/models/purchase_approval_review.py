import hashlib
import secrets
from datetime import timedelta

from markupsafe import Markup

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import UserError

REVIEW_STATES = [
    ("waiting", "Waiting"),
    ("pending", "To Approve"),
    ("approved", "Approved"),
    ("refused", "Refused"),
    ("correction", "Sent Back for Correction"),
    ("cancelled", "Not Needed"),
]


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


class PurchaseApprovalReview(models.Model):
    """One approval request sent to one approver for one order and one cycle.

    Reviews are the audit trail: they are never deleted by the module.
    Every change of state goes through the methods of this model, in sudo.
    """

    _name = "purchase.approval.review"
    _description = "Purchase Approval Request"
    _order = "order_id, cycle desc, stage, step_index, id"
    _rec_name = "order_id"

    order_id = fields.Many2one(
        "purchase.order", required=True, ondelete="cascade", index=True, readonly=True
    )
    company_id = fields.Many2one(related="order_id.company_id", store=True)
    cycle = fields.Integer(readonly=True)
    kind = fields.Selection(
        [("order", "Order"), ("change", "Change")],
        required=True,
        default="order",
        readonly=True,
    )
    rule_id = fields.Many2one("purchase.approval.rule", readonly=True, ondelete="set null")
    step_id = fields.Many2one(
        "purchase.approval.rule.step", string="Rule Step", readonly=True, ondelete="set null"
    )
    step_name = fields.Char(string="Step", readonly=True)
    stage = fields.Integer(readonly=True, help="Steps of the same stage run at the same time.")
    step_index = fields.Integer(readonly=True)
    required_approvals = fields.Integer(readonly=True)
    user_id = fields.Many2one("res.users", string="Approver", readonly=True, index=True)
    partner_id = fields.Many2one("res.partner", string="Approver Contact", readonly=True)
    state = fields.Selection(REVIEW_STATES, default="waiting", required=True, readonly=True, index=True)
    request_date = fields.Datetime(readonly=True)
    decision_date = fields.Datetime(readonly=True)
    delay_hours = fields.Float(string="Delay (hours)", compute="_compute_delay_hours", store=True)
    channel = fields.Selection(
        [("odoo", "Odoo"), ("email", "Email link"), ("auto", "Automatic")],
        readonly=True,
    )
    comment = fields.Text(readonly=True)
    refusal_reason_id = fields.Many2one(
        "purchase.approval.refusal.reason", string="Refusal Reason", readonly=True
    )
    ip_address = fields.Char(string="IP Address", readonly=True, groups="purchase.group_purchase_manager")
    user_agent = fields.Char(readonly=True, groups="purchase.group_purchase_manager")
    activity_id = fields.Many2one("mail.activity", readonly=True, ondelete="set null")
    token_hash = fields.Char(readonly=True, copy=False, index="btree_not_null", groups="base.group_system")
    token_expiry = fields.Datetime(readonly=True, copy=False)

    @api.depends("request_date", "decision_date")
    def _compute_delay_hours(self):
        for review in self:
            if review.request_date and review.decision_date:
                delta = review.decision_date - review.request_date
                review.delay_hours = delta.total_seconds() / 3600
            else:
                review.delay_hours = 0.0

    @api.depends("order_id.name", "partner_id", "user_id", "step_name")
    def _compute_display_name(self):
        for review in self:
            approver = review.user_id.name or review.partner_id.name or ""
            review.display_name = f"{review.order_id.name} - {review.step_name or ''} - {approver}"

    # ------------------------------------------------------------------
    # Tokens
    # ------------------------------------------------------------------

    def _generate_token(self):
        """Create a new single-use token and return it in clear (never stored)."""
        self.ensure_one()
        token = secrets.token_urlsafe(32)
        days = self.order_id.company_id.po_approval_link_days or 7
        self.sudo().write({
            "token_hash": hash_token(token),
            "token_expiry": fields.Datetime.now() + timedelta(days=days),
        })
        return token

    @api.model
    def _get_by_token(self, token):
        """Return ``(review, error)``: the pending review of a valid token, or an error code."""
        if not token or len(token) > 128:
            return self.browse(), "invalid"
        review = self.sudo().search([("token_hash", "=", hash_token(token))], limit=1)
        if not review:
            return self.browse(), "invalid"
        if review.state != "pending" or review.cycle != review.order_id.approval_cycle:
            return review, "done"
        if review.token_expiry and review.token_expiry < fields.Datetime.now():
            return review, "expired"
        return review, False

    def _get_action_urls(self, token):
        self.ensure_one()
        base_url = self.order_id.get_base_url()
        return {
            "approve_url": f"{base_url}/purchase_approval/{token}/approve",
            "refuse_url": f"{base_url}/purchase_approval/{token}/refuse",
            "order_url": f"{base_url}/odoo/action-purchase.purchase_form_action/{self.order_id.id}",
        }

    # ------------------------------------------------------------------
    # Requests
    # ------------------------------------------------------------------

    def _request(self):
        """Ask the approvers of these (waiting) reviews: activity and email."""
        activity_type = self.env.ref(
            "rj_purchase_approval.mail_activity_type_purchase_approval", raise_if_not_found=False
        )
        template = self.env.ref(
            "rj_purchase_approval.mail_template_purchase_approval_request", raise_if_not_found=False
        )
        now = fields.Datetime.now()
        for review in self.sudo():
            order = review.order_id
            review.write({"state": "pending", "request_date": now})
            email = order.company_id.po_approval_email
            if review.user_id and activity_type and review.user_id.has_group("purchase.group_purchase_user"):
                summary = (
                    self.env._("Approve the change of %s", order.name)
                    if review.kind == "change" else self.env._("Approve %s", order.name)
                )
                activity = order.with_context(mail_activity_quick_update=email).activity_schedule(
                    activity_type_id=activity_type.id,
                    user_id=review.user_id.id,
                    summary=summary,
                    note=review.step_name,
                )
                review.activity_id = activity[:1]
            if email and template and review.partner_id.email:
                token = review._generate_token()
                # Sent as the superuser and attached to no document: the message,
                # which holds the links, must not be readable by the buyer.
                template.with_user(SUPERUSER_ID).with_context(**review._get_action_urls(token)).send_mail(
                    review.id,
                    email_layout_xmlid="mail.mail_notification_light",
                    email_values={
                        "model": False,
                        "res_id": False,
                        "author_id": order.company_id.partner_id.id,
                    },
                )

    def _close_activity(self, feedback=None):
        for review in self.sudo():
            activity = review.activity_id
            if activity and activity.exists():
                if feedback is None:
                    activity.unlink()
                else:
                    activity.action_feedback(feedback=feedback or "")

    def _cancel(self):
        """Close reviews that are no longer needed."""
        reviews = self.sudo().filtered(lambda review: review.state in ("waiting", "pending"))
        reviews._close_activity()
        # The token hash is kept: a later click says "already processed".
        reviews.write({"state": "cancelled"})

    # ------------------------------------------------------------------
    # Decisions
    # ------------------------------------------------------------------

    def _check_can_decide(self):
        """An internal user can decide only on their own pending request."""
        self.ensure_one()
        if self.state != "pending" or self.cycle != self.order_id.approval_cycle:
            raise UserError(self.env._("This approval request has already been processed."))
        if self.user_id != self.env.user:
            raise UserError(self.env._("This approval request is not addressed to you."))

    def _check_not_requester(self):
        """The author, the buyer and the submitter never approve the order,
        even if they became one of them after the request was sent."""
        self.ensure_one()
        requesters = self.order_id._approval_requesters()
        if (self.user_id and self.user_id in requesters) or self.partner_id in requesters.partner_id:
            raise UserError(self.env._(
                "You cannot decide on this order: you are its author, its buyer or you submitted it."
            ))

    def _decide(self, decision, comment=False, refusal_reason=False, channel="odoo",
                ip_address=False, user_agent=False):
        """Record the decision of the approver and move the order forward.

        :param decision: ``approve``, ``refuse`` or ``correction``
        """
        self.ensure_one()
        review = self.sudo()
        order = review.order_id
        _ = self.env._
        # Two approvers deciding at the same time must not both see the other
        # one still pending: decisions on an order are serialized.
        order.lock_for_update()
        review.invalidate_recordset(["state"])
        order.invalidate_recordset(["approval_cycle"])
        if review.state != "pending" or review.cycle != order.approval_cycle:
            raise UserError(_("This approval request has already been processed."))
        review._check_not_requester()
        if decision == "refuse":
            if not refusal_reason:
                raise UserError(_("Choose a refusal reason."))
            if refusal_reason.comment_required and not comment:
                raise UserError(_("Explain the refusal in a comment."))
        if decision == "correction" and not comment:
            raise UserError(_("Explain what must be corrected in a comment."))

        state = {"approve": "approved", "refuse": "refused", "correction": "correction"}[decision]
        review.write({
            "state": state,
            "decision_date": fields.Datetime.now(),
            "channel": channel,
            "comment": comment or False,
            "refusal_reason_id": refusal_reason.id if refusal_reason else False,
            "ip_address": ip_address or False,
            "user_agent": (user_agent or "")[:250] or False,
        })
        review._close_activity(feedback=comment or "")
        review._post_decision_message()
        if decision == "approve":
            order._approval_advance()
        else:
            order._approval_stop(review)
        return True

    def _post_decision_message(self):
        self.ensure_one()
        _ = self.env._
        approver = self.user_id.name or self.partner_id.name
        channel = dict(self._fields["channel"]._description_selection(self.env)).get(self.channel, "")
        if self.state == "approved":
            title = _("Approved by %(approver)s (%(step)s, %(channel)s)")
        elif self.state == "refused":
            title = _("Refused by %(approver)s (%(step)s, %(channel)s)")
        else:
            title = _("Sent back for correction by %(approver)s (%(step)s, %(channel)s)")
        body = Markup("<p><b>%s</b></p>") % (
            title % {"approver": approver, "step": self.step_name or "", "channel": channel}
        )
        if self.refusal_reason_id:
            body += Markup("<p>%s %s</p>") % (_("Reason:"), self.refusal_reason_id.name)
        if self.comment:
            body += Markup("<p>%s</p>") % self.comment
        self.order_id.message_post(
            body=body,
            author_id=self.partner_id.id,
            subtype_xmlid="mail.mt_note",
        )
