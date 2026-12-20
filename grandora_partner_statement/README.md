# grandora_partner_statement

Grandora contact-statement workflow and ledger-style output for the vendored `partner_statement` addon.

## Purpose

- Opens a date-selection wizard from the Activity Statement and Outstanding Statement buttons on a contact.
- Uses a current-month activity period and today's outstanding “as at” date by default.
- Presents statements as Date, Invoice no., Description, Debit, Credit, and Balance.
- Customer Activity Statement browser and PDF show `Delivery Note No. : <value>` in Description when set. It replaces a duplicate invoice number or is appended to meaningful text; payments, balances, outstanding, Excel, and vendor reports are unchanged.
- Uses the existing branded browser-print template for the wizard’s View action.
- Names saved PDFs and browser Save-as-PDF files `<Customer> - <Activity|Outstanding> Statement - <YYYY-MM-DD>`.

## Partial payments, write-offs, and advances (audited)

- Partial payment: the invoice row keeps its full debit while the payment row
  carries the credit, so the running Balance settles on the residual; the
  outstanding statement shows the invoice with the residual open amount.
- Write-off: Odoo books the difference inside the payment entry, so it is
  absorbed into the payment row and the invoice closes fully.
- Unapplied advance: appears as a credit row (negative running balance) and as
  an open credit line on the outstanding statement.
- Payment description: uses the payment Memo when provided. Without a memo,
  it uses `Payment Received – <Journal Name>` (or `Payment Sent – <Journal Name>`
  for outbound payments).

## Models

| Model | Type | File |
|---|---|---|
| `res.partner` | Inherit | `models/res_partner.py` |
| `account.move` | Inherit (Print actions only) | `models/account_move.py` |
| `grandora.vendor.statement.wizard` | New transient | `models/vendor_statement_wizard.py` |
| `report.grandora_partner_statement.vendor_statement` | New abstract report adapter | `report/vendor_statement.py` |
| `report.grandora_partner_statement.financial_summary` | New abstract XLSX report; no fields | `report/financial_summary.py` |
| `statement.common` | Inherit | `report/report_statement_common.py` |
| `report.p_s.report_activity_statement_xlsx` | Inherit | `report/statement_xlsx.py` |
| `report.p_s.report_outstanding_statement_xlsx` | Inherit | `report/statement_xlsx.py` |

## Vendor Bills statements

Vendor Bills → Print → **Vendor Outstanding Statement** / **Vendor Activity Statement** opens a date wizard. **View PDF** opens Odoo's built-in PDF.js preview page; PDF and Excel exports are also available. The statement covers the full payable account for the selected bills' vendors, not just the selected bills. Multiple vendors are supported within one company; currencies remain separate. Draft/cancelled entries are excluded by the existing statement engine, while partial payments, supplier credits and unapplied advances are retained. Customer reports and their existing Contacts buttons are unchanged; no new Contacts or purchase-order shortcut is added.

The wizard and report recheck accounting access, selected bill access, allowed company, and record rules on every payable entry/bill included through the report date. Because the upstream report engine uses SQL, an elevated ID-only lookup discovers the complete ledger scope before checking those records in the requester's environment; it does not render privileged data. An explicit owner-only rule protects saved report wizards. The PDF report derives its data from the user's transient wizard, not caller-supplied report options. No permanent statement attachment is created.

## Minimal financial summaries from Contacts

Contacts List and Kanban cog menus provide **Export Customer Statement** and **Export Vendor Statement**. On the dedicated Customers/Vendors pages only the corresponding entry appears; the general Contacts page offers both. Each report exports every matching contact of that type across all pages, ordered by name, without a date dialog or selection step.

Each Excel file has exactly four columns: **Contact**, **Net invoiced / Net billed**, **Payments received / Payments made**, and **Balance owed to us / Balance we owe**. The title identifies the active company, company currency, and generation date. It is a current snapshot of posted records, not a historical as-of report. Zero-balance contacts are retained. Customer/vendor balances are never netted against each other. A dual-role contact can appear in each separate report.

