import { download } from "@web/core/network/download";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";
import { exprToBoolean } from "@web/core/utils/strings";
import { ExportAll, exportAllItem } from "@web/views/list/export_all/export_all";
import { ListController } from "@web/views/list/list_controller";

/**
 * Columns exported by Contacts ▸ Export All.
 *
 * The export is sent in native import-compatible mode so that:
 * - the first column is the contact's external ID;
 * - tags stay in one cell instead of expanding the sheet into extra rows;
 * - bank accounts keep the native one-to-many row layout;
 * - the resulting file can be imported back without duplicating records.
 *
 * Technical field paths are used as headers by the native export controller.
 */
export const CONTACT_EXPORT_FIELDS = [
    { name: "name", label: "Name", type: "char" },
    { name: "is_company", label: "Is a Company", type: "boolean" },
    { name: "company_name", label: "Company Name", type: "char" },
    { name: "parent_id/display_name", label: "Related Company", type: "char" },
    { name: "parent_id/id", label: "Related Company/External ID", type: "char" },
    { name: "ref", label: "Reference", type: "char" },
    { name: "partner_type", label: "Type", type: "char" },
    { name: "is_customer", label: "Is a Customer", type: "boolean" },
    { name: "is_vendor", label: "Is a Vendor", type: "boolean" },
    { name: "function", label: "Job Position", type: "char" },
    { name: "title/display_name", label: "Title", type: "char" },
    { name: "title/id", label: "Title/External ID", type: "char" },
    { name: "phone", label: "Phone", type: "char" },
    { name: "mobile", label: "Mobile", type: "char" },
    { name: "email", label: "Email", type: "char" },
    { name: "website", label: "Website Link", type: "char" },
    { name: "street", label: "Street", type: "char" },
    { name: "street2", label: "Street2", type: "char" },
    { name: "city", label: "City", type: "char" },
    { name: "state_id/display_name", label: "State", type: "char" },
    { name: "state_id/id", label: "State/External ID", type: "char" },
    { name: "zip", label: "Zip", type: "char" },
    { name: "country_id/display_name", label: "Country", type: "char" },
    { name: "country_id/id", label: "Country/External ID", type: "char" },
    { name: "vat", label: "Tax ID", type: "char" },
    { name: "category_id/display_name", label: "Tags", type: "char" },
    { name: "category_id/id", label: "Tags/External ID", type: "char" },
    { name: "lang", label: "Language", type: "selection" },
    { name: "comment", label: "Notes", type: "html" },
    { name: "bank_ids/id", label: "Banks/External ID", type: "char" },
    { name: "bank_ids/bank_id/display_name", label: "Banks/Bank", type: "char" },
    { name: "bank_ids/bank_id/id", label: "Banks/Bank/External ID", type: "char" },
    { name: "bank_ids/acc_number", label: "Banks/Account Number", type: "char" },
];

class ContactKanbanExport extends ExportAll {
    async onDirectExportData() {
        const { domain, context } = this.env.searchModel;
        return download({
            url: "/web/export/xlsx",
            data: {
                data: JSON.stringify({
                    model: "res.partner",
                    fields: [{ name: "id", label: "External ID", type: "char" }, ...CONTACT_EXPORT_FIELDS],
                    ids: false,
                    domain,
                    context,
                    groupby: [],
                    import_compat: true,
                }),
            },
        });
    }
}

registry.category("cogMenu").add("grandora-contact-kanban-export", {
    ...exportAllItem,
    Component: ContactKanbanExport,
    isDisplayed: async (env) =>
        env.config.viewType === "kanban" &&
        env.searchModel.resModel === "res.partner" &&
        exprToBoolean(env.config.viewArch.getAttribute("export_xlsx"), true) &&
        (await user.hasGroup("base.group_allow_export")),
}, { sequence: 10 });

patch(ListController.prototype, {
    async onDirectExportData() {
        if (this.model.root.resModel !== "res.partner") {
            return super.onDirectExportData();
        }
        return this.downloadExport(CONTACT_EXPORT_FIELDS, true, "xlsx");
    },
});
