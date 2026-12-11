from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    grandora_expense_count = fields.Integer(compute="_compute_grandora_expense_count")

    @api.depends_context("uid")
    def _compute_grandora_expense_count(self):
        counts = dict(self.env["hr.expense"]._read_group(
            [("grandora_related_sale_order_id", "in", self.ids)],
            ["grandora_related_sale_order_id"],
            ["__count"],
        ))
        for order in self:
            order.grandora_expense_count = counts.get(order, 0)
