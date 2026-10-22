# Grandora Business Dashboard

## Purpose
Executive business overview in Odoo’s existing **Dashboards** application. The dashboard provides selectable Today, This Week, This Month, and This Year sales periods alongside a clearly labelled current inventory-health snapshot.

## Models
| Model | Type | File |
|---|---|---|
| `grandora.business.dashboard` | Abstract service | `models/business_dashboard.py` |

## Fields added
None. This addon does not add persistent or inherited Odoo fields.

## Dashboard metrics
- **Sales total**, **invoice count**, and **average invoice value**: posted customer invoices (`out_invoice`) in the selected `invoice_date` period. Credit notes are excluded.
- **Inventory value**, **low-stock items**, and **batches expiring in 30 days**: current active-company values from `grandora.onhand.batch.dashboard`.

All internal users can view these aggregate KPIs, including inventory value. The endpoint returns no line-level records; normal Odoo access controls still govern drill-downs.

## Cross-addon links
- Depends on `grandora_onhand_batch_dashboard` and reuses its active-company batch valuation, low-stock, expiry, product, lot, and quantity semantics.
- Depends on Odoo `spreadsheet_dashboard` only to make Business Overview the default action of the existing Dashboards app. The native Dashboards submenu remains available.

## Downstream dependents
None.
