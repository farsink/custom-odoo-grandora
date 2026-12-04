import io
import json
from urllib.parse import urlencode

from openpyxl import load_workbook

from odoo import Command, fields, http
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestFinancialSummary(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contact = cls.env["res.partner"].create(
            {"name": "Summary Contact", "is_customer": True, "is_vendor": True}
        )

    def _invoice(self, amount=100, kind="out_invoice", partner=None, post=True, **values):
        account = self.company_data[
            "default_account_revenue" if kind.startswith("out_") else "default_account_expense"
        ]
        return self._create_invoice(
            move_type=kind,
            partner_id=partner or self.contact,
            invoice_line_ids=[Command.create({
                "name": "Summary test", "quantity": 1, "price_unit": amount,
                "account_id": account.id, "tax_ids": [Command.clear()],
            })],
            post=post,
            **values,
        )

    def _pay(self, invoice, amount, **values):
        wizard = self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=invoice.ids
        ).create({"amount": amount, **values})
        return wizard._create_payments()

    def _advance(self, amount, kind="customer", direction="inbound", post=True):
        payment = self.env["account.payment"].create({
            "partner_id": self.contact.id,
            "partner_type": kind,
            "payment_type": direction,
            "amount": amount,
            "date": fields.Date.today(),
            "journal_id": self.company_data["default_journal_bank"].id,
            "payment_method_line_id": (
                self.inbound_payment_method_line if direction == "inbound"
                else self.outbound_payment_method_line
            ).id,
        })
        if post:
            payment.action_post()
        return payment

    def test_customer_and_vendor_summaries_are_separate(self):
        invoice = self._invoice(100)
        bill = self._invoice(200, kind="in_invoice")
        self._pay(invoice, 30)
        self._pay(bill, 80)
        self._invoice(10, kind="out_refund")
        self._invoice(20, kind="in_refund")
        self._advance(5)
        self._advance(15, kind="supplier", direction="outbound")
        self._invoice(999, post=False)
        self._advance(777, post=False)
        self.assertEqual(
            self.contact._financial_summary_rows("customer"),
            [(self.contact.name, 90.0, 35.0, 55.0)],
        )
        self.assertEqual(
            self.contact._financial_summary_rows("vendor"),
            [(self.contact.name, 180.0, 95.0, 85.0)],
        )

    def test_writeoff_is_not_reported_as_cash_payment(self):
        invoice = self._invoice(100)
        self._pay(
            invoice, 95, payment_difference_handling="reconcile",
            writeoff_account_id=self.company_data["default_account_expense"].id,
        )
        self.assertEqual(invoice.amount_residual, 0)
        self.assertEqual(
            self.contact._financial_summary_rows("customer"),
            [(self.contact.name, 100.0, 95.0, 0.0)],
        )

    def test_advance_refund_and_zero_balance_contact(self):
        self._advance(50)
        self._advance(10, direction="outbound")
        empty = self.env["res.partner"].create({"name": "Zero Summary", "is_customer": True})
        self.assertEqual(
            (self.contact | empty)._financial_summary_rows("customer"),
            [(self.contact.name, 0.0, 40.0, -40.0), (empty.name, 0.0, 0.0, 0.0)],
        )

    def test_contact_records_do_not_repeat_parent_balance(self):
        child = self.env["res.partner"].create({
            "name": "Summary Child", "parent_id": self.contact.id, "is_customer": True,
        })
        self._invoice(100)
        self.assertEqual(
            child._financial_summary_rows("customer"), [(child.name, 0.0, 0.0, 0.0)]
        )

    def test_current_company_only_and_company_currency(self):
        other_currency = self.setup_other_currency("EUR", rounding=0.01)
        invoice = self._invoice(100, currency_id=other_currency.id)
        other_company = self.env["res.company"].create({"name": "Other Summary Company"})
        other_account = self.env["account.account"].create({
            "name": "Other Receivable", "code": "SUMREC", "account_type": "asset_receivable",
            "reconcile": True, "company_ids": [Command.set(other_company.ids)],
        })
        other_offset = self.env["account.account"].create({
            "name": "Other Offset", "code": "SUMOFF", "account_type": "income",
            "company_ids": [Command.set(other_company.ids)],
        })
        journal = self.env["account.journal"].create({
            "name": "Other Summary", "code": "SUM", "type": "general",
            "company_id": other_company.id,
        })
        self.env["account.move"].with_company(other_company).create({
            "journal_id": journal.id,
            "line_ids": [
                Command.create({"partner_id": self.contact.id, "account_id": other_account.id, "debit": 900}),
                Command.create({"account_id": other_offset.id, "credit": 900}),
            ],
        }).action_post()
        rows = self.contact.with_context(
            allowed_company_ids=(self.env.company | other_company).ids
        )._financial_summary_rows("customer")
        self.assertEqual(rows, [(self.contact.name, invoice.amount_total_signed, 0.0, invoice.amount_residual_signed)])

    def test_action_filters_contacts_and_no_extra_details(self):
        vendor = self.env["res.partner"].create({
            "name": "Vendor Only Summary", "is_customer": False, "is_vendor": True,
        })
        domain = [("id", "in", (self.contact | vendor).ids)]
        action = self.env["res.partner"].action_export_financial_summary(domain, "customer")
        self.assertEqual(action["report_type"], "xlsx")
        self.assertEqual(action["data"]["partner_ids"], self.contact.ids)
        self.assertEqual(action["data"]["kind"], "customer")
        with self.assertRaises(UserError):
            self.env["res.partner"].action_export_financial_summary([("id", "=", vendor.id)], "customer")
        with self.assertRaises(UserError):
            self.contact._financial_summary_rows("invalid")
        with self.assertRaises(UserError):
            self.env["res.partner"].action_export_financial_summary("[]", "customer")
        with self.assertRaises(UserError):
            vendor._financial_summary_rows("customer")

    def test_accounting_and_export_permissions_required(self):
        no_accounting = new_test_user(
            self.env, login="summary_no_accounting",
            groups="base.group_user,base.group_allow_export",
        )
        no_export = new_test_user(
            self.env, login="summary_no_export", groups="account.group_account_invoice",
        )
        for user in (no_accounting, no_export):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                self.contact.with_user(user)._financial_summary_rows("customer")

    def test_hidden_entries_do_not_produce_misleading_partial_totals(self):
        hidden = self._invoice(100)
        user = new_test_user(
            self.env, login="summary_restricted",
            groups="account.group_account_invoice,base.group_allow_export",
            company_id=self.env.company.id, company_ids=[Command.set(self.env.company.ids)],
        )
        self.env["ir.rule"].create({
            "name": "Hide summary invoice",
            "model_id": self.env["ir.model"]._get_id("account.move"),
            "domain_force": repr([("id", "!=", hidden.id)]),
        })
        with self.assertRaises(AccessError):
            self.contact.with_user(user)._financial_summary_rows("customer")

    def test_xlsx_has_only_four_columns_and_safe_contact_text(self):
        self.contact.name = "=1+1"
        self._invoice(100)
        report = self.env.ref("grandora_partner_statement.financial_summary_xlsx")
        content, extension = report._render_xlsx(
            report.report_name, self.contact.ids, {"kind": "customer"}
        )
        self.assertEqual(extension, "xlsx")
        sheet = load_workbook(io.BytesIO(content), data_only=False).active
        self.assertEqual(sheet.max_column, 4)
        self.assertEqual([cell.value for cell in sheet[2]], [
            "Contact", "Net invoiced", "Payments received", "Balance owed to us",
        ])
        self.assertEqual(sheet.cell(3, 1).value, "=1+1")
        self.assertEqual(sheet.cell(3, 1).data_type, "s")
        self.assertEqual([sheet.cell(3, col).value for col in range(2, 5)], [100, 0, 100])
        with self.assertRaises(UserError):
            report._render_xlsx(report.report_name, self.contact.ids, {"kind": "invalid"})


