# grandora_inventory_product_features

Core inventory customization module. **Other Grandora modules depend on this one** — changes here have downstream impact (see AGENTS.md → Dependency Map).

## Purpose
Product references (auto SKU), brand/item-group classification, base/landing cost model, receipt batch entry with automatic internal lot generation, lot-tracking defaults, and audited correction of mistaken product measurement labels.

## Models
| Model | Type | File |
|---|---|---|
| `product.brand` | New | `models/product_brand.py` |
| `product.item.group` | New | `models/product_item_group.py` |
| `grandora.receipt.batch.line` | New | `models/receipt_batch_line.py` |
| `grandora.product.uom.correction` | New, persistent correction/audit record | `models/product_uom_correction.py` |
| `product.template` | Inherit | `models/product_template.py` |
| `product.product`, `product.category`, `stock.lot`, `stock.picking`, `stock.quant` | Inherit | respective files |
| `res.config.settings` | Inherit | `models/res_config_settings.py` |

## Fields added by this addon
### On `product.template` (referenced by other addons)
| Field | Type | Notes |
|---|---|---|
| `brand_id` | Many2one → `product.brand` | Used by `grandora_onhand_batch_dashboard` |
| `item_group_id` | Many2one → `product.item.group` | Used by `grandora_onhand_batch_dashboard` |
| `base_cost` | Float, tracked | Base cost before landing cost; synced with `standard_price` |
| `landing_cost` | Float, tracked | Entered as fixed QAR or % of base cost |
| `landing_cost_type` | Selection `fixed`/`percentage` | Required, default `fixed` |
| `landing_cost_actual` | Float, computed+stored | Effective landing cost in company currency. **Consumed by `sale_lot_margin`** |
| `total_cost` | Float, computed+stored | `base_cost + landing_cost_actual`; synced back to Odoo's `standard_price`. **Consumed by `sale_lot_margin` and dashboard SQL** |
| `minimum_shelf_life_days` | Integer | Shelf-life rule used in expiry checks |

### On `grandora.product.uom.correction`
All fields belong to this addon; none is added to the product schema. Consumers are normal product Save, background audit history and technical guarded reversal. No extra correction buttons appear on product forms.

| Fields | Type | Computed/stored | Purpose |
|---|---|---|---|
| `product_tmpl_id` | Many2one → product.template | Stored | Product/template and all its variants being corrected |
| `source_uom_id`, `target_uom_id` | Many2one → uom.uom | Stored | Original and corrected measurement labels |
| `company_id` | Many2one → res.company | Stored | Audit record's allowed-company scope |
| `reason` | Text | Stored | Explanation; normal Save records that the product unit field was corrected |
| `confirmed` | Boolean | Stored | Background acknowledgement of Save's label-correction semantics |
| `state` | Selection: draft/reviewed/applied/reversed | Stored | Server-controlled lifecycle |
| `summary` | Text | Stored | Review impact and current on-hand quantity |
| `review_signature`, `after_signature` | Char | Stored, restricted to stock managers | Before/after fingerprints for stale review and guarded reversal |
| `before_units` | Json | Stored, restricted to stock managers | Original record IDs, unit fields, and values for reversal |
| `applied_by_id`, `reversed_by_id` | Many2one → res.users | Stored | Correction/reversal operators |
| `applied_at`, `reversed_at` | Datetime | Stored | Correction/reversal timestamps |

### On `res.config.settings`
| Field | Type | Notes |
|---|---|---|
| `sale_markup` | Float | Transient settings field; persisted as global system parameter `grandora_inventory_product_features.sale_markup`, default 15%. Consumed by product sale-price calculation. |

### On `grandora.receipt.batch.line`
`picking_id`, `move_id`, `received_qty`, `supplier_lot`, `expiry_date`, `manufacture_date`, `quality_status` (`pass`/`fail`/`pending`), `internal_lot_id` (→ `stock.lot`), `lot_name`.

### On other inherited models
- `stock.picking`: `batch_line_ids` (One2many to receipt batch lines), `show_batch_entry`.
- `stock.lot`: `supplier_lot`, `purchase_order_id`, `receipt_id`, `manufacture_date`, `quality_status`.
- `stock.quant`, `product.product`, `product.category`: minor extensions (`minimum_shelf_life_days` on category).

## Key behaviors
- **Inventory landing page**: the Inventory app opens the storable Product Templates list by default; the standard Overview menu remains available.
- **Product pages and creation popups**: the shared template/variant form exposes Brand and Item Group (optional) and the existing Grandora cost fields in General Information. Invoicing Policy and the product explanation are in Sales. Stock tracking, lot sequences, and lot valuation are in Inventory; their existing defaults, permissions, and conditional visibility are preserved. Customer tax labels/containers (including tax summaries) and vendor tax fields are hidden; tax records, defaults, and calculations are unchanged.
- **Product list defaults**: Base Cost and Grandora Total Cost are shown; duplicate Odoo standard cost and landing-cost columns are hidden.
- **Automatic sales price**: on creation or Base Cost change, set Odoo Sales Price to Base Cost plus the configured markup (15% by default), rounded in the product currency. Manual Sales Price edits persist until Base Cost changes; changing the markup or landing cost does not reprice existing products. Pricelists remain independent.
- **Auto product SKU**: `create()` assigns next reference from sequence code `grandora.product.reference` when `default_code` is empty.
- **Cost sync**: `total_cost` ↔ Odoo `standard_price` kept in sync via `_grandora_sync_standard_price_from_total()`; guard context keys `grandora_skip_total_cost_sync` / `grandora_skip_lot_sequence_sync` must be preserved.
- **Lot tracking defaults**: new storable products default to `tracking = "lot"` and stock-tracked (`is_storable = True`) (configurable via `default_new_storable_products_to_lots` system parameter; an explicit `default_is_storable` context value is still respected).
- **Lot sequences**: builds on OCA `product_lot_sequence`; per-product prefix `BTCH-{ACRONYM}-` with ID disambiguation on acronym clash.
- **Receipt batches**: validating a picking creates `stock.lot` records from batch lines.

