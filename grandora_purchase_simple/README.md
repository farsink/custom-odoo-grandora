# Grandora Simple Purchase

A focused Odoo 18 purchase-order workflow for ordinary warehouse staff. It simplifies the purchase-order form without replacing Odoo stock operations.

## Scope

- Keeps vendor, vendor reference, expected arrival, order lines, quantities, UoM, prices, and totals prominent.
- Replaces the standard PO receipt-navigation action with **Receive Products** for safe, full, one-step warehouse receipts.
- Labels the confirmed PO state **Confirmed** and keeps it confirmed after receipt; the technical **Locked** state is not shown in the simplified status bar.
- Leaves Odoo's normal receipt, lot, stock valuation, and audit records in place, with receipt and bill smart buttons available for troubleshooting.
- Shows **Create Bill** only when Odoo reports invoiceable quantities; otherwise use **Vendor Bills** to open existing draft or posted bills. Partial billing and receipt-based bill control remain unchanged.
- Cancels draft or unreceived orders normally. For received orders, cancellation first creates and validates standard stock returns with the original lots, cancels pending receipts, and then cancels the PO. Posted vendor bills still block cancellation.

## Models

| Model | Type | Fields added |
|---|---|---|
| `purchase.order` | Inherit | Overrides the existing `state` selection label for `purchase` to display **Confirmed**. Adds workflow methods and the read-only list-status field documented below. |

## Purchase-list reporting

- Accounting-authorized users see a calculated **Status** badge on purchase lists: RFQ, RFQ Sent, To Approve, Confirmed, Bill Draft, Partially Billed, Pending Payment, Partially Paid, In Payment, Paid, or Cancelled. Core purchase states and the existing form/workflow are unchanged.
- Posted bill quantities (net of posted vendor credits, converted to each purchase line's unit) must cover all positive ordered quantities before payment labels apply. Draft/cancelled/reversed bills cannot make an order Paid; multiple bills are considered. Partial billing takes precedence over payment labels. Payment states come from the linked bills, including when one bill covers several orders; no misleading PO-specific balance is calculated.
- Users without Accounting invoice access retain the existing order/billing status columns. The new financial status does not use `sudo` or broaden Accounting access.
- Purchase → Reporting → **Unpaid Vendor Bills** opens posted vendor bills with remaining amounts, grouped by vendor and currency. Amount Due is the existing bill-currency residual; the report does not total unlike currencies or net unmatched advances/credits. Use the existing Overdue filter and open bills for payment details.
- Vendor statement Print actions are available on that bill list through `grandora_partner_statement`. No purchase-order statement shortcut is added. The statement addon separately provides minimal customer/vendor financial summaries from Contacts; these do not change this unpaid-bill workflow.

## Fields added

| Model | Field | Type | Computed/stored | Consumers |
|---|---|---|---|---|
| `purchase.order` | `grandora_list_status` | Selection | Computed, not stored; Accounting invoice group only | Purchase lists; derived from existing order quantities and bill/payment records |

## Workflow methods

| Method | Purpose |
|---|---|
| `action_grandora_receive_products` | Receives a full, single, one-step incoming receipt using Grandora's existing lot automation and standard Odoo validation. |
| `action_grandora_cancel_purchase` | Cancels draft/unreceived POs normally; returns received quantities with their original lots before cancelling received POs. Posted vendor bills block the action. |

## Scope boundaries

The one-click receipt action intentionally rejects serial-tracked products, multi-step warehouses, multiple active receipts, and manually split lot batches. Use the Receipt smart button for those cases. Automatic cancellation is blocked when returned stock is no longer available or a return is already in progress, preventing negative stock or duplicate returns.

## Cross-addon links

- Depends on `grandora_partner_statement` for the vendor-reporting release and the Print statement actions on the unpaid-bill screen. Its minimal Contacts summaries also consume the explicit flags from `grandora_partner_type` (which depends on core Purchase); there is no dependency back to this simplified-purchase addon.
- Depends on `grandora_inventory_product_features` and reuses its `stock.picking` lot/batch automation. It does not add or duplicate stock, lot, or receipt-batch fields.
- Inventory's normal unit-field Save corrects native purchase/receipt/bill UoM labels together without changing quantity, unit price, bill balance or financial-status inputs. New operations use the corrected product unit; mixed-unit or locked-document cases are rejected by the owning inventory addon.
- Indirectly uses the vendored `product_lot_sequence` module through `grandora_inventory_product_features`; that vendored addon is not modified.

## Downstream dependents

None.

## Verification

The Create Bill regression checks the merged form and actual invoice status before receipt, after receipt, with a partially billed order, and with fully billed draft and posted bills.

The bill-unit conversion regression explicitly prices the converted dozen units and checks a positive residual before expecting Pending Payment. Odoo recomputes the default price on unit changes; with a zero-cost test product, an unpriced converted bill is correctly marked Paid instead.

```bash
./odoo/venv/bin/python -m py_compile custom-addons/grandora_purchase_simple/models/purchase_order.py
./odoo/venv/bin/python -c "import lxml.etree as ET; ET.parse('custom-addons/grandora_purchase_simple/views/purchase_order_views.xml')"
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf -d odoo18_dev -i grandora_purchase_simple --stop-after-init
```
