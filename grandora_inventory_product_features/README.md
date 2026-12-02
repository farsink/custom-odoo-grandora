# grandora_inventory_product_features

Core inventory customization module. **Other Grandora modules depend on this one** — changes here have downstream impact (see AGENTS.md → Dependency Map).

## Purpose
Product references (auto SKU), brand/item-group classification, base/landing cost model, receipt batch entry with automatic internal lot generation, and lot-tracking defaults.

## Models
| Model | Type | File |
|---|---|---|
| `product.brand` | New | `models/product_brand.py` |
| `product.item.group` | New | `models/product_item_group.py` |
| `grandora.receipt.batch.line` | New | `models/receipt_batch_line.py` |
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

## Depends on
`stock`, `purchase_stock`, `sale`, `stock_account`, `product_expiry`, `product_lot_sequence` (vendored OCA). The explicit `sale` and `stock_account` dependencies supply the invoicing and lot-valuation fields moved by the shared form.

## Downstream dependents
- `grandora_onhand_batch_dashboard` (reads brand, item group, total_cost in its SQL view)
- `sale_lot_margin` (reads `landing_cost_actual`, `total_cost`)

## Verification
- `tests/test_product_forms.py` checks both merged forms, classification/cost entry, lot defaults, automatic template references/lot sequences, hidden tax controls, and service form defaults/Inventory-tab visibility.
- Known pre-existing limitations (not changed in this layout release): variant-form creation can leave the reference blank, and template service creation/type switching can retain goods/lot defaults. Service persistence needs a separate business-logic fix; this release checks service form rendering, not that pre-existing save behavior.
- This layout-only release adds no fields and changes no shared schema or cost/lot business logic; downstream dashboards and margin computations continue to consume the same fields.

⚠️ Changing any field above requires `-u` on all three modules and doc updates in their READMEs.
