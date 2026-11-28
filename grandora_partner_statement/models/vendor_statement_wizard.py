from urllib.parse import quote

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class VendorStatementWizard(models.TransientModel):
    _name = "grandora.vendor.statement.wizard"
    _description = "Vendor Statement"

    bill_ids = fields.Many2many("account.move", required=True)
    statement_type = fields.Selection(
        [("outstanding", "Outstanding"), ("activity", "Activity")],
        required=True, default="outstanding",
    )
    date_start = fields.Date(default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_end = fields.Date(required=True, default=fields.Date.context_today)

    @api.constrains("date_start", "date_end", "statement_type")
    def _check_dates(self):
        for wizard in self:
            if wizard.statement_type == "activity" and (
                not wizard.date_start or wizard.date_start > wizard.date_end
            ):
                raise ValidationError(_("The start date must be on or before the end date."))

    def _statement_data(self):
        self.ensure_one()
        self.check_access("read")
        if not self.env.user.has_group("account.group_account_invoice"):
            raise AccessError(_("Accounting access is required to view vendor statements."))
        bills = self.bill_ids
        bills.check_access("read")
        if not bills or any(bill.move_type not in ("in_invoice", "in_refund") for bill in bills):
            raise UserError(_("Select vendor bills or vendor credit notes to view a vendor statement."))
        companies = bills.company_id
        if len(companies) != 1 or companies not in self.env.companies:
            raise UserError(_("Select vendor bills from one allowed company at a time."))
        self._check_dates()
        partners = bills.commercial_partner_id
        # The statement engine uses SQL; enforce ledger record rules before rendering.
        entries = self.env["account.move.line"].sudo().search([
            ("company_id", "=", companies.id), ("partner_id", "in", partners.ids),
            ("account_id.account_type", "=", "liability_payable"),
            ("parent_state", "=", "posted"), ("date", "<=", self.date_end),
        ]).with_env(self.env)
        entries.check_access("read")
        entries.move_id.check_access("read")
        return {
            "company_id": companies.id,
            "partner_ids": partners.ids,
            "account_type": "liability_payable",
            "date_start": self.date_start if self.statement_type == "activity" else False,
            "date_end": self.date_end,
            "is_activity": self.statement_type == "activity",
            "is_outstanding": self.statement_type == "outstanding",
            "amount_field": "amount" if self.statement_type == "activity" else "open_amount",
            "show_aging_buckets": True,
            "show_only_overdue": False,
            "aging_type": "days",
            "filter_non_due_partners": False,
            "filter_negative_balances": False,
            "excluded_accounts_ids": [],
        }

    def action_view_pdf(self):
        self._statement_data()
        report_url = "/report/pdf/grandora_partner_statement.vendor_statement/%s" % self.id
        return {
            "type": "ir.actions.act_url",
            "url": "/web/static/lib/pdfjs/web/viewer.html?file=" + quote(report_url, safe=""),
            "target": "new",
        }

    def action_export_pdf(self):
        self._statement_data()
        return self.env.ref("grandora_partner_statement.vendor_statement_pdf").report_action(self)

    def action_export_xlsx(self):
        data = self._statement_data()
        report = self.env.ref(
            "partner_statement.action_print_%s_statement_xlsx" % self.statement_type
        )
        return report.report_action(self.env["res.partner"].browse(data["partner_ids"]), data=data)
