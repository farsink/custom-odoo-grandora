from odoo import _, fields, models


class ReportStatementCommon(models.AbstractModel):
    _inherit = "statement.common"

    def _set_payment_descriptions(self, lines_by_partner):
        line_ids = {
            line_id
            for lines in lines_by_partner.values()
            for line in lines
            for line_id in line.get("ids") or [line.get("id")]
            if line_id
        }
        payments = {
            line.id: line.payment_id
            for line in self.env["account.move.line"].browse(line_ids)
            if line.payment_id
        }
        for lines in lines_by_partner.values():
            for line in lines:
                payment = next(
                    (
                        payments[line_id]
                        for line_id in line.get("ids") or [line.get("id")]
                        if line_id in payments
                    ),
                    False,
                )
                if not payment:
                    continue
                line["name"] = "/"
                line["ref"] = (payment.memo or "").strip() or _(
                    "Payment %(direction)s – %(journal)s",
                    direction=(
                        _("Received")
                        if payment.payment_type == "inbound"
                        else _("Sent")
                    ),
                    journal=payment.journal_id.name,
                )
        return lines_by_partner

    def _get_report_values(self, docids, data=None):
        values = super()._get_report_values(docids, data)
        docs = values.get("docs")
        if docs:
            # ponytail: single-partner title; multi-partner falls back to first partner
            kind = "Activity" if "activity" in (self._name or "") else "Outstanding"
            partner_name = (docs[0].name or "statement").replace("/", "-")
            today = fields.Date.context_today(self).isoformat()
            values["title"] = "%s - %s Statement - %s" % (partner_name, kind, today)
        if self._name != "report.partner_statement.activity_statement":
            return values

        for partner_data in values["data"].values():
            for currency_data in partner_data["currencies"].values():
                balance_forward = currency_data["balance_forward"]
                for line in currency_data["lines"]:
                    line["balance"] += balance_forward
        return values


class ActivityStatementPaymentDescription(models.AbstractModel):
    _inherit = "report.partner_statement.activity_statement"

    def _get_account_display_lines(
        self, company_id, partner_ids, date_start, date_end, account_type
    ):
        return self._set_payment_descriptions(
            super()._get_account_display_lines(
                company_id, partner_ids, date_start, date_end, account_type
            )
        )

    def _get_report_values(self, docids, data=None):
        values = super()._get_report_values(docids, data)
        if (
            self._name not in (
                "report.partner_statement.activity_statement",
                "report.partner_statement.activity_statement_browser",
            )
            or values.get("account_type") != "asset_receivable"
            or (data or {}).get("report_type") not in (None, "html", "pdf")
            or self.env.context.get("grandora_skip_delivery_note")
        ):
            return values
        lines = [
            line
            for partner_data in values.get("data", {}).values()
            for currency_data in partner_data.get("currencies", {}).values()
            for line in currency_data.get("lines", [])
        ]
        line_ids = sorted({
            line_id
            for line in lines
            for line_id in (line.get("ids") or [line.get("id")])
            if line_id
        })
        if not line_ids:
            return values
        move_lines = self.env["account.move.line"].browse(line_ids)
        move_by_line = {move_line.id: move_line.move_id for move_line in move_lines}
        moves = {move.id: move for move in move_by_line.values()}
        delivery_notes = {
            move_id: move.delivery_note_no.strip()
            for move_id, move in moves.items()
            if move.move_type == "out_invoice" and move.delivery_note_no
        }
        for line in lines:
            note = next(
                (
                    delivery_notes[move_by_line[line_id].id]
                    for line_id in (line.get("ids") or [line.get("id")])
                    if line_id in move_by_line
                    and move_by_line[line_id].id in delivery_notes
                    and delivery_notes[move_by_line[line_id].id]
                ),
                "",
            )
            if not note:
                continue
            current = line.get("name") if line.get("name") != "/" else line.get("ref")
            current = (current or "").strip()
            note_text = "Delivery Note No. : %s" % note
            if not current or current == (line.get("move_id") or "").strip():
                line["name"] = note_text
            else:
                line["name"] = "%s — %s" % (current, note_text)
        return values


class OutstandingStatementPaymentDescription(models.AbstractModel):
    _inherit = "report.partner_statement.outstanding_statement"

    def _get_account_display_lines(
        self, company_id, partner_ids, date_start, date_end, account_type
    ):
        return self._set_payment_descriptions(
            super()._get_account_display_lines(
                company_id, partner_ids, date_start, date_end, account_type
            )
        )
