from odoo import api, models


class ProductProduct(models.Model):
    _inherit = "product.product"

    def write(self, vals):
        if 'uom_id' in vals and any(product.uom_id.id != vals['uom_id'] for product in self):
            self.check_access('write')
            self.check_field_access_rights('write', vals.keys())
            with self.env.cr.savepoint():
                unit_values = {name: value for name, value in vals.items() if name in ('uom_id', 'uom_po_id')}
                other_values = {name: value for name, value in vals.items() if name not in unit_values}
                if other_values:
                    super().write(other_values)
                # Correct the template last so its audit includes the whole variant Save.
                return self.product_tmpl_id.write(unit_values)
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            product_type = vals.setdefault("type", "consu")
            if product_type == "consu":
                vals.setdefault("is_storable", True)
                if (
                    "tracking" not in vals
                    and vals.get("is_storable")
                    and self.env["product.template"]._grandora_should_default_lot_tracking()
                ):
                    vals["tracking"] = "lot"
        products = super().create(vals_list)
        products.product_tmpl_id._grandora_sync_standard_price_from_total()
        for product, vals in zip(products, vals_list):
            if not vals.get('product_tmpl_id'):
                product.product_tmpl_id._grandora_update_sale_price()
        return products
