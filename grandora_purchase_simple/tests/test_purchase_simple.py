from lxml import etree

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import Form
from odoo.tests.common import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install")
class TestGrandoraSimplePurchase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Simple Purchase Vendor"})
        cls.uom = cls.env.ref("uom.product_uom_unit")

    def _create_product(self, name, tracking="lot"):
        return self.env["product.product"].create(
            {
                "name": name,
                "type": "consu",
                "is_storable": True,
                "purchase_ok": True,
                "tracking": tracking,
                "uom_id": self.uom.id,
                "uom_po_id": self.uom.id,
            }
        )

    def _create_purchase_order(self, product, quantity=5):
        order = self.env["purchase.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "name": product.display_name,
                            "product_id": product.id,
                            "product_qty": quantity,
                            "product_uom": product.uom_po_id.id,
                            "price_unit": 10.0,
                            "date_planned": fields.Datetime.now(),
                        },
                    )
                ],
            }
        )
        order.button_confirm()
        return order

    def test_receive_products_validates_full_lot_tracked_receipt(self):
        product = self._create_product("Simple Receive Product")
        order = self._create_purchase_order(product, quantity=5)

        self.assertTrue(order.action_grandora_receive_products())

        picking = order.picking_ids.filtered(
            lambda transfer: transfer.picking_type_code == "incoming"
        )
        self.assertEqual(picking.state, "done")
        self.assertEqual(picking.move_ids.quantity, 5)
        self.assertTrue(picking.move_line_ids.lot_id)
        self.assertEqual(
            picking.move_line_ids.lot_id.purchase_order_id,
            order,
        )

    def test_receive_products_handles_a_new_line_added_after_first_receipt(self):
        first_product = self._create_product("First Received Product")
        second_product = self._create_product("Later Received Product")
        order = self._create_purchase_order(first_product, quantity=1)
        order.action_grandora_receive_products()

        order.write(
            {
                "order_line": [
                    Command.create(
                        {
                            "name": second_product.display_name,
                            "product_id": second_product.id,
                            "product_qty": 2,
                            "product_uom": second_product.uom_po_id.id,
                            "price_unit": 10.0,
                            "date_planned": fields.Datetime.now(),
                        }
                    )
                ]
            }
        )

        self.assertTrue(order.action_grandora_receive_products())
        self.assertTrue(all(picking.state == "done" for picking in order.picking_ids))
        self.assertEqual(
            order.order_line.filtered(lambda line: line.product_id == second_product).qty_received,
            2,
        )

    def test_receive_products_receives_receipts_from_custom_vendor_locations(self):
        product = self._create_product("Custom Vendor Location Product")
        transit_location = self.env["stock.location"].search(
            [("usage", "=", "transit")], limit=1
        )
        if not transit_location:
            transit_location = self.env.ref("stock.stock_location_suppliers")
        vendor = self.env["res.partner"].create(
            {
                "name": "Custom Vendor Location Partner",
                "property_stock_supplier": transit_location.id,
            }
        )
        order = (
            self.env["purchase.order"]
            .with_context(default_partner_id=vendor.id)
            .create(
                {
                    "partner_id": vendor.id,
                    "order_line": [
                        (
                            0,
                            0,
                            {
                                "name": product.display_name,
                                "product_id": product.id,
                                "product_qty": 3,
                                "product_uom": product.uom_po_id.id,
                                "price_unit": 10.0,
                                "date_planned": fields.Datetime.now(),
                            },
                        )
                    ],
                }
            )
        )
        order.button_confirm()

        self.assertTrue(order.action_grandora_receive_products())

        picking = order.picking_ids.filtered(
            lambda transfer: transfer.picking_type_code == "incoming"
        )
        self.assertEqual(picking.state, "done")

    def test_receive_products_rejects_serial_tracked_products(self):
        product = self._create_product("Serial Receive Product", tracking="serial")
        order = self._create_purchase_order(product)

        with self.assertRaises(UserError):
            order.action_grandora_receive_products()

    def test_cancel_cancels_unreceived_purchase_order(self):
        product = self._create_product("Cancel Pending Product")
        order = self._create_purchase_order(product)

        self.assertTrue(order.action_grandora_cancel_purchase())

        self.assertEqual(order.state, "cancel")
        self.assertEqual(order.picking_ids.state, "cancel")

    def test_cancel_returns_received_products_with_the_same_lot(self):
        product = self._create_product("Cancel Received Product")
        order = self._create_purchase_order(product)
        order.action_grandora_receive_products()
        receipt = order.picking_ids.filtered(
            lambda transfer: transfer.picking_type_code == "incoming"
        )
        received_lot = receipt.move_line_ids.lot_id

        self.assertTrue(order.action_grandora_cancel_purchase())

        returned_move = receipt.move_ids.returned_move_ids.filtered(
            lambda move: move.state == "done"
        )
        self.assertEqual(order.state, "cancel")
        self.assertTrue(returned_move)
        self.assertEqual(returned_move.move_line_ids.lot_id, received_lot)
        self.assertEqual(returned_move.quantity, receipt.move_ids.quantity)

    def _create_bill(self, order, post=False, quantity=False):
        order.action_create_invoice()
        bill = order.invoice_ids.filtered(lambda move: move.state == "draft")
        bill.ensure_one()
        bill.invoice_date = fields.Date.context_today(self.env.user)
        if quantity:
            bill.invoice_line_ids.quantity = quantity
        if post:
            bill.action_post()
        return bill

    def test_create_bill_button_only_when_quantities_are_invoiceable(self):
        root = etree.fromstring(self.env["purchase.order"].get_view(view_type="form")["arch"])
        buttons = root.xpath("//header/button[@name='action_create_invoice']")
        self.assertEqual(len(buttons), 2)

        def visible_buttons(order):
            values = {"state": order.state, "invoice_status": order.invoice_status, "order_line": order.order_line.ids}
            return sum(not safe_eval(button.get("invisible", "False"), values) for button in buttons)

        product = self._create_product("Bill Button Product")
        product.purchase_method = "receive"
        order = self._create_purchase_order(product)
        self.assertEqual(order.invoice_status, "no")
        self.assertEqual(visible_buttons(order), 0)
        order.action_grandora_receive_products()
        self.assertEqual(order.invoice_status, "to invoice")
        self.assertEqual(visible_buttons(order), 1)
        bill = self._create_bill(order, quantity=2)
        self.assertEqual(order.invoice_status, "to invoice")
        self.assertEqual(visible_buttons(order), 1)
        bill.invoice_line_ids.quantity = 5
        self.assertEqual(order.invoice_status, "invoiced")
        self.assertEqual(visible_buttons(order), 0)
        bill.action_post()
        self.assertEqual(visible_buttons(order), 0)
        self.assertTrue(root.xpath("//button[@name='action_view_invoice']"))

    def _pay_bill(self, bill, amount):
        form = Form(self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=bill.ids,
        ))
        form.amount = amount
        form.save().action_create_payments()

    def test_list_status_tracks_bill_posting_and_actual_partial_payments(self):
        order = self._create_purchase_order(self._create_product("Status Product"))
        self.assertEqual(order.grandora_list_status, "confirmed")
        order.action_grandora_receive_products()
        bill = self._create_bill(order)
        self.assertEqual(order.grandora_list_status, "bill_draft")
        bill.action_post()
        self.assertEqual(order.grandora_list_status, "pending")
        self._pay_bill(bill, 10)
        self.assertEqual(order.grandora_list_status, "partial")
        self._pay_bill(bill, bill.amount_residual)
        self.assertIn(bill.payment_state, ("paid", "in_payment"))
        self.assertEqual(order.grandora_list_status, bill.payment_state)
        self.assertEqual(order.state, "purchase")

    def test_partially_billed_order_cannot_be_paid_and_all_bills_are_considered(self):
        order = self._create_purchase_order(self._create_product("Partial Billing Product"))
        order.action_grandora_receive_products()
        first = self._create_bill(order, post=True, quantity=2)
        self._pay_bill(first, first.amount_residual)
        self.assertEqual(order.grandora_list_status, "partially_billed")
        second = self._create_bill(order)
        self.assertEqual(order.grandora_list_status, "partially_billed")
        second.action_post()
        # Isolate payment-state aggregation from journal reconciliation configuration.
        first.payment_state = "paid"
        self.assertEqual(order.grandora_list_status, "partial")
        second.payment_state = "in_payment"
        self.assertEqual(order.grandora_list_status, "in_payment")
        second.payment_state = "paid"
        self.assertEqual(order.grandora_list_status, "paid")

    def test_cancelled_and_credited_bills_do_not_leave_a_paid_purchase(self):
        order = self._create_purchase_order(self._create_product("Credit Status Product"))
        order.action_grandora_receive_products()
        bill = self._create_bill(order)
        bill.button_cancel()
        self.assertEqual(order.grandora_list_status, "confirmed")
        bill = self._create_bill(order, post=True)
        today = fields.Date.context_today(self.env.user)
        bill._reverse_moves([{"date": today, "invoice_date": today}], cancel=True)
        self.assertNotEqual(order.grandora_list_status, "paid")

    def test_posted_bill_coverage_converts_units(self):
        order = self._create_purchase_order(self._create_product("UoM Status Product"), quantity=24)
        order.action_grandora_receive_products()
        bill = self._create_bill(order)
        bill.invoice_line_ids.product_uom_id = self.env.ref("uom.product_uom_dozen")
        bill.invoice_line_ids.quantity = 2
        # Changing units resets the default price; keep this an unpaid, nonzero bill.
        bill.invoice_line_ids.price_unit = 120
        bill.action_post()
        self.assertGreater(bill.amount_residual, 0)
        self.assertEqual(order.grandora_list_status, "pending")

    def test_nonfinancial_states_and_purchase_only_access(self):
        order = self.env["purchase.order"].create({"partner_id": self.partner.id})
        for state in ("draft", "sent", "to approve", "cancel"):
            order.state = state
            self.assertEqual(order.grandora_list_status, state)
        user = self.env["res.users"].create({
            "name": "Purchase Only", "login": "purchase_status_no_accounting",
            "groups_id": [(6, 0, [self.env.ref("purchase.group_purchase_user").id])],
        })
        self.assertNotIn("grandora_list_status", self.env["purchase.order"].with_user(user).fields_get())
        arch = etree.fromstring(self.env["purchase.order"].with_user(user).get_view(
            view_id=self.env.ref("purchase.purchase_order_kpis_tree").id, view_type="list"
        )["arch"])
        self.assertFalse(arch.xpath("//field[@name='grandora_list_status']"))
        self.assertTrue(arch.xpath("//field[@name='state' and not(@column_invisible)]"))

    def test_reporting_lists_and_unpaid_bill_domain(self):
        for xmlid in ("purchase.purchase_order_kpis_tree", "purchase.purchase_order_tree", "purchase.purchase_order_view_tree"):
            arch = etree.fromstring(self.env["purchase.order"].get_view(
                view_id=self.env.ref(xmlid).id, view_type="list"
            )["arch"])
            self.assertEqual(len(arch.xpath("//field[@name='grandora_list_status']")), 1)
        order = self._create_purchase_order(self._create_product("Unpaid Report Product"))
        order.action_grandora_receive_products()
        bill = self._create_bill(order)
        action = self.env.ref("grandora_purchase_simple.action_unpaid_vendor_bills")
        domain = safe_eval(action.domain) + [("id", "=", bill.id)]
        self.assertFalse(self.env["account.move"].search(domain))
        bill.action_post()
        self.assertEqual(self.env["account.move"].search(domain), bill)
        self._pay_bill(bill, bill.amount_residual)
        self.assertFalse(self.env["account.move"].search(domain))
        self.assertEqual(safe_eval(action.context)["group_by"], ["partner_id", "currency_id"])

    def test_purchase_view_uses_simple_actions(self):
        view = self.env.ref(
            "grandora_purchase_simple.view_purchase_order_form_grandora_simple"
        )

        self.assertIn('name="action_grandora_receive_products"', view.arch_db)
        self.assertIn('name="action_grandora_cancel_purchase"', view.arch_db)
        self.assertIn('confirm="Are you sure you want to cancel this purchase?"', view.arch_db)
        self.assertNotIn("base.group_system", view.arch_db)
        self.assertIn("(//header/button[@name='action_rfq_send'])[3]", view.arch_db)
        self.assertIn("<attribute name=\"invisible\">1</attribute>", view.arch_db)

        arch = etree.fromstring(
            self.env["purchase.order"].get_view(
                view_id=self.env.ref("purchase.purchase_order_form").id
            )["arch"].encode()
        )
        for button in arch.xpath("//header/button[@name='action_rfq_send']"):
            self.assertEqual(button.get("invisible"), "1")
        self.assertFalse(arch.xpath("//div[@name='button_box'][@invisible]"))
        status = arch.xpath("//header/field[@name='state']")[0]
        self.assertEqual(status.get("statusbar_visible"), "draft,purchase,cancel")
        self.assertIn("no_quick_create", view.arch_db)

    def test_purchase_state_is_labelled_confirmed(self):
        labels = dict(
            self.env["purchase.order"]._fields["state"]._description_selection(self.env)
        )
        self.assertEqual(labels["purchase"], "Confirmed")
