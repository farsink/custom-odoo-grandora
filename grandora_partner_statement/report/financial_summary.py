from odoo import _, fields, models


class FinancialSummaryXlsx(models.AbstractModel):
    _name = "report.grandora_partner_statement.financial_summary"
    _inherit = "report.report_xlsx.abstract"
    _description = "Contact Financial Summary"

    def _get_objs_for_report(self, docids, data):
        return self.env["res.partner"].browse(docids or (data or {}).get("partner_ids", []))

    def get_workbook_options(self):
        return {**super().get_workbook_options(), "strings_to_formulas": False, "strings_to_urls": False}

    def generate_xlsx_report(self, workbook, data, partners):
        kind = (data or {}).get("kind")
        rows = partners._financial_summary_rows(kind)
        customer = kind == "customer"
        title = _("Customer Statement") if customer else _("Vendor Statement")
        currency = self.env.company.currency_id
        sheet = workbook.add_worksheet(title)
        bold = workbook.add_format({"bold": True})
        money = workbook.add_format({"num_format": self._report_xlsx_currency_format(currency)})
        sheet.set_column(0, 0, 35)
        sheet.set_column(1, 3, 23)
        sheet.merge_range(
            0, 0, 0, 3,
            "%s — %s — %s — %s" % (
                title, self.env.company.name, currency.name, fields.Date.context_today(self)
            ), bold,
        )
        headers = [
            _("Contact"),
            _("Net invoiced") if customer else _("Net billed"),
            _("Payments received") if customer else _("Payments made"),
            _("Balance owed to us") if customer else _("Balance we owe"),
        ]
        sheet.write_row(1, 0, headers, bold)
        for row_index, (name, invoiced, paid, balance) in enumerate(rows, start=2):
            sheet.write_string(row_index, 0, name or "")
            for column, amount in enumerate((invoiced, paid, balance), start=1):
                sheet.write_number(row_index, column, amount, money)
        sheet.freeze_panes(2, 1)
        sheet.merge_range(
            len(rows) + 3, 0, len(rows) + 3, 3,
            _("Payments are posted registered payments, net of refunds. Balances also include credits, advances, write-offs and other ledger entries."),
            workbook.add_format({"text_wrap": True}),
        )
