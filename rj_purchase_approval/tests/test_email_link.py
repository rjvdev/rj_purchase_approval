import re
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged

from .common import PurchaseApprovalCommon

TOKEN_RE = re.compile(r"/purchase_approval/([A-Za-z0-9_\-]+)/(approve|refuse)")


@tagged("post_install", "-at_install")
class TestEmailLink(PurchaseApprovalCommon, HttpCase):
    """Approval from the email, without an Odoo session."""

    def _email_tokens(self, order, partner):
        mails = self.env["mail.mail"].search([("recipient_ids", "in", partner.ids)])
        mails = mails.filtered(lambda m: order.name in (m.subject or "") and "/purchase_approval/" in m.body_html)
        self.assertTrue(mails, f"An approval email is sent to {partner.name}")
        found = dict((action, token) for token, action in TOKEN_RE.findall(mails[-1:].body_html))
        self.assertEqual(set(found), {"approve", "refuse"})
        return found

    def _external_order(self):
        self._create_rule(steps=[{"approver_type": "external", "partner_ids": [self.external.id]}])
        order = self._create_order()
        self._confirm(order)
        self.assertEqual(order.state, "to approve")
        return order

    def test_email_contains_order_and_buttons(self):
        order = self._external_order()
        mail = self.env["mail.mail"].search([("recipient_ids", "in", self.external.ids)], order="id desc", limit=1)
        self.assertIn(order.name, mail.subject)
        self.assertIn(self.vendor.name, mail.body_html)
        self.assertIn(self.product.name, mail.body_html)

    def test_external_approves_with_one_click(self):
        order = self._external_order()
        tokens = self._email_tokens(order, self.external)
        response = self.url_open(f"/purchase_approval/{tokens['approve']}/approve")
        self.assertEqual(response.status_code, 200)
        self.assertIn("your approval is recorded", response.text)
        order.invalidate_recordset()
        self.assertEqual(order.state, "purchase")
        review = order.approval_current_review_ids
        self.assertEqual(review.state, "approved")
        self.assertEqual(review.channel, "email")
        self.assertTrue(review.ip_address)

        # Single use.
        response = self.url_open(f"/purchase_approval/{tokens['approve']}/approve")
        self.assertIn("already been processed", response.text)

    def test_head_request_does_not_approve(self):
        order = self._external_order()
        tokens = self._email_tokens(order, self.external)
        self.opener.head(self.base_url() + f"/purchase_approval/{tokens['approve']}/approve", timeout=30)
        order.invalidate_recordset()
        self.assertEqual(order.state, "to approve")

    def test_internal_approver_by_email(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        tokens = self._email_tokens(order, self.manager.partner_id)
        self.url_open(f"/purchase_approval/{tokens['approve']}/approve")
        order.invalidate_recordset()
        self.assertEqual(order.state, "purchase")
        review = order.approval_current_review_ids
        self.assertFalse(review.activity_id.exists() and review.activity_id.active)

    def test_refuse_page_and_post(self):
        order = self._external_order()
        tokens = self._email_tokens(order, self.external)
        url = f"/purchase_approval/{tokens['refuse']}/refuse"
        page = self.url_open(url)
        self.assertIn(self.reason.name, page.text)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)

        # Without reason: refused by the server, the page shows the error.
        response = self.url_open(url, data={"csrf_token": csrf, "decision": "refuse", "comment": ""})
        self.assertIn("Choose a refusal reason", response.text)
        order.invalidate_recordset()
        self.assertEqual(order.state, "to approve")

        response = self.url_open(url, data={
            "csrf_token": csrf, "decision": "refuse", "refusal_reason_id": str(self.reason.id),
            "comment": "Too expensive",
        })
        self.assertIn("your refusal is recorded", response.text)
        order.invalidate_recordset()
        self.assertEqual(order.approval_state, "refused")
        review = order.approval_current_review_ids
        self.assertEqual(review.refusal_reason_id, self.reason)
        self.assertEqual(review.comment, "Too expensive")

    def test_correction_from_email(self):
        order = self._external_order()
        tokens = self._email_tokens(order, self.external)
        url = f"/purchase_approval/{tokens['refuse']}/refuse"
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.url_open(url).text).group(1)
        self.url_open(url, data={"csrf_token": csrf, "decision": "correction", "comment": "Add a quote"})
        order.invalidate_recordset()
        self.assertEqual(order.approval_state, "to_correct")
        self.assertEqual(order.state, "draft")

    def test_links_not_readable_by_the_buyer(self):
        """The buyer must not find the approver's link in a message."""
        order = self._external_order()
        self._email_tokens(order, self.external)
        messages = self.env["mail.message"].with_user(self.buyer).search(
            [("body", "ilike", "/purchase_approval/")]
        )
        self.assertFalse(messages)
        reviews = self.env["purchase.approval.review"].with_user(self.buyer).search([("order_id", "=", order.id)])
        self.assertTrue(reviews)
        with self.assertRaises(AccessError):
            reviews.read(["token_hash"])

    def test_approver_email_cannot_be_redirected(self):
        """A buyer must not redirect an approver's links to their own mailbox."""
        self.buyer.group_ids = [(4, self.env.ref("base.group_partner_manager").id)]
        self._create_rule(steps=[{"approver_type": "external", "partner_ids": [self.external.id]}])
        with self.assertRaises(AccessError):
            self.external.with_user(self.buyer).email = "buyer-inbox@example.com"
        with self.assertRaises(AccessError):
            self.manager.partner_id.with_user(self.buyer).email = "buyer-inbox@example.com"
        # Their own address, an unrelated contact, and a purchase administrator: allowed.
        self.buyer.partner_id.with_user(self.buyer).email = "pa_buyer2@example.com"
        self.vendor.with_user(self.buyer).email = "sales@vendor.example.com"
        self.external.with_user(self.purchase_admin).email = "board2@example.com"
        self.assertEqual(self.external.email, "board2@example.com")

    def test_email_click_signed_by_approver(self):
        self._create_rule(steps=[{"approver_type": "manager"}])
        order = self._create_order()
        self._confirm(order)
        tokens = self._email_tokens(order, self.manager.partner_id)
        self.url_open(f"/purchase_approval/{tokens['approve']}/approve")
        order.invalidate_recordset()
        public = self.env.ref("base.public_user").partner_id
        self.assertNotIn(public, order.message_ids.author_id)

    def test_expired_and_invalid_links(self):
        order = self._external_order()
        tokens = self._email_tokens(order, self.external)
        response = self.url_open("/purchase_approval/not-a-real-token/approve")
        self.assertIn("This link is not valid", response.text)
        order.approval_current_review_ids.sudo().token_expiry = fields.Datetime.now() - timedelta(minutes=1)
        response = self.url_open(f"/purchase_approval/{tokens['approve']}/approve")
        self.assertIn("This link has expired", response.text)
        order.invalidate_recordset()
        self.assertEqual(order.state, "to approve")

    def test_link_invalid_after_restart(self):
        order = self._external_order()
        tokens = self._email_tokens(order, self.external)
        order.with_user(self.buyer).order_line.product_qty = 2
        response = self.url_open(f"/purchase_approval/{tokens['approve']}/approve")
        self.assertIn("already been processed", response.text)
        order.invalidate_recordset()
        self.assertEqual(order.state, "to approve")
