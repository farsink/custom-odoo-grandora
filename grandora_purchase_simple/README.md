# Grandora Simple Purchase

A focused Odoo 18 purchase-order workflow for ordinary warehouse staff. It simplifies the purchase-order form without replacing Odoo stock operations.

## Scope

- Keeps vendor, vendor reference, expected arrival, order lines, quantities, UoM, prices, and totals prominent.
- Replaces the standard PO receipt-navigation action with **Receive Products** for safe, full, one-step warehouse receipts.
- Labels the confirmed PO state **Confirmed** and keeps it confirmed after receipt; the technical **Locked** state is not shown in the simplified status bar.
- Leaves Odoo's normal receipt, lot, stock valuation, and audit records in place, with receipt and bill smart buttons available for troubleshooting.
- Cancels draft or unreceived orders normally. For received orders, cancellation first creates and validates standard stock returns with the original lots, cancels pending receipts, and then cancels the PO. Posted vendor bills still block cancellation.

## Models

| Model | Type | Fields added |
|---|---|---|
| `purchase.order` | Inherit | Overrides the existing `state` selection label for `purchase` to display **Confirmed**. Adds workflow methods. |

## Workflow methods

| Method | Purpose |
|---|---|
| `action_grandora_receive_products` | Receives a full, single, one-step incoming receipt using Grandora's existing lot automation and standard Odoo validation. |
| `action_grandora_cancel_purchase` | Cancels draft/unreceived POs normally; returns received quantities with their original lots before cancelling received POs. Posted vendor bills block the action. |

## Scope boundaries

The one-click receipt action intentionally rejects serial-tracked products, multi-step warehouses, multiple active receipts, and manually split lot batches. Use the Receipt smart button for those cases. Automatic cancellation is blocked when returned stock is no longer available or a return is already in progress, preventing negative stock or duplicate returns.

## Cross-addon links

- Depends on `grandora_inventory_product_features` and reuses its `stock.picking` lot/batch automation. It does not add or duplicate stock, lot, or receipt-batch fields.
- Indirectly uses the vendored `product_lot_sequence` module through `grandora_inventory_product_features`; that vendored addon is not modified.

## Downstream dependents

None.

## Verification

```bash
./odoo/venv/bin/python -m py_compile custom-addons/grandora_purchase_simple/models/purchase_order.py
./odoo/venv/bin/python -c "import lxml.etree as ET; ET.parse('custom-addons/grandora_purchase_simple/views/purchase_order_views.xml')"
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf -d odoo18_dev -i grandora_purchase_simple --stop-after-init
```
