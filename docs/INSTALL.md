# Install runbook

Odoo 19 Community + OCA field-service, Docker Compose, behind a reverse proxy.
Everything below was executed on a live instance; the ordering is the ordering that works.

## 0. Prerequisites

- Docker + Compose, and a Postgres 16 container.
- `OCA/field-service` at branch `19.0`, plus `OCA/server-ux` (it carries `date_range`,
  which several field-service modules depend on).
- A reverse proxy (Caddy/nginx/Cloudflare tunnel) if the instance is public. Set
  `proxy_mode = True` in `odoo.conf` or links and callback URLs come out `http://`.

## 1. Compose shape

```yaml
services:
  db:
    image: postgres:16
    environment: [POSTGRES_DB=odoo, POSTGRES_USER=odoo, POSTGRES_PASSWORD=***]
    volumes: ["/srv/odoo/pgdata:/var/lib/postgresql/data"]
  odoo:
    image: odoo:19.0
    depends_on: [db]
    ports: ["127.0.0.1:8069:8069"]          # bind to loopback; the proxy fronts it
    volumes:
      - /srv/odoo/data:/var/lib/odoo       # filestore + sessions
      - /srv/odoo/config/odoo.conf:/etc/odoo/odoo.conf:ro
      - /srv/odoo/addons:/mnt/extra-addons:ro
```

`odoo.conf` keys that matter:

```ini
addons_path = /usr/lib/python3/dist-packages/odoo/addons,/mnt/oca/fieldservice,/mnt/oca/server-ux,/mnt/extra-addons
proxy_mode = True
dbfilter = ^odoo$
list_db = False            # no /web/database/manager exposed
```

**Ownership.** The container runs as **uid 100**. `odoo.conf` copied in as a root-owned 600
file is unreadable and the server dies with `configparser.NoSectionError` — chown it
`100:101`. `/var/lib/odoo` must be writable by uid 100 or module install fails deep inside a
base data file with `PermissionError: '/var/lib/odoo/.local'`, which reads like corrupt XML.

## 2. Addons

Copy this repo's `addons/*` into `/srv/odoo/addons/`, then:

```bash
docker compose run --rm odoo odoo -c /etc/odoo/odoo.conf -d odoo \
    -i uptown_invoice_report,uptown_lead_intake,uptown_service_board \
    --without-demo=all --stop-after-init --no-http
docker compose restart odoo
```

`-i` without `-d` silently does nothing: the log shows a database name, then "Initiating
shutdown", and no module is installed.

Verify:

```sql
select name, state, latest_version from ir_module_module where name like 'uptown_%';
```

## 3. Provisioning

```bash
# mail
docker cp ops/provisioning/setup_mail.py odoo:/var/lib/odoo/tmpx/
docker exec -u 0 odoo chmod 644 /var/lib/odoo/tmpx/setup_mail.py
# put the SMTP password in /var/lib/odoo/tmpx/smtp.pass (chmod 600) first
docker exec -e SMTP_HOST=smtppro.zoho.com -e SMTP_USER=you@example.com \
    -e FROM_FILTER=example.com -e BASE_URL=https://odoo.example.com \
    -w /var/lib/odoo/tmpx odoo sh -c 'odoo shell -d odoo --no-http < setup_mail.py'
docker exec -u 0 odoo rm -f /var/lib/odoo/tmpx/smtp.pass
```

Then `install_terms.py` with your terms file.

## 4. Lead-intake token

```python
env['ir.config_parameter'].sudo().set_param('uptown_lead_intake.token', TOKEN)
env.cr.commit()
```

Probe both paths, delete the probe lead. See `AGENT-INSTALL-PROMPT.md` step 4 for the
curl pair and the delete.

## 5. Stripe (only if you take cards online)

Three gates, all required, or the portal refuses every invoice with no error logged:

1. `account_payment.enable_portal_payment = True` in `ir.config_parameter`.
2. **Restart the container** — the DB write alone changes nothing.
3. `payment.provider.is_published = True` (writing `state='enabled'` from the shell skips
   the publish step the UI performs; the form then renders "No payment method available").

Also set `payment_method_ids` explicitly: a fresh Stripe provider arrives with bancontact /
eps / p24 / ideal attached, which render on a US checkout.

## 6. Backups

See [`BACKUP.md`](BACKUP.md). The artefact must contain the dump, the filestore, `odoo.conf`
**and the custom addons** — losing the addons loses the invoice layout.
