from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _post(self, soft=True):
        """A bill of an order whose change waits for approval cannot be posted."""
        self.sudo().line_ids.purchase_line_id.order_id._approval_check_not_blocked()
        return super()._post(soft=soft)
