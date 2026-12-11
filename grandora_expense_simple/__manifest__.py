{
    "name": "Grandora Simple Expenditure",
    "summary": "Minimal expenditure entry over native expense reports",
    "version": "18.0.1.0.1",
    "category": "Human Resources/Expenses",
    "author": "Grandora",
    "license": "LGPL-3",
    "depends": ["hr_expense", "purchase", "sale", "sale_expense"],
    "data": [
        "data/expense_categories.xml",
        "views/hr_expense_views.xml",
        "views/purchase_order_views.xml",
        "views/sale_order_views.xml",
    ],
    "installable": True,
    "application": False,
}
