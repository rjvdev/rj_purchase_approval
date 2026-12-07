from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import format_amount
from odoo.tools.safe_eval import safe_eval


class PurchaseApprovalRule(models.Model):
    """When must an order be approved, and by which circuit.

    Rules are evaluated by priority (sequence); the first matching rule applies.
    A rule without steps approves the order automatically.
    """

    _name = "purchase.approval.rule"
    _description = "Purchase Approval Rule"
    _order = "sequence, id"
    _check_company_auto = True

    name = fields.Char(required=True)
    sequence = fields.Integer(string="Priority", default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    currency_id = fields.Many2one(
        "res.currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    amount_min = fields.Monetary(
        string="From Amount", help="The rule applies from this amount (included)."
    )
    amount_max = fields.Monetary(
        string="Up To Amount",
        help="The rule applies below this amount (excluded). 0 = no maximum.",
    )
    # Advanced criteria
    department_ids = fields.Many2many(
        "hr.department",
        string="Buyer Departments",
        check_company=True,
        help="The department of the buyer's employee is one of these.",
    )
    product_category_ids = fields.Many2many(
        "product.category",
        string="Product Categories",
        help="The order contains a product of one of these categories or their subcategories.",
    )
    partner_ids = fields.Many2many(
        "res.partner",
        string="Vendors",
        help="The vendor of the order is one of these.",
    )
    new_vendor = fields.Boolean(
        string="New Vendors Only",
        help="The vendor has no confirmed order yet.",
    )
    analytic_account_ids = fields.Many2many(
        "account.analytic.account",
        string="Analytic Accounts",
        help="A line of the order is charged to one of these analytic accounts.",
    )
    purchase_type = fields.Selection(
        [("goods", "Goods"), ("services", "Services"), ("investment", "Investment")],
        string="Purchase Type",
        help="Goods and services follow the product type; investments follow the "
        "product category option.",
    )
    domain = fields.Char(
        string="Expert Condition",
        default="[]",
        help="Free condition on the order, for special cases.",
    )
    step_ids = fields.One2many(
        "purchase.approval.rule.step", "rule_id", string="Approval Steps", copy=True
    )
    summary = fields.Text(compute="_compute_summary")

    @api.constrains("amount_min", "amount_max")
    def _check_amounts(self):
        for rule in self:
            if rule.amount_max and rule.amount_max <= rule.amount_min:
                raise ValidationError(
                    self.env._("The maximum amount must be greater than the minimum amount.")
                )

    @api.constrains("domain")
    def _check_domain(self):
        for rule in self:
            try:
                domain = safe_eval(rule.domain or "[]", self._domain_eval_context())
                self.env["purchase.order"].search_count(domain, limit=1)
            except Exception as error:
                raise ValidationError(
                    self.env._("The expert condition of rule %(rule)s is invalid: %(error)s",
                               rule=rule.name, error=error)
                ) from error

    def _domain_eval_context(self):
        return self.env["ir.rule"]._eval_context()

    # ------------------------------------------------------------------
    # Matching
    # ------------------------------------------------------------------

    @api.model
    def _find_rule(self, order, amount):
        """First rule of the order's company matching ``order``.

        ``amount`` is the approval amount of the order, in the order currency.
        """
        rules = self.sudo().search([("company_id", "=", order.company_id.id)])
        for rule in rules:
            if rule._matches(order, amount):
                return rule
        return self.browse()

    def _matches(self, order, amount):
        self.ensure_one()
        date = order.date_order or fields.Date.context_today(self)
        rule_amount = order.currency_id._convert(
            amount, self.currency_id, order.company_id, date
        )
        if self.currency_id.compare_amounts(rule_amount, self.amount_min) < 0:
            return False
        if self.amount_max and self.currency_id.compare_amounts(rule_amount, self.amount_max) >= 0:
            return False
        lines = order.order_line.filtered(lambda line: not line.display_type and line.product_id)
        if self.department_ids:
            employee = order._approval_buyer_employee()
            if employee.department_id not in self.department_ids:
                return False
        if self.product_category_ids:
            categories = self.env["product.category"].search(
                [("id", "child_of", self.product_category_ids.ids)]
            )
            if not lines.product_id.categ_id & categories:
                return False
        if self.partner_ids:
            partners = self.partner_ids | self.partner_ids.child_ids
            if order.partner_id not in partners and order.partner_id.commercial_partner_id not in partners:
                return False
        if self.new_vendor and order._approval_vendor_has_history():
            return False
        if self.analytic_account_ids:
            account_ids = set()
            for line in lines:
                for key in (line.analytic_distribution or {}):
                    account_ids.update(int(account_id) for account_id in str(key).split(","))
            if not account_ids & set(self.analytic_account_ids.ids):
                return False
        if self.purchase_type:
            if self.purchase_type == "goods" and not lines.filtered(lambda l: l.product_id.type != "service"):
                return False
            if self.purchase_type == "services" and not lines.filtered(lambda l: l.product_id.type == "service"):
                return False
            if self.purchase_type == "investment" and not lines.filtered(
                lambda l: l.product_id.categ_id.purchase_approval_investment
            ):
                return False
        if self.domain and self.domain.strip() not in ("", "[]"):
            domain = safe_eval(self.domain, self._domain_eval_context())
            if not order.sudo().filtered_domain(domain):
                return False
        return True

    # ------------------------------------------------------------------
    # Plain language summary
    # ------------------------------------------------------------------

    @api.depends(
        "amount_min", "amount_max", "currency_id", "department_ids", "product_category_ids",
        "partner_ids", "new_vendor", "analytic_account_ids", "purchase_type", "domain",
        "step_ids", "step_ids.approver_type", "step_ids.user_ids", "step_ids.group_id",
        "step_ids.partner_ids", "step_ids.min_approvals", "step_ids.parallel", "company_id",
    )
    def _compute_summary(self):
        for rule in self:
            rule.summary = rule._get_summary()

    def _get_summary(self):
        self.ensure_one()
        _ = self.env._
        basis = self.company_id.po_approval_amount_basis or "untaxed"
        conditions = []
        if self.amount_min and self.amount_max:
            text = _("the untaxed amount is between %(min)s and %(max)s") if basis == "untaxed" \
                else _("the total amount is between %(min)s and %(max)s")
            conditions.append(text % {
                "min": format_amount(self.env, self.amount_min, self.currency_id),
                "max": format_amount(self.env, self.amount_max, self.currency_id),
            })
        elif self.amount_min:
            text = _("the untaxed amount reaches %(min)s") if basis == "untaxed" \
                else _("the total amount reaches %(min)s")
            conditions.append(text % {"min": format_amount(self.env, self.amount_min, self.currency_id)})
        elif self.amount_max:
            text = _("the untaxed amount is below %(max)s") if basis == "untaxed" \
                else _("the total amount is below %(max)s")
            conditions.append(text % {"max": format_amount(self.env, self.amount_max, self.currency_id)})
        if self.department_ids:
            conditions.append(_("the department is %s", _or(self.env, self.department_ids.mapped("name"))))
        if self.product_category_ids:
            conditions.append(_("the order contains %s products",
                                _or(self.env, self.product_category_ids.mapped("name"))))
        if self.partner_ids:
            conditions.append(_("the vendor is %s", _or(self.env, self.partner_ids.mapped("name"))))
        if self.new_vendor:
            conditions.append(_("the vendor is new"))
        if self.analytic_account_ids:
            conditions.append(_("the order is charged to %s",
                                _or(self.env, self.analytic_account_ids.mapped("name"))))
        if self.purchase_type:
            conditions.append({
                "goods": _("the order contains goods"),
                "services": _("the order contains services"),
                "investment": _("the order contains investments"),
            }[self.purchase_type])
        if self.domain and self.domain.strip() not in ("", "[]"):
            conditions.append(_("the expert condition is met"))

        if not self.step_ids:
            outcome = _("the order is approved automatically")
        else:
            parts = []
            for index, step in enumerate(self.step_ids.sorted(lambda s: (s.sequence, s.id))):
                text = step._get_summary()
                if index == 0:
                    parts.append(text)
                elif step.parallel:
                    parts.append(_("at the same time %s", text))
                else:
                    parts.append(_("then %s", text))
            outcome = ", ".join(parts)

        if not conditions:
            return _("For every order, %s.", outcome)
        return _("If %(conditions)s, %(outcome)s.",
                 conditions=_and(self.env, conditions), outcome=outcome)


def _join(items, last_word):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} {last_word} {items[-1]}"


def _or(env, items):
    return _join(items, env._("or"))


def _and(env, items):
    return _join(items, env._("and"))
