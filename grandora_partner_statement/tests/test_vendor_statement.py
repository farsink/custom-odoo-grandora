from urllib.parse import unquote

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestVendorStatement(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vendor = cls.env["res.partner"].create({"name": "Vendor Statement Test"})

    def _bill(self, amount=100, move_type="in_invoice", date=False, partner=False, currency=False):
        form = Form(self.env["account.move"].with_context(default_move_type=move_type))
        form.partner_id = partner or self.vendor
        if currency:
            form.currency_id = currency
        form.invoice_date = date or fields.Date.context_today(self.env.user)
        with form.invoice_line_ids.new() as line:
            line.name = "Vendor statement test"
            line.price_unit = amount
        bill = form.save()
        bill.action_post()
        return bill

    def _wizard(self, bills, kind="outstanding", **dates):
        action = bills.action_grandora_vendor_statement(kind)
        wizard = self.env[action["res_model"]].browse(action["res_id"])
        if dates:
            wizard.write(dates)
        return wizard

    def _values(self, wizard):
        return self.env["report.grandora_partner_statement.vendor_statement"]._get_report_values(wizard.ids)

    def test_partial_payment_advance_and_vendor_credit(self):
        bill = self._bill(100)
        pay = Form(self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=bill.ids
        ))
        pay.amount = 30
        pay.save().action_create_payments()
        self._bill(10, move_type="in_refund")
        advance = Form(self.env["account.payment"].with_context(
            default_partner_id=self.vendor.id, default_partner_type="supplier",
            default_payment_type="outbound",
        ))
        advance.amount = 20
        advance.save().action_post()
        for kind in ("activity", "outstanding"):
            wizard = self._wizard(bill, kind)
            values = self._values(wizard)
            self.assertEqual(values["account_type"], "liability_payable")
            currency = values["data"][self.vendor.id]["currencies"][bill.currency_id.id]
            self.assertEqual(currency["amount_due"], -40)
            self.assertTrue(any(line["debit"] for line in currency["lines"]))
            html, _ = self.env.ref("grandora_partner_statement.vendor_statement_pdf")._render_qweb_html(
                "grandora_partner_statement.vendor_statement", wizard.ids
            )
            self.assertIn("Amount to Pay", html.decode())
            self.assertIn("Vendor %s Statement" % kind.title(), html.decode())

    def test_full_vendor_account_not_selected_bills_and_pdf_preview(self):
        bill = self._bill(100)
        self._bill(50)
        wizard = self._wizard(bill)
        values = self._values(wizard)
        currency = values["data"][self.vendor.id]["currencies"][bill.currency_id.id]
        self.assertEqual(currency["amount_due"], -150)
        preview = wizard.action_view_pdf()
        self.assertIn("/web/static/lib/pdfjs/web/viewer.html?file=", preview["url"])
        self.assertIn("/report/pdf/grandora_partner_statement.vendor_statement/%s" % wizard.id, unquote(preview["url"]))
        self.assertEqual(wizard.action_export_pdf()["report_type"], "qweb-pdf")
        self.assertEqual(wizard.action_export_xlsx()["report_type"], "xlsx")
        tampered = self.env["report.grandora_partner_statement.vendor_statement"]._get_report_values(
            wizard.ids, {"account_type": "asset_receivable", "company_id": -1}
        )
        self.assertEqual(tampered["account_type"], "liability_payable")
        self.assertEqual(tampered["company"], bill.company_id)

    def test_historical_outstanding_and_activity_opening_balance(self):
        bill = self._bill(100, date=fields.Date.from_string("2026-01-15"))
        self._bill(50, date=fields.Date.from_string("2026-02-15"))
        wizard = self._wizard(bill, date_end=fields.Date.from_string("2026-01-31"))
        currency = self._values(wizard)["data"][self.vendor.id]["currencies"][bill.currency_id.id]
        self.assertEqual(currency["amount_due"], -100)
        pay = Form(self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=bill.ids
        ))
        pay.save().action_create_payments()
        historical = self._values(wizard)["data"][self.vendor.id]["currencies"][bill.currency_id.id]
        self.assertEqual(historical["amount_due"], -100)
        wizard.write({"statement_type": "activity", "date_start": "2026-02-01", "date_end": "2026-02-28"})
        currency = self._values(wizard)["data"][self.vendor.id]["currencies"][bill.currency_id.id]
        self.assertEqual(currency["balance_forward"], -100)
        self.assertEqual(currency["lines"][0]["balance"], -150)

    def test_invalid_selection_dates_and_accounting_access(self):
        invoice = self._bill(move_type="out_invoice")
        with self.assertRaises(UserError):
            self._wizard(invoice)
        wizard = self._wizard(self._bill())
        with self.assertRaises(ValidationError), self.cr.savepoint():
            wizard.write({"statement_type": "activity", "date_start": "2026-03-01", "date_end": "2026-02-01"})
        user = self.env["res.users"].create({
            "name": "No Accounting", "login": "vendor_statement_no_accounting",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        with self.assertRaises(AccessError):
            wizard.with_user(user).action_view_pdf()

    def test_multiple_vendors_and_currencies_remain_separate(self):
        bill = self._bill(100)
        other_currency = self.env.ref("base.USD")
        if other_currency == bill.currency_id:
            other_currency = self.env.ref("base.EUR")
        other_currency.active = True
        foreign_bill = self._bill(25, currency=other_currency)
        vendor = self.env["res.partner"].create({"name": "Other Statement Vendor"})
        other_bill = self._bill(50, partner=vendor)
        wizard = self._wizard(bill | foreign_bill | other_bill)
        values = self._values(wizard)
        self.assertEqual(set(values["data"]), {self.vendor.id, vendor.id})
        currencies = values["data"][self.vendor.id]["currencies"]
        self.assertEqual(currencies[bill.currency_id.id]["amount_due"], -100)
        self.assertEqual(currencies[other_currency.id]["amount_due"], -25)

    def test_cross_company_and_other_users_wizards_are_rejected(self):
        bill = self._bill()
        company = self.env["res.company"].create({"name": "Other Statement Company"})
        journal = self.env["account.journal"].create({
            "name": "Other Purchases", "code": "VST", "type": "purchase", "company_id": company.id,
        })
        other_bill = self.env["account.move"].with_company(company).create({
            "move_type": "in_invoice", "journal_id": journal.id, "partner_id": self.vendor.id,
        })
        with self.assertRaises(UserError):
            self._wizard(bill | other_bill)
        with self.assertRaises(UserError):
            self._wizard(other_bill.with_context(allowed_company_ids=bill.company_id.ids))
        wizard = self._wizard(bill)
        user = self.env["res.users"].create({
            "name": "Other Accountant", "login": "vendor_statement_other_accountant",
            "groups_id": [(6, 0, [self.env.ref("account.group_account_invoice").id])],
        })
        with self.assertRaises(AccessError):
            self.env["report.grandora_partner_statement.vendor_statement"].with_user(user)._get_report_values(wizard.ids)

    def test_full_account_statement_respects_bill_record_rules(self):
        selected = self._bill(100)
        restricted = self._bill(50)
        self.env["ir.rule"].create({
            "name": "Restricted vendor bill for statement test",
            "model_id": self.env["ir.model"]._get_id("account.move"),
            "domain_force": "[('id', '!=', %s)]" % restricted.id,
        })
        user = self.env["res.users"].create({
            "name": "Restricted Accountant", "login": "vendor_statement_restricted_accountant",
            "groups_id": [(6, 0, [self.env.ref("account.group_account_invoice").id])],
        })
        with self.assertRaises(AccessError):
            selected.with_user(user).action_grandora_vendor_statement("outstanding")

    def test_print_entries_only_on_vendor_bill_actions(self):
        print_ids = {
            self.env.ref("grandora_partner_statement.vendor_activity_print").id,
            self.env.ref("grandora_partner_statement.vendor_outstanding_print").id,
        }
        for xmlid, expected in (
            ("account.action_move_in_invoice_type", print_ids),
            ("account.action_move_out_invoice_type", set()),
        ):
            action = self.env.ref(xmlid)
            views = self.env["account.move"].get_views([(action.view_id.id, "list")], {
                "toolbar": True, "action_id": action.id,
            })
            ids = {a["id"] for a in views["views"]["list"]["toolbar"].get("print", [])}
            self.assertEqual(ids & print_ids, expected)
