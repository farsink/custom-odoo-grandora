from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request


class GrandoraBusinessDashboardController(http.Controller):
    @http.route(
        "/grandora_business_dashboard/data",
        type="json",
        auth="user",
        methods=["POST"],
        readonly=True,
    )
    def get_dashboard_data(self, period_key="month"):
        if not request.env.user._is_internal():
            raise AccessError("Business Overview is available to internal users only.")
        return request.env["grandora.business.dashboard"].get_dashboard_data(period_key)
