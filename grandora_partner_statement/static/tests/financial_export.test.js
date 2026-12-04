import { expect, test } from "@odoo/hoot";
import { Deferred, animationFrame } from "@odoo/hoot-mock";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import {
    contains,
    mockService,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";
import "@grandora_partner_type/contact_export";
import "@grandora_partner_statement/financial_export";

defineMailModels();

async function mountContacts(type, context = {}, resModel = "res.partner") {
    return mountView({
        type,
        resModel,
        noBreadcrumbs: true,
        arch: type === "list"
            ? '<list><field name="name"/></list>'
            : '<kanban><templates><t t-name="card"><field name="name"/></t></templates></kanban>',
        domain: [["id", ">", 0]],
        context: { allowed_company_ids: [1], ...context },
    });
}

for (const type of ["list", "kanban"]) {
    for (const kind of ["customer", "vendor"]) {
        test(`Financial ${kind} export works from the ${type} cog with current filters`, async () => {
            onRpc("has_group", () => true);
            const label = kind === "customer" ? "Export Customer Statement" : "Export Vendor Statement";
            const reportAction = {
                type: "ir.actions.report", report_type: "xlsx",
                report_name: "grandora_partner_statement.financial_summary",
            };
            const responseReady = new Deferred();
            onRpc("action_export_financial_summary", async ({ model, args, kwargs }) => {
                expect(model).toBe("res.partner");
                expect(args).toEqual([[["id", ">", 0]], kind]);
                expect(kwargs.context.allowed_company_ids).toEqual([1]);
                expect.step("requested");
                await responseReady;
                return reportAction;
            });
            mockService("action", {
                doAction(action) {
                    expect(action).toEqual(reportAction);
                    expect.step("downloaded");
                },
            });
            await mountContacts(type, {
                default_is_customer: kind === "customer",
                default_is_vendor: kind === "vendor",
            });
            await contains(".o_cp_action_menus button").click();
            expect(".o_contact_financial_export").toHaveCount(1);
            expect(".o_contact_financial_export").toHaveText(label);
            await contains(".o_contact_financial_export").click();
            expect(".o_contact_financial_export").toHaveCount(0);
            responseReady.resolve();
            await animationFrame();
            expect.verifySteps(["requested", "downloaded"]);
        });
    }
}

test("General Contacts offers separate customer and vendor summaries", async () => {
    onRpc("has_group", () => true);
    await mountContacts("kanban");
    await contains(".o_cp_action_menus button").click();
    expect(".o_contact_financial_export").toHaveCount(2);
});

test("Financial menus require accounting access", async () => {
    onRpc("has_group", ({ args }) => args[1] === "base.group_allow_export");
    await mountContacts("kanban");
    await contains(".o_cp_action_menus button").click();
    expect(".o_contact_financial_export").toHaveCount(0);
    expect(".o_export_all_menu").toHaveCount(1);
});

test("Financial menus require export access", async () => {
    onRpc("has_group", ({ args }) => args[1] === "account.group_account_invoice");
    await mountContacts("kanban");
    expect(".o_cp_action_menus").toHaveCount(0);
});

test("Other models do not gain financial export menus", async () => {
    onRpc("has_group", () => true);
    await mountContacts("kanban", {}, "res.users");
    expect(".o_cp_action_menus").toHaveCount(0);
});
