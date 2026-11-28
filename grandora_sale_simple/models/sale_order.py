from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools import float_compare


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _grandora_validate_outgoing_deliveries(self):
        """Complete only fully reserved, ordinary outgoing deliveries."""
        for order in self:
            open_pickings = order.picking_ids.filtered(
                lambda picking: picking.state not in ("done", "cancel")
                and picking.picking_type_code == "outgoing"
                and any(
                    move.state not in ("done", "cancel")
                    and move.product_id.is_storable
                    and move.product_uom_qty > 0
                    for move in picking.move_ids
                )
            )
            for picking in open_pickings:
                warehouse = picking.picking_type_id.warehouse_id
                if not warehouse or warehouse.delivery_steps != "ship_only":
                    raise UserError(
                        _(
                            "Create Invoice supports only one-step warehouse deliveries. "
                            "Use the Delivery smart button for this sales order."
                        )
                    )
                if any(
                    move.product_id.tracking == "serial" for move in picking.move_ids
                ):
                    raise UserError(
                        _(
                            "Create Invoice cannot validate serial-tracked products "
                            "automatically. Use the Delivery smart button first."
                        )
                    )

            if not open_pickings:
                continue

            open_pickings.action_assign()
            unavailable_moves = open_pickings.move_ids.filtered(
                lambda move: move.state not in ("done", "cancel")
                and move.product_id.is_storable
                and float_compare(
                    move.quantity,
                    move.product_uom_qty,
                    precision_rounding=move.product_uom.rounding,
                )
                < 0
            )
            if unavailable_moves:
                lines = "\n".join(
                    "• %(product)s: required %(required).3f, reserved %(reserved).3f %(uom)s"
                    % {
                        "product": move.product_id.display_name,
                        "required": move.product_uom_qty,
                        "reserved": move.quantity,
                        "uom": move.product_uom.name,
                    }
                    for move in unavailable_moves
                )
                raise UserError(
                    _(
                        "Invoice cannot be created because stock is not fully "
                        "available for sales order %(order)s:\n%(lines)s",
                        order=order.name,
                        lines=lines,
                    )
                )

            for picking in open_pickings:
                for move_line in picking.move_line_ids:
                    move_line.quantity = move_line.product_id.uom_id._compute_quantity(
                        move_line.quantity_product_uom,
                        move_line.product_uom_id,
                    )
                result = picking.with_context(cancel_backorder=True).button_validate()
                if result is not True or picking.state != "done":
                    raise UserError(
                        _(
                            "The delivery for %(order)s needs manual processing. "
                            "Use the Delivery smart button before creating the invoice.",
                            order=order.name,
                        )
                    )

    def action_grandora_create_regular_invoice(self):
        """Deliver fully available stock and open one normal draft invoice."""
        self.ensure_one()
        if self.state != "sale":
            raise UserError(_("Confirm the sales order before creating an invoice."))

        self._grandora_validate_outgoing_deliveries()
        invoices = self._create_invoices(grouped=False, final=False)
        if not invoices:
            raise UserError(
                _(
                    "No invoiceable lines are available. Check the delivery and "
                    "invoice policy for this sales order."
                )
            )
        if len(invoices) != 1:
            raise UserError(
                _(
                    "Create Invoice produced multiple invoices. Use the invoice "
                    "smart button to review them."
                )
            )
        return self.action_view_invoice(invoices)

    def action_view_invoice(self, invoices=False):
        action = super().action_view_invoice(invoices)
        if action.get("res_model") == "account.move":
            invoice_view = self.env.ref(
                "grandora_sale_simple.view_customer_invoice_form_no_create"
            ).id
            action["views"] = [
                (invoice_view if mode == "form" else view_id, mode)
                for view_id, mode in action["views"]
            ]
        return action
