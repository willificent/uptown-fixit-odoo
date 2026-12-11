# intake/

`new_client.py` — one JSON payload becomes **client + site + service call + opportunity**.

## Payload

See the docstring at the top of the script. Only `name` and `phone` are required; the
script prints every resolved id and refuses to continue if the payload is missing either.

Two shapes worth knowing:

- **Job at the client's home** — give `street`, `city`, `zip`; the location is created on the
  client's own partner record.
- **Job at someone else's address** (a gift, a rental, a parent's house) — add a `job_site`
  block. Odoo's `fsm.location` address fields are the *partner's* fields, so writing the
  site address onto the client overwrites their home address. The script creates a
  separate "job site" partner, points the location at it, and keeps billing on the client.

## Behaviour

- Dedupes by name, last-10 phone digits and street. A hit aborts — update the existing
  record rather than creating a second one.
- `scheduled_date_start` is written as **UTC-naive**; the payload takes local wall-clock
  time and converts (`America/Chicago` by default, `ODOO_TZ` to change).
- `expected_revenue = duration × rate`. If no rate is known, pass the rate you are going to
  quote and put the caveat in `rate_note` — a zero-revenue lead is worse than a flagged
  estimate.
- The partner's internal `comment` carries the rate, the source and any history; the order
  and lead descriptions carry neutral scope and the rate only.
- `source` maps to a `utm.source` name (`Website`, `Taskrabbit`, `Referral`, …). Omit it
  rather than guessing — a wrong channel hides a win.

## After it runs

Confirm on the Service Calls board that the call exists at the right local time, and check
the opportunity sits in Proposition. Then, if the client came from the website form, link
the form's lead to this partner instead of leaving two records.
