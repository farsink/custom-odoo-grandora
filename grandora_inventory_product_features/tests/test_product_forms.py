from lxml import etree

from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestProductForms(TransactionCase):
    def test_shared_product_layout(self):
        for model in ("product.template", "product.product"):
            with self.subTest(model=model):
                root = etree.fromstring(self.env[model].get_view(view_type="form")["arch"])
                for page, names in (
                    ("general_information", ("brand_id", "item_group_id", "base_cost", "landing_cost", "total_cost")),
                    ("sales", ("invoice_policy", "product_tooltip")),
                    ("inventory", ("is_storable", "tracking", "lot_sequence_prefix", "lot_sequence_padding", "lot_sequence_number_next", "lot_sequence_id", "lot_valuated")),
                ):
                    for name in names:
                        self.assertTrue(root.xpath(f"//page[@name='{page}']//field[@name='{name}']"), (model, page, name))
                general = root.xpath("//page[@name='general_information']")[0]
                self.assertFalse(general.xpath(".//field[@name='invoice_policy' or @name='is_storable' or @name='product_tooltip' or @name='lot_valuated']"))
                for path in ("//label[@for='taxes_id']", "//div[@name='taxes_div']", "//field[@name='supplier_taxes_id']"):
                    self.assertEqual(root.xpath(path)[0].get("invisible"), "1")
                self.assertEqual(len(root.xpath("//field[@name='brand_id']")), 1)
                self.assertEqual(len(root.xpath("//field[@name='item_group_id']")), 1)

    def test_creation_from_template_and_variant_forms(self):
        brand = self.env["product.brand"].create({"name": "Form Test Brand"})
        group = self.env["product.item.group"].create({"name": "Form Test Group"})
        for model in ("product.template", "product.product"):
            with self.subTest(model=model):
                form = Form(self.env[model])
                form.name = "Product Form Test"
                form.brand_id = brand
                form.item_group_id = group
                form.base_cost = 10
                form.landing_cost = 2
                self.assertTrue(form.is_storable)
                self.assertEqual(form.tracking, "lot")
                product = form.save()
                self.assertEqual(product.brand_id, brand)
                self.assertEqual(product.item_group_id, group)
                self.assertEqual(product.total_cost, 12)
                if model == "product.template":
                    self.assertTrue(product.default_code)
                self.assertEqual(product.lot_sequence_id.padding, 3)
                self.assertGreaterEqual(product.lot_sequence_id.number_next_actual, 100)

    def test_service_form_defaults_and_inventory_visibility(self):
        for model in ("product.template", "product.product"):
            with self.subTest(model=model):
                products = self.env[model].with_context(
                    default_type="service", default_is_storable=False, default_tracking="none"
                )
                form = Form(products)
                self.assertEqual(form.type, "service")
                self.assertFalse(form.is_storable)
                self.assertEqual(form.tracking, "none")
                root = etree.fromstring(products.get_view(view_type="form")["arch"])
                self.assertIn("service", root.xpath("//page[@name='inventory']")[0].get("invisible"))
