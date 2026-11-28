# grandora_partner_statement

Grandora contact-statement workflow and ledger-style output for the vendored `partner_statement` addon.

## Purpose

- Opens a date-selection wizard from the Activity Statement and Outstanding Statement buttons on a contact.
- Uses a current-month activity period and today's outstanding “as at” date by default.
- Presents statements as Date, Invoice no., Description, Debit, Credit, and Balance.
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
| `statement.common` | Inherit | `report/report_statement_common.py` |
| `report.p_s.report_activity_statement_xlsx` | Inherit | `report/statement_xlsx.py` |
| `report.p_s.report_outstanding_statement_xlsx` | Inherit | `report/statement_xlsx.py` |

## Vendor Bills statements

Vendor Bills → Print → **Vendor Outstanding Statement** / **Vendor Activity Statement** opens a date wizard. **View PDF** opens Odoo's built-in PDF.js preview page; PDF and Excel exports are also available. The statement covers the full payable account for the selected bills' vendors, not just the selected bills. Multiple vendors are supported within one company; currencies remain separate. Draft/cancelled entries are excluded by the existing statement engine, while partial payments, supplier credits and unapplied advances are retained. Customer reports and their existing Contacts buttons are unchanged; no new Contacts or purchase-order shortcut is added.

The wizard and report recheck accounting access, selected bill access, allowed company, and record rules on every payable entry/bill included through the report date. Because the upstream report engine uses SQL, an elevated ID-only lookup discovers the complete ledger scope before checking those records in the requester's environment; it does not render privileged data. An explicit owner-only rule protects saved report wizards. The PDF report derives its data from the user's transient wizard, not caller-supplied report options. No permanent statement attachment is created.

## Fields added

| Model | Field | Type | Computed/stored | Consumers |
|---|---|---|---|---|
| `grandora.vendor.statement.wizard` (new transient model) | `bill_ids` | Many2many → `account.move` | Stored transient, required, read-only in UI | Determines accessible vendors and the single report company; revalidated at export/render |
| `grandora.vendor.statement.wizard` | `statement_type` | Selection: activity/outstanding | Stored transient, required | Selects the existing payable statement engine |
| `grandora.vendor.statement.wizard` | `date_start` | Date | Stored transient, defaults to month start | Activity period start |
| `grandora.vendor.statement.wizard` | `date_end` | Date | Stored transient, required, defaults to today | Activity period end / Outstanding as-of date |

## Cross-addon links

- Depends on `partner_statement` and extends its contact actions, report data, QWeb templates, and XLSX report models.
- Does not alter the vendored addon.
- `grandora_purchase_simple` depends on this addon for a consistent vendor-account reporting release. Its unpaid-bill action also exposes these Print entries; it does not add a purchase-order statement shortcut.

## Downstream dependents

- `grandora_purchase_simple` (unpaid vendor bills screen).
