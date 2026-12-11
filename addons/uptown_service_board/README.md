# uptown_service_board

A "Service Calls" list at the top of the Field Service app: when, how long, which job,
which client, where — soonest first, with Today / Upcoming / Open / Completed filters and
group-by day, client, status or team.

## What it adds

- `fsm.order.partner_id` — stored related field to `location_id.partner_id`, so the list can
  show and group by client.
- `fsm.order.client_address` — stored computed "street, unit, city, STATE ZIP".
- **Tracking on the three schedule fields.** OCA ships `scheduled_date_start`,
  `scheduled_duration` and `scheduled_date_end` untracked, so a schedule change leaves no
  chatter line at all. They are redeclared with `tracking=True`: a call's hours are exactly
  the thing you want a history of when something looks wrong later.

## Install

Depends on `fieldservice` (OCA/field-service, 19.0 branch). Install after it:
`-i uptown_service_board`, then restart the container.
