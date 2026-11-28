from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    grandora_available_qty = fields.Float(
        string="Available",
        compute="_compute_grandora_available_qty",
        digits="Product Unit of Measure",
        help="Unreserved stock in this sale's warehouse, in the line's unit. Incoming stock is excluded.",
    )

    @api.depends(
        "product_id.free_qty", "product_uom", "order_id.warehouse_id", "company_id", "is_storable"
    )
    def _compute_grandora_available_qty(self):
        for line in self:
            line.grandora_available_qty = 0.0
            if line.is_storable and line.product_uom and line.order_id.warehouse_id:
                product = line.product_id.with_company(line.company_id).with_context(
                    warehouse_id=line.order_id.warehouse_id.id, to_date=False
                )
                line.grandora_available_qty = product.uom_id._compute_quantity(
                    product.free_qty, line.product_uom
                )
