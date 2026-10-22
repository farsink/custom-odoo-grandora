# business_inventory_sales

Starter/sandbox module for testing the Inventory/Sales customization workflow. Not part of the Grandora production dependency chain.

## Models
| Model | Type | File |
|---|---|---|
| `business.inventory.sales.note` | New | `models/inventory_sales_note.py` |
| `product.template` | Inherit | `models/product_template.py` |
| `sale.order` | Inherit | `models/sale_order.py` |

## Workflow rules
- **Deliver before invoice**: creating an invoice on a sale order with open outgoing deliveries automatically checks stock availability and validates the deliveries first. If any storable product is not fully reserved, invoice creation is blocked with an informative `UserError`. Down payments, services, and empty delivery shells bypass the gate.

## Fields added
### On `business.inventory.sales.note`
`name`, `product_id` (→ `product.product`), `sale_order_id` (→ `sale.order`), `priority` (`0/1/2`), `note`, `active`.

### On `product.template`
| Field | Type | Notes |
|---|---|---|
| `x_business_sku` | Char | Test business reference (uses `x_` prefix — sandbox only) |
| `x_reorder_note` | Text | Internal replenishment note |

## Depends on
`sale_management`, `stock`. No other custom addon depends on this module.
