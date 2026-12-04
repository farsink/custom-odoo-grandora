from odoo import _, api, models
from odoo.exceptions import AccessError, UserError
from odoo.osv import expression


class ResPartner(models.Model):
    _inherit = "res.partner"

    def _financial_summary_config(self, kind):
        if kind not in ("customer", "vendor"):
            raise UserError(_("Choose a customer or vendor statement."))
        if not (
            self.env.user.has_group("account.group_account_invoice")
            and self.env.user.has_group("base.group_allow_export")
        ):
            raise AccessError(_("Accounting and export access are required."))
        self.check_access("read")
        return {
            "customer": ("is_customer", "asset_receivable", ("out_invoice", "out_refund"), "customer", 1),
            "vendor": ("is_vendor", "liability_payable", ("in_invoice", "in_refund"), "supplier", -1),
        }[kind]

    @api.model
    def action_export_financial_summary(self, domain, kind):
        flag = self._financial_summary_config(kind)[0]
        if not isinstance(domain, list):
            raise UserError(_("The contact filter must be a domain."))
        partners = self.search(expression.AND([domain, [(flag, "=", True)]]), order="name, id")
        if not partners:
            raise UserError(_("No matching contacts to export."))
        return self.env.ref("grandora_partner_statement.financial_summary_xlsx").report_action(
            partners, data={"kind": kind, "partner_ids": partners.ids}, config=False
        )

    def _financial_summary_rows(self, kind):
        flag, account_type, invoice_types, payment_role, sign = self._financial_summary_config(kind)
        if not self or any(not partner[flag] for partner in self):
            raise UserError(_("Select contacts of the matching customer/vendor type."))
        domain = [
            ("partner_id", "in", self.ids),
            ("company_id", "=", self.env.company.id),
            ("parent_state", "=", "posted"),
            ("account_id.account_type", "=", account_type),
        ]
        Line = self.env["account.move.line"]
        # Discover IDs only, then reject incomplete ledgers under the user's rules.
        lines = Line.sudo().search(domain).with_env(self.env)
        lines.check_access("read")
        lines.move_id.check_access("read")
        balances = dict(Line._read_group(domain, ["partner_id"], ["amount_residual:sum"]))
        invoiced = dict(Line._read_group(
            domain + [("move_id.move_type", "in", invoice_types)],
            ["partner_id"], ["balance:sum"],
        ))
        Payment = self.env["account.payment"]
        payment_domain = [
            ("partner_id", "in", self.ids),
            ("company_id", "=", self.env.company.id),
            ("partner_type", "=", payment_role),
            ("state", "in", ("in_process", "paid")),
            ("move_id.state", "=", "posted"),
        ]
        payments = Payment.sudo().search(payment_domain).with_env(self.env)
        payments.check_access("read")
        payments.move_id.check_access("read")
        payments.move_id.line_ids.check_access("read")
        paid = dict(Payment._read_group(
            payment_domain, ["partner_id"], ["amount_company_currency_signed:sum"]
        ))
        return [
            (partner.name, sign * invoiced.get(partner, 0.0),
             sign * paid.get(partner, 0.0), sign * balances.get(partner, 0.0))
            for partner in self.sorted("name")
        ]

    def _open_statement_wizard(self, title, model, view_xmlid):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": title,
            "res_model": model,
            "view_mode": "form",
            "views": [(self.env.ref(view_xmlid).id, "form")],
            "target": "new",
            "context": {
                "active_model": "res.partner",
                "active_id": self.id,
                "active_ids": self.ids,
            },
        }

    def action_preview_activity_statement(self):
        return self._open_statement_wizard(
            _("Activity Statement"),
            "activity.statement.wizard",
            "grandora_partner_statement.activity_statement_wizard_view",
        )

    def action_preview_outstanding_statement(self):
        return self._open_statement_wizard(
            _("Outstanding Statement"),
            "outstanding.statement.wizard",
            "grandora_partner_statement.outstanding_statement_wizard_view",
        )
