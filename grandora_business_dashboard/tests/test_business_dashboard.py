from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestGrandoraBusinessDashboard(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dashboard = cls.env["grandora.business.dashboard"]

    def test_administrator_home_is_business_overview(self):
        self.assertEqual(
            self.env.ref("base.user_admin").action_id.id,
            self.env.ref("grandora_business_dashboard.action_grandora_business_dashboard").id,
        )

    def _create_posted_invoice(self, invoice_date, move_type="out_invoice"):
        return self._create_invoice_one_line(
            move_type=move_type,
            invoice_date=invoice_date,
            price_unit=100.0,
            post=True,
        )

    def test_period_bounds_are_inclusive_and_reject_unknown_keys(self):
        month = self.dashboard._period_bounds("month")
        week = self.dashboard._period_bounds("week")

        self.assertEqual(month["date_start"].day, 1)
        self.assertEqual(week["date_start"].weekday(), 0)
        self.assertEqual(week["date_end"] - week["date_start"], timedelta(days=6))
        with self.assertRaises(ValidationError):
            self.dashboard._period_bounds("last_quarter")

    def test_sales_kpis_include_only_posted_customer_invoices(self):
        today = fields.Date.context_today(self.dashboard)
        before = self.dashboard.get_dashboard_data("today")["sales"]
        invoice = self._create_posted_invoice(today)
        after_invoice = self.dashboard.get_dashboard_data("today")["sales"]
        self.assertEqual(after_invoice["invoice_count"], before["invoice_count"] + 1)
        self.assertAlmostEqual(
            after_invoice["sales_total"],
            before["sales_total"] + invoice.amount_total_signed,
        )

        self._create_posted_invoice(today, move_type="out_refund")
        after_refund = self.dashboard.get_dashboard_data("today")["sales"]
        self.assertEqual(after_refund["invoice_count"], after_invoice["invoice_count"])
        self.assertAlmostEqual(after_refund["sales_total"], after_invoice["sales_total"])

    def test_sales_trend_has_complete_period_buckets(self):
        today = fields.Date.context_today(self.dashboard)
        today_data = self.dashboard.get_dashboard_data("today")
        month_data = self.dashboard.get_dashboard_data("month")
        year_data = self.dashboard.get_dashboard_data("year")

        self.assertEqual(today_data["sales"]["trend"][0]["date"], fields.Date.to_string(today))
        self.assertEqual(len(month_data["sales"]["trend"]), int(month_data["period"]["date_end"][-2:]))
        self.assertEqual(len(year_data["sales"]["trend"]), 12)

    def test_inventory_snapshot_uses_current_batch_dashboard_data(self):
        data = self.dashboard.get_dashboard_data("month")

        self.assertIn("inventory_value", data["inventory"])
        self.assertIn("low_stock_count", data["inventory"])
        self.assertIn("expiring_count", data["inventory"])
        self.assertEqual(
            data["inventory"]["expiry_limit"],
            fields.Date.to_string(fields.Date.context_today(self.dashboard) + timedelta(days=30)),
        )

    def test_internal_user_service_response_is_aggregate_only(self):
        data = self.dashboard.get_dashboard_data("month")

        self.assertEqual(data["company"]["id"], self.env.company.id)
        self.assertEqual(set(data["sales"]), {"sales_total", "invoice_count", "average_invoice_value", "trend"})
        self.assertNotIn("invoice_ids", data["sales"])
        self.assertNotIn("batch_ids", data["inventory"])

    def test_dashboard_uses_the_active_company_only(self):
        other_company = self.env["res.company"].create(
            {
                "name": "Dashboard Other Company",
                "currency_id": self.env.company.currency_id.id,
            }
        )
        other_data = self.dashboard.with_company(other_company).get_dashboard_data("month")

        self.assertEqual(other_data["company"]["id"], other_company.id)
        self.assertEqual(other_data["company"]["currency_id"], other_company.currency_id.id)

    def test_portal_user_is_rejected(self):
        portal_user = self.env["res.users"].create(
            {
                "name": "Dashboard Portal",
                "login": "dashboard-portal@example.com",
                "email": "dashboard-portal@example.com",
                "groups_id": [(6, 0, [self.env.ref("base.group_portal").id])],
            }
        )

        with self.assertRaises(AccessError):
            self.dashboard.with_user(portal_user).get_dashboard_data("month")
