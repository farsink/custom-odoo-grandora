from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_compare


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _validate_deliveries_before_invoice(self):
        """Reserve, check availability, and validate all open outgoing deliveries.

        Raises UserError if any storable move is not fully reserved after
        action_assign(), or if button_validate() returns a wizard that requires
        manual intervention (lot/serial assignment, etc.).
        """
        for order in self:
            open_pickings = order.picking_ids.filtered(
                lambda p: p.state not in ("done", "cancel")
                and p.picking_type_code == "outgoing"
                and any(
                    move.state not in ("done", "cancel")
                    and move.product_id.is_storable
                    and move.product_uom_qty > 0
                    for move in p.move_ids
                )
            )
            if not open_pickings:
                continue

            # Attempt reservation.
            open_pickings.action_assign()

            # Check that all storable moves are fully reserved.
            # In Odoo 18, move.quantity = sum(move_line_ids.quantity) = reserved qty.
            unavailable = open_pickings.move_ids.filtered(
                lambda m: m.state not in ("done", "cancel")
                and m.product_id.is_storable
                and float_compare(
                    m.quantity,
                    m.product_uom_qty,
                    precision_rounding=m.product_uom.rounding,
                )
                < 0
            )
            if unavailable:
                lines = "\n".join(
                    "• %s: required %.3f, reserved %.3f %s"
                    % (
                        m.product_id.display_name,
                        m.product_uom_qty,
                        m.quantity,
                        m.product_uom.name,
                    )
                    for m in unavailable
                )
                raise UserError(
                    _(
                        "Invoice cannot be created — stock is not fully available"
                        " for sale order %(name)s:\n%(lines)s",
                        name=order.name,
                        lines=lines,
                    )
                )

            # Set done quantities = reserved quantities and validate.
            for picking in open_pickings:
                for move_line in picking.move_line_ids:
                    move_line.quantity = move_line.quantity_product_uom

                result = picking.with_context(
                    cancel_backorder=True  # no backorder — demand is fully met
                ).button_validate()

                # button_validate returns True on success; anything else means
                # a wizard is required (lot/serial numbers, etc.).
                if result is not True:
                    raise UserError(
                        _(
                            "The delivery for sale order %(name)s requires "
                            "additional manual processing (for example, lot or "
                            "serial number assignment). Please validate the "
                            "delivery manually before creating the invoice.",
                            name=order.name,
                        )
                    )

    def _create_invoices(self, grouped=False, final=False, date=None):
        """Validate open deliveries before creating invoices.

        Only applies to regular 'delivered-qty' invoice flows on stockable
        orders. Down-payment invoices bypass the gate because they do not
        depend on delivery.
        """
        # Skip gate for down-payment flows or fully-delivered/service orders.
        orders_to_gate = self.filtered(
            lambda o: o.state == "sale"
            and any(
                line.product_id.is_storable
                for line in o.order_line
                if not line.display_type
            )
        )
        if orders_to_gate:
            orders_to_gate._validate_deliveries_before_invoice()

        return super()._create_invoices(grouped=grouped, final=final, date=date)
