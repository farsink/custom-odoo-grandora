import { expect, test } from "@odoo/hoot";
import { ListController } from "@web/views/list/list_controller";

import { CONTACT_EXPORT_FIELDS } from "@grandora_partner_type/contact_export";

function exportAll(controller) {
    return ListController.prototype.onDirectExportData.call(controller);
}

test.tags("grandora_partner_type_export");
test("Contacts Export All uses the full import-compatible field set", async () => {
    const calls = [];
    const controller = {
        model: { root: { resModel: "res.partner" } },
        downloadExport: (...args) => calls.push(args),
    };

    await exportAll(controller);

    expect(calls).toHaveLength(1);
    const [fields, importCompat, format] = calls[0];
    expect(fields).toBe(CONTACT_EXPORT_FIELDS);
    expect(importCompat).toBe(true);
    expect(format).toBe("xlsx");
    expect(fields.map((field) => field.name)).toEqual([
        "name",
        "is_company",
        "company_name",
        "parent_id/display_name",
        "parent_id/id",
        "ref",
        "partner_type",
        "is_customer",
        "is_vendor",
        "function",
        "title/display_name",
        "title/id",
        "phone",
        "mobile",
        "email",
        "website",
        "street",
        "street2",
        "city",
        "state_id/display_name",
        "state_id/id",
        "zip",
        "country_id/display_name",
        "country_id/id",
        "vat",
        "category_id/display_name",
        "category_id/id",
        "lang",
        "comment",
        "bank_ids/id",
        "bank_ids/bank_id/display_name",
        "bank_ids/bank_id/id",
        "bank_ids/acc_number",
    ]);
});

test.tags("grandora_partner_type_export");
test("Export All for other models keeps the native field list", async () => {
    const calls = [];
    const defaultExportList = [{ name: "name", label: "Name", type: "char" }];
    const controller = {
        model: { root: { resModel: "partner" } },
        defaultExportList,
        downloadExport: (...args) => calls.push(args),
    };

    await exportAll(controller);

    expect(calls).toHaveLength(1);
    expect(calls[0][0]).toBe(defaultExportList);
    expect(calls[0][1]).toBe(false);
    expect(calls[0][2]).toBe("xlsx");
});
