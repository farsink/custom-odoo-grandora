# Grandora Simple Sales

A focused Odoo 18 sales workflow for ordinary users. It simplifies quotations, directly creates a regular invoice, and keeps Odoo deliveries, lots, and accounting records underneath.

## Workflow

```text
New Quotation → Confirm Order → Create Invoice → Draft Invoice → Confirm → Print / Save
```

`Create Invoice` reserves and validates all fully available outgoing deliveries before creating one regular draft invoice. This removes the regular-invoice/down-payment wizard without bypassing Odoo stock or accounting logic.

## Models

| Model | Type | Fields added |
|---|---|---|
| `sale.order` | Inherit | None. Adds workflow methods only. |
| `sale.order.line` | Inherit | `grandora_available_qty` (see below). |

## Fields added

| Model | Field | Type | Computed/stored | Consumers |
|---|---|---|---|---|
| `sale.order.line` | `grandora_available_qty` | Float, Product Unit of Measure precision | Computed, not stored, read-only | Sales order line list/form: **Available**. Reuses Odoo `product.product.free_qty` in the sale company's selected warehouse, converted to the line's unit; excludes reservations and incoming stock. |

## Workflow methods

| Method | Purpose |
|---|---|
| `action_grandora_create_regular_invoice` | Reserves and validates complete deliveries, then creates and opens one regular draft invoice. |
| `action_view_invoice` | Opens Sales-linked invoices with the customer invoice form that hides New. |

## User interface

- Shows **Confirm Order** as the quotation primary action.
- Hides quotation email, pro-forma, preview, and lock controls.
- Keeps delivery and invoice smart buttons available for troubleshooting.
- Shows **Create Invoice** on confirmed sales orders; it creates a regular invoice directly, without the down-payment wizard.
- Shows a read-only **Available** column next to Quantity, also available in the line form. Hidden for non-stock products, services, sections, and notes. Updates on product, warehouse, or unit changes and reload; no polling/live widget. It is a stock snapshot, does not reserve stock, and does not subtract draft order quantities.
- Hides **New/Create** in the customer invoice list, kanban, and form views, including invoice forms opened from Sales. Dedicated vendor bill and credit-note actions keep their normal creation controls. This is UI-only, not a server-side creation restriction: other entry points remain governed by existing accounting permissions.
- Removes inline product quick-create while retaining **Create and Edit…** in sales order lines.
- Hides email and preview actions on customer invoices while retaining **Confirm** and **Print Invoice**.

## Scope boundaries

The automatic invoice flow requires complete available stock for every storable outgoing line. It blocks insufficient stock, serial-tracked deliveries that require extra input, partial delivery/backorder flows, dropshipping, and multi-step delivery workflows. Service-only sales orders create invoices normally.

## Cross-addon links

- Reuses core `sale_stock`/`stock` product stock calculations; no custom quantity ledger or persistent inventory copy is added.
- Depends on `sale_lot_margin` for Grandora sale-line cost/margin fields and its dependency on `grandora_inventory_product_features`.
- Depends on `grandora_invoice_report` for the customer invoice layout and direct print action.
- Inventory's audited **Correct unit** action preserves quantities/prices while correcting native product, stock, sale and invoice unit references. Available stock continues to consume core `free_qty`; no parallel stock data or sale-line field is added here.
- Does not depend on the `business_inventory_sales` sandbox addon.

## Downstream dependents

None.

## Verification

`tests/test_sale_simple.py` covers warehouse-specific unreserved availability, unit conversion, product changes, services, customer invoice creation controls, unchanged bill/credit-note controls, and the existing Sales-to-invoice delivery workflow.

```bash
./odoo/venv/bin/python -m py_compile custom-addons/grandora_sale_simple/models/sale_order.py
./odoo/venv/bin/python -c "import lxml.etree as ET; ET.parse('custom-addons/grandora_sale_simple/views/sale_order_views.xml')"
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf -d odoo18_dev -i grandora_sale_simple --stop-after-init
```
