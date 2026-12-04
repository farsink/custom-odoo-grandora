import { Component } from "@odoo/owl";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { exprToBoolean } from "@web/core/utils/strings";
import { STATIC_ACTIONS_GROUP_NUMBER } from "@web/search/action_menus/action_menus";

class FinancialExport extends Component {
    static template = "grandora_partner_statement.FinancialExport";
    static components = { DropdownItem };
    static props = {};

    get label() {
        return this.constructor.kind === "customer"
            ? _t("Export Customer Statement") : _t("Export Vendor Statement");
    }

    async exportStatement() {
        const { domain, context } = this.env.searchModel;
        // The dropdown unmounts before the RPC returns; the download must outlive it.
        const { orm, action: actionService } = this.env.services;
        const action = await orm.call("res.partner", "action_export_financial_summary", [
            domain, this.constructor.kind,
        ], { context });
        return actionService.doAction(action);
    }
}

class CustomerFinancialExport extends FinancialExport {
    static kind = "customer";
}

class VendorFinancialExport extends FinancialExport {
    static kind = "vendor";
}

for (const Component of [CustomerFinancialExport, VendorFinancialExport]) {
    registry.category("cogMenu").add(`grandora-financial-${Component.kind}`, {
        Component,
        groupNumber: STATIC_ACTIONS_GROUP_NUMBER,
        isDisplayed: async (env) => {
            if (
                !["list", "kanban"].includes(env.config.viewType) ||
                env.searchModel.resModel !== "res.partner" ||
                !exprToBoolean(env.config.viewArch.getAttribute("export_xlsx"), true)
            ) {
                return false;
            }
            const context = env.searchModel.context;
            const opposite = Component.kind === "customer" ? "vendor" : "customer";
            if (context[`default_is_${opposite}`] === true && context[`default_is_${Component.kind}`] === false) {
                return false;
            }
            return (await user.hasGroup("base.group_allow_export")) &&
                (await user.hasGroup("account.group_account_invoice"));
        },
    }, { sequence: 20 });
}