- One row per exact `res.partner` record. Child contacts do not inherit/repeat a company's ledger balance. Odoo may book an individual contact's accounting entries to its commercial parent; those entries appear only on the parent's row.
- **Net invoiced/billed** uses the existing company-currency balances of posted receivable/payable invoice lines, including credit notes. Draft/cancelled invoices and unbilled orders are excluded.
- **Payments received/made** uses Odoo's native `account.payment.amount_company_currency_signed` for posted registered payments, including unapplied advances and net of refunds. It is not calculated as invoiced minus residual; write-offs are not cash. Bank-statement-only entries without an `account.payment` affect the balance, not this registered-payment total.
- **Balance** uses native receivable/payable `account.move.line.amount_residual` in the active company's currency. It includes credits, advances, opening balances, bank reconciliations, and other posted ledger entries. A negative balance is a credit/advance, not another contact's debt.
- No new stored or computed financial fields are added. Existing accounting models are queried with grouped ORM aggregates. Other allowed companies are excluded even if selected in the company switcher.
- Both Accounting invoice access and Export access are required, checked again at render time. Partner, ledger, invoice and payment record rules are enforced. As in the vendor statement wizard, elevated ID-only discovery is followed by normal-user access checks; a hidden entry blocks the report rather than silently returning incomplete totals. No privileged values are exported.
- OCA's existing XLSX report/download infrastructure is reused. String cells are literal text, with automatic formulas and hyperlinks disabled. No new HTTP endpoint or permanent attachment is created.

## Fields added

| Model | Field | Type | Computed/stored | Consumers |
|---|---|---|---|---|
| `grandora.vendor.statement.wizard` (new transient model) | `bill_ids` | Many2many → `account.move` | Stored transient, required, read-only in UI | Determines accessible vendors and the single report company; revalidated at export/render |
| `grandora.vendor.statement.wizard` | `statement_type` | Selection: activity/outstanding | Stored transient, required | Selects the existing payable statement engine |
| `grandora.vendor.statement.wizard` | `date_start` | Date | Stored transient, defaults to month start | Activity period start |
| `grandora.vendor.statement.wizard` | `date_end` | Date | Stored transient, required, defaults to today | Activity period end / Outstanding as-of date |

## Cross-addon links

- Depends on `partner_statement` and extends its contact actions, report data, QWeb templates, and XLSX report models.
- Depends explicitly on `grandora_invoice_report` for `account.move.delivery_note_no`; reads it from the existing statement lines under the caller’s access rules.
- Depends explicitly on `grandora_partner_type` and consumes its existing `res.partner.is_customer` / `is_vendor` flags to filter the financial summaries. It does not add a parallel partner classification. The full contact-directory export remains owned by that source addon.
- Uses existing `report_xlsx`, `web`, and Accounting models for the financial summaries; no duplicated stored balances.
- Does not alter the vendored addon.
- `grandora_purchase_simple` depends on this addon for a consistent vendor-account reporting release. Its unpaid-bill action also exposes these Print entries; it does not add a purchase-order statement shortcut.

## Financial summary verification

`tests/test_financial_summary.py` checks separate customer/vendor totals, credits, partial payments, unapplied advances/refunds, write-offs versus actual payments, draft exclusion, exact-contact scope, company/currency isolation, permissions/record rules, and real four-column XLSX rendering with formula-like contact names. An HTTP test downloads both report types through the native `/report/download` flow. `static/tests/financial_export.test.js` covers the rendered cog actions in List and Kanban, role/default filters, accounting/export access, and a delayed RPC completing after the dropdown is destroyed (the download must outlive the menu).

Run on the isolated test database:

```bash
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf -d odoo18_test_grandora_partner_type --test-tags /grandora_partner_statement --http-port=8070 --db-filter='^odoo18_test_grandora_partner_type$' --stop-after-init
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf -d odoo18_test_grandora_partner_type --test-tags '/web:WebSuite.test_unit_desktop[@grandora_partner_statement]' --http-port=8070 --db-filter='^odoo18_test_grandora_partner_type$' --stop-after-init
```

## Downstream dependents

- `grandora_purchase_simple` (unpaid vendor bills screen).
