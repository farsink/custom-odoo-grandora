{
    "name": "Grandora Simple Sales",
    "summary": "Simplified sales order and regular invoice workflow",
    "version": "18.0.1.0.1",
    "category": "Sales/Sales",
    "author": "Grandora",
    "license": "LGPL-3",
    "depends": ["sale_stock", "sale_lot_margin", "grandora_invoice_report"],
    "data": [
        "views/sale_order_views.xml",
        "views/account_move_views.xml",
    ],
    "installable": True,
    "application": False,
}
