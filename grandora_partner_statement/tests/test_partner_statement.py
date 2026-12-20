import io

from freezegun import freeze_time
from openpyxl import load_workbook

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import Form
from odoo.tests.common import TransactionCase
from odoo.tools.safe_eval import safe_eval, time


class TestPartnerStatement(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Statement Test Partner"})

    @freeze_time("2026-02-15 08:00")
    def test_contact_activity_statement_uses_current_month_and_running_balance(self):
        def post_invoice(invoice_date):
            form = Form(
                self.env["account.move"].with_context(default_move_type="out_invoice")
            )
            form.partner_id = self.partner
            form.invoice_date = invoice_date
            with form.invoice_line_ids.new() as line:
                line.name = "Statement test"
                line.price_unit = 100
            invoice = form.save()
            invoice.action_post()
            return invoice

        post_invoice(fields.Date.from_string("2026-01-31"))
        current_invoice = post_invoice(fields.Date.from_string("2026-02-01"))
        action = self.partner.action_preview_activity_statement()
        self.assertEqual(action["res_model"], "activity.statement.wizard")
        self.assertEqual(action["target"], "new")

        wizard = self.env["activity.statement.wizard"].with_context(
            active_ids=self.partner.ids
        ).create({"date_end": fields.Date.from_string("2026-02-15")})
        self.assertEqual(wizard.date_start, fields.Date.from_string("2026-02-01"))
        self.assertEqual(
            wizard.button_export_html()["report_name"],
            "partner_statement.activity_statement_browser",
        )

        data = wizard._prepare_statement()
        report = self.env["report.partner_statement.activity_statement"]._get_report_values(
            self.partner.ids, data
        )
        lines = report["data"][self.partner.id]["currencies"][
            current_invoice.currency_id.id
        ]["lines"]
        current_line = next(line for line in lines if line["move_id"] == current_invoice.name)
        self.assertEqual(current_line["balance"], 200.0)

    def test_outstanding_statement_view_uses_browser_template(self):
        wizard = self.env["outstanding.statement.wizard"].with_context(
            active_ids=self.partner.ids
        ).create({})
        self.assertEqual(
            wizard.button_export_html()["report_name"],
            "partner_statement.outstanding_statement_browser",
        )

    @freeze_time("2026-02-15 08:00")
    def test_statement_filename_uses_customer_and_generated_date(self):
        wizard = self.env["activity.statement.wizard"].with_context(
            active_ids=self.partner.ids
        ).create({})
        values = self.env[
            "report.partner_statement.activity_statement"
        ]._get_report_values(self.partner.ids, wizard._prepare_statement())
        self.assertEqual(
            values["title"],
            "Statement Test Partner - Activity Statement - 2026-02-15",
        )
        report = self.env.ref("partner_statement.action_print_activity_statement")
        self.assertIn("object.name", report.print_report_name)
        filename = safe_eval(
            report.print_report_name, {"object": self.partner, "time": time}
        )
        # ponytail: print_report_name uses the real server clock, not frozen time
        self.assertTrue(
            filename.startswith("Statement-Activity-Statement Test Partner-")
        )

    def test_partial_payment_and_unapplied_advance(self):
        today = fields.Date.context_today(self.env.user)
        form = Form(
            self.env["account.move"].with_context(default_move_type="out_invoice")
        )
        form.partner_id = self.partner
        form.invoice_date = today.replace(day=1)
        with form.invoice_line_ids.new() as line:
            line.name = "Audit test"
            line.price_unit = 1290
        invoice = form.save()
        invoice.action_post()

        pay = Form(
            self.env["account.payment.register"].with_context(
                active_model="account.move", active_ids=invoice.ids
            )
        )
        pay.amount = 1000
        pay.communication = "INV/2026/01035 Partial"
        pay.save().action_create_payments()
        self.assertEqual(invoice.payment_state, "partial")

        advance = Form(
            self.env["account.payment"].with_context(
                default_partner_id=self.partner.id,
                default_partner_type="customer",
                default_payment_type="inbound",
            )
        )
        advance.amount = 200
        advance_payment = advance.save()
        advance_payment.memo = False
        advance_payment.action_post()

        wizard = self.env["activity.statement.wizard"].with_context(
            active_ids=self.partner.ids
        ).create({})
        values = self.env[
            "report.partner_statement.activity_statement"
        ]._get_report_values(self.partner.ids, wizard._prepare_statement())
        currency_data = next(
            iter(values["data"][self.partner.id]["currencies"].values())
        )
        self.assertEqual(currency_data["amount_due"], 90.0)
        self.assertEqual(
            [line["balance"] for line in currency_data["lines"]],
            [1290.0, 290.0, 90.0],
        )
        self.assertEqual(
            next(line for line in currency_data["lines"] if line["credit"] == 1000)[
                "ref"
            ],
            "INV/2026/01035 Partial",
        )
        self.assertEqual(
            next(line for line in currency_data["lines"] if line["credit"] == 200)[
                "ref"
            ],
            "Payment Received – Bank",
        )

        browser_report = self.env.ref(
            "partner_statement.action_print_activity_statement_browser"
        )
        html, _ = browser_report._render_qweb_html(
            browser_report.report_name, self.partner.ids, data=wizard._prepare_statement()
        )
        self.assertIn("INV/2026/01035 Partial", html.decode())

        outstanding_wizard = self.env["outstanding.statement.wizard"].with_context(
            active_ids=self.partner.ids
        ).create({})
        outstanding = self.env[
            "report.partner_statement.outstanding_statement"
        ]._get_report_values(
            self.partner.ids, outstanding_wizard._prepare_statement()
        )
        outstanding_data = next(
            iter(outstanding["data"][self.partner.id]["currencies"].values())
        )
        self.assertEqual(outstanding_data["amount_due"], 90.0)
        self.assertEqual(
            sorted(line["open_amount"] for line in outstanding_data["lines"]),
            [-200.0, 290.0],
        )
        self.assertEqual(
            next(line for line in outstanding_data["lines"] if line["credit"] == 200)[
                "ref"
            ],
            "Payment Received – Bank",
        )

    def _delivery_note_activity_invoice(self, note="DN-2026-001", line_name=None):
        form = Form(
            self.env["account.move"].with_context(default_move_type="out_invoice")
        )
        form.partner_id = self.partner
        form.invoice_date = fields.Date.from_string("2026-02-05")
        with form.invoice_line_ids.new() as line:
            line.name = "Delivery note product"
            line.price_unit = 100
        invoice = form.save()
        if line_name:
            invoice.line_ids.filtered(
                lambda line: line.account_id.account_type == "asset_receivable"
            ).name = line_name
        if note:
            invoice.delivery_note_no = note
        invoice.action_post()
        return invoice

    @freeze_time("2026-02-15 08:00")
    def test_customer_activity_delivery_note_details_in_browser_and_pdf(self):
        invoice = self._delivery_note_activity_invoice()
        pay = Form(
            self.env["account.payment.register"].with_context(
                active_model="account.move", active_ids=invoice.ids
            )
        )
        pay.amount = 40
        pay.communication = "Invoice payment memo"
        pay.save().action_create_payments()

        wizard = self.env["activity.statement.wizard"].with_context(
            active_ids=self.partner.ids
        ).create({"date_end": fields.Date.from_string("2026-02-15")})
        data = wizard._prepare_statement()
        values = self.env[
            "report.partner_statement.activity_statement_browser"
        ]._get_report_values(self.partner.ids, dict(data))
        lines = next(iter(values["data"][self.partner.id]["currencies"].values()))[
            "lines"
        ]
        invoice_line = next(line for line in lines if line["move_id"] == invoice.name)
        self.assertEqual(invoice_line["name"], "Delivery Note No. : DN-2026-001")
        payment_line = next(line for line in lines if line["credit"] == 40)
        self.assertEqual(payment_line["name"], "/")
        self.assertEqual(payment_line["ref"], "Invoice payment memo")

        for action_xmlid, report_name in (
            (
                "partner_statement.action_print_activity_statement_browser",
                "partner_statement.activity_statement_browser",
            ),
            (
                "partner_statement.action_print_activity_statement",
                "partner_statement.activity_statement",
            ),
        ):
            report = self.env.ref(action_xmlid)
            html = report._render_qweb_html(
                report_name, self.partner.ids, data=dict(data)
            )[0].decode()
            self.assertIn("Delivery Note No. : DN-2026-001", html)
            self.assertIn("Invoice payment memo", html)

        xlsx_report = self.env.ref("partner_statement.action_print_activity_statement_xlsx")
        content, extension = xlsx_report._render_xlsx(
            xlsx_report.report_name, self.partner.ids, dict(data)
        )
        self.assertEqual(extension, "xlsx")
        sheet = load_workbook(io.BytesIO(content)).active
        cells = [
            cell.value
            for row in sheet.iter_rows()
            for cell in row
            if cell.value is not None
        ]
        self.assertNotIn("Delivery Note No. : DN-2026-001", cells)
        self.assertIn(invoice.name, cells)

        outstanding_wizard = self.env["outstanding.statement.wizard"].with_context(
            active_ids=self.partner.ids
        ).create({})
        outstanding_values = self.env[
            "report.partner_statement.outstanding_statement"
        ]._get_report_values(self.partner.ids, outstanding_wizard._prepare_statement())
        outstanding_lines = next(
            iter(outstanding_values["data"][self.partner.id]["currencies"].values())
        )["lines"]
        self.assertNotIn(
            "Delivery Note No. : DN-2026-001",
            [line["name"] for line in outstanding_lines],
        )

    @freeze_time("2026-02-15 08:00")
    def test_customer_activity_delivery_note_appends_to_meaningful_description(self):
        invoice = self._delivery_note_activity_invoice(line_name="Custom service charge")
        wizard = self.env["activity.statement.wizard"].with_context(
            active_ids=self.partner.ids
        ).create({"date_end": fields.Date.from_string("2026-02-15")})
        values = self.env[
            "report.partner_statement.activity_statement"
        ]._get_report_values(self.partner.ids, wizard._prepare_statement())
        lines = next(iter(values["data"][self.partner.id]["currencies"].values()))[
            "lines"
        ]
        invoice_line = next(line for line in lines if line["move_id"] == invoice.name)
        self.assertEqual(
            invoice_line["name"],
            "Custom service charge — Delivery Note No. : DN-2026-001",
        )
        self.assertEqual(invoice_line["balance"], 100.0)

    @freeze_time("2026-02-15 08:00")
    def test_customer_activity_delivery_note_respects_record_rules_and_vendors(self):
        invoice = self._delivery_note_activity_invoice(note="SECRET-DN")
        restricted = self.env["res.users"].create({
            "name": "Restricted Statement User",
            "login": "restricted_statement_delivery_note",
            "groups_id": [(
                6,
                0,
                [
                    self.env.ref("base.group_user").id,
                    self.env.ref("account.group_account_invoice").id,
                ],
            )],
        })
        self.env["ir.rule"].create({
            "name": "Hide delivery note invoice from statement test user",
            "model_id": self.env["ir.model"]._get_id("account.move"),
            "domain_force": "[('id', '!=', %s)]" % invoice.id,
        })
        wizard = self.env["activity.statement.wizard"].with_context(
            active_ids=self.partner.ids
        ).create({"date_end": fields.Date.from_string("2026-02-15")})
        data = wizard._prepare_statement()
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.env["report.partner_statement.activity_statement"].with_user(
                restricted
            )._get_report_values(self.partner.ids, dict(data))

        vendor = self.env["res.partner"].create({"name": "Delivery Note Vendor"})
        bill_form = Form(
            self.env["account.move"].with_context(default_move_type="in_invoice")
        )
        bill_form.partner_id = vendor
        bill_form.invoice_date = fields.Date.from_string("2026-02-05")
        with bill_form.invoice_line_ids.new() as line:
            line.name = "Vendor bill line"
            line.price_unit = 50
        bill = bill_form.save()
        bill.delivery_note_no = "VENDOR-DN"
        bill.action_post()
        vendor_wizard = self.env["grandora.vendor.statement.wizard"].create({
            "bill_ids": [(6, 0, bill.ids)],
            "statement_type": "activity",
            "date_start": fields.Date.from_string("2026-02-01"),
            "date_end": fields.Date.from_string("2026-02-28"),
        })
        vendor_values = self.env[
            "report.grandora_partner_statement.vendor_statement"
        ]._get_report_values(vendor_wizard.ids)
        vendor_lines = next(
            iter(vendor_values["data"][vendor.id]["currencies"].values())
        )["lines"]
        self.assertNotIn(
            "VENDOR-DN", [line["name"] for line in vendor_lines]
        )
