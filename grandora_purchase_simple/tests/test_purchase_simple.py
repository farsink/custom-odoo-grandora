from lxml import etree

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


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
