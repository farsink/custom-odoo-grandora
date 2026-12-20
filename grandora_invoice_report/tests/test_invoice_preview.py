from io import BytesIO
from pathlib import Path

from lxml import etree

from odoo import fields
from odoo.tests import Form
from odoo.tests.common import TransactionCase
from odoo.tools.pdf import PdfFileReader


class TestInvoicePreview(TransactionCase):
    def _customer_invoice(self, note=None, reference=None):
        partner = self.env["res.partner"].create({"name": "Invoice Preview Partner"})
        form = Form(
            self.env["account.move"].with_context(default_move_type="out_invoice")
        )
        form.partner_id = partner
        form.invoice_date = fields.Date.today()
        form.ref = reference
        with form.invoice_line_ids.new() as line:
            line.name = "Delivery note product"
            line.price_unit = 10
        invoice = form.save()
        invoice.delivery_note_no = note
        return invoice

    def test_customer_invoice_print_uses_direct_browser_print(self):
        partner = self.env["res.partner"].create({"name": "Invoice Preview Partner"})
        invoice = self.env["account.move"].create(
            {"move_type": "out_invoice", "partner_id": partner.id}
        )

        self.assertEqual(
            invoice.action_print_pdf(),
            {
                "type": "ir.actions.act_url",
                "url": (
                    "/report/html/"
                    "grandora_invoice_report.report_invoice_inkjet_print/"
                    f"{invoice.id}"
                ),
                "target": "new",
            },
        )
        html = self.env["ir.actions.report"]._render_qweb_html(
            "grandora_invoice_report.report_invoice_inkjet_print", invoice.ids
        )[0].decode()
        self.assertIn("window.print();", html)

    def test_save_invoice_downloads_branded_a4_pdf(self):
        invoice = self._customer_invoice(note="000123")
        invoice.action_post()
        action = self.env.ref("grandora_invoice_report.action_report_grandora_invoice_save")
        self.assertEqual(action.report_type, "qweb-pdf")
        self.assertFalse(action.binding_model_id)
        arch = etree.fromstring(invoice.get_view(view_type="form")["arch"])
        button, = arch.xpath(f"//header/button[@name='{action.id}']")
        self.assertEqual(button.get("string"), "Save Invoice")
        self.assertEqual(button.get("invisible"), "state != 'posted' or move_type != 'out_invoice'")
        if self.env["ir.actions.report"].get_wkhtmltopdf_state() != "ok":
            self.skipTest("wkhtmltopdf is required to verify the downloaded PDF")
        report = self.env["ir.actions.report"].with_context(force_report_rendering=True)
        content, output_type = report._render_qweb_pdf(action.report_name, invoice.ids)
        self.assertEqual(output_type, "pdf")
        pdf = PdfFileReader(BytesIO(content))
        self.assertEqual(pdf.numPages, 1)
        page = pdf.getPage(0)
        self.assertAlmostEqual(float(page.mediaBox.getWidth()), 595, delta=2)
        self.assertAlmostEqual(float(page.mediaBox.getHeight()), 842, delta=2)
        images = page["/Resources"]["/XObject"].getObject().values()
        self.assertGreaterEqual(sum(image.getObject().get("/Subtype") == "/Image" for image in images), 2)

    def test_customer_invoice_delivery_note_field_and_layouts(self):
        invoice = self._customer_invoice(note="DN-2026-001", reference="CUSTOMER-PO-1")
        invoice.delivery_time = "09:00 AM - 12:00 PM"
        self.assertEqual(invoice.delivery_note_no, "DN-2026-001")
        self.assertEqual(invoice.delivery_time, "09:00 AM - 12:00 PM")
        self.assertFalse(self.env["account.move"]._fields["delivery_note_no"].copy)
        self.assertTrue(self.env["sale.order"]._fields["delivery_time"].copy)
        self.assertFalse(invoice.copy().delivery_note_no)

        arch = etree.fromstring(self.env["account.move"].get_view(view_type="form")["arch"])
        note_field, = arch.xpath("//field[@name='delivery_note_no']")
        time_field, = arch.xpath("//field[@name='delivery_time']")
        self.assertEqual(note_field.get("invisible"), "move_type != 'out_invoice'")
        self.assertEqual(note_field.get("readonly"), "state != 'draft'")
        self.assertEqual(time_field.get("invisible"), "move_type not in ('out_refund', 'out_receipt')")

        for report_name in (
            "grandora_invoice_report.report_invoice_inkjet_print",
            "grandora_invoice_report.report_invoice_browser_print",
        ):
            html = self.env["ir.actions.report"]._render_qweb_html(
                report_name, invoice.ids
            )[0].decode()
            self.assertIn("DELIVERY NOTE NO.", html)
            self.assertIn("DN-2026-001", html)
            self.assertNotIn("P.O. NUMBER", html)
            self.assertNotIn("CUSTOMER-PO-1", html)
        self.assertEqual(invoice.ref, "CUSTOMER-PO-1")

        preview = (
            Path(__file__).resolve().parents[1]
            / "report"
            / "grandora_sales_invoice_inkjet_preview.html"
        ).read_text()
        self.assertIn("DELIVERY NOTE NO. : DN-87421", preview)
        self.assertNotIn("P.O. NUMBER", preview)
