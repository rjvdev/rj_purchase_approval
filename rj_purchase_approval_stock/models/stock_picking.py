from odoo import models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        """A receipt of an order whose change waits for approval cannot be validated."""
        self.sudo().move_ids.purchase_line_id.order_id._approval_check_not_blocked()
        return super().button_validate()
