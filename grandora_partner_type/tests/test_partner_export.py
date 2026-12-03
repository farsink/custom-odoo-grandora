import io
import json
import unittest

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover - base_import requires it for xlsx
    load_workbook = None

# Keep this list in sync with static/src/contact_export.js.
CONTACT_EXPORT_FIELDS = [
    "name",
    "is_company",
    "company_name",
    "parent_id/display_name",
    "parent_id/id",
    "ref",
    "partner_type",
    "is_customer",
    "is_vendor",
    "function",
    "title/display_name",
    "title/id",
    "phone",
    "mobile",
    "email",
    "website",
    "street",
    "street2",
    "city",
    "state_id/display_name",
    "state_id/id",
    "zip",
    "country_id/display_name",
    "country_id/id",
    "vat",
    "category_id/display_name",
    "category_id/id",
    "lang",
    "comment",
    "bank_ids/id",
    "bank_ids/bank_id/display_name",
    "bank_ids/bank_id/id",
    "bank_ids/acc_number",
]


class TestPartnerExportData(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.prefix = "ZZ Partner Export"
        Partner = cls.env["res.partner"]
        cls.customer = Partner.create(
            {
                "name": f"{cls.prefix} Customer",
                "ref": "ZZ-EXPORT-CUSTOMER",
                "is_customer": True,
                "is_vendor": False,
            }
        )
        cls.vendor = Partner.create(
            {
                "name": f"{cls.prefix} Vendor",
                "ref": "ZZ-EXPORT-VENDOR",
                "is_customer": False,
                "is_vendor": True,
            }
        )
        cls.dual = Partner.create(
            {
                "name": f"{cls.prefix} Dual",
                "ref": "ZZ-EXPORT-DUAL",
                "is_customer": True,
                "is_vendor": True,
            }
        )
        cls.neither = Partner.create(
            {
                "name": f"{cls.prefix} Neither",
                "ref": "ZZ-EXPORT-NEITHER",
                "is_customer": False,
                "is_vendor": False,
            }
        )

    def _export(self, domain):
        records = self.env["res.partner"].search(domain, limit=False, order=False)
        rows = records.with_context(import_compat=True).export_data(
            ["id"] + CONTACT_EXPORT_FIELDS
        )["datas"]
        return records, rows

    def _xids(self, records):
        return {records.get_external_id()[record.id] for record in records}

    def test_export_fields_exist(self):
        for path in CONTACT_EXPORT_FIELDS:
            model = self.env["res.partner"]
            field = None
            for name in path.split("/"):
                field = model._fields.get(name)
                self.assertTrue(field, f"{path}: field {name!r} is missing")
                if field.relational:
                    model = self.env[field.comodel_name]
        self.assertTrue(self.env["res.partner"]._fields["partner_type"].readonly)
        self.assertFalse(self.env["res.partner"]._fields["partner_type"].store)

    def test_export_all_matches_domain_and_counts_dual_role_once(self):
        base_domain = [("name", "=like", f"{self.prefix}%")]
        all_records, all_rows = self._export(base_domain)
        customer_records, customer_rows = self._export(
            base_domain + [("is_customer", "=", True)]
        )
        vendor_records, vendor_rows = self._export(
            base_domain + [("is_vendor", "=", True)]
        )

        self.assertEqual(len(all_rows), len(all_records))
        self.assertEqual(len(customer_rows), len(customer_records))
        self.assertEqual(len(vendor_rows), len(vendor_records))
        self.assertEqual(set(self._xids(all_records)), {row[0] for row in all_rows})
        self.assertEqual(
            set(self._xids(customer_records)), {row[0] for row in customer_rows}
        )
        self.assertEqual(
            set(self._xids(vendor_records)), {row[0] for row in vendor_rows}
        )

        customer_xid = self.customer.get_external_id()[self.customer.id]
        vendor_xid = self.vendor.get_external_id()[self.vendor.id]
        dual_xid = self.dual.get_external_id()[self.dual.id]
        neither_xid = self.neither.get_external_id()[self.neither.id]

        self.assertEqual(
            {row[0] for row in all_rows},
            {customer_xid, vendor_xid, dual_xid, neither_xid},
        )
        self.assertEqual(
            {row[0] for row in customer_rows}, {customer_xid, dual_xid}
        )
        self.assertEqual({row[0] for row in vendor_rows}, {vendor_xid, dual_xid})
        self.assertIn(dual_xid, {row[0] for row in all_rows})
        self.assertNotIn(neither_xid, {row[0] for row in customer_rows})
        self.assertNotIn(neither_xid, {row[0] for row in vendor_rows})

    def test_export_respects_search_filter(self):
        records, rows = self._export(
            [
                ("name", "=like", f"{self.prefix}%"),
                ("ref", "=", "ZZ-EXPORT-DUAL"),
            ]
        )
        self.assertEqual(records, self.dual)
        self.assertEqual({row[0] for row in rows}, {rows[0][0]})
        self.assertEqual(
            {row[0] for row in rows}, {self.dual.get_external_id()[self.dual.id]}
        )

    def test_export_respects_archived_filter(self):
        archived = self.env["res.partner"].create(
            {
                "name": f"{self.prefix} Archived",
                "is_customer": False,
                "is_vendor": False,
                "active": False,
            }
        )
        active_records, _rows = self._export(
            [("name", "=like", f"{self.prefix}%")]
        )
        self.assertNotIn(archived, active_records)

        archived_records, archived_rows = self._export(
            [
                ("name", "=like", f"{self.prefix}%"),
                ("active", "=", False),
            ]
        )
        self.assertEqual(archived_records, archived)
        self.assertEqual(
            {row[0] for row in archived_rows},
            {archived.get_external_id()[archived.id]},
        )

    def test_export_respects_record_rules(self):
        user = new_test_user(
            self.env,
            login="zz_partner_export_record_rule",
            groups="base.group_user,base.group_allow_export",
        )
        self.env["ir.rule"].create(
            {
                "name": "ZZ Export only permitted customer",
                "model_id": self.env["ir.model"]._get_id("res.partner"),
                "domain_force": repr([("id", "=", self.customer.id)]),
            }
        )
        partners = self.env["res.partner"].with_user(user).search(
            [("name", "=like", f"{self.prefix}%")]
        )
        self.assertEqual(partners.ids, self.customer.ids)
        rows = partners.with_context(import_compat=True).export_data(["name"])["datas"]
        self.assertEqual(rows, [[self.customer.name]])
        with self.assertRaises(AccessError):
            self.vendor.with_user(user).export_data(["name"])

    def test_export_respects_allowed_companies(self):
        company = self.env.company
        other_company = self.env["res.company"].create({"name": "ZZ Export Other Company"})
        private_partner = self.env["res.partner"].create(
            {"name": f"{self.prefix} Other Company", "company_id": other_company.id}
        )
        user = new_test_user(
            self.env,
            login="zz_partner_export_company",
            groups="base.group_user,base.group_allow_export",
            company_id=company.id,
            company_ids=[(6, 0, company.ids)],
        )
        Partner = self.env["res.partner"].with_user(user).with_context(
            allowed_company_ids=company.ids
        )
        records = Partner.search([("name", "=like", f"{self.prefix}%")])
        self.assertNotIn(private_partner.id, records.ids)
        self.assertNotIn(
            private_partner.name,
            [row[0] for row in records.export_data(["name"])["datas"]],
        )
        with self.assertRaises(AccessError):
            Partner.browse(private_partner.id).export_data(["name"])

    def test_export_requires_allow_export_group(self):
        denied_user = new_test_user(
            self.env, login="zz_partner_export_denied", groups="base.group_user"
        )
        with self.assertRaises(UserError):
            self.customer.with_user(denied_user).export_data(["name"])

        allowed_user = new_test_user(
            self.env,
            login="zz_partner_export_allowed",
            groups="base.group_user,base.group_allow_export",
        )
        data = self.customer.with_user(allowed_user).export_data(["name"])
        self.assertEqual(data["datas"][0][0], self.customer.name)


@tagged("post_install", "-at_install")
@unittest.skipUnless(load_workbook, "openpyxl is required to inspect XLSX exports")
class TestPartnerXlsxExport(HttpCase):
    def setUp(self):
        super().setUp()
        self.authenticate("admin", "admin")

    def _export_fields(self):
        fields = [{"name": "id", "label": "External ID", "type": "integer"}]
        for path in CONTACT_EXPORT_FIELDS:
            model = self.env["res.partner"]
            field = None
            for name in path.split("/"):
                field = model._fields[name]
                if field.relational:
                    model = self.env[field.comodel_name]
            fields.append(
                {
                    "name": path,
                    "label": field.string,
                    "type": field.type,
                    "store": field.store,
                }
            )
        return fields

    def _export_xlsx(self, domain, model="res.partner", fields=None):
        data = {
            "data": json.dumps(
                {
                    "model": model,
                    "domain": domain,
                    "fields": self._export_fields() if fields is None else fields,
                    "groupby": [],
                    "ids": False,
                    "import_compat": True,
                    "context": {
                        "lang": "en_US",
                        "tz": "UTC",
                        "uid": self.env.uid,
                        "allowed_company_ids": self.env.company.ids,
                    },
                }
            ),
            "csrf_token": http.Request.csrf_token(self),
        }
        response = self.url_open("/web/export/xlsx", data=data)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content)
        return response.content

    def _workbook_rows(self, content):
        workbook = load_workbook(io.BytesIO(content), data_only=True)
        rows = list(workbook.active.iter_rows(values_only=True))
        return list(rows[0]), rows[1:]

    def _reimport_xlsx(self, content):
        wizard = self.env["base_import.import"].create(
            {
                "res_model": "res.partner",
                "file": content,
                "file_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "file_name": "contacts.xlsx",
            }
        )
        preview = wizard.parse_preview({"has_headers": True})
        self.assertIsNone(preview.get("error"))
        mapped = {
            index: "/".join(path)
            for index, path in (preview.get("matches") or {}).items()
        }
        self.assertNotIn("partner_type", mapped.values())
        self.assertFalse(any("display_name" in path for path in mapped.values()))
        fields = [mapped.get(index, False) for index in range(len(preview["headers"]))]
        options = dict(preview["options"], advanced=True)
        result = wizard.execute_import(fields, preview["headers"], options)
        self.assertFalse(result["messages"], result["messages"])
        return result

    def test_formula_like_text_stays_literal(self):
        for value in ("=1+1", "{=1+1}", "+00123", "-00123", "@SUM(1,1)", "https://example.com"):
            with self.subTest(value=value):
                partner = self.env["res.partner"].create(
                    {"name": "ZZ Export Literal", "ref": value}
                )
                content = self._export_xlsx([("id", "in", partner.ids)])
                workbook = load_workbook(io.BytesIO(content), data_only=False)
                headers = [cell.value for cell in workbook.active[1]]
                cell = workbook.active.cell(2, headers.index("ref") + 1)
                self.assertEqual(cell.data_type, "s")
                self.assertEqual(cell.value, value)
                self.assertIsNone(cell.hyperlink)
                partner.ref = "changed after export"
                self._reimport_xlsx(content)
                partner.invalidate_recordset()
                self.assertEqual(partner.ref, value)

    def test_other_model_keeps_native_xlsx_export(self):
        country = self.env.ref("base.be")
        content = self._export_xlsx(
            [("id", "in", country.ids)],
            model="res.country",
            fields=[{"name": "name", "label": "Country", "type": "char"}],
        )
        headers, rows = self._workbook_rows(content)
        self.assertEqual(headers, ["name"])
        self.assertEqual(rows, [(country.name,)])

    def test_export_all_uses_domain_not_page(self):
        prefix = "ZZ Partner Xlsx All"
        partners = self.env["res.partner"].create(
            [
                {"name": f"{prefix} {index}", "is_customer": True, "is_vendor": False}
                for index in range(5)
            ]
        )
        self.env["res.partner"].create(
            {"name": f"{prefix} Vendor", "is_customer": False, "is_vendor": True}
        )

        content = self._export_xlsx(
            [("name", "=like", f"{prefix}%"), ("is_customer", "=", True)]
        )
        headers, rows = self._workbook_rows(content)
        self.assertIn("id", headers)
        self.assertIn("partner_type", headers)
        self.assertEqual(len(rows), len(partners))
        exported_ids = {row[0] for row in rows}
        self.assertEqual(len(exported_ids), len(partners))
        self.assertTrue(all(exported_ids))
        self.assertEqual(exported_ids, set(partners.get_external_id().values()))

    def test_xlsx_export_and_reimport_round_trip(self):
        partner_model = self.env["res.partner"]
        bank_model = self.env["res.partner.bank"]
        country = self.env.ref("base.be")
        state = self.env["res.country.state"].search(
            [("country_id", "=", country.id)], limit=1
        )
        title = self.env["res.partner.title"].create({"name": "ZZ Export Title"})
        partner_model.create(
            {"name": "ZZ Export Parent Company", "is_company": True}
        )
        self.env["res.bank"].create({"name": "ZZ Export Bank"})
        parent = partner_model.create(
            {
                "name": "ZZ Export Parent Company",
                "is_company": True,
                "is_customer": False,
                "vat": "BE0477472701",
            }
        )
        tag_one = self.env["res.partner.category"].create({"name": "ZZ Export Tag, One"})
        tag_two = self.env["res.partner.category"].create({"name": "ZZ Export Tag Two"})
        bank = self.env["res.bank"].create({"name": "ZZ Export Bank"})
        customer = partner_model.create(
            {
                "name": "Zoë 测试 Export",
                "is_company": False,
                "company_name": "Grandora Export Test",
                "parent_id": parent.id,
                "ref": "ZZ-ROUND-TRIP",
                "is_customer": True,
                "is_vendor": True,
                "function": "Directrice",
                "title": title.id,
                "phone": "+32 2 123 45 67",
                "mobile": "+32 470 12 34 56",
                "email": "zoe.export@example.com",
                "website": "https://example.com/zoe",
                "street": "Rue de l'Église 1",
                "street2": "Bâtiment B",
                "city": "Bruxelles",
                "state_id": state.id,
                "zip": "00123",
                "country_id": country.id,
                "category_id": [(6, 0, (tag_one | tag_two).ids)],
                "lang": "en_US",
                "comment": "line1\nline2 ünïcode",
            }
        )
        bank_model.create(
            {
                "acc_number": "00123456789",
                "partner_id": customer.id,
                "bank_id": bank.id,
            }
        )
        bank_model.create({"acc_number": "00987654321", "partner_id": customer.id})

        content = self._export_xlsx([("id", "in", customer.ids)])
        headers, rows = self._workbook_rows(content)
        self.assertEqual(headers[:2], ["id", "name"])
        self.assertIn("partner_type", headers)
        self.assertEqual(len(rows), 2, "one contact row plus one native bank row")
        self.assertEqual(rows[0][headers.index("partner_type")], "Customer & Vendor")
        self.assertIn(rows[1][headers.index("id")], (None, ""))
        self.assertIn("00123456789", rows[0])
        self.assertIn("00987654321", rows[1])
        self.assertEqual(customer.get_external_id()[customer.id], rows[0][0])
        self.assertEqual(
            rows[0][headers.index("parent_id/display_name")], parent.display_name
        )
        self.assertEqual(
            rows[0][headers.index("category_id/display_name")],
            ", ".join(customer.category_id.mapped("display_name")),
        )
        self.assertEqual(
            rows[0][headers.index("bank_ids/bank_id/display_name")], bank.display_name
        )
        self.assertTrue(customer.bank_ids.get_external_id())

        partner_count = partner_model.search_count([])
        bank_count = bank_model.search_count([])
        result = self._reimport_xlsx(content)
        self.assertIn(customer.id, result["ids"])
        self.assertEqual(partner_model.search_count([]), partner_count)
        self.assertEqual(bank_model.search_count([]), bank_count)
        customer.invalidate_recordset()
        self.assertEqual(customer.name, "Zoë 测试 Export")
        self.assertEqual(customer.phone, "+32 2 123 45 67")
        self.assertEqual(customer.mobile, "+32 470 12 34 56")
        self.assertEqual(customer.email, "zoe.export@example.com")
        self.assertEqual(customer.website, "https://example.com/zoe")
        self.assertEqual(customer.vat, "BE0477472701")
        self.assertEqual(customer.function, "Directrice")
        self.assertEqual(customer.title, title)
        self.assertEqual(customer.parent_id, parent)
        self.assertEqual(customer.country_id, country)
        self.assertEqual(customer.state_id, state)
        self.assertTrue(customer.is_customer)
        self.assertTrue(customer.is_vendor)
        self.assertEqual(customer.zip, "00123")
        self.assertIn("line2 ünïcode", customer.comment)
        self.assertEqual(
            set(customer.bank_ids.mapped("acc_number")),
            {"00123456789", "00987654321"},
        )
        self.assertEqual(
            set(customer.category_id.mapped("name")), {tag_one.name, tag_two.name}
        )
        self.assertEqual(customer.partner_type, "Customer & Vendor")
        self.assertEqual(
            customer.bank_ids.filtered(lambda account: account.acc_number == "00123456789").bank_id,
            bank,
        )
