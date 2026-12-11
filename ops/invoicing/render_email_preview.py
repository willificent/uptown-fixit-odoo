#!/usr/bin/env python3
"""Render an invoice email without queueing anything.

    TPL_ID=16 MOVE_ID=42 OUT=/var/lib/odoo/tmpx/preview.html \
    docker exec -e TPL_ID -e MOVE_ID -e OUT -w /var/lib/odoo/tmpx <ctr> \
        sh -c 'odoo shell -d <db> --no-http --log-level=error < render_email_preview.py'

Two renders, deliberately different:

  _generate_template()  -> subject + body_html, creates NO mail.mail row at all.
  send_mail(force_send=False) + rollback -> the exact body the queue would deliver,
                           including the layout wrapper and any report attachment.

The second one is rolled back on purpose: a committed outgoing mail is picked up by the
queue cron within a minute and actually sends.
"""

import base64
import os

TPL_ID = int(os.environ["TPL_ID"])
MOVE_ID = int(os.environ["MOVE_ID"])
OUT = os.environ.get("OUT", "/var/lib/odoo/tmpx/preview.html")

tpl = env["mail.template"].browse(TPL_ID)
move = env["account.move"].browse(MOVE_ID)

vals = tpl._generate_template([move.id], ["subject", "body_html"])
body = vals[move.id]["body_html"]
print("template subject:", vals[move.id]["subject"])
print("body bytes:", len(body), "| has line items:", "labor" in body.lower())

mid = tpl.send_mail(move.id, force_send=False, email_values={"email_to": "preview@example.invalid"})
mail = env["mail.mail"].browse(mid)
full = mail.body_html or ""
print("full bytes:", len(full), "| attachments:", mail.attachment_ids.mapped("name"))
open(OUT, "w").write(full)
env.cr.rollback()
print("wrote", OUT, "— transaction rolled back, nothing queued")
