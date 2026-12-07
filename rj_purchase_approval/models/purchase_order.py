import hashlib
import json

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import format_amount

APPROVAL_STATES = [
    ("none", "Not Submitted"),
    ("not_required", "No Approval Needed"),
    ("pending", "Waiting for Approval"),
    ("to_correct", "To Correct"),
    ("approved", "Approved"),
    ("refused", "Refused"),
    ("change_pending", "Change to Approve"),
    ("change_refused", "Change Refused"),
    ("change_to_correct", "Change to Correct"),
]
# Approval states of a confirmed order whose change blocks receipts and bills.
CHANGE_BLOCKING_STATES = ("change_pending", "change_refused", "change_to_correct")
# Fields of the order and of its lines whose change restarts the approval.
ORDER_TRACKED_FIELDS = {"partner_id", "currency_id", "order_line", "user_id", "company_id", "date_order"}
LINE_TRACKED_FIELDS = {
    "product_id", "product_qty", "price_unit", "tax_ids", "discount", "product_uom_id", "analytic_distribution",
}
# Context value marking the line writes of an order save, checked once at the
# end of the save. A Python object, so that no RPC client can send it.
DEFER_CHECK = object()

# Fields only the module itself (in sudo) may write.
ORDER_PROTECTED_FIELDS = {
    "approval_state", "approval_rule_id", "approval_cycle", "approval_fingerprint",
    "approval_requester_id", "approved_amount", "approved_partner_id",
}
LINE_PROTECTED_FIELDS = {"approved", "approved_qty", "approved_price_unit", "approved_product_id"}


