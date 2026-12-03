{
    "name": "Contacts: Customer / Vendor Type",
    "version": "18.0.1.1.0",
    "summary": "Explicit customer and vendor flags for contacts",
    "category": "Contacts",
    "author": "Local Development",
    "license": "LGPL-3",
    "depends": ["contacts", "sale_management", "purchase", "web"],
    "data": ["views/res_partner_views.xml"],
    "assets": {
        "web.assets_backend": ["grandora_partner_type/static/src/**/*"],
        "web.assets_unit_tests": ["grandora_partner_type/static/tests/**/*"],
    },
    "installable": True,
    "application": False,
}
