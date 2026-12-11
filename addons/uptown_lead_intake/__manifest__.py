{
    "name": "Uptown Fix-It — Lead Intake",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Token-authenticated webhook that turns uptownfixit.com form submissions into CRM leads.",
    "description": """
Exposes POST /uptownfixit/lead. The WordPress lead form calls it with a shared
token header (X-UF-Token). Every accepted request creates a crm.lead with the
contact details, the job description and the campaign/UTM trace.

Token lives in ir.config_parameter: uptown_lead_intake.token
""",
    "author": "Telson",
    "license": "LGPL-3",
    "depends": ["crm", "utm"],
    "data": [
        "data/ir_config_parameter.xml",
    ],
    "installable": True,
    "application": False,
}
