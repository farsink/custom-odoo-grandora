from lxml import etree

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestGrandoraSimpleSales(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env["res.partner"].create(
            {"name": "Simple Sales Customer", "customer_rank": 1}
        )
        cls.uom = cls.env.ref("uom.product_uom_unit")
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1
        )

    def _create_product(self, name, tracking="none"):
        return self.env["product.product"].create(
            {
                "name": name,
                "type": "consu",
                "is_storable": True,
                "sale_ok": True,
                "tracking": tracking,
                "uom_id": self.uom.id,
                "uom_po_id": self.uom.id,
                "list_price": 25.0,
            }
        )

    def _stock_product(self, product, quantity, lot=False):
        quant = self.env["stock.quant"].with_context(inventory_mode=True).create(
            {
                "product_id": product.id,
                "location_id": self.warehouse.lot_stock_id.id,
                "lot_id": lot.id if lot else False,
                "inventory_quantity": quantity,
            }
        )
        quant.action_apply_inventory()

    def _create_sale_order(self, product, quantity=2):
        order = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "name": product.display_name,
                            "product_id": product.id,
                            "product_uom_qty": quantity,
                            "product_uom": product.uom_id.id,
                            "price_unit": 25.0,
                        },
                    )
                ],
            }
        )
        order.action_confirm()
        return order

    def test_create_invoice_delivers_lot_tracked_stock_and_opens_draft(self):
        product = self._create_product("Simple Sale Lot Product", tracking="lot")
        lot = self.env["stock.lot"].create(
            {
                "name": "SIMPLE-SALE-LOT",
                "product_id": product.id,
                "company_id": self.env.company.id,
            }
        )
        self._stock_product(product, 5, lot=lot)
        order = self._create_sale_order(product)

        action = order.action_grandora_create_regular_invoice()

        invoice = self.env["account.move"].browse(action["res_id"])
        delivery = order.picking_ids.filtered(
            lambda picking: picking.picking_type_code == "outgoing"
        )
        self.assertEqual(invoice.state, "draft")
        self.assertEqual(invoice.move_type, "out_invoice")
        self.assertEqual(action["views"][0], (
            self.env.ref("grandora_sale_simple.view_customer_invoice_form_no_create").id, "form"
        ))
        self.assertEqual(order.action_view_invoice()["views"][0], action["views"][0])
        self.assertEqual(delivery.state, "done")
        self.assertEqual(delivery.move_line_ids.lot_id, lot)

    def test_create_invoice_for_service_order_needs_no_delivery(self):
        product = self.env["product.product"].create(
            {
                "name": "Simple Sale Service",
                "type": "service",
                "is_storable": False,
                "tracking": "none",
                "sale_ok": True,
                "uom_id": self.uom.id,
                "uom_po_id": self.uom.id,
                "list_price": 25.0,
            }
        )
        order = self._create_sale_order(product)
        self.assertFalse(order.picking_ids)

        action = order.action_grandora_create_regular_invoice()

        invoice = self.env["account.move"].browse(action["res_id"])
        self.assertEqual(invoice.state, "draft")
        self.assertFalse(
            order.picking_ids.filtered(
                lambda picking: picking.picking_type_code == "outgoing"
            )
        )

    def test_create_invoice_blocks_insufficient_stock(self):
        product = self._create_product("Simple Sale Short Stock")
        order = self._create_sale_order(product)

        with self.assertRaises(UserError):
            order.action_grandora_create_regular_invoice()

    def test_available_stock_excludes_reservations_and_tracks_warehouse_unit_product(self):
        product = self._create_product("Availability Product")
        self._stock_product(product, 24)
        self._create_sale_order(product, quantity=6)
        order = self.env["sale.order"].create({
            "partner_id": self.customer.id,
            "warehouse_id": self.warehouse.id,
            "order_line": [(0, 0, {
                "product_id": product.id, "product_uom": self.uom.id,
                "product_uom_qty": 10,
            })],
        })
        line = order.order_line
        self.assertEqual(line.grandora_available_qty, 18)
        line.product_uom = self.env.ref("uom.product_uom_dozen")
        self.assertEqual(line.grandora_available_qty, 1.5)

        other_warehouse = self.env["stock.warehouse"].create({
            "name": "Availability Warehouse", "code": "AVL",
            "company_id": self.env.company.id,
        })
        self.env["stock.quant"]._update_available_quantity(product, other_warehouse.lot_stock_id, 48)
        order.warehouse_id = other_warehouse
        self.assertEqual(line.grandora_available_qty, 4)
        other_product = self._create_product("Other Availability Product")
        self.env["stock.quant"]._update_available_quantity(other_product, other_warehouse.lot_stock_id, 12)
        line.product_id = other_product
        line.product_uom = self.uom
        self.assertEqual(line.grandora_available_qty, 12)

    def test_available_stock_on_unsaved_lines_and_nonstock_products(self):
        product = self._create_product("Unsaved Availability Product")
        self._stock_product(product, 5)
        order = self.env["sale.order"].new({
            "partner_id": self.customer.id, "warehouse_id": self.warehouse.id,
            "order_line": [(0, 0, {
                "product_id": product.id, "product_uom": self.uom.id,
                "product_uom_qty": 2,
            })],
        })
        self.assertEqual(order.order_line.grandora_available_qty, 5)
        order.order_line.product_id = False
        self.assertEqual(order.order_line.grandora_available_qty, 0)
        service = self.env["product.product"].create({
            "name": "Availability Service", "type": "service",
            "is_storable": False, "tracking": "none",
        })
        order.order_line.product_id = service
        self.assertEqual(order.order_line.grandora_available_qty, 0)

    def test_customer_invoice_views_hide_new_without_affecting_bills_and_credit_notes(self):
        for xmlid in ("account.action_move_out_invoice_type", "account.action_move_out_invoice"):
            action = self.env.ref(xmlid)
            self.assertEqual(action.views[0][1], "list")
            for view_id, mode in action.views:
                if mode in ("list", "form", "kanban"):
                    root = etree.fromstring(self.env["account.move"].get_view(
                        view_id=view_id, view_type=mode
                    )["arch"])
                    self.assertEqual(root.get("create"), "false", (xmlid, mode))
        for xmlid in ("account.action_move_in_invoice_type", "account.action_move_out_refund_type"):
            for view_id, mode in self.env.ref(xmlid).views:
                if mode in ("list", "form", "kanban"):
                    root = etree.fromstring(self.env["account.move"].get_view(
                        view_id=view_id, view_type=mode
                    )["arch"])
                    self.assertNotEqual(root.get("create"), "false", (xmlid, mode))

    def test_sale_and_invoice_views_hide_email_and_quick_create(self):
        sale_view = self.env.ref(
            "grandora_sale_simple.view_sale_order_form_grandora_simple"
        )
        invoice_view = self.env.ref(
            "grandora_sale_simple.view_account_move_form_grandora_simple_sales"
        )

        self.assertIn('name="action_grandora_create_regular_invoice"', sale_view.arch_db)
        self.assertIn("no_quick_create", sale_view.arch_db)
        self.assertIn("action_quotation_send", sale_view.arch_db)
        self.assertIn("action_invoice_sent", invoice_view.arch_db)

        sale_arch = etree.fromstring(
            self.env["sale.order"].get_view(
                view_id=self.env.ref("sale.view_order_form").id
            )["arch"].encode()
        )
        for mode in ("list", "form"):
            available = sale_arch.xpath(f"//field[@name='order_line']/{mode}//field[@name='grandora_available_qty']")
            self.assertEqual(len(available), 1)
            self.assertEqual(available[0].get("readonly"), "1")
            self.assertEqual(available[0].get("invisible"), "not is_storable")
        for button in sale_arch.xpath("//header/button[@name='action_quotation_send']"):
            self.assertEqual(button.get("invisible"), "1")
