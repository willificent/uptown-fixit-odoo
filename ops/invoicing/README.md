# invoicing/

Two scripts: closing a call (which includes invoicing it) and previewing the invoice email.

## close_and_invoice.py

Inputs: `ORDER_ID`, `HOURS`, `RATE`, `SCOPE_NOTE`, optional `DELIVERED_SCOPE`,
`START_LOCAL`, `END_LOCAL`, `INVOICE_DATE`, `REF_SLUG`, `APPLY=1`.

The order is deliberate and each step exists because the naive order failed at least once:

1. **Chatter note first.** `date_start`/`date_end` are untracked on OCA field-service, so
   the note is the only durable record of the real hours and of scope that changed on site.
2. **`action_complete()`** — required, and it *stamps `date_end` with the current time*.
3. **Real times written after completion** — otherwise the completion overwrite wins and a
   20-minute visit reads as a multi-hour one.
4. **Order and lead renamed to the delivered scope**, lead moved to the `is_won` stage.
   A won job reading $70 against a $192.50 invoice is a report that lies.
5. **Invoice created under `ref='uptown:<slug>'`** (search first — idempotent), one labor
   line with no tax, `invoice_date_due` = service date, then `action_post()`.
6. **Portal token minted, committed, link read once.** The token is minted lazily; reading
   the link in an uncommitted transaction produces a link that dies with the rollback.

`invoice_origin` is kept short (`FSM order #4 - 632 Hinman Ave`) because it prints on
client PDFs. The stock `account.report_invoice` prints `invoice_origin` as "Source" and
`ref` as "Reference" — send the designed PDF, not that one.

## render_email_preview.py

Renders the template's subject and body (`_generate_template`, creates no mail row), then
produces the exact body the queue would deliver (`send_mail(force_send=False)`) and **rolls
the transaction back** so nothing sends. Inspect the HTML at ~600px before any real send.

## Rules that keep coming up

- Edits after posting are reset → edit → repost, and **the pay link must be re-minted**:
  the portal URL carries the amount and a per-mint token, so an old link charges the old
  total.
- A draft prepared before an offline payment arrived is stale the moment the money lands:
  it asserts an amount due and carries a live pay button. Rebuild it against the settled
  move.
