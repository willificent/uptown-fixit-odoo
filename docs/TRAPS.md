# Odoo 19 traps that cost real time

Grouped by where they bite. Every one of these produced a confusing failure before it
produced a fix.

## Writing data

- **`odoo shell` saves nothing without `env.cr.commit()`.** A script that simply ends exits
  clean, prints nothing, and discards every write. An exception rolls back — that is the
  safety net, use it deliberately.
- **Run shell scripts from a clean directory.** A stale `/tmp/inspect.py` shadows the stdlib
  and the failure surfaces as `NameError: name 'env' is not defined` from inside `passlib`.
  Use `/var/lib/odoo/tmpx`, and give each script a job-specific name: a reused name ran a
  previous session's script and printed another job's invoices.
- **The shell pre-imports neither `fields` nor `datetime`.** `fields.Date.today()` raises
  `NameError`. Pass ISO strings or import explicitly.
- **There is no usable API.** Passkey users have an empty `password`, and API keys are
  rejected on both XML-RPC and `/web/session/authenticate`. Never reset a login to "fix"
  access — it invalidates live sessions and the stored credential copy.
- **Dates are UTC-naive in Postgres.** 10:00 Chicago winter = `16:00`. `AT TIME ZONE
  'America/Chicago'` on a naive column reinterprets it and lies by six hours; use
  `(col AT TIME ZONE 'UTC') AT TIME ZONE 'America/Chicago'`.
- **A computed count cannot go in a domain.** `crm.lead.fsm_order_count` is non-stored, so
  `search([('fsm_order_count','>',0)])` raises. Traverse `fsm.order.opportunity_id` instead.
- **Count your domain operators.** N leaf conditions need N−1 leading `|`; one extra raises
  `Domain() malformed domain` and aborts everything before the commit.

## Model fields that are not what you expect

- `res.partner` has **`function`**, not `job_title`, and **no `mobile`** (merged into `phone`
  in 19). An unknown field aborts the whole create — no partial write.
- `res.partner.company_id = False` means **shared across companies**.
- `res.partner` has **no `category_id` column** in Postgres: it is the
  `res_partner_res_partner_category_rel` join table.
- `fsm_location` has **no `street`/`city`/`zip`/`company_id` columns** — they are related to
  the partner. A psql read-back that selects them dies on the first missing column.
- **`fsm.location` address fields ARE the partner's address fields**, both ways: creating a
  location with an address rewrites the partner's address, and one partner cannot sit at two
  addresses. A job at a third-party site needs a site partner.
- `fsm.location` has a NOT NULL `owner_id` with no ORM default: `create()` without it fails.
- **`mail.activity` has no `res_model`/`res_id` in 19.** Use
  `record.activity_schedule(...)`.
- `crm.lead.description` is `fields.Html`: a plain `str` write stores escaped markup
  (`&lt;p&gt;`). Build with `markupsafe.Markup` and check `str(field)` afterwards.
- `message_post()` defaults `body_is_html=False` for `mail.mt_note`: the chatter then shows
  literal tags. Pass `body_is_html=True`.
- `product.template` has `type`, not `detailed_type`.

## Field service (OCA)

- **Completing an order is an action, not a stage write.** `write({'stage_id': completed})`
  raises "Cannot move to completed from Kanban" because stages carry a `stage_type`.
  Call `order.action_complete()`.
- **`action_complete()` stamps `date_end` with the current time** and overwrites anything
  written earlier. Write real times *after* completing.
- **The three schedule fields are untracked** in OCA. Redeclare them with `tracking=True`
  (see `addons/uptown_service_board`) or schedule changes leave no trace at all.
- **A template with `duration 0.0` collapses every job it is applied to**: the order's end
  time becomes its start time.
- `fsm.order.unlink()` refuses unless the order is in the default stage.
- Resolve stages by `name` + `stage_type`, never by hard-coded id — duplicate names make id
  order meaningless.

## Invoicing

- **The invoice totals are not in `account.report_invoice_document`.** The `<tr class=
  "o_total">` rows live in the shared sub-template `account.document_tax_totals_template`;
  an xpath aimed at them in the invoice document fails with "cannot be located in parent
  view". Inherit the totals template, or replace the `t-call` inside `//div[@id='total']`.
- **The totals panel prints `account.tax.group.name`, not the tax name.** The generic chart
  ships a group literally named "Tax 15%", so a correct 10.25% tax prints as "Tax 15%" while
  `amount_tax` is right the whole time. Rename the group.
- **`invoice_terms` only reaches new invoices.** `account.use_invoice_terms` must be True,
  and changing the company field does not retrofit posted moves (write `narration` per
  move). A posted move still accepts `narration` without a reset — amounts, lines, taxes
  and dates do not.
- **`account.move.line.price_total` is stored and can be stale** after edits. Compare with
  `line.tax_ids.compute_all(...)["total_included"]` before trusting it in a report.
- **Line `display_type` for a product line is the string `'product'`, not `False`.** A QWeb
  loop filtering `not l.display_type` renders an empty line-item block, silently.
- **The portal pay link carries the amount and a per-mint token.** After any reset/repost,
  call `_portal_ensure_token()`, commit, and re-read the link — an old link charges the old
  total. An uncommitted token does not exist: printing a link and exiting without commit
  produces a dead link.
- **Print and Preview are different documents.** The portal's PDF download asks for the
  legal invoice document; when the document-store layer is absent (Community) it falls back
  to the proforma rendering, so the title reads "Proforma Invoice". Diagnose from the log
  (`action_print_pdf` vs a `/my/invoices/...report_type=pdf` GET), not from the page.

## Views and UI

- **`/odoo` opens the lowest-sequence root menu**, and Discuss ships at sequence 5. Demoting
  it hands off to a folder with no action, which opens nothing silently. Promote the wanted
  app to sequence 1, or set `res.users.action_id` as the home action.
- **The menu tree is cached in localStorage** (`webclient_menus`), so a correct sequence
  change can appear not to take. Clear it or use a fresh profile.
- **Search views: `<group>` takes no attributes.** `<group expand="0" string="Group by">`
  fails RNG validation at module load; the error names the record, not the attribute.
- **A non-stored computed field cannot appear in a search view** — and a `timedelta` inside
  a filter domain is reported as "field timedelta does not exist".
- **Shell view edits sometimes do not reach the running server.** Render through the shell
  to prove the view is correct, then `docker restart odoo`.

## Money and reconciliation

- A manual payment posts to **Outstanding Receipts (101403)**, not to the bank. The invoice
  reads `paid` while the cash is still in transit; that is the checkpoint, not a bug.
- **A processor pays out net.** Gross-to-net differences are fees.
- **A wallet is not a bank**: Venmo receipts sit in a balance and leave in batches, so one
  deposit can settle receipts from two months. Allocate FIFO against the statement's own
  opening/closing balance.
- **An amount above the invoice becomes an unapplied partner credit**, invisible in revenue.
- `account.payment` has no `ref` (use `memo`), and `payment_date` is `date`.

## Mail

- **A fresh install has zero `ir.mail_server` rows** — invites and password resets silently
  do nothing.
- **`from_filter` is a hard sender constraint**, not a preference: nothing leaves as a
  domain outside it. A second business domain needs a second server row.
- `email_primary_color` of `#FFFFFF` paints white buttons on white.
- Scheduling a send exists in `mail.compose.message` (`scheduled_date`), not in
  `account.move.send.wizard`. The release mechanism is an `ir.cron.trigger` row, not
  `nextcall` — judging scheduling by `nextcall` reads as broken when it is working.
