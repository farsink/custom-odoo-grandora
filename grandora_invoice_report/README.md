# grandora_invoice_report

Grandora commercial invoice layout (browser-print) and sales invoice metadata.

## Models
| Model | Type | File |
|---|---|---|
| `sale.order` | Inherit | `models/sale_order.py` |
| `account.move` | Inherit | `models/account_move.py` |

## Fields added
| Model | Field | Type | Notes |
|---|---|---|---|
| `sale.order` | `division_name` | Char, default `RESTAURANT` | Copied to invoice via `_prepare_invoice` |
| `sale.order` | `delivery_time` | Char | Unchanged; copied to invoice via `_prepare_invoice` |
| `account.move` | `division_name` | Stored Char | Printed on Grandora layout |
| `account.move` | `delivery_time` | Stored Char | Legacy value retained; no longer shown on the invoice form |
| `account.move` | `delivery_note_no` | Optional stored Char, `copy=False` | Shown in place of Delivery Time for draft `out_invoice` only; printed in place of P.O. NUMBER on both layouts; consumed by `grandora_partner_statement` Customer Activity Statement |
| `account.move` | `sale_order_number` | Stored Char | Source SO reference |
| `account.move` | `grandora_remarks` | Stored Text | Free-text remarks block on the report |

## Reports
- `report/grandora_sales_invoice.xml` — A4 browser-print layout and the inkjet QWeb template; both label the delivery note number in place of P.O. NUMBER without moving coordinates, while Odoo's `ref` field is unchanged.
- `report/invoice_report.xml` — report definitions and paper formats.
- `report/grandora_sales_invoice_inkjet_preview.html` — standalone US Letter (8.5 × 11 in) mock-data overlay used to calibrate the production template. It prints field labels and values, but no logos, borders, or other form artwork. Its position variables—including each line column's X position—match the final report; it shows the Delivery Note No. label in place of P.O. NUMBER.
- **Default customer invoice Print** — opens the US Letter (8.5 × 11 in) inkjet form in a new browser tab, then opens the native browser print dialog after the report loads. Users can print or save as PDF without an Odoo preview; the page’s Print button remains available as a fallback. It prints invoice/delivery field labels and values, up to 19 invoice lines, totals, remarks, and delivery date at the calibrated positions (delivered-by prints blank for handwritten signature); the physical form supplies all borders, artwork, and footer labels.
- **Save Invoice** on a posted customer invoice downloads `Invoice - <invoice number>.pdf` directly. The A4 PDF renders live invoice data in the branded `docs/Company/report-template.html` design, including the artwork and Delivery Note No. It uses the same QWeb invoice document as `report_invoice_browser_print`; PDF-specific CSS accommodates Odoo’s wkhtmltopdf renderer. The branded PDF gives all four invoice details cells a 156 px minimum height and extends the ruled items area down to the bottom page margin even on short invoices. The larger total is right-aligned with the Amount column.

## Depends on
`account`, `sale_management`, `stock`. No Grandora module dependencies.

## Downstream dependents
- `grandora_sale_simple` (customer invoice layout and direct print action).
- `grandora_partner_statement` (Customer Activity Statement browser and PDF read `account.move.delivery_note_no` via the statement line IDs).
