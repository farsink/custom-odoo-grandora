from odoo import api, fields, models
from odoo.exceptions import ValidationError


_LOT_TRACKING_DEFAULT_PARAM = (
    "grandora_inventory_product_features.default_new_storable_products_to_lots"
)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    sale_markup = fields.Float(
        string="Sales Price Markup (%)", default=15,
        help="Percentage added to Base Cost when creating a product or changing its Base Cost.",
    )

    new_storable_products_lot_tracking = fields.Boolean(
        string="Default New Storable Products to By Lots",
        default=True,
        help=(
            "When enabled, new storable goods default to lot tracking. "
            "An explicit tracking choice on a product always takes precedence."
        ),
    )

    @api.model
    def get_values(self):
        values = super().get_values()
        values["sale_markup"] = float(self.env['ir.config_parameter'].sudo().get_param(
            'grandora_inventory_product_features.sale_markup', '15'
        ))
        values["new_storable_products_lot_tracking"] = self.env[
            "product.template"
        ]._grandora_should_default_lot_tracking()
        return values

    def set_values(self):
        if any(settings.sale_markup < 0 for settings in self):
            raise ValidationError("Sales Price Markup cannot be negative.")
        super().set_values()
        self.env['ir.config_parameter'].sudo().set_param(
            'grandora_inventory_product_features.sale_markup', str(self.sale_markup)
        )
        self.env["ir.config_parameter"].sudo().set_param(
            _LOT_TRACKING_DEFAULT_PARAM,
            "True" if self.new_storable_products_lot_tracking else "False",
        )
