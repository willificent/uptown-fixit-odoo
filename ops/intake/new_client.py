#!/usr/bin/env python3
"""Create a client, site, service call and opportunity in one pass.

Runs inside the Odoo container:

    docker cp new_client.py <ctr>:/var/lib/odoo/tmpx/new_client.py
    docker exec -u 0 <ctr> chmod 644 /var/lib/odoo/tmpx/new_client.py
    docker exec -e INTAKE_JSON=/var/lib/odoo/tmpx/client.json \
                -w /var/lib/odoo/tmpx <ctr> sh -c \
                'odoo shell -d <db> --no-http --log-level=error < new_client.py'

Dry by default. Set APPLY=1 to commit.

Payload (JSON) — only name + phone are required:

{
  "name": "Jane Client",
  "phone": "+15555550100",
  "email": "jane@example.com",
  "street": "1234 N Example St", "street2": "Unit 2", "city": "Chicago",
  "zip": "60640", "state": "IL", "country": "US",
  "service_tag": "Uptown Fixit",
  "rate": 75.0, "rate_note": "quoted by text on 2026-01-05",
  "scope": "Hang two floating shelves in the living room",
  "job_start_local": "2026-01-10 13:00",     # local wall clock, naive
  "duration_hours": 2.0,
  "source": "Taskrabbit",                     # utm.source name; omit if unknown
  "notes": "Returning client. Dog in the unit.",
  "job_site": {                               # omit when the job is at the client's home
    "street": "99 W Elsewhere Ave", "street2": "Apt 3",
    "city": "Chicago", "zip": "60614", "state": "IL", "country": "US",
    "contact": "Site contact name (the payer is still the client)"
  }
}
"""

import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.environ.get("ODOO_TZ", "America/Chicago"))
APPLY = os.environ.get("APPLY") == "1"
payload = json.load(open(os.environ["INTAKE_JSON"]))

for k in ("name", "phone"):
    if not payload.get(k):
        raise SystemExit("payload missing required field: %s" % k)

# ---------- lookups ----------
def state_id(code):
    rec = env["res.country.state"].search(
        [("code", "=", code), ("country_id.code", "=", payload.get("country", "US"))], limit=1)
    if not rec:
        raise SystemExit("unknown state code: %s" % code)
    return rec.id

country = env["res.country"].search([("code", "=", payload.get("country", "US"))], limit=1)
tag = env["res.partner.category"].search([("name", "=", payload.get("service_tag", "Handyman"))], limit=1)
team = env["crm.team"].browse(int(os.environ.get("TEAM_ID", 1)))
company = env["res.company"].browse(int(os.environ.get("COMPANY_ID", 1)))
stage = env["crm.stage"].search([("name", "=", os.environ.get("STAGE_NAME", "Proposition"))], limit=1)
source = env["utm.source"].search([("name", "=", payload["source"])], limit=1) if payload.get("source") else None

digits = "".join(c for c in payload["phone"] if c.isdigit())
dupe = env["res.partner"].search(
    ["|", "|", ("name", "ilike", payload["name"]), ("phone", "ilike", digits[-10:]),
     ("street", "ilike", payload.get("street") or "---")])
print("partner dedupe hits:", [(p.id, p.name) for p in dupe])
if dupe:
    raise SystemExit("partner already exists — update it instead of creating a second one")

start_local = payload.get("job_start_local")
start_utc = None
if start_local:
    start_utc = (datetime.strptime(start_local, "%Y-%m-%d %H:%M")
                 .replace(tzinfo=TZ).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%d %H:%M:%S"))

rate = float(payload.get("rate") or 0.0)
hours = float(payload.get("duration_hours") or 0.0)

print("resolved: tag=%s team=%s company=%s stage=%s source=%s start_utc=%s rate=%s hours=%s"
      % (tag.id if tag else None, team.id, company.id, stage.id if stage else None,
         source.id if source else None, start_utc, rate, hours))

if not APPLY:
    print("DRY RUN — nothing written. Set APPLY=1 to commit.")
    env.cr.rollback()
    raise SystemExit

# ---------- partner ----------
comment = "\n".join(filter(None, [
    "Service line: %s" % (payload.get("service_tag") or "Handyman"),
    "Pay structure: Hourly",
    "Hourly rate: $%.2f/hr%s" % (rate, (", " + payload["rate_note"]) if payload.get("rate_note") else ""),
    "Source: %s" % payload.get("source", "undocumented"),
    payload.get("notes") or "",
]))

partner = env["res.partner"].create({
    "name": payload["name"], "is_company": False, "company_id": False,
    "customer_rank": 1,
    "phone": payload["phone"],
    "email": payload.get("email") or False,
    "street": payload.get("street") or False,
    "street2": payload.get("street2") or False,
    "city": payload.get("city") or False,
    "zip": payload.get("zip") or False,
    "state_id": state_id(payload.get("state", "IL")),
    "country_id": country.id,
    "category_id": [(6, 0, [tag.id])] if tag else False,
    "comment": comment,
})
print("partner", partner.id, partner.name)

# ---------- site ----------
# fsm.location address fields are the PARTNER's address fields: a job at another
# address needs its own site partner, or the client's home address is overwritten.
site = payload.get("job_site")
if site:
    site_partner = env["res.partner"].create({
        "name": "%s — job site" % payload["name"], "is_company": False, "company_id": False,
        "customer_rank": 0,
        "street": site.get("street"), "street2": site.get("street2") or False,
        "city": site.get("city"), "zip": site.get("zip"),
        "state_id": state_id(site.get("state", "IL")), "country_id": country.id,
        "comment": "Job site only — not a client. Bill %s." % payload["name"],
    })
    loc = env["fsm.location"].create({"name": site_partner.name,
                                      "partner_id": site_partner.id, "owner_id": site_partner.id})
else:
    loc = env["fsm.location"].create({"name": partner.name,
                                      "partner_id": partner.id, "owner_id": partner.id})
print("location", loc.id, "for partner", loc.partner_id.id)

# ---------- service call ----------
order = env["fsm.order"].create({
    "name": "%s - %s" % (payload["name"], payload.get("scope") or "Service call"),
    "location_id": loc.id, "team_id": team.id, "company_id": company.id,
    "stage_id": env["fsm.stage"].search([("stage_type", "=", "order")], limit=1).id
               or env["fsm.stage"].search([], limit=1).id,
    "scheduled_date_start": start_utc,
    "scheduled_duration": hours,
    "description": "<p><strong>Scope:</strong> %s</p><p><strong>Billing:</strong> $%.2f/hr, "
                   "labor only; invoice actual hours.</p>" % (payload.get("scope") or "", rate),
})
print("order", order.id, order.name)

# ---------- opportunity ----------
lead = env["crm.lead"].create({
    "name": order.name, "type": "opportunity",
    "stage_id": stage.id if stage else False,
    "team_id": team.id, "company_id": company.id,
    "source_id": source.id if source else False,
    "partner_id": partner.id, "contact_name": partner.name,
    "phone": digits,
    "expected_revenue": round(hours * rate, 2),
    "date_deadline": start_local[:10] if start_local else False,
    "description": order.description,
})
order.write({"opportunity_id": lead.id})
print("lead", lead.id, lead.stage_id.name, lead.expected_revenue)

env.cr.commit()
print("COMMITTED — partner %s / location %s / order %s / lead %s"
      % (partner.id, loc.id, order.id, lead.id))
