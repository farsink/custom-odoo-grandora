import { expect, test } from "@odoo/hoot";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    pagerNext,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { download } from "@web/core/network/download";
import { defineMailModels, mailModels } from "@mail/../tests/mail_test_helpers";
import { CONTACT_EXPORT_FIELDS } from "@grandora_partner_type/contact_export";

class Contact extends models.Model {
    _name = "res.partner";

    name = fields.Char();
    is_customer = fields.Boolean();
    is_vendor = fields.Boolean();

    _records = [
        ...mailModels.ResPartner._records,
        { id: 101, name: "Customer", is_customer: true, is_vendor: false },
        { id: 102, name: "Vendor", is_customer: false, is_vendor: true },
        { id: 103, name: "Both A", is_customer: true, is_vendor: true },
        { id: 104, name: "Both B", is_customer: true, is_vendor: true },
        { id: 105, name: "Both C", is_customer: true, is_vendor: true },
    ];
}

class OtherContact extends models.Model {
    _name = "other.contact";
    name = fields.Char();
}

defineMailModels();
defineModels([Contact, OtherContact]);

async function mountCards({ domain = [], resModel = "res.partner", exportEnabled = true } = {}) {
    const view = await mountView({
        resModel,
        type: "kanban",
        noBreadcrumbs: true,
        config: { actionType: "ir.actions.act_window" },
        arch: `<kanban export_xlsx="${exportEnabled}"><templates><t t-name="card"><field name="name"/></t></templates></kanban>`,
        domain,
        context: { allowed_company_ids: [1], active_test: false },
        limit: 2,
    });
    return view;
}

for (const [category, domain] of [
    ["all contacts", []],
    ["customers", [["is_customer", "=", true]]],
    ["vendors", [["is_vendor", "=", true]]],
]) {
    test.tags("grandora_partner_type_export");
    test(`Kanban cog exports ${category} across pages with the full contact fields`, async () => {
        onRpc("has_group", ({ args }) => args[1] === "base.group_allow_export");
        patchWithCleanup(download, {
            _download: async ({ url, data }) => {
                expect(url).toBe("/web/export/xlsx");
                const params = JSON.parse(data.data);
                expect(params.model).toBe("res.partner");
                expect(params.ids).toBe(false);
                expect(params.domain).toEqual(domain);
                expect(params.import_compat).toBe(true);
                expect(params.context.allowed_company_ids).toEqual([1]);
                expect(params.context.active_test).toBe(false);
                expect(params.fields.map((field) => field.name)).toEqual([
                    "id",
                    ...CONTACT_EXPORT_FIELDS.map((field) => field.name),
                ]);
                expect.step("exported");
            },
        });
        await mountCards({ domain });
        expect("article.o_kanban_record").toHaveCount(2);
        await pagerNext();
        await contains(".o_cp_action_menus button").click();
        expect(".o_export_all_menu").toHaveCount(1);
        await contains(".o_export_all_menu").click();
        expect.verifySteps(["exported"]);
    });
}

test.tags("grandora_partner_type_export");
test("Kanban Export All is hidden without export permission", async () => {
    onRpc("has_group", () => false);
    await mountCards();
    expect(".o_cp_action_menus").toHaveCount(0);
});

test.tags("grandora_partner_type_export");
test("Kanban Export All is not added to other models", async () => {
    onRpc("has_group", () => true);
    await mountCards({ resModel: "other.contact" });
    expect(".o_cp_action_menus").toHaveCount(0);
});

test.tags("grandora_partner_type_export");
test("Kanban respects export_xlsx disabled on the view", async () => {
    onRpc("has_group", () => true);
    await mountCards({ exportEnabled: false });
    expect(".o_cp_action_menus").toHaveCount(0);
});
