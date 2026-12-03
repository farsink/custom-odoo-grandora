import json

from odoo import http
from odoo.addons.web.controllers.export import ExcelExport, ExportXlsxWriter
from odoo.http import request


class ContactExportXlsxWriter(ExportXlsxWriter):
    def write(self, row, column, cell_value, style=None):
        if isinstance(cell_value, str):
            return self.worksheet.write_string(row, column, cell_value, style)
        return super().write(row, column, cell_value, style)


class ContactExcelExport(ExcelExport):
    @http.route()
    def web_export_xlsx(self, data):
        return super().web_export_xlsx(data)

    def from_data(self, fields, columns_headers, rows):
        params = json.loads(request.params["data"])
        if (
            params.get("model") != "res.partner"
            or not params.get("import_compat")
            or "partner_type" not in columns_headers
        ):
            return super().from_data(fields, columns_headers, rows)

        if "category_id/id" in columns_headers and "category_id/display_name" in columns_headers:
            id_column = columns_headers.index("category_id/id")
            name_column = columns_headers.index("category_id/display_name")
            # Native import-compatible m2m export fills IDs or names, never both.
            tag_ids = {
                xid: request.env.ref(xid).id
                for row in rows
                for xid in (row[id_column] or "").split(",")
                if xid
            }
            tag_names = {
                tag.id: tag.display_name
                for tag in request.env["res.partner.category"].browse(list(tag_ids.values()))
            }
            for row in rows:
                row[name_column] = ", ".join(
                    tag_names[tag_ids[xid]]
                    for xid in (row[id_column] or "").split(",")
                    if xid
                )

        with ContactExportXlsxWriter(fields, columns_headers, len(rows)) as writer:
            for row_index, row in enumerate(rows, start=1):
                for column, value in enumerate(row):
                    writer.write_cell(row_index, column, value)
        return writer.value
