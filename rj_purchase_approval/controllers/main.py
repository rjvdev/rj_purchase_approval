from odoo import SUPERUSER_ID, http
from odoo.exceptions import UserError
from odoo.http import request


class PurchaseApprovalController(http.Controller):
    """Approval links sent by email.

    The token identifies the approval request: no Odoo session is needed, so
    approvers without an account (board members, donors) can decide too.
    Tokens are single-use and expire.
    """

    def _render(self, review, template="rj_purchase_approval.approval_page", **values):
        if review and review.partner_id.lang:
            request.update_context(lang=review.partner_id.lang)
        review = review.with_env(request.env).sudo() if review else None
        order = review.order_id if review else None
        values.update({
            "review": review,
            "order": order,
            "reviews": order._approval_cycle_reviews() if order else None,
            "no_header": True,
            "no_footer": True,
        })
        return request.render(template, values)

    def _as_approver(self, review):
        """Act as the approver (an internal user) or as the superuser (an external
        approver), so that the chatter and the documents created on confirmation
        are not signed by the public user."""
        return review.with_user(review.user_id.id or SUPERUSER_ID)

    def _client_info(self):
        httprequest = request.httprequest
        return {
            "ip_address": httprequest.remote_addr,
            "user_agent": httprequest.headers.get("User-Agent", ""),
        }

    @http.route("/purchase_approval/<string:token>/approve", type="http", auth="public",
                methods=["GET"], sitemap=False)
    def approve(self, token, **kwargs):
        Review = request.env["purchase.approval.review"].sudo()
        review, error = Review._get_by_token(token)
        if error:
            return self._render(review, error=error)
        # A HEAD request (link preview) must never approve.
        if request.httprequest.method != "GET":
            return self._render(review, error="invalid")
        try:
            self._as_approver(review)._decide("approve", channel="email", **self._client_info())
        except UserError as user_error:
            request.env.cr.rollback()
            return self._render(review, error="failed", message=str(user_error))
        return self._render(review, done="approve")

    @http.route("/purchase_approval/<string:token>/refuse", type="http", auth="public",
                methods=["GET", "POST"], sitemap=False)
    def refuse(self, token, decision=None, refusal_reason_id=None, comment=None, **kwargs):
        Review = request.env["purchase.approval.review"].sudo()
        review, error = Review._get_by_token(token)
        if error:
            return self._render(review, error=error)
        reasons = request.env["purchase.approval.refusal.reason"].sudo().with_context(
            lang=review.partner_id.lang
        ).search([])
        values = {"token": token, "reasons": reasons, "form": True}
        if request.httprequest.method != "POST":
            return self._render(review, **values)
        decision = decision if decision in ("refuse", "correction") else "refuse"
        reason = reasons.filtered(lambda r: str(r.id) == (refusal_reason_id or ""))
        comment = (comment or "").strip()[:5000]
        try:
            self._as_approver(review)._decide(
                decision,
                comment=comment,
                refusal_reason=reason if decision == "refuse" else False,
                channel="email",
                **self._client_info(),
            )
        except UserError as user_error:
            request.env.cr.rollback()
            values.update(message=str(user_error), decision=decision, comment=comment)
            return self._render(review, **values)
        return self._render(review, done=decision)