## Correct a mistaken product unit

Inventory managers change the **existing Unit of Measure dropdown and Save normally**, on either the product template or variant form. There are no additional product buttons, dialogs or confirmation steps. A unit-field tooltip explains that this corrects mistaken labels rather than converting numbers. The purchase unit and relevant historical unit references are synchronized automatically, and the old/new units are logged in product chatter and protected background audit records. The template's unit is shared, so all variants are included.

Changing the same unit again does not create an audit. Explicit unrelated edits in the same Save retain ordinary Odoo behavior, including existing Grandora cost/markup rules. Both template and variant Saves, including bulk writes, are atomic: any correction error rolls back the whole Save and its audit, not just the unit. If an explicit purchase-unit value accompanies the change, it must equal the new inventory unit; alternate purchase units can be configured separately afterward.

This is a one-for-one label correction, not a converter: e.g. 9.2 incorrectly labelled Units becomes 9.2 kg only when the numbers were already kilograms. The same product ID, SKU, lots, quantities, reservations, receipt/sale/invoice amounts, costs, margins and stock valuation values are retained. Historical units on a different scale/category (for example Dozens), changes to inactive units, rounding that would lose quantities, and stale backend reviews are rejected. Saving an unchanged unit remains a normal no-op, not a correction. Same-category one-for-one aliases such as Units and Pcs are corrected together; reversal restores each record's exact original alias. Normal inventory-unit writes invoke the existing guarded correction backend before reaching Odoo's stock-history restriction. No general core guard is disabled, and no client-supplied bypass context is introduced. Cost/lot synchronization context flags cannot bypass unit checks.

The operation discovers stored UoM links on installed models with a direct product/template relationship (including receipts/deliveries, lot metadata, sales/purchases, invoices, analytics and quotation templates). Non-stored related units follow their corrected source. Product, quant, valuation, supplier, packaging, replenishment/batch and parent-document rows are fingerprinted for safe review/reversal. Brief transaction-wide table locks prevent concurrent stock/document edits; if a table is busy, the action fails immediately with a retry message. Any error rolls the whole correction back.

All affected records must be accessible within the manager's allowed companies. Existing accounting history additionally requires Accounting Administrator access. Secured/hash-protected accounting entries, entries in locked periods, and invoices with archived PDF reports block correction; no lock bypass, silent PDF replacement, or journal reposting occurs. Historical report reprints use corrected units once applied; amounts remain unchanged. Shared `uom.uom` definitions and conversion ratios are never edited.

Audit values and applied history cannot be supplied, edited or deleted through ordinary RPC, even by an inventory manager. The product chatter records the reason and old/new units. The existing technical audit API's guarded reversal restores the saved original references only while the product, linked records, and unit definitions still match the post-correction fingerprint. It is not exposed as an extra product-page button; choosing a unit in the normal dropdown is a new label correction, not an automatic snapshot restore. Later transactions, document edits, reservations, price changes, or archival/locking require review instead of a blind undo. Reversal is also atomic and rechecks accounting/company permissions. Applying a correction is deliberate; addon installation/upgrades never correct existing products automatically.

Numeric stored computes are intentionally not retriggered by this narrowly scoped data migration: all stored unit references are changed together and caches invalidated, preventing standard price/onchange machinery from repricing historical lines. Regression tests compare quantities, prices, journal balances, valuation layers and totals before/after correction and reversal, and exercise a return using the corrected unit.

## Depends on
`stock`, `purchase_stock`, `sale`, `stock_account`, `account`, `product_expiry`, `product_lot_sequence` (vendored OCA). The explicit `sale` and `stock_account` dependencies supply the invoicing and lot-valuation fields moved by the shared form.

## Downstream dependents
- `grandora_onhand_batch_dashboard` (reads brand, item group, total_cost in its SQL view)
- `sale_lot_margin` (reads `landing_cost_actual`, `total_cost`)

## Verification
- `tests/test_product_forms.py` checks both merged forms, classification/cost entry, lot defaults, automatic template references/lot sequences, hidden tax controls, and service form defaults/Inventory-tab visibility.
- Known pre-existing limitations (not changed in this layout release): variant-form creation can leave the reference blank, and template service creation/type switching can retain goods/lot defaults. Service persistence needs a separate business-logic fix; this release checks service form rendering, not that pre-existing save behavior.
- `tests/test_uom_correction.py` covers normal template/variant/form Save, absence of extra buttons, unchanged-unit writes, explicit unrelated edits, bulk/variant failure rollback, context-flag safety and accounting permissions, plus backend correction/reversal with completed lot-tracked receipts and a posted bill, invoice HTML unit labels, monetary/valuation invariants, stale review, later activity, rounding, mixed units, company scope, concurrent activity and audit forgery.
- This correction release adds the documented audit model only; existing product cost fields and dashboard SQL columns are unchanged. Downstream dashboards/margins retain their numeric values and read the corrected native product/document units.

⚠️ Changing any field above requires `-u` on all three modules and doc updates in their READMEs.
