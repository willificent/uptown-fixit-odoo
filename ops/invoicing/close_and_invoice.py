#!/usr/bin/env python3
"""Close a service call and invoice it, in one auditable sequence.

    docker exec -e ORDER_ID=16 -e HOURS=2.5 -e RATE=75 -e SCOPE_NOTE="..." \
                -e INVOICE_DATE=2026-01-10 -e APPLY=1 -w /var/lib/odoo/tmpx <ctr> \
                sh -c 'odoo shell -d <db> --no-http --log-level=error < close_and_invoice.py'

Order of operations matters and is the whole point:

 1. chatter note  — the only durable record of real hours (schedule fields are untracked)
 2. action_complete() — stamps date_end with NOW and overwrites anything written earlier
 3. rewrite date_start/date_end AFTER completion with the real times
 4. rename the order and the lead to the delivered scope, move the lead to Won
 5. create the invoice under an idempotent ref, post it
 6. mint the portal token, commit, read the pay link ONCE

Set APPLY=1 to write. Without it the script prints what it would do.
"""

import os
from markupsafe import Markup
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.environ.get("ODOO_TZ", "America/Chicago"))
APPLY = os.environ.get("APPLY") == "1"

ORDER_ID = int(os.environ["ORDER_ID"])
HOURS = float(os.environ["HOURS"])
RATE = float(os.environ["RATE"])
SCOPE = os.environ.get("DELIVERED_SCOPE") or os.environ.get("SCOPE_NOTE", "On-site work")
NOTE = os.environ.get("SCOPE_NOTE", SCOPE)
START_LOCAL = os.environ.get("START_LOCAL")      # "2026-01-10 13:00"
END_LOCAL = os.environ.get("END_LOCAL")          # "2026-01-10 15:30"
INVOICE_DATE = os.environ.get("INVOICE_DATE")    # "2026-01-10"
REF_SLUG = os.environ.get("REF_SLUG")            # "jane-client-20260110"

order = env["fsm.order"].browse(ORDER_ID)
if not order.exists():
    raise SystemExit("no fsm.order with id %s" % ORDER_ID)
lead = order.opportunity_id
partner = order.location_id.partner_id

def to_utc(local):
    from datetime import datetime
    return (datetime.strptime(local, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
            .astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%d %H:%M:%S"))

amount = round(HOURS * RATE, 2)
print("BEFORE:", order.name, "|", order.stage_id.name, "| billed %.2f h x %.2f = %.2f" % (HOURS, RATE, amount))
print("client:", partner.name, "(id %s)" % partner.id)

if not APPLY:
    print("DRY RUN — nothing written. Set APPLY=1 to commit.")
    env.cr.rollback()
    raise SystemExit

# 1) chatter note — internal, carries the arithmetic and what was NOT done
order.message_post(body=Markup(
    "<p><strong>Visit closed.</strong> %s</p>"
    "<p>%.2f h x $%.2f/hr = $%.2f, labor only.</p>" % (NOTE, HOURS, RATE, amount)
), subtype_xmlid="mail.mt_note", body_is_html=True)

# 2) complete (stamps date_end with now, required-activity checks included)
order.action_complete()

# 3) real times, written after completion
if START_LOCAL and END_LOCAL:
    order.write({"date_start": to_utc(START_LOCAL), "date_end": to_utc(END_LOCAL)})

# 4) delivered scope on the records; lead to Won
order.write({"name": "%s - %s" % (partner.name, SCOPE)})
if lead:
    lead.write({"name": order.name, "expected_revenue": amount})
    won = env["crm.stage"].search([("is_won", "=", True)], limit=1)
    lead.write({"stage_id": won.id})
env.cr.commit()
print("A:", order.stage_id.name, order.date_start, "->", order.date_end, "| lead", lead.stage_id.name if lead else "-")

# 5) invoice under an idempotency key
ref = "uptown:%s" % (REF_SLUG or "%s-%s" % (partner.id, INVOICE_DATE.replace("-", "")))
inv = env["account.move"].search([("ref", "=", ref)], limit=1)
if inv:
    print("invoice already exists:", inv.id, inv.name, inv.state)
else:
    co = order.company_id
    journal = env["account.journal"].search([("type", "=", "sale"), ("company_id", "=", co.id)], limit=1)
    inv = env["account.move"].create({
        "move_type": "out_invoice", "partner_id": partner.id, "company_id": co.id,
        "journal_id": journal.id,
        "invoice_date": INVOICE_DATE, "invoice_date_due": INVOICE_DATE,
        "ref": ref,
        "invoice_origin": "FSM order #%s - %s" % (order.id, SCOPE[:60]),
        "invoice_line_ids": [(0, 0, {
            "name": "On-site labor - %s (%.2f hours)" % (SCOPE, HOURS),
            "quantity": HOURS, "price_unit": RATE,
            "tax_ids": [(6, 0, [])],          # labor: no sales tax
        })],
    })
    inv.action_post()
    env.cr.commit()
    print("B: invoice", inv.id, inv.name, inv.state, inv.amount_total)

# 6) pay link — mint the token, COMMIT, then read it once
inv._portal_ensure_token()
env.cr.commit()
inv.invalidate_recordset()
print("payment_state:", inv.payment_state, "| residual:", inv.amount_residual)
print("online_error:", inv._get_online_payment_error())
print("PAY_LINK:", inv._get_portal_payment_link().replace(".com//my/", ".com/my/"))
