from odoo.exceptions import UserError
from odoo.tests import Form
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestDeliverBeforeInvoice(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Test Customer"})
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1
        )
        cls.stock_location = cls.warehouse.lot_stock_id

        cls.storable_product = cls.env["product.product"].create(
            {
                "name": "Storable Test Item",
                "type": "consu",
                "is_storable": True,
                "tracking": "none",
                "invoice_policy": "delivery",
                "list_price": 100.0,
            }
        )
        cls.service_product = cls.env["product.product"].create(
            {
                "name": "Service Test Item",
                "type": "service",
                "invoice_policy": "order",
                "list_price": 50.0,
            }
        )

    def _create_sale_order(self, lines):
        order_lines = []
        for product, qty in lines:
            order_lines.append(
                (
                    0,
                    0,
                    {
                        "product_id": product.id,
                        "product_uom_qty": qty,
                        "price_unit": product.list_price,
                    },
                )
            )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": order_lines,
            }
        )
        order.action_confirm()
        return order

    def test_storable_order_insufficient_stock_blocks_invoice(self):
        """When stock is not available, creating an invoice must raise UserError and create no invoice."""
        order = self._create_sale_order([(self.storable_product, 5.0)])
        self.assertEqual(order.state, "sale")
        self.assertTrue(order.picking_ids)
        self.assertEqual(order.picking_ids.state, "confirmed")

        with self.assertRaises(UserError) as cm:
            order._create_invoices()

        self.assertIn("stock is not fully available", str(cm.exception))
        self.assertFalse(order.invoice_ids)
        self.assertNotEqual(order.picking_ids.state, "done")

    def test_storable_order_with_stock_validates_delivery_and_invoices(self):
        """When stock is available, creating an invoice validates the delivery and creates the invoice."""
        self.env["stock.quant"]._update_available_quantity(
            self.storable_product, self.stock_location, 10.0
        )

        order = self._create_sale_order([(self.storable_product, 4.0)])
        self.assertEqual(order.state, "sale")

        invoices = order._create_invoices()
        self.assertTrue(invoices)
        self.assertEqual(order.invoice_ids, invoices)
        self.assertEqual(order.picking_ids.state, "done")
        self.assertEqual(order.order_line[0].qty_delivered, 4.0)

    def test_service_order_bypasses_delivery_gate(self):
        """Service/non-stockable orders bypass the delivery gate and invoice directly."""
        order = self._create_sale_order([(self.service_product, 2.0)])
        self.assertFalse(order.picking_ids)

        invoices = order._create_invoices()
        self.assertTrue(invoices)
        self.assertEqual(order.invoice_ids, invoices)
