{
    "name": "Vietnam VAT Accounting",
    "summary": (
        "Ke toan VAT Viet Nam: Thong tu 200 chart of accounts, "
        "hoa don GTGT, and To khai thue GTGT (Mau 01/GTGT) workflows."
    ),
    "description": (
        "Localization addon that extends Odoo 16 Accounting to cover the "
        "Vietnamese statutory VAT regime defined by Thong tu 200/2014/TT-BTC "
        "and Thong tu 78/2021/TT-BTC. Provides the Vietnamese chart of "
        "accounts, VAT tax records, GTGT invoice numbering, MST partner "
        "validation, and the Mau 01/GTGT declaration report."
    ),
    "version": "16.0.1.0.0",
    "category": "Accounting/Localizations",
    "license": "LGPL-3",
    "author": "vytharion",
    "website": "https://github.com/vytharion/odoo-ke-toan-vat-vietnam",
    "depends": [
        "account",
    ],
    "data": [
        "security/ir.model.access.csv",
        "security/l10n_vn_vat_security.xml",
        "data/account_chart_template_data.xml",
        "data/account.account.template.csv",
        "data/account_tax_group_data.xml",
        "data/account_tax_template_data.xml",
        "data/account_fiscal_position_template_data.xml",
        "data/ir_sequence_data.xml",
        "reports/l10n_vn_vat_declaration_template.xml",
        "views/l10n_vn_vat_declaration_views.xml",
    ],
    "demo": [
        "demo/l10n_vn_vat_demo.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
