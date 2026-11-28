from odoo import models


class VendorStatementReport(models.AbstractModel):
    _name = "report.grandora_partner_statement.vendor_statement"
    _description = "Vendor Statement PDF"

    def _get_report_values(self, docids, data=None):
        wizard = self.env["grandora.vendor.statement.wizard"].browse(docids).exists()
        wizard.ensure_one()
        statement_data = wizard._statement_data()
        values = self.env[
            "report.partner_statement.%s_statement" % wizard.statement_type
        ]._get_report_values(statement_data["partner_ids"], statement_data)
        values["vendor_statement_type"] = wizard.statement_type
        return values
