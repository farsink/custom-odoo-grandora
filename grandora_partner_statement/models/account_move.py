from odoo import _, api, models


class AccountMove(models.Model):
    _inherit = "account.move"

    def action_grandora_vendor_statement(self, statement_type):
        wizard = self.env["grandora.vendor.statement.wizard"].create({
            "bill_ids": [(6, 0, self.ids)], "statement_type": statement_type,
        })
        wizard._statement_data()
        return {
            "type": "ir.actions.act_window", "name": _("Vendor Statement"),
            "res_model": wizard._name, "res_id": wizard.id,
            "view_mode": "form", "target": "new",
        }

    @api.model
    def get_views(self, views, options=None):
        result = super().get_views(views, options)
        if (options or {}).get("toolbar"):
            vendor_actions = {
                action.id for xmlid in (
                    "account.action_move_in_invoice_type",
                    "grandora_purchase_simple.action_unpaid_vendor_bills",
                ) if (action := self.env.ref(xmlid, raise_if_not_found=False))
            }
            if options.get("action_id") not in vendor_actions:
                statement_actions = {
                    self.env.ref("grandora_partner_statement.vendor_activity_print").id,
                    self.env.ref("grandora_partner_statement.vendor_outstanding_print").id,
                }
                for view in result["views"].values():
                    toolbar = view.get("toolbar", {})
                    toolbar["print"] = [
                        action for action in toolbar.get("print", [])
                        if action["id"] not in statement_actions
                    ]
        return result
