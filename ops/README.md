# ops/

Shell scripts that run **inside the Odoo container** as `odoo shell`. They exist because
the UI is slow for repeated paperwork and because some things (a chatter note with the
arithmetic, an idempotent invoice, a receipt reconciled against its own bank line) are
easier to get right in code than in a form.

```
intake/          client + site + service call + opportunity from one JSON file
invoicing/       close a call end-to-end; preview the invoice email without queueing it
payments/        record Zelle / Venmo / check / cash against an invoice
reconciliation/  bank CSV line -> statement line -> reconciled receipts
provisioning/    first-run config: SMTP, web.base.url, invoice terms
```

## Running any of them

```bash
docker cp script.py <odoo-ctr>:/var/lib/odoo/tmpx/script.py
docker exec -u 0 <odoo-ctr> chmod 644 /var/lib/odoo/tmpx/script.py
docker exec -e VAR=value -w /var/lib/odoo/tmpx <odoo-ctr> \
    sh -c 'odoo shell -d <db> --no-http --log-level=error < script.py'
```

## Three rules every script follows

1. **Nothing persists without `env.cr.commit()`.** A shell script that simply ends
   discards every write with no error. An exception also rolls everything back — use that.
2. **Dry by default.** Money- and record-writing scripts require `APPLY=1`.
3. **Read back, then report.** Ids printed, rows re-fetched, journal lines shown.

## Why not XML-RPC

The users on this instance log in with a passkey: `res_users.password` is empty, and API
keys are rejected on both `/xmlrpc/2` and `/web/session/authenticate`. `odoo shell` runs as
superuser with no credential path, which is also why nothing here needs a stored secret.
