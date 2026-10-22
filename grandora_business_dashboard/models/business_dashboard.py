from datetime import timedelta

from odoo import _, fields, models
from odoo.exceptions import AccessError, ValidationError


_PERIODS = {
    "today": "Today",
    "week": "This Week",
    "month": "This Month",
    "year": "This Year",
}


class GrandoraBusinessDashboard(models.AbstractModel):
    _name = "grandora.business.dashboard"
    _description = "Grandora Business Dashboard Service"

    def _period_bounds(self, period_key):
        """Return the inclusive dates and display label for a supported period."""
        if period_key not in _PERIODS:
            raise ValidationError(_("Unknown dashboard period."))

        today = fields.Date.context_today(self)
        if period_key == "today":
            date_start = date_end = today
        elif period_key == "week":
            date_start = today - timedelta(days=today.weekday())
            date_end = date_start + timedelta(days=6)
        elif period_key == "month":
            date_start = today.replace(day=1)
            next_month = (date_start.replace(day=28) + timedelta(days=4)).replace(day=1)
            date_end = next_month - timedelta(days=1)
        else:
            date_start = today.replace(month=1, day=1)
            date_end = today.replace(month=12, day=31)

        return {
            "key": period_key,
            "label": _(_PERIODS[period_key]),
            "date_start": date_start,
            "date_end": date_end,
        }

    def _sales_domain(self, period):
        return [
            ("company_id", "=", self.env.company.id),
            ("state", "=", "posted"),
            ("move_type", "=", "out_invoice"),
            ("invoice_date", ">=", period["date_start"]),
            ("invoice_date", "<=", period["date_end"]),
        ]

    def _trend_bucket_dates(self, period):
        if period["key"] == "year":
            return [period["date_start"].replace(month=month) for month in range(1, 13)]

        bucket_dates = []
        bucket_date = period["date_start"]
        while bucket_date <= period["date_end"]:
            bucket_dates.append(bucket_date)
            bucket_date += timedelta(days=1)
        return bucket_dates

    def _sales_data(self, period):
        moves = self.env["account.move"].sudo().with_company(self.env.company)
        domain = self._sales_domain(period)
        invoice_count = moves.search_count(domain)
        totals = moves.read_group(domain, ["amount_total_signed:sum"], [])
        sales_total = (totals[0].get("amount_total_signed") or 0.0) if totals else 0.0

        groupby = "invoice_date:month" if period["key"] == "year" else "invoice_date:day"
        grouped = moves.read_group(domain, ["amount_total_signed:sum"], [groupby], lazy=False)
        grouped_values = {
            fields.Date.to_date(group["__range"][groupby]["from"]): group.get("amount_total_signed") or 0.0
            for group in grouped
            if group.get("__range", {}).get(groupby, {}).get("from")
        }
        trend = [
            {
                "date": fields.Date.to_string(bucket_date),
                "value": grouped_values.get(bucket_date, 0.0),
            }
            for bucket_date in self._trend_bucket_dates(period)
        ]
        return {
            "sales_total": sales_total,
            "invoice_count": invoice_count,
            "average_invoice_value": sales_total / invoice_count if invoice_count else 0.0,
            "trend": trend,
        }

    def _distinct_count(self, records, domain, field_name):
        groups = records.read_group(
            domain + [(field_name, "!=", False)],
            [field_name],
            [field_name],
            lazy=False,
        )
        return len(groups)

    def _inventory_data(self):
        dashboard = self.env["grandora.onhand.batch.dashboard"].sudo().with_company(
            self.env.company
        )
        company_domain = [("company_id", "=", self.env.company.id)]
        on_hand_domain = company_domain + [("quantity", ">", 0)]
        today = fields.Date.context_today(self)
        expiry_limit = today + timedelta(days=30)

        totals = dashboard.read_group(on_hand_domain, ["batch_value:sum"], [])
        inventory_value = (totals[0].get("batch_value") or 0.0) if totals else 0.0
        low_stock = self._distinct_count(
            dashboard,
            on_hand_domain + [("is_low_stock", "=", True)],
            "product_id",
        )
        expiring = self._distinct_count(
            dashboard,
            on_hand_domain
            + [
                ("expiry_date", ">=", today),
                ("expiry_date", "<=", expiry_limit),
            ],
            "lot_id",
        )
        expired = self._distinct_count(
            dashboard,
            on_hand_domain + [("expiry_date", "<", today)],
            "lot_id",
        )
        return {
            "inventory_value": inventory_value,
            "low_stock_count": low_stock,
            "expiring_count": expiring,
            "expired_count": expired,
            "as_of": fields.Date.to_string(today),
            "expiry_limit": fields.Date.to_string(expiry_limit),
        }

    def _drill_down_access(self):
        return {
            "invoices": self.env["account.move"].has_access("read"),
            "inventory": self.env["grandora.onhand.batch.dashboard"].has_access("read"),
        }

    def get_dashboard_data(self, period_key="month"):
        """Return aggregate-only data for the current internal user and company."""
        if not self.env.user._is_internal():
            raise AccessError(_("Business Overview is available to internal users only."))

        period = self._period_bounds(period_key)
        return {
            "period": {
                "key": period["key"],
                "label": period["label"],
                "date_start": fields.Date.to_string(period["date_start"]),
                "date_end": fields.Date.to_string(period["date_end"]),
            },
            "company": {
                "id": self.env.company.id,
                "name": self.env.company.display_name,
                "currency_id": self.env.company.currency_id.id,
                "currency_name": self.env.company.currency_id.name,
            },
            "sales": self._sales_data(period),
            "inventory": self._inventory_data(),
            "drill_down_access": self._drill_down_access(),
        }
