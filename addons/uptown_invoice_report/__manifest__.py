{
    "name": "Uptown Fix-It — Invoice Layout",
    "version": "19.0.1.1.0",
    "category": "Accounting/Accounting",
    "summary": "Editable invoice totals block: Purchases / Sales Tax / Labor / Total.",
    "description": """
Replaces the stock invoice totals block ("Untaxed Amount" plus a tax line naming
its own base) with four plain rows and lets the labels and total size be edited
from Settings → Invoicing without touching any code.

Amounts are computed from the invoice's own tax totals, never stored, so the block
cannot drift from the accounting entries.
""",
    "author": "Telson",
    "license": "LGPL-3",
    "depends": ["account"],
    "data": [
        "views/res_config_settings_views.xml",
        "views/report_invoice.xml",
    ],
    "installable": True,
    "application": False,
}