def check_protected_fields(records, vals_list, protected):
    """Approval fields cannot be written through the ORM API by a user (RPC)."""
    if records.env.su:
        return
    for vals in vals_list:
        forbidden = protected & set(vals)
        if forbidden:
            raise AccessError(records.env._(
                "The approval fields (%s) are managed by the approval process.", ", ".join(sorted(forbidden))
            ))


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    approval_active = fields.Boolean(related="company_id.po_approval_enabled")
    approval_state = fields.Selection(
        APPROVAL_STATES,
        string="Approval Status",
        default="none",
        required=True,
        copy=False,
        readonly=True,
        tracking=True,
        index=True,
    )
    approval_rule_id = fields.Many2one(
        "purchase.approval.rule", string="Approval Rule", copy=False, readonly=True
    )
    approval_cycle = fields.Integer(copy=False, readonly=True)
    approval_fingerprint = fields.Char(copy=False, readonly=True)
    approval_requester_id = fields.Many2one(
        "res.users", string="Submitted By", copy=False, readonly=True,
        help="User who started the current approval cycle. They cannot approve it.",
    )
    approval_review_ids = fields.One2many(
        "purchase.approval.review", "order_id", string="Approval History", readonly=True
    )
    approval_current_review_ids = fields.One2many(
        "purchase.approval.review",
        compute="_compute_approval_current_review_ids",
        string="Approval Circuit",
    )
    approval_waiting_on = fields.Char(
        string="Waiting For", compute="_compute_approval_current_review_ids"
    )
    approval_can_review = fields.Boolean(
        compute="_compute_approval_can_review",
        search="_search_approval_can_review",
        string="To Approve by Me",
    )
    approved_amount = fields.Monetary(string="Last Approved Amount", copy=False, readonly=True)
    approved_partner_id = fields.Many2one("res.partner", copy=False, readonly=True)
    approval_change_summary = fields.Html(
        string="Change to Approve", compute="_compute_approval_change_summary", sanitize=False
    )

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------

    @api.depends("approval_review_ids.state", "approval_cycle")
    def _compute_approval_current_review_ids(self):
        for order in self:
            reviews = order.approval_review_ids.filtered(
                lambda review: review.cycle == order.approval_cycle and order.approval_cycle
            )
            order.approval_current_review_ids = reviews
            pending = reviews.filtered(lambda review: review.state == "pending")
            order.approval_waiting_on = ", ".join(
                pending.mapped(lambda review: review.user_id.name or review.partner_id.name)
            )

    @api.depends_context("uid")
    @api.depends("approval_review_ids.state", "approval_review_ids.user_id", "approval_cycle")
    def _compute_approval_can_review(self):
        for order in self:
            order.approval_can_review = bool(order.approval_review_ids.filtered(
                lambda review: review.state == "pending"
                and review.cycle == order.approval_cycle
                and review.user_id == self.env.user
            ))

    def _search_approval_can_review(self, operator, value):
        if operator in ("=", "!="):
            operator, value = ("in" if operator == "=" else "not in"), [value]
        if operator not in ("in", "not in"):
            return NotImplemented
        positive = (operator == "in") == (True in value)
        reviews = self.env["purchase.approval.review"].sudo().search([
            ("state", "=", "pending"), ("user_id", "=", self.env.uid),
        ])
        order_ids = reviews.filtered(lambda r: r.cycle == r.order_id.approval_cycle).order_id.ids
        return Domain("id", "in" if positive else "not in", order_ids)

    @api.depends(
        "approval_state", "order_line.product_qty", "order_line.price_unit", "order_line.approved",
        "order_line.approved_qty", "order_line.approved_price_unit", "approved_amount",
        "partner_id", "approved_partner_id",
    )
    def _compute_approval_change_summary(self):
        for order in self:
            order.approval_change_summary = (
                order._approval_change_html() if order.approval_state in CHANGE_BLOCKING_STATES else False
            )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _approval_amount(self):
        """Amount the approval is based on, in the order currency."""
        self.ensure_one()
        if self.company_id.po_approval_amount_basis == "total":
            return self.amount_total
        return self.amount_untaxed

    def _approval_date(self):
        self.ensure_one()
        return self.date_order or fields.Date.context_today(self)

    def _approval_skip_check(self):
        """Internal writes of the module skip the change detection. The flag is
        honoured in sudo only, so that an RPC client cannot use it."""
        return self.env.su and self.env.context.get("purchase_approval_no_check")

    def _approval_requesters(self):
        """Users who cannot approve the order: its author, its buyer and the
        user who submitted the current cycle."""
        self.ensure_one()
        users = self.create_uid | self.user_id | self.approval_requester_id
        return users.filtered(lambda user: not user._is_superuser())

    def _approval_employee(self, user):
        """Employee of ``user`` in the company of the order (whatever the active company)."""
        self.ensure_one()
        if not user:
            return self.env["hr.employee"]
        Employee = self.env["hr.employee"].sudo().with_context(active_test=True)
        return (
            Employee.search([("user_id", "=", user.id), ("company_id", "=", self.company_id.id)], limit=1)
            or Employee.search([("user_id", "=", user.id)], limit=1)
        )

    def _approval_buyer_employee(self):
        self.ensure_one()
        return self._approval_employee(self.user_id or self.create_uid)

    def _approval_vendor_has_history(self):
        self.ensure_one()
        return bool(self.sudo().search_count([
            ("id", "!=", self.id),
            ("company_id", "=", self.company_id.id),
            ("partner_id", "child_of", self.partner_id.commercial_partner_id.id),
            ("state", "=", "purchase"),
        ], limit=1))

    def _approval_fingerprint(self):
        """Everything an approval depends on: when it changes, the approval is obsolete."""
        self.ensure_one()
        lines = [
            (line.id, line.product_id.id, line.product_qty, line.price_unit, line.discount,
             sorted(line.tax_ids.ids), line.product_uom_id.id, line.analytic_distribution or {})
            for line in self.order_line.filtered(lambda line: not line.display_type)
        ]
        data = [
            self.partner_id.id, self.currency_id.id, self.user_id.id, self.company_id.id,
            str(self.date_order), sorted(lines, key=lambda line: line[0] or 0),
        ]
        return hashlib.sha1(json.dumps(data, default=str, sort_keys=True).encode()).hexdigest()

    def _approval_cycle_reviews(self):
        self.ensure_one()
        return self.approval_review_ids.sudo().filtered(lambda r: r.cycle == self.approval_cycle)

    def _approval_write(self, vals):
        """Internal write of approval fields."""
        self.sudo().with_context(purchase_approval_no_check=True).write(vals)

    def _approval_message(self, body, notify_buyer=False):
        self.ensure_one()
        partner_ids = []
        if notify_buyer:
            partner_ids = (self.user_id | self.create_uid).partner_id.ids
        self.sudo().message_post(
            body=body, partner_ids=partner_ids, subtype_xmlid="mail.mt_note"
        )

    # ------------------------------------------------------------------
    # Is an approval needed?
    # ------------------------------------------------------------------

    def _approval_get_rule(self, requester=None):
        """Rule that applies to the order, or an empty recordset when the
        order needs no approval.

        :param requester: user submitting the order; their purchase limit must
            cover the order too (the stricter limit applies).
        """
        self.ensure_one()
        company = self.company_id
        amount = self._approval_amount()
        date = self._approval_date()
        Rule = self.env["purchase.approval.rule"]
        if company.po_approval_exemption_amount:
            company_amount = self.currency_id._convert(amount, company.currency_id, company, date)
            if company.currency_id.compare_amounts(company_amount, company.po_approval_exemption_amount) < 0:
                return Rule
        Limit = self.env["purchase.approval.limit"]
        buyers = (self.user_id or self.create_uid) | (requester or self.env["res.users"])
        buyers = buyers.filtered(lambda user: not user._is_superuser())
        if buyers and all(
            Limit._get_limits(self._approval_employee(user), company)._covers(
                "purchase_limit", amount, self.currency_id, company, date)
            for user in buyers
        ):
            return Rule
        rule = Rule._find_rule(self, amount)
        if not rule.step_ids:
            return Rule
        return rule

    def _approval_build_reviews(self, rule, kind):
        """Create the reviews of a new cycle for ``rule``. Nothing is sent yet.

        The current user is recorded as the requester of the cycle.
        """
        self.ensure_one()
        _ = self.env._
        requester = self.env.user if not self.env.user._is_superuser() else self.env["res.users"]
        self._approval_write({"approval_requester_id": requester.id})
        amount = self._approval_amount()
        stages = []
        for step in rule.step_ids.sorted(lambda s: (s.sequence, s.id)):
            if step.parallel and stages:
                stages[-1].append(step)
            else:
                stages.append([step])
        vals_list = []
        cycle = self.approval_cycle + 1
        step_index = 0
        for stage_index, steps in enumerate(stages):
            for step in steps:
                approvers = step._get_approvers(self, amount)
                if not approvers:
                    raise UserError(_(
                        "Nobody can approve the step \"%(step)s\" of the rule \"%(rule)s\" for %(order)s. "
                        "The author, the buyer and the person who submits an order cannot approve it. "
                        "Check the rule, the managers of the buyer or the signing limits.",
                        step=step._label(), rule=rule.name, order=self.name,
                    ))
                if not self.company_id.po_approval_email:
                    without_access = [
                        partner.name for user, partner in approvers
                        if not user or not user.has_group("purchase.group_purchase_user")
                    ]
                    if without_access:
                        raise UserError(_(
                            "%(approvers)s cannot open purchase orders and approval by email is "
                            "disabled. Give them access to Purchase or enable approval by email.",
                            approvers=", ".join(without_access),
                        ))
                required = step._required_approvals(len(approvers))
                for user, partner in approvers:
                    vals_list.append({
                        "order_id": self.id,
                        "cycle": cycle,
                        "kind": kind,
                        "rule_id": rule.id,
                        "step_id": step.id,
                        "step_name": step._label(),
                        "stage": stage_index,
                        "step_index": step_index,
                        "required_approvals": required,
                        "user_id": user.id or False,
                        "partner_id": partner.id,
                    })
                step_index += 1
        self.env["purchase.approval.review"].sudo().create(vals_list)
        self._approval_write({
            "approval_cycle": cycle,
            "approval_rule_id": rule.id,
            "approval_fingerprint": self._approval_fingerprint(),
        })

    # ------------------------------------------------------------------
    # Circuit
    # ------------------------------------------------------------------

    def _approval_advance(self):
        """Move the circuit forward after a decision: close completed steps,
        start the next stage, or finish the approval."""
        self.ensure_one()
        reviews = self._approval_cycle_reviews()
        while True:
            pending = reviews.filtered(lambda r: r.state == "pending")
            if pending:
                stage = min(pending.mapped("stage"))
                if not self._approval_close_done_steps(reviews.filtered(lambda r: r.stage == stage)):
                    return
                continue
            waiting = reviews.filtered(lambda r: r.state == "waiting")
            if not waiting:
                self._approval_finish()
                return
            self._approval_start_stage(reviews, min(waiting.mapped("stage")))

    def _approval_close_done_steps(self, stage_reviews):
        """Cancel the open reviews of the steps that have enough approvals.

        :return: whether every step of the stage is done
        """
        stage_done = True
        for step_index in set(stage_reviews.mapped("step_index")):
            step_reviews = stage_reviews.filtered(lambda r: r.step_index == step_index)
            approved = step_reviews.filtered(lambda r: r.state == "approved")
            if len(approved) >= step_reviews[0].required_approvals:
                step_reviews._cancel()
            else:
                stage_done = False
        return stage_done

    def _approval_start_stage(self, reviews, stage):
        stage_reviews = reviews.filtered(lambda r: r.stage == stage and r.state == "waiting")
        approved_partners = reviews.filtered(lambda r: r.state == "approved").partner_id
        skipped = stage_reviews.filtered(
            lambda r: r.step_id.skip_if_approved and r.partner_id in approved_partners
        )
        if skipped:
            now = fields.Datetime.now()
            skipped.write({
                "state": "approved",
                "channel": "auto",
                "request_date": now,
                "decision_date": now,
                "comment": self.env._("Already approved at a previous step."),
            })
            # Steps already complete thanks to the skipped approvers ask nobody.
            self._approval_close_done_steps(stage_reviews)
        stage_reviews.filtered(lambda r: r.state == "waiting")._request()

    def _approval_finish(self):
        self.ensure_one()
        _ = self.env._
        order = self.sudo()
        kind = order._approval_cycle_reviews()[:1].kind or "order"
        order._approval_write({"approval_state": "approved"})
        if kind == "change":
            order._approval_take_snapshot()
            order._approval_message(
                Markup("<p>%s</p>") % _("The change of the order is approved."), notify_buyer=True
            )
            return
        if order.company_id.po_approval_auto_confirm and order.state == "to approve":
            order.button_approve()
            order._approval_message(
                Markup("<p>%s</p>") % _("The order is approved and confirmed."), notify_buyer=True
            )
        else:
            order._approval_message(
                Markup("<p>%s</p>") % _("The order is approved. It can now be confirmed."),
                notify_buyer=True,
            )

    def _approval_stop(self, review):
        """End the cycle after a refusal or a request for correction."""
        self.ensure_one()
        _ = self.env._
        order = self.sudo()
        order._approval_cycle_reviews()._cancel()
        kind = review.kind
        refused = review.state == "refused"
        no_check = order.with_context(purchase_approval_no_check=True)
        if kind == "change":
            state = "change_refused" if refused else "change_to_correct"
        else:
            state = "refused" if refused else "to_correct"
            if refused and order.company_id.po_approval_close_on_refusal:
                no_check.button_cancel()
            else:
                no_check.button_draft()
        order._approval_write({"approval_state": state})
        if refused:
            text = _("The order is refused: %s", review.refusal_reason_id.name)
        elif kind == "change":
            text = _("The change must be corrected, then submitted again.")
        else:
            text = _("The order must be corrected, then confirmed again.")
        order._approval_message(Markup("<p>%s</p>") % text, notify_buyer=True)

    def _approval_restart(self, kind):
        """The order changed during the circuit (or after its approval, before
        its confirmation): cancel the cycle and start again."""
        self.ensure_one()
        self.lock_for_update()
        self._approval_cycle_reviews()._cancel()
        self._approval_message(Markup("<p>%s</p>") % self.env._(
            "The order was modified during its approval: the approval circuit starts again."
        ))
        rule = self._approval_get_rule(requester=self.env.user)
        if not rule:
            if kind == "change":
                self._approval_take_snapshot()
                self._approval_write({"approval_state": "approved"})
            else:
                self._approval_write({"approval_state": "not_required"})
                self.sudo().button_approve()
            return
        self._approval_build_reviews(rule, kind)
        self._approval_write({"approval_state": "change_pending" if kind == "change" else "pending"})
        self._approval_advance()

    def _approval_take_snapshot(self):
        """Remember what was approved, to measure later changes."""
        for order in self.sudo().with_context(purchase_approval_no_check=True):
            order.write({
                "approved_amount": order._approval_amount(),
                "approved_partner_id": order.partner_id.id,
                "approval_fingerprint": order._approval_fingerprint(),
            })
            for line in order.order_line.filtered(lambda line: not line.display_type):
                line.write({
                    "approved": True,
                    "approved_product_id": line.product_id.id,
                    "approved_qty": line.product_qty,
                    "approved_price_unit": line.price_unit,
                })

    # ------------------------------------------------------------------
    # Changes after confirmation
    # ------------------------------------------------------------------

    def _approval_change_needs_review(self):
        """A confirmed order needs a new approval if its vendor changed, if it
        contains a new product, or if its amount grew beyond the tolerance."""
        self.ensure_one()
        if self.approved_partner_id and self.partner_id != self.approved_partner_id:
            return True
        lines = self.order_line.filtered(lambda line: not line.display_type and line.product_id)
        # A line whose product was replaced counts as a new line.
        approved_lines = lines.filtered(lambda line: line.approved and line.product_id == line.approved_product_id)
        approved_products = approved_lines.product_id
        # Lines without quantity (a product received without being ordered) add nothing.
        new_lines = (lines - approved_lines).filtered(lambda line: line.product_qty)
        if any(line.product_id not in approved_products for line in new_lines):
            return True
        tolerance = self.company_id.po_approval_change_tolerance or 0.0
        limit = self.approved_amount * (1 + tolerance / 100.0)
        return self.currency_id.compare_amounts(self._approval_amount(), limit) > 0

    def _approval_change_html(self):
        self.ensure_one()
        _ = self.env._
        rows = []
        if self.approved_partner_id and self.partner_id != self.approved_partner_id:
            rows.append((_("Vendor"), self.approved_partner_id.name, self.partner_id.name))
        for line in self.order_line.filtered(lambda line: not line.display_type and line.product_id):
            if not line.approved or line.product_id != line.approved_product_id:
                rows.append((line.product_id.display_name, _("New line"),
                             f"{line.product_qty:g} x {format_amount(self.env, line.price_unit, self.currency_id)}"))
                continue
            if line.product_qty != line.approved_qty or line.price_unit != line.approved_price_unit:
                rows.append((
                    line.product_id.display_name,
                    f"{line.approved_qty:g} x {format_amount(self.env, line.approved_price_unit, self.currency_id)}",
                    f"{line.product_qty:g} x {format_amount(self.env, line.price_unit, self.currency_id)}",
                ))
        amount = self._approval_amount()
        increase = (amount - self.approved_amount) / self.approved_amount * 100 if self.approved_amount else 0.0
        rows.append((
            _("Amount"),
            format_amount(self.env, self.approved_amount, self.currency_id),
            "%s (%+.1f %%)" % (format_amount(self.env, amount, self.currency_id), increase),
        ))
        html = Markup(
            "<table class='table table-sm o_purchase_approval_change'><thead><tr>"
            "<th>%s</th><th>%s</th><th>%s</th></tr></thead><tbody>"
        ) % ("", _("Approved"), _("Now"))
        for label, before, after in rows:
            html += Markup("<tr><td>%s</td><td>%s</td><td><b>%s</b></td></tr>") % (label, before, after)
        return html + Markup("</tbody></table>")

    def _approval_on_change(self):
        """Called after a write that may change what was approved."""
        if self._approval_skip_check() or self.env.context.get("purchase_approval_defer") is DEFER_CHECK:
            return
        for order in self.sudo():
            if not order.company_id.po_approval_enabled:
                continue
            if order.state == "to approve" and order.approval_state in ("pending", "approved"):
                if order._approval_fingerprint() != order.approval_fingerprint:
                    order._approval_restart("order")
            elif order.state == "purchase":
                order._approval_check_confirmed_change()

    def _approval_check_confirmed_change(self):
        self.ensure_one()
        _ = self.env._
        state = self.approval_state
        if state in ("approved", "not_required", "none"):
            if not self._approval_change_needs_review():
                return
            self.lock_for_update()
            rule = self._approval_get_rule(requester=self.env.user)
            if not rule:
                self._approval_take_snapshot()
                return
            self._approval_build_reviews(rule, "change")
            self._approval_write({"approval_state": "change_pending"})
            self._approval_message(
                Markup("<p>%s</p>") % _("This change must be approved. Receipts and bills are "
                                        "blocked until then."),
                notify_buyer=True,
            )
            self._approval_advance()
        elif state in CHANGE_BLOCKING_STATES:
            if not self._approval_change_needs_review():
                self.lock_for_update()
                self._approval_cycle_reviews()._cancel()
                self._approval_write({"approval_state": "approved"})
                self._approval_message(Markup("<p>%s</p>") % _(
                    "The order is back within the approved amount: no approval needed."
                ))
            elif state == "change_pending" and self._approval_fingerprint() != self.approval_fingerprint:
                self._approval_restart("change")

    def _approval_check_not_blocked(self):
        blocked = self.filtered(lambda order: order.approval_state in CHANGE_BLOCKING_STATES)
        if blocked:
            raise UserError(self.env._(
                "The change of %s must be approved first.", ", ".join(blocked.mapped("name"))
            ))

    # ------------------------------------------------------------------
    # Native hooks
    # ------------------------------------------------------------------

    def _approval_allowed(self):
        self.ensure_one()
        if not self.company_id.po_approval_enabled:
            return super()._approval_allowed()
        if self.approval_state == "not_required":
            return True
        # An approval is valid only for the order as it was approved.
        return self.approval_state == "approved" and self.approval_fingerprint == self._approval_fingerprint()

    @api.model_create_multi
    def create(self, vals_list):
        check_protected_fields(self, vals_list, ORDER_PROTECTED_FIELDS)
        return super().create(vals_list)

    def write(self, vals):
        check_protected_fields(self, [vals], ORDER_PROTECTED_FIELDS)
        if not ORDER_TRACKED_FIELDS & set(vals) or self._approval_skip_check():
            return super().write(vals)
        # The line writes of this save are checked once, below.
        res = super(PurchaseOrder, self.with_context(purchase_approval_defer=DEFER_CHECK)).write(vals)
        self._approval_on_change()
        return res

    def button_confirm(self):
        to_start = self.browse()
        for order in self:
            if not order.company_id.po_approval_enabled or order.state not in ("draft", "sent"):
                continue
            rule = order._approval_get_rule(requester=self.env.user)
            if rule:
                order._approval_build_reviews(rule, "order")
                order._approval_write({"approval_state": "pending"})
                to_start |= order
            else:
                order._approval_write({"approval_state": "not_required"})
        res = super().button_confirm()
        for order in to_start.filtered(lambda o: o.state == "to approve"):
            order._approval_message(Markup("<p>%s</p>") % self.env._(
                "Approval requested (rule: %s).", order.approval_rule_id.name
            ))
            order._approval_advance()
        return res

    def button_approve(self, force=False):
        # Snapshot only the orders this call actually confirms.
        to_confirm = self.filtered(lambda order: order.state != "purchase")
        res = super().button_approve(force=force)
        to_confirm.filtered(lambda order: order.state == "purchase")._approval_take_snapshot()
        return res

    def button_draft(self):
        res = super().button_draft()
        for order in self.filtered(lambda o: o.approval_state in ("pending", "approved", "not_required")):
            order._approval_cycle_reviews()._cancel()
            order._approval_write({"approval_state": "none"})
        return res

    def button_cancel(self):
        res = super().button_cancel()
        for order in self:
            order._approval_cycle_reviews()._cancel()
            if order.approval_state != "none":
                order._approval_write({"approval_state": "none"})
        return res

    def action_create_invoice(self, attachment_ids=False):
        self._approval_check_not_blocked()
        return super().action_create_invoice(attachment_ids=attachment_ids)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _approval_open_wizard(self, decision):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Approval"),
            "res_model": "purchase.approval.decision.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id, "default_decision": decision},
        }

    def action_approval_approve(self):
        return self._approval_open_wizard("approve")

    def action_approval_refuse(self):
        return self._approval_open_wizard("refuse")

    def action_approval_correction(self):
        return self._approval_open_wizard("correction")

    def action_approval_approve_batch(self):
        """Approve, without comment, every selected order waiting for me."""
        reviews = self.env["purchase.approval.review"].sudo().search([
            ("order_id", "in", self.ids), ("state", "=", "pending"), ("user_id", "=", self.env.uid),
        ]).filtered(lambda r: r.cycle == r.order_id.approval_cycle)
        if not reviews:
            raise UserError(self.env._("None of the selected orders is waiting for your approval."))
        for review in reviews:
            review.with_user(self.env.user)._check_can_decide()
            review._decide("approve", channel="odoo")
        return True

    def action_approval_submit_change(self):
        """Submit again a refused or corrected change."""
        for order in self.filtered(lambda o: o.approval_state in ("change_refused", "change_to_correct")):
            rule = order._approval_get_rule(requester=self.env.user)
            if not rule:
                order._approval_take_snapshot()
                order._approval_write({"approval_state": "approved"})
                continue
            order._approval_build_reviews(rule, "change")
            order._approval_write({"approval_state": "change_pending"})
            order._approval_advance()
        return True
