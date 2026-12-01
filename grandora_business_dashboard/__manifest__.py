{
    "name": "Grandora Business Dashboard",
    "version": "18.0.1.0.1",
    "summary": "Executive sales and current inventory overview",
    "category": "Productivity/Dashboard",
    "author": "Grandora",
    "license": "LGPL-3",
    "depends": [
        "web",
        "account",
        "spreadsheet_dashboard",
        "grandora_onhand_batch_dashboard",
    ],
    "data": [
        "views/business_dashboard_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "grandora_business_dashboard/static/src/business_dashboard/business_dashboard.js",
            "grandora_business_dashboard/static/src/business_dashboard/business_dashboard.xml",
            "grandora_business_dashboard/static/src/business_dashboard/business_dashboard.scss",
        ],
    },
    "application": False,
    "installable": True,
}
