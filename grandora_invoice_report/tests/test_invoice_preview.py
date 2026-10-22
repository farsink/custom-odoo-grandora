from odoo.tests.common import TransactionCase


class TestInvoicePreview(TransactionCase):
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
