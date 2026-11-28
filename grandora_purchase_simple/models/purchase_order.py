from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_is_zero


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    state = fields.Selection(selection_add=[("purchase", "Confirmed")])

    grandora_list_status = fields.Selection(
        [
            ("draft", "RFQ"), ("sent", "RFQ Sent"), ("to approve", "To Approve"),
            ("confirmed", "Confirmed"), ("bill_draft", "Bill Draft"),
            ("partially_billed", "Partially Billed"), ("pending", "Pending Payment"),
            ("partial", "Partially Paid"), ("in_payment", "In Payment"),
            ("paid", "Paid"), ("cancel", "Cancelled"),
        ],
        string="Status", compute="_compute_grandora_list_status",
        groups="account.group_account_invoice",
    )

    @api.depends(
        "state", "order_line.display_type", "order_line.product_qty", "order_line.product_uom",
        "order_line.invoice_lines.quantity", "order_line.invoice_lines.product_uom_id",
        "order_line.invoice_lines.move_id.state", "order_line.invoice_lines.move_id.move_type",
        "order_line.invoice_lines.move_id.payment_state",
    )
    def _compute_grandora_list_status(self):
        for order in self:
            if order.state in ("draft", "sent", "to approve", "cancel"):
                order.grandora_list_status = order.state
                continue
            bills = order.invoice_ids.filtered(
                lambda bill: bill.move_type == "in_invoice" and bill.state != "cancel"
                and bill.payment_state != "reversed"
            )
            posted = bills.filtered(lambda bill: bill.state == "posted")
            drafts = bills.filtered(lambda bill: bill.state == "draft")
            if not posted:
                order.grandora_list_status = "bill_draft" if drafts else "confirmed"
                continue
            lines = order.order_line.filtered(lambda line: not line.display_type and line.product_qty > 0)
            fully_billed = bool(lines) and not drafts
            for line in lines:
                quantity = sum(
                    invoice_line.product_uom_id._compute_quantity(invoice_line.quantity, line.product_uom)
                    * (-1 if invoice_line.move_id.move_type == "in_refund" else 1)
                    for invoice_line in line._get_invoice_lines().filtered(
                        lambda item: item.move_id.state == "posted"
                        and item.move_id.move_type in ("in_invoice", "in_refund")
                    )
                )
                if float_compare(quantity, line.product_qty, precision_rounding=line.product_uom.rounding) < 0:
                    fully_billed = False
            if not fully_billed:
                order.grandora_list_status = "partially_billed"
                continue
            payment_states = set(posted.mapped("payment_state"))
            if payment_states == {"paid"}:
                order.grandora_list_status = "paid"
            elif payment_states <= {"paid", "in_payment"}:
                order.grandora_list_status = "in_payment"
            elif payment_states & {"partial", "paid", "in_payment"}:
                order.grandora_list_status = "partial"
            else:
                order.grandora_list_status = "pending"

    def _grandora_simple_receipt(self):
        """Return the one direct incoming receipt supported by the simple flow."""
        self.ensure_one()
        pending_pickings = self.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "incoming"
            and picking.state not in ("done", "cancel")
        )
        if not pending_pickings:
            raise UserError(_("All products on this purchase order are already received."))
        if len(pending_pickings) != 1:
            raise UserError(
                _(
                    "Receive Products supports one pending incoming receipt at a time. "
                    "Use the receipt smart button for this purchase order."
                )
            )

        picking = pending_pickings

        warehouse = picking.picking_type_id.warehouse_id
        if not warehouse or warehouse.reception_steps != "one_step":
            raise UserError(
                _(
                    "Receive Products is available only for warehouses configured "
                    "to receive directly into stock in one step."
                )
            )
        if any(
            move.location_dest_id.usage not in ("internal", "transit")
            for move in picking.move_ids
        ):
            raise UserError(
                _(
                    "Receive Products is designed for receipts coming into the "
                    "warehouse. Use the receipt smart button for direct "
                    "deliveries or non-standard transfers."
                )
            )
        if any(move.product_id.tracking == "serial" for move in picking.move_ids):
            raise UserError(
                _(
                    "Receive Products cannot assign serial numbers automatically. "
                    "Use the receipt smart button for serial-tracked products."
                )
            )
        return picking

    def action_grandora_receive_products(self):
        """Receive the full PO quantity through Grandora's normal lot automation."""
        self.ensure_one()
        if self.state != "purchase":
            raise UserError(_("Confirm the purchase order before receiving products."))

        picking = self._grandora_simple_receipt()
        picking.action_confirm()
        moves = picking.move_ids.filtered(lambda move: move.state != "cancel")
        if not moves:
            raise UserError(_("This receipt has no products to receive."))

        picking.action_generate_batch_lines()
        lot_moves = moves.filtered(lambda move: move.product_id.tracking == "lot")
        for move in lot_moves:
            batch_lines = picking.batch_line_ids.filtered(
                lambda line: line.move_id == move
            )
            if len(batch_lines) != 1:
                raise UserError(
                    _(
                        "Receive Products supports one automatic lot per product. "
                        "Use the receipt smart button to receive split batches."
                    )
                )
            batch_lines.write({"received_qty": move.product_uom_qty})

        for move in moves:
            move.quantity = move.product_uom_qty

        picking.button_validate()
        if picking.state != "done":
            raise UserError(
                _(
                    "The receipt needs additional input. Use the receipt smart "
                    "button to complete it."
                )
            )
        return True

    def _grandora_return_splits(self, move):
        """Return remaining received quantities grouped by exact lot and owner."""
        splits = defaultdict(float)
        for line in move.move_line_ids.filtered(lambda move_line: move_line.state == "done"):
            splits[(line.lot_id.id, line.owner_id.id)] += line.quantity_product_uom

        completed_returns = move.returned_move_ids.filtered(
            lambda returned_move: returned_move.state == "done"
        )
        for line in completed_returns.move_line_ids:
            splits[(line.lot_id.id, line.owner_id.id)] -= line.quantity_product_uom

        rounding = move.product_id.uom_id.rounding
        return {
            key: quantity
            for key, quantity in splits.items()
            if not float_is_zero(quantity, precision_rounding=rounding)
            and quantity > 0
        }

    def _grandora_check_return_availability(self, move, splits):
        """Avoid creating negative stock while undoing a receipt."""
        if not move.product_id.is_storable:
            return
        for (lot_id, owner_id), quantity in splits.items():
            available = self.env["stock.quant"]._get_available_quantity(
                move.product_id,
                move.location_dest_id,
                lot_id=self.env["stock.lot"].browse(lot_id),
                owner_id=self.env["res.partner"].browse(owner_id),
                strict=False,
            )
            if float_compare(
                available,
                quantity,
                precision_rounding=move.product_id.uom_id.rounding,
            ) < 0:
                lot = self.env["stock.lot"].browse(lot_id)
                raise UserError(
                    _(
                        "Cannot cancel because %(quantity)s %(uom)s of %(product)s "
                        "from lot %(lot)s is no longer available in stock. Return "
                        "or correct the downstream stock movement first.",
                        quantity=quantity,
                        uom=move.product_id.uom_id.name,
                        product=move.product_id.display_name,
                        lot=lot.name or _("No Lot"),
                    )
                )

    def _grandora_return_done_receipt(self, picking):
        """Create and validate a standard full return using the original lots."""
        self.ensure_one()
        done_moves = picking.move_ids.filtered(lambda move: move.state == "done")
        open_returns = done_moves.returned_move_ids.filtered(
            lambda move: move.state not in ("done", "cancel")
        )
        if open_returns:
            raise UserError(
                _(
                    "A return for receipt %(receipt)s is already in progress. "
                    "Complete or cancel it before cancelling this purchase order.",
                    receipt=picking.name,
                )
            )

        splits_by_move = {}
        for move in done_moves:
            splits = self._grandora_return_splits(move)
            if splits:
                self._grandora_check_return_availability(move, splits)
                splits_by_move[move.id] = splits
        if not splits_by_move:
            return self.env["stock.picking"]

        wizard = self.env["stock.return.picking"].with_context(
            active_model="stock.picking",
            active_id=picking.id,
            active_ids=picking.ids,
        ).create({"picking_id": picking.id})
        action = wizard.action_create_returns_all()
        return_picking = self.env["stock.picking"].browse(action["res_id"])

        return_picking.do_unreserve()
        return_picking.move_ids.move_line_ids.unlink()
        for return_move in return_picking.move_ids:
            splits = splits_by_move.get(return_move.origin_returned_move_id.id, {})
            quantity = sum(splits.values())
            return_move.product_uom_qty = return_move.product_id.uom_id._compute_quantity(
                quantity,
                return_move.product_uom,
            )
            for (lot_id, owner_id), split_quantity in splits.items():
                self.env["stock.move.line"].create(
                    {
                        "move_id": return_move.id,
                        "picking_id": return_picking.id,
                        "product_id": return_move.product_id.id,
                        "product_uom_id": return_move.product_uom.id,
                        "location_id": return_move.location_id.id,
                        "location_dest_id": return_move.location_dest_id.id,
                        "lot_id": lot_id,
                        "owner_id": owner_id,
                        "quantity": return_move.product_id.uom_id._compute_quantity(
                            split_quantity,
                            return_move.product_uom,
                        ),
                        "company_id": return_move.company_id.id,
                        "picked": True,
                    }
                )

        return_picking.with_context(skip_backorder=True).button_validate()
        if return_picking.state != "done":
            raise UserError(
                _(
                    "The automatic return for %(receipt)s could not be completed. "
                    "Open the return transfer and resolve it before cancelling.",
                    receipt=picking.name,
                )
            )
        return return_picking

    def action_grandora_cancel_purchase(self):
        """Return received stock, cancel pending receipts, and cancel the PO."""
        self.ensure_one()
        if self.state not in ("draft", "sent", "to approve", "purchase"):
            raise UserError(_("Only open purchase orders can be cancelled."))
        if self.invoice_ids.filtered(lambda bill: bill.state not in ("draft", "cancel")):
            raise UserError(
                _(
                    "This purchase order has a posted vendor bill. Cancel or credit "
                    "the bill through Accounting before cancelling the purchase order."
                )
            )

        completed_receipts = self.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "incoming"
            and any(move.state == "done" for move in picking.move_ids)
        )
        returns = self.env["stock.picking"]
        for picking in completed_receipts:
            returns |= self._grandora_return_done_receipt(picking)

        pending_receipts = self.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "incoming"
            and picking.state not in ("done", "cancel")
        )
        if pending_receipts:
            pending_receipts.action_cancel()

        if completed_receipts:
            self.write({"state": "cancel", "mail_reminder_confirmed": False})
            self.message_post(
                body=_(
                    "Purchase cancelled after automatically returning received "
                    "products in: %(returns)s",
                    returns=", ".join(returns.mapped("name")),
                )
            )
        else:
            self.button_cancel()
        return True
