from odoo import fields, models


class ProductCategory(models.Model):
    _inherit = "product.category"

    purchase_approval_investment = fields.Boolean(
        string="Investment",
        help="Purchases of this category are investments for the approval rules.",
    )
