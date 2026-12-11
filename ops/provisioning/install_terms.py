#!/usr/bin/env python3
"""Install invoice Terms & Conditions as a company default.

    TERMS_FILE=/var/lib/odoo/tmpx/terms.html \
    docker exec -e TERMS_FILE -w /var/lib/odoo/tmpx <ctr> \
      sh -c 'odoo shell -d <db> --no-http < install_terms.py'

The feature is gated: res.company.invoice_terms is only copied onto a new move's
narration when the config parameter account.use_invoice_terms is True. Turn it on first,
or every invoice prints no terms and nothing looks broken.

Changing invoice_terms later does NOT retrofit posted invoices: the compute depends on
company/partner, not on the field. Write narration per move if you need to backfill.
"""

import os

TERMS = open(os.environ["TERMS_FILE"]).read()

env["ir.config_parameter"].sudo().set_param("account.use_invoice_terms", "True")

for co in env["res.company"].search([]):
    co.write({"terms_type": os.environ.get("TERMS_TYPE", "plain"), "invoice_terms": TERMS})
    print("company", co.id, co.name, "| terms_type", co.terms_type, "| bytes", len(co.invoice_terms or ""))

env.cr.commit()

# prove the default reaches a NEW record instead of trusting the field write
probe = env["account.move"].create({"move_type": "out_invoice", "partner_id": env["res.partner"].search([], limit=1).id})
print("probe narration bytes:", len(probe.narration or ""), "| starts:", (probe.narration or "")[:60])
probe.unlink()
env.cr.commit()
