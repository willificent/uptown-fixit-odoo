#!/usr/bin/env python3
"""Configure outgoing mail so invites, password resets and invoice emails work.

A fresh Odoo install has ZERO ir.mail_server rows: Settings -> Users -> New fails at the
invite step and "Reset password" silently does nothing.

    SMTP_HOST=smtppro.zoho.com SMTP_PORT=587 SMTP_USER=you@example.com \
    FROM_FILTER=example.com BASE_URL=https://odoo.example.com \
    PASS_FILE=/var/lib/odoo/tmpx/smtp.pass \
    docker exec -e SMTP_HOST -e SMTP_PORT -e SMTP_USER -e FROM_FILTER -e BASE_URL -e PASS_FILE \
      -w /var/lib/odoo/tmpx <ctr> sh -c 'odoo shell -d <db> --no-http < setup_mail.py'

PASS_FILE holds only the SMTP password. Copy it in, chmod 600, and delete it afterwards:
the container keeps the host uid on a docker cp, while the server runs as uid 100.

Notes that matter later:
  * ir.mail_server has NO company field in 19 — servers are global and selected by
    matching from_filter against the From address, in sequence order. A second business
    domain means a SECOND server with its own from_filter, never a widened first one.
  * res.company.email alone does not set the From: the rendering falls back through the
    template and then env.user.partner_id.email.
"""

import os
import pathlib

PASS = pathlib.Path(os.environ.get("PASS_FILE", "/var/lib/odoo/tmpx/smtp.pass")).read_text().strip()
print("credential length:", len(PASS))

BASE_URL = os.environ.get("BASE_URL")
if BASE_URL:
    env["ir.config_parameter"].sudo().set_param("web.base.url", BASE_URL)
    env["ir.config_parameter"].sudo().set_param("web.base.url.freeze", "True")
print("web.base.url:", env["ir.config_parameter"].sudo().get_param("web.base.url"))

HOST = os.environ["SMTP_HOST"]
vals = {
    "name": os.environ.get("SERVER_NAME", "%s (%s)" % (HOST, os.environ["SMTP_USER"])),
    "smtp_host": HOST,
    "smtp_port": int(os.environ.get("SMTP_PORT", 587)),
    "smtp_user": os.environ["SMTP_USER"],
    "smtp_pass": PASS,
    "smtp_encryption": os.environ.get("SMTP_ENCRYPTION", "starttls"),
    "smtp_authentication": "login",
    "from_filter": os.environ["FROM_FILTER"],
    "sequence": 10,
    "active": True,
}

srv = env["ir.mail_server"].search([("smtp_host", "=", HOST)], limit=1)
if srv:
    srv.write(vals)
    print("updated mail server", srv.id)
else:
    srv = env["ir.mail_server"].create(vals)
    print("created mail server", srv.id)

co = env["res.company"].browse(int(os.environ.get("COMPANY_ID", 1)))
co.write({"email": os.environ["SMTP_USER"]})
env.cr.commit()

try:
    srv.test_smtp_connection()
    print("SMTP TEST: connected and authenticated (nothing sent)")
except Exception as e:
    print("SMTP TEST FAILED:", type(e).__name__, str(e)[:300])
