from odoo import models
from odoo.exceptions import AccessError


class ResPartner(models.Model):
    _inherit = "res.partner"

    def write(self, vals):
        """Approval links are sent to the approver's email address: whoever can
        change that address can receive the link. Only the person themselves, a
        purchase administrator or an administrator may change the address of an
        internal user or of an external approver."""
        if "email" in vals and not self.env.su:
            self._check_approval_email_change(vals["email"])
        return super().write(vals)

    def _check_approval_email_change(self, email):
        user = self.env.user
        if user.has_group("purchase.group_purchase_manager") or user.has_group("base.group_erp_manager"):
            return
        changed = self.filtered(lambda partner: (partner.email or "") != (email or ""))
        if not changed:
            return
        internal_partners = self.env["res.users"].sudo().search([
            ("partner_id", "in", changed.ids), ("share", "=", False),
        ]).partner_id - user.partner_id
        external_approvers = self.env["purchase.approval.rule.step"].sudo().search([
            ("partner_ids", "in", changed.ids),
        ]).partner_ids & changed
        protected = internal_partners | external_approvers
        if protected:
            raise AccessError(self.env._(
                "Only the person themselves, a purchase administrator or an administrator can change the "
                "email address of %s: purchase approval links are sent to it.",
                ", ".join(protected.mapped("display_name")),
            ))
