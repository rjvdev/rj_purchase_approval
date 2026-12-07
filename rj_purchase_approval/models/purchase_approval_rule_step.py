from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .purchase_approval_rule import _or

APPROVER_TYPES = [
    ("user", "Specific users"),
    ("group", "Members of a group"),
    ("manager", "Buyer's manager"),
    ("department_manager", "Manager of the buyer's department"),
    ("signing_limit", "First manager whose signing limit covers the amount"),
    ("external", "External approvers (by email)"),
]


class PurchaseApprovalRuleStep(models.Model):
    """Who approves: one step of the approval circuit of a rule."""

    _name = "purchase.approval.rule.step"
    _description = "Purchase Approval Step"
    _order = "sequence, id"

    rule_id = fields.Many2one(
        "purchase.approval.rule", required=True, ondelete="cascade", index=True
    )
    company_id = fields.Many2one(related="rule_id.company_id", store=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(
        string="Step",
        help="Label shown to users, for example Finance Director.",
    )
    approver_type = fields.Selection(
        APPROVER_TYPES, string="Approved By", required=True, default="user"
    )
    user_ids = fields.Many2many(
        "res.users",
        string="Users",
        domain=[("share", "=", False)],
    )
    group_id = fields.Many2one("res.groups", string="Group")
    partner_ids = fields.Many2many(
        "res.partner",
        "purchase_approval_step_external_partner_rel",
        string="External Approvers",
        help="Contacts without an Odoo account. They approve from the email they receive.",
    )
    min_approvals = fields.Integer(
        string="Approvals Required",
        default=1,
        help="Number of approvals needed to complete the step. 0 = all approvers.",
    )
    parallel = fields.Boolean(
        string="With Previous Step",
        help="Run this step at the same time as the previous one.",
    )
    skip_if_approved = fields.Boolean(
        string="Skip If Already Approved",
        help="An approver who already approved the order at a previous step "
        "is not asked again.",
    )

    @api.constrains("approver_type", "user_ids", "group_id", "partner_ids", "min_approvals")
    def _check_approvers(self):
        for step in self:
            if step.min_approvals < 0:
                raise ValidationError(self.env._("The number of approvals cannot be negative."))
            if step.approver_type == "user" and not step.user_ids:
                raise ValidationError(self.env._("Choose at least one user for step %s.", step._label()))
            if step.approver_type == "group" and not step.group_id:
                raise ValidationError(self.env._("Choose a group for step %s.", step._label()))
            if step.approver_type == "external":
                if not step.partner_ids:
                    raise ValidationError(
                        self.env._("Choose at least one external approver for step %s.", step._label())
                    )
                if step.partner_ids.filtered(lambda partner: not partner.email):
                    raise ValidationError(self.env._("Every external approver needs an email address."))

    def _label(self):
        self.ensure_one()
        return self.name or dict(APPROVER_TYPES)[self.approver_type]

    # ------------------------------------------------------------------
    # Approvers
    # ------------------------------------------------------------------

    def _get_approvers(self, order, amount):
        """Approvers of this step for ``order``, without the requesters.

        :return: list of ``(user, partner)``; ``user`` is empty for an external approver.
        """
        self.ensure_one()
        requester_users = order._approval_requesters()
        users = self.env["res.users"]
        partners = self.env["res.partner"]
        employee = order._approval_buyer_employee()
        if self.approver_type == "user":
            users = self.user_ids
        elif self.approver_type == "group":
            users = self.group_id.sudo().all_user_ids.filtered(lambda user: not user.share)
        elif self.approver_type == "manager":
            users = employee.parent_id.user_id
        elif self.approver_type == "department_manager":
            users = employee.department_id.manager_id.user_id
        elif self.approver_type == "signing_limit":
            users = self._find_signing_approver(order, amount, employee, requester_users)
        elif self.approver_type == "external":
            partners = self.partner_ids
        users = users.filtered(lambda user: user.active and user not in requester_users)
        users = users.filtered(lambda user: order.company_id in user.company_ids)
        partners = partners - requester_users.partner_id
        return [(user, user.partner_id) for user in users] + [
            (self.env["res.users"], partner) for partner in partners
        ]

    def _find_signing_approver(self, order, amount, employee, requester_users):
        """Climb the managers of ``employee`` up to the first one whose
        approval limit covers ``amount`` (in the order currency)."""
        Limit = self.env["purchase.approval.limit"]
        date = order.date_order or fields.Date.context_today(self)
        manager = employee.parent_id
        visited = set()
        while manager and manager.id not in visited:
            visited.add(manager.id)
            if manager.user_id and manager.user_id not in requester_users:
                limits = Limit._get_limits(manager, order.company_id)
                if limits._covers("approval_limit", amount, order.currency_id, order.company_id, date):
                    return manager.user_id
            manager = manager.parent_id
        return self.env["res.users"]

    def _required_approvals(self, approver_count):
        self.ensure_one()
        if not self.min_approvals:
            return approver_count
        return min(self.min_approvals, approver_count)

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    def _get_summary(self):
        self.ensure_one()
        _ = self.env._
        if self.approver_type == "user":
            who = _or(self.env, self.user_ids.mapped("name"))
        elif self.approver_type == "group":
            who = _("a member of %s", self.group_id.name or "")
        elif self.approver_type == "manager":
            who = _("the buyer's manager")
        elif self.approver_type == "department_manager":
            who = _("the manager of the buyer's department")
        elif self.approver_type == "signing_limit":
            who = _("the first manager whose signing limit covers the amount")
        else:
            who = _or(self.env, self.partner_ids.mapped("name"))
        if self.min_approvals > 1:
            return _("%(who)s approve (%(count)s approvals)", who=who, count=self.min_approvals)
        if self.min_approvals == 0 and self.approver_type in ("user", "group", "external"):
            return _("%s approve (all of them)", who)
        return _("%s approves", who)
