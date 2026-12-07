from odoo import api, fields, models

from .purchase_order import LINE_PROTECTED_FIELDS, LINE_TRACKED_FIELDS, check_protected_fields


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    approved = fields.Boolean(copy=False, readonly=True, help="The line was part of the last approval.")
    approved_product_id = fields.Many2one("product.product", copy=False, readonly=True)
    approved_qty = fields.Float(copy=False, readonly=True, digits="Product Unit")
    approved_price_unit = fields.Float(copy=False, readonly=True, digits="Product Price")

    @api.model_create_multi
    def create(self, vals_list):
        check_protected_fields(self, vals_list, LINE_PROTECTED_FIELDS)
        lines = super().create(vals_list)
        lines.order_id._approval_on_change()
        return lines

    def write(self, vals):
        check_protected_fields(self, [vals], LINE_PROTECTED_FIELDS)
        res = super().write(vals)
        if LINE_TRACKED_FIELDS & set(vals):
            self.order_id._approval_on_change()
        return res

    def unlink(self):
        orders = self.order_id
        res = super().unlink()
        orders.exists()._approval_on_change()
        return res
