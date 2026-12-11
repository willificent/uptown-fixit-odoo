{
    "name": "Uptown Fix-It — Service Calls Board",
    "version": "19.0.1.0.0",
    "category": "Field Service",
    "summary": "One screen listing every service call sorted by date and time.",
    "description": """
Adds a Service Calls list at the top of the Field Service app: when, how long,
which job, which client, where — sorted by scheduled date, with Today / This
week / Upcoming / Done filters. The job objects themselves are unchanged.
""",
    "author": "Telson",
    "license": "LGPL-3",
    "depends": ["fieldservice"],
    "data": ["views/fsm_order_views.xml"],
    "installable": True,
    "application": False,
}
