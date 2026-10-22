/** @odoo-module **/

import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, onMounted, onPatched, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

const PERIODS = [
    { key: "today", label: _t("Today") },
    { key: "week", label: _t("This Week") },
    { key: "month", label: _t("This Month") },
    { key: "year", label: _t("This Year") },
];

export class GrandoraBusinessDashboard extends Component {
    static template = "grandora_business_dashboard.BusinessOverview";
    static props = { ...standardActionServiceProps };

    setup() {
        this.actionService = useService("action");
        this.salesCanvasRef = useRef("salesCanvas");
        this.alertsCanvasRef = useRef("alertsCanvas");
        this.salesChart = null;
        this.alertsChart = null;
        this.state = useState({
            data: null,
            error: null,
            isLoading: true,
            periodKey: "month",
            status: _t("Loading Business Overview"),
        });
        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            await this.refresh();
        });
        onMounted(() => this.renderCharts());
        onPatched(() => this.renderCharts());
        onWillUnmount(() => this.destroyCharts());
    }

    get periods() {
        return PERIODS;
    }

    get data() {
        return this.state.data;
    }

    get sales() {
        return this.data?.sales || {};
    }

    get inventory() {
        return this.data?.inventory || {};
    }

    get canOpenInvoices() {
        return Boolean(this.data?.drill_down_access?.invoices);
    }

    get canOpenInventory() {
        return Boolean(this.data?.drill_down_access?.inventory);
    }

    async setPeriod(periodKey) {
        if (periodKey === this.state.periodKey || this.state.isLoading) {
            return;
        }
        this.state.periodKey = periodKey;
        await this.refresh();
    }

    async refresh() {
        this.state.isLoading = true;
        this.state.error = null;
        this.state.status = _t("Loading dashboard data");
        try {
            this.state.data = await rpc("/grandora_business_dashboard/data", {
                period_key: this.state.periodKey,
            });
            this.state.status = _t("Showing %(period)s sales and current inventory health", {
                period: this.data.period.label,
            });
        } catch {
            this.state.error = _t("Dashboard data could not be loaded.");
            this.state.status = this.state.error;
        } finally {
            this.state.isLoading = false;
        }
    }

    formatMoney(value) {
        const currency = this.data?.company?.currency_name;
        if (!currency) {
            return this.formatNumber(value);
        }
        return new Intl.NumberFormat(undefined, {
            style: "currency",
            currency,
            maximumFractionDigits: 2,
        }).format(value || 0);
    }

    formatNumber(value) {
        return new Intl.NumberFormat().format(value || 0);
    }

    formatTrendDate(dateString) {
        const [year, month, day] = dateString.split("-").map(Number);
        const date = new Date(year, month - 1, day);
        const options = this.data.period.key === "year" ? { month: "short" } : { month: "short", day: "numeric" };
        return new Intl.DateTimeFormat(undefined, options).format(date);
    }

    get salesTrendSummary() {
        const trend = this.sales.trend || [];
        if (!this.sales.invoice_count) {
            return _t("No posted customer invoices in this period.");
        }
        return _t("Invoice sales trend for %(period)s, with %(count)s reporting points.", {
            period: this.data.period.label,
            count: trend.length,
        });
    }

    get inventoryAlertSummary() {
        return _t("%(lowStock)s low-stock items, %(expiring)s batches expiring within 30 days, and %(expired)s expired batches.", {
            lowStock: this.inventory.low_stock_count || 0,
            expiring: this.inventory.expiring_count || 0,
            expired: this.inventory.expired_count || 0,
        });
    }

    destroyCharts() {
        for (const chart of [this.salesChart, this.alertsChart]) {
            if (chart) {
                chart.destroy();
            }
        }
        this.salesChart = null;
        this.alertsChart = null;
    }

    renderCharts() {
        if (!this.data || !this.salesCanvasRef.el || !this.alertsCanvasRef.el) {
            return;
        }
        this.destroyCharts();

        const trend = this.sales.trend || [];
        this.salesChart = new Chart(this.salesCanvasRef.el, {
            type: "line",
            data: {
                labels: trend.map((point) => this.formatTrendDate(point.date)),
                datasets: [{
                    label: _t("Invoice sales"),
                    data: trend.map((point) => point.value),
                    borderColor: "#714b67",
                    backgroundColor: "rgba(113, 75, 103, 0.12)",
                    fill: true,
                    tension: 0.25,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true } },
                onClick: (_event, elements) => {
                    const point = elements[0];
                    if (point && this.canOpenInvoices) {
                        this.openSales(trend[point.index]);
                    }
                },
            },
        });

        this.alertsChart = new Chart(this.alertsCanvasRef.el, {
            type: "bar",
            data: {
                labels: [_t("Low-stock items"), _t("Expiring batches"), _t("Expired batches")],
                datasets: [{
                    label: _t("Current alerts"),
                    data: [
                        this.inventory.low_stock_count || 0,
                        this.inventory.expiring_count || 0,
                        this.inventory.expired_count || 0,
                    ],
                    backgroundColor: ["#b45309", "#d97706", "#b91c1c"],
                    borderRadius: 6,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
                onClick: (_event, elements) => {
                    const alert = elements[0];
                    const alerts = ["low_stock", "expiring", "expired"];
                    if (alert && this.canOpenInventory) {
                        this.openInventory(alerts[alert.index]);
                    }
                },
            },
        });
    }

    _monthEnd(dateString) {
        const [year, month] = dateString.split("-").map(Number);
        return new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
    }

    openSales(point = null) {
        if (!this.canOpenInvoices) {
            return;
        }
        const dateStart = point?.date || this.data.period.date_start;
        const dateEnd = point
            ? this.data.period.key === "year"
                ? this._monthEnd(point.date)
                : point.date
            : this.data.period.date_end;
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: _t("Posted Customer Invoices"),
            res_model: "account.move",
            views: [[false, "list"], [false, "form"], [false, "pivot"], [false, "graph"]],
            view_mode: "list,form,pivot,graph",
            domain: [
                ["company_id", "=", this.data.company.id],
                ["state", "=", "posted"],
                ["move_type", "=", "out_invoice"],
                ["invoice_date", ">=", dateStart],
                ["invoice_date", "<=", dateEnd],
            ],
        });
    }

    openInventory(alert = "on_hand") {
        if (!this.canOpenInventory) {
            return;
        }
        const domain = [
            ["company_id", "=", this.data.company.id],
            ["quantity", ">", 0],
        ];
        if (alert === "low_stock") {
            domain.push(["is_low_stock", "=", true]);
        } else if (alert === "expiring") {
            domain.push(["expiry_date", ">=", this.inventory.as_of]);
            domain.push(["expiry_date", "<=", this.inventory.expiry_limit]);
        } else if (alert === "expired") {
            domain.push(["expiry_date", "<", this.inventory.as_of]);
        }
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: _t("On-hand Batch Cost"),
            res_model: "grandora.onhand.batch.dashboard",
            views: [[false, "list"], [false, "pivot"], [false, "form"]],
            view_mode: "list,pivot,form",
            domain,
        });
    }
}

registry.category("actions").add("grandora_business_dashboard.business_overview", GrandoraBusinessDashboard);