@tagged("post_install", "-at_install")
class TestFinancialSummaryDownload(HttpCase):
    def test_native_report_download_for_each_role(self):
        self.authenticate("admin", "admin")
        contact = self.env["res.partner"].create({
            "name": "HTTP Summary Contact", "is_customer": True, "is_vendor": True,
        })
        for kind, header in (("customer", "Net invoiced"), ("vendor", "Net billed")):
            with self.subTest(kind=kind):
                action = self.env["res.partner"].action_export_financial_summary(
                    [("id", "in", contact.ids)], kind
                )
                url = "/report/xlsx/%s?%s" % (
                    action["report_name"], urlencode({
                        "options": json.dumps(action["data"]),
                        "context": json.dumps(action["context"]),
                    }),
                )
                response = self.url_open("/report/download", data={
                    "data": json.dumps([url, "xlsx"]),
                    "context": json.dumps({"allowed_company_ids": self.env.company.ids}),
                    "csrf_token": http.Request.csrf_token(self),
                })
                self.assertEqual(response.status_code, 200)
                self.assertIn("spreadsheetml.sheet", response.headers["Content-Type"])
                self.assertIn(".xlsx", response.headers["Content-Disposition"])
                sheet = load_workbook(io.BytesIO(response.content), data_only=True).active
                self.assertEqual(sheet.max_column, 4)
                self.assertEqual(sheet.cell(2, 2).value, header)
                self.assertEqual(sheet.cell(3, 1).value, contact.name)
