# Grandora Partner Type

Adds explicit customer and vendor flags to Contacts in Odoo 18 Community. A partner can be both.

## Features

- Customer and vendor checkboxes in the **Sales & Purchase** tab.
- Labeled native Customer and Vendor toggles in the partner form header.
- Optional Customer and Vendor columns in the Contacts list, plus search filters.
- Contacts ▸ Customers and Contacts ▸ Vendors menus, each with a matching domain and defaults for new contacts.
- One-way synchronization to Odoo's native partner ranks, so ticking a flag includes the partner in Odoo's standard Sales/Purchase customer or vendor flows.
- Contacts ▸ Export All (List and Kanban cog menus) exports a complete contact directory with customer/vendor/type data, addresses, communication details, tags, notes, and bank accounts. The same file can be imported back with Odoo's native import to update existing contacts and bank accounts.

## Fields

| Model | Field | Type | Stored | Consumers |
|---|---|---|---|---|
| `res.partner` | `is_customer` | Boolean | Yes | Partner form/list/search and Contacts ▸ Customers; syncs `customer_rank` to at least 1 when ticked; exported by Contacts ▸ Export All. |
| `res.partner` | `is_vendor` | Boolean | Yes | Partner form/list/search and Contacts ▸ Vendors; syncs `supplier_rank` to at least 1 when ticked; exported by Contacts ▸ Export All. |
| `res.partner` | `partner_type` | Char | No — computed, read-only | Contacts ▸ Export All only. Label is **Type**; values are `Customer`, `Vendor`, `Customer & Vendor`, or `Neither`, derived from `is_customer`/`is_vendor`. |

Unticking a flag does not reduce the matching rank: Odoo uses ranks as historical counters and other modules may update them.

## Contacts Export All

The native **cog menu ▸ Export All** action is extended for `res.partner` List views and added to Kanban (card) views. Both use Odoo's native XLSX export engine and permission checks (`base.group_allow_export`) with the same complete contact column set. Other models' menus and exports are unchanged.

- Exports every record matching the current action and search domain, across all pages — not only the current page or selected rows. The native Export All menu is hidden while rows are selected.
- Contacts ▸ Customers exports partners with `is_customer = True`; Contacts ▸ Vendors exports partners with `is_vendor = True`; the all-Contacts list exports every matching contact, including partners with neither flag.
- A dual-role partner appears once. Archived records follow the active/archive filters and context; record and company access rules are applied by the native search and export code.
- Multiple bank accounts use the native one-to-many export layout: the contact row is followed by additional rows containing only the remaining bank fields.
- The export is requested in native import-compatible mode (`import_compat = true`). This keeps tag external IDs in a single cell, adds the contact's external ID as the first column, and exports external IDs for every related record (company, title, state, country, tags, bank accounts, and banks). Duplicate names and commas in tag names cannot reconnect records incorrectly on re-import.
- Related records also have readable `.../display_name` columns. The native writer extension fills readable tag names alongside IDs because native import-compatible many-to-many export normally fills only one representation. Display names are read-only and left unmapped during import.
- Headers are technical field paths for native import. Identity/contact fields use `id`, `name`, `is_company`, `company_name`, `ref`, `partner_type`, `is_customer`, `is_vendor`, `function`, `phone`, `mobile`, `email`, `website`, `street`, `street2`, `city`, `zip`, `vat`, `lang`, `comment`; relations use `parent_id`, `title`, `state_id`, `country_id`, `category_id` each with `/display_name` and `/id`; banks use `bank_ids/id`, `bank_ids/bank_id/display_name`, `bank_ids/bank_id/id`, `bank_ids/acc_number`.
- An inherited native XLSX controller/writer writes all string cells explicitly as text for this import-compatible contact directory (identified by model and Type column). Formula-like values such as `=1+1` and `{=1+1}` cannot execute as formulas, and phone/account/reference text is preserved without adding apostrophes. Other exports retain their native writer.
- Exporting a record that has no external ID makes Odoo create one (native behavior for import-compatible exports). The ID is what makes re-imports update instead of duplicate.

### Re-importing the export

1. Download the file from **Contacts ▸ Export All**.
2. In Contacts, use the native **Import records** action and upload the same `.xlsx`.
3. Keep the headers unchanged. The `id` column maps to **External ID**, and bank columns map to `bank_ids/...`.
4. Leave **Type** (`partner_type`) and all `.../display_name` columns unmapped: they are read-only and the native import field selector does not offer them. The `.../id` columns are authoritative for relationships; the two flags are authoritative for Type. Never remap readable names or Type to other fields.
5. Check the preview, then import. Rows with an existing contact external ID update that contact; rows with an existing bank external ID update that bank account. Additional bank rows with a blank contact ID belong to the contact row above them. Contacts and bank accounts without an external ID are created.
6. Test on a copy first: imported fields overwrite the corresponding values on existing records, including flags, addresses, tags, notes, and bank accounts.

Importing a file exported with an older Odoo version, or after renaming the columns, can cause new records to be created instead of updates.

## Cross-addon links

- Depends on Odoo's `contacts`, `sale_management`, `purchase`, and `web` modules.
- Does not depend on another custom addon. `grandora_partner_statement` explicitly depends on this addon and consumes `is_customer` / `is_vendor` for its separate minimal financial summaries; no classification fields are duplicated.
- The Contacts Export All integration lives in `static/src/contact_export.js`; it only affects `res.partner` List/Kanban views and leaves other models on the native export path. `controllers/export.py` inherits the existing `/web/export/xlsx` route and writer, preserving authentication, domain, permission, and native export behavior without a new endpoint.

## Downstream dependents

- `grandora_partner_statement`: filters its customer/vendor financial summary exports using the existing flags.

## Verification

```bash
./odoo/venv/bin/python -m py_compile custom-addons/grandora_partner_type/models/res_partner.py
./odoo/venv/bin/python -m py_compile custom-addons/grandora_partner_type/tests/test_partner_type.py
./odoo/venv/bin/python -m py_compile custom-addons/grandora_partner_type/tests/test_partner_export.py
./odoo/venv/bin/python -c "import lxml.etree as ET; ET.parse('custom-addons/grandora_partner_type/views/res_partner_views.xml')"
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf -d odoo18_dev -u grandora_partner_type --stop-after-init
```

Run the addon tests on an isolated test database (never with `--test-enable` on the live development database):

```bash
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf -d odoo18_test_grandora_partner_type --test-tags /grandora_partner_type --http-port=8070 --db-filter='^odoo18_test_grandora_partner_type$' --stop-after-init
```

The Python tests cover flags/Type, category/search/archive filters, export permission, record rules, company isolation, other-model XLSX fallback, literal formula-like strings, and a native import round trip with duplicate parent/bank names, comma-containing tags, multiple bank accounts, Unicode, and leading zeroes.

Run the Hoot tests through Odoo's native web suite:

```bash
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf -d odoo18_test_grandora_partner_type --test-tags '/web:WebSuite.test_unit_desktop[@grandora_partner_type/contact_export]' --http-port=8070 --db-filter='^odoo18_test_grandora_partner_type$' --stop-after-init
```

The focused List Hoot tests check the complete column set and non-partner fallback. The `contact_kanban_export` Hoot suite mounts actual Kanban views, moves to a later page, clicks the cog menu, and checks full-field export requests for all contacts/customers/vendors, company/archive context, export permissions, disabled exports, and non-partner isolation. Run all addon JS tests with `--test-tags '/web:WebSuite.test_unit_desktop[@grandora_partner_type]'`. The HTTP test verifies unrestricted domain export across five records; native List Export All remains hidden while rows are selected.
