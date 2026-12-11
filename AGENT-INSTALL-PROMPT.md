# Agent install prompt

Paste everything below the line into Claude Code (or any harness with shell access to the
Odoo host). It is written to install the stack against a **fresh Odoo 19 Community + OCA
field-service** instance and to verify every step. Replace the `<<...>>` placeholders
before handing it over; anything left as `<<...>>` must be asked for, never guessed.

---

You are installing a small field-service stack onto an Odoo 19 Community instance. Work
step by step, verify each step by reading data back, and **stop and ask** whenever a step
says STOP.

## Ground rules for this job

- Never set or reset a user password. Users here may log in with a passkey and have an
  empty `password` column; a reset invalidates live sessions. If you believe you need API
  credentials, stop — this stack deliberately does not use XML-RPC or the JSON API.
- Do all writes through `odoo shell` inside the container. A shell script that simply ends
  **discards every write**: nothing is saved without `env.cr.commit()`. Add the commit as
  the last line, then verify from a second read.
- Run shell scripts from a clean directory (`/var/lib/odoo/tmpx`), never `/tmp` — a stray
  `inspect.py` there shadows the standard library and the failure looks like a broken
  `odoo` install.
- Copy scripts in with `docker cp`, then `docker exec -u 0 <ctr> chmod 644 <path>`; the
  copy keeps the host uid while the server runs as uid 100.
- Anything that creates an invoice, posts a payment, sends mail, or deletes a record:
  do it only after a dry run and only when the operator has said yes.

## Environment

- Odoo host: `<<HOST_SSH_TARGET>>` (Docker Compose project at `<<ODOO_COMPOSE_DIR>>`)
- Odoo container name: `<<ODOO_CONTAINER>>`, database container: `<<DB_CONTAINER>>`
- Database name: `<<DB_NAME>>`, public URL: `<<PUBLIC_URL>>`
- Custom addons host path: `<<ADDONS_HOST_PATH>>` (must be mounted at `/mnt/extra-addons`)
- Company id `<<COMPANY_ID>>`, sales team id `<<TEAM_ID>>`, admin user login
  `<<ADMIN_LOGIN>>`

## Step 1 — confirm the instance is what it claims to be

```
docker exec <<ODOO_CONTAINER>> odoo --version
docker exec <<DB_CONTAINER>> psql -U odoo -d <<DB_NAME>> -tAc \
  "select name, latest_version, state from ir_module_module where name in ('base','account','crm','fieldservice');"
```

Expect Odoo 19.x and `fieldservice` present or installable. If `fieldservice` is missing,
STOP and report: the OCA field-service repo (19.0 branch) must be cloned into the addons
path first. `uptown_service_board` depends on it.

## Step 2 — install the addons

1. Copy `addons/uptown_invoice_report`, `addons/uptown_lead_intake`, `addons/uptown_service_board`
   into `<<ADDONS_HOST_PATH>>` on the host, keeping the folder names.
2. Confirm `odoo.conf` lists that path in `addons_path` and that the mount is read-only at
   `/mnt/extra-addons`. Confirm `proxy_mode = True` if the instance sits behind a reverse
   proxy.
3. Check ownership: `docker exec -u 0 <<ODOO_CONTAINER>> ls -ld /var/lib/odoo` must be
   writable by uid 100, or module install dies on
   `PermissionError: '/var/lib/odoo/.local'`.
4. Install:

```
docker exec <<ODOO_CONTAINER>> sh -c "odoo -c /etc/odoo/odoo.conf -d <<DB_NAME>> \
  -i uptown_invoice_report,uptown_lead_intake,uptown_service_board \
  --stop-after-init --no-http --log-level=warn"
docker restart <<ODOO_CONTAINER>>
```

Always pass `-d`; `-o -i <module>` without a database silently does nothing.

5. Verify:

```
docker exec <<DB_CONTAINER>> psql -U odoo -d <<DB_NAME>> -tAc \
 "select name, state, latest_version from ir_module_module where name like 'uptown_%';"
```

Expect three rows, all `installed`.

## Step 3 — configure the company

Run `ops/provisioning/setup_mail.py` after editing the SMTP host, port, login, from-filter
domain and the public URL at the top. It reads the SMTP password from a file you place at
`/var/lib/odoo/tmpx/smtp.pass` (chmod 600, deleted afterwards). It sets `web.base.url`,
freezes it, creates (or updates) the `ir.mail_server` row and runs
`test_smtp_connection()` — that proves transport, not delivery; say so in your report.

Then run `ops/provisioning/install_terms.py` with your terms text. It turns on
`account.use_invoice_terms`, writes `res.company.invoice_terms` for every company, and
prints the length read back. Remember: it does not retrofit invoices that are already
posted.

## Step 4 — seed the intake token

1. Generate a random token of at least 32 characters (e.g. `openssl rand -hex 32`).
2. Write it **from the shell**, never into a data file:

```python
env['ir.config_parameter'].sudo().set_param('uptown_lead_intake.token', TOKEN)
env.cr.commit()
```

3. Verify both paths from outside the container:

```
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://<<PUBLIC_URL>>/uptownfixit/lead \
  -H 'Content-Type: application/json' -d '{"name":"probe"}'
# expect 401 (no token)

curl -s -o /dev/null -w '%{http_code}\n' -X POST https://<<PUBLIC_URL>>/uptownfixit/lead \
  -H 'Content-Type: application/json' -H 'X-UF-Token: <<TOKEN>>' \
  -d '{"name":"Install Probe","phone":"5555550100","message":"probe","service_type":"probe"}'
# expect 200 with {"ok": true, "lead_id": N}
```

4. Delete the probe lead afterwards (it is a real CRM row) and confirm the row is gone:

```python
env['crm.lead'].browse(N).unlink(); env.cr.commit()
```

## Step 5 — wire the website (optional)

Install `integrations/wordpress-lead-form/uf-lead-form.php` into
`wp-content/plugins/uf-lead-form/uf-lead-form.php`, activate it, then on **Leads →
Settings** set: the Odoo URL (full `/uptownfixit/lead` path), the shared token, the SMTP
account for notifications, and the Turnstile keys if you have them. Confirm a real
submission creates a lead by checking `wp_uf_leads` and the Odoo CRM list.

## Step 6 — smoke-test the operating scripts

Do these against a scratch client you create and delete, never against real data:

1. `ops/intake/new_client.py` with `APPLY=0` (default) — it prints the resolved ids and
   writes nothing.
2. Same with `APPLY=1` and a JSON payload — expect partner, location, order and lead ids.
3. `ops/invoicing/close_and_invoice.py` with the order id, a 1-hour duration and a rate —
   expect a chatter note, a completed order, a posted invoice and a pay link.
4. `ops/payments/book_offline_payment.py` with that invoice and a small amount — expect the
   invoice to settle and the receipt line to sit in Outstanding Receipts.
5. Delete the scratch partner, order and invoice (reset the invoice to draft first), and
   confirm zero rows remain.

If any step fails, stop and report the exact traceback plus the read-back you attempted.
Do not "fix" a failure by resetting a login, dropping a column, or editing posted moves.

## What to report back

A short list: module states, the settings you wrote (never the token value), what each smoke
test returned, and anything the operator still has to do by hand (DNS, Turnstile keys, the
WordPress settings form, the Stripe provider gates).
