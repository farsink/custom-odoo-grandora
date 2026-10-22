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

## Workflow methods

| Method | Purpose |
|---|---|
| `action_grandora_create_regular_invoice` | Reserves and validates complete deliveries, then creates and opens one regular draft invoice. |

## User interface

- Shows **Confirm Order** as the quotation primary action.
- Hides quotation email, pro-forma, preview, and lock controls.
- Keeps delivery and invoice smart buttons available for troubleshooting.
- Shows **Create Invoice** on confirmed sales orders; it creates a regular invoice directly, without the down-payment wizard.
- Removes inline product quick-create while retaining **Create and Edit…** in sales order lines.
- Hides email and preview actions on customer invoices while retaining **Confirm** and **Print Invoice**.

## Scope boundaries

The automatic invoice flow requires complete available stock for every storable outgoing line. It blocks insufficient stock, serial-tracked deliveries that require extra input, partial delivery/backorder flows, dropshipping, and multi-step delivery workflows. Service-only sales orders create invoices normally.

## Cross-addon links

- Depends on `sale_lot_margin` for Grandora sale-line cost/margin fields and its dependency on `grandora_inventory_product_features`.
- Depends on `grandora_invoice_report` for the customer invoice layout and direct print action.
- Does not depend on the `business_inventory_sales` sandbox addon.

## Downstream dependents

None.

## Verification

```bash
./odoo/venv/bin/python -m py_compile custom-addons/grandora_sale_simple/models/sale_order.py
./odoo/venv/bin/python -c "import lxml.etree as ET; ET.parse('custom-addons/grandora_sale_simple/views/sale_order_views.xml')"
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf -d odoo18_dev -i grandora_sale_simple --stop-after-init
```
