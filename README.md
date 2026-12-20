# Custom Odoo addons

Custom business modules for the local Odoo 18 Community development setup.

## Custom module state

`__manifest__.py` is the canonical version. This table is a compact index; update its row whenever a custom module changes.

| Addon | Version | Latest functional change |
|---|---|---|
| [`grandora_inventory_product_features`](grandora_inventory_product_features/README.md) | 18.0.1.0.5 | Correct unit labels through the existing dropdown and normal Save; no extra buttons |
| [`sale_lot_margin`](sale_lot_margin/README.md) | 18.0.1.0.0 | Percentage landing-cost entry |
| [`grandora_onhand_batch_dashboard`](grandora_onhand_batch_dashboard/README.md) | 18.0.1.0.0 | Batch dashboard improvements |
| [`grandora_business_dashboard`](grandora_business_dashboard/README.md) | 18.0.1.0.1 | Business Overview as administrator home; manual app launcher retained |
| [`grandora_invoice_report`](grandora_invoice_report/README.md) | 18.0.1.0.9 | Delivery Note No. and full-page branded A4 Save Invoice download |
| [`grandora_partner_statement`](grandora_partner_statement/README.md) | 18.0.1.3.0 | Customer Activity Statement browser/PDF shows invoice Delivery Note No. |
| [`grandora_partner_type`](grandora_partner_type/README.md) | 18.0.1.1.1 | Full contact XLSX export from List and Kanban, with safe text and re-import IDs |
| [`grandora_expense_simple`](grandora_expense_simple/README.md) | 18.0.1.0.1 | Single Save & Submit entry with both Create Report controls hidden; derived posting status, restricted menus and real concurrent-request tests |
| [`grandora_purchase_simple`](grandora_purchase_simple/README.md) | 18.0.1.0.3 | Hide Create Bill when no purchase quantities are invoiceable |
| [`grandora_sale_simple`](grandora_sale_simple/README.md) | 18.0.1.0.1 | Available stock on sales lines; hide New on customer invoice screens |
| [`custom_admin_home`](custom_admin_home/README.md) | 18.0.1.0.0 | Admin home access check |
| [`business_inventory_sales`](business_inventory_sales/README.md) | 18.0.1.0.2 | Skip empty delivery shells when invoicing services |

## Dependency map

```text
grandora_inventory_product_features
  └── grandora_onhand_batch_dashboard
        └── grandora_business_dashboard
partner_statement + grandora_partner_type + grandora_invoice_report
  └── grandora_partner_statement
        └── grandora_purchase_simple
grandora_expense_simple    (independent — hr_expense + purchase + sale + sale_expense)
```

`grandora_business_dashboard` also depends on Odoo `account`, `web`, and `spreadsheet_dashboard` to provide its invoice KPIs, backend client action, and Dashboards-app entry point.

See root `AGENTS.md` → "Custom Addon Reference Docs" for dependency and field-reuse rules.

## Vendored OCA modules

- `partner_statement`
- `report_xlsx`
- `report_xlsx_helper`

See [THIRD_PARTY_ADDONS.md](THIRD_PARTY_ADDONS.md) for upstream provenance and update rules.
