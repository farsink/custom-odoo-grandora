from odoo.tests.common import TransactionCase


class TestPartnerType(TransactionCase):
    def test_flags_set_partner_ranks(self):
        partner = self.env["res.partner"].create(
            {"name": "Partner Type Test", "is_customer": False, "is_vendor": False}
        )
        self.assertFalse(partner.customer_rank)
        self.assertFalse(partner.supplier_rank)

        partner.write({"is_customer": True, "is_vendor": True})

        self.assertEqual(partner.customer_rank, 1)
        self.assertEqual(partner.supplier_rank, 1)

        partner.write({"is_customer": False, "is_vendor": False})
        self.assertEqual(partner.customer_rank, 1)
        self.assertEqual(partner.supplier_rank, 1)

    def test_partner_type_labels(self):
        cases = [
            (False, False, "Neither"),
            (True, False, "Customer"),
            (False, True, "Vendor"),
            (True, True, "Customer & Vendor"),
        ]
        for is_customer, is_vendor, expected in cases:
            partner = self.env["res.partner"].create(
                {
                    "name": f"Partner Type {expected}",
                    "is_customer": is_customer,
                    "is_vendor": is_vendor,
                }
            )
            self.assertEqual(partner.partner_type, expected)

    def test_partner_type_recomputes_on_flag_change(self):
        partner = self.env["res.partner"].create(
            {
                "name": "Partner Type Recompute",
                "is_customer": False,
                "is_vendor": False,
            }
        )
        self.assertEqual(partner.partner_type, "Neither")
        partner.write({"is_vendor": True})
        self.assertEqual(partner.partner_type, "Vendor")
        partner.write({"is_customer": True})
        self.assertEqual(partner.partner_type, "Customer & Vendor")
        partner.write({"is_vendor": False})
        self.assertEqual(partner.partner_type, "Customer")
        partner.write({"is_customer": False})
        self.assertEqual(partner.partner_type, "Neither")

    def test_partner_type_is_computed_and_readonly(self):
        field = self.env["res.partner"]._fields["partner_type"]
        self.assertFalse(field.store)
        self.assertTrue(field.readonly)
        self.assertTrue(field.compute)
