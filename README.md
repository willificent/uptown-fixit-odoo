# Uptown Fix-It — Odoo stack

The working parts of a one-person field-service business running on **Odoo 19 Community
+ OCA field-service**, with a WordPress lead form on the front and a set of shell
scripts for the things the UI does badly: intake, closing a call, invoicing, taking a
Zelle/Venmo payment, and reconciling it against the bank.

Nothing here is a demo. Every script was run against the live database before it was
committed, and each one starts from a check that reads the records back.

```
  uptownfixit.com form  ──POST──▶  addons/uptown_lead_intake  ──▶  crm.lead
                                                                     │
                                            (a real booking happens) ▼
  ops/intake/new_client.py  ──▶  res.partner + fsm.location + fsm.order + crm.lead
                                                                     │
                                                     (the visit happens) ▼
  ops/invoicing/close_and_invoice.py  ──▶  chatter note, fsm.order completed,
                                            account.move posted, portal pay link
                                                                     │
                                          (money arrives by text/email) ▼
  ops/payments/book_offline_payment.py  ──▶  account.payment (Zelle/Venmo/check)
                                                                     │
                                                     (deposit hits the bank) ▼
  ops/reconciliation/reconcile_statement_line.py  ──▶  statement line reconciled
```

## Folders

| Path | What it is | Stack |
|---|---|---|
| `addons/uptown_invoice_report` | Editable invoice totals block: Purchases / Sales Tax / Labor / Total, labels and sizes set in **Settings → Invoicing → Invoice Appearance** | Odoo 19 addon (Python + QWeb) |
| `addons/uptown_service_board` | "Service Calls" list at the top of Field Service: when, how long, which job, which client, where — plus tracking on the three schedule fields OCA leaves untracked | Odoo 19 addon |
| `addons/uptown_lead_intake` | `POST /uptownfixit/lead` — token-authenticated webhook that turns site submissions into `crm.lead` rows, with a folded Spam stage for scored junk | Odoo 19 addon |
| `ops/intake` | Create a client + site + service call + opportunity in one pass from one JSON file | `odoo shell` |
| `ops/invoicing` | Close a call end-to-end (note → complete → times → invoice → pay link), and preview the invoice email without queueing it | `odoo shell` |
| `ops/payments` | Record a Zelle / Venmo / check / cash payment against an invoice, with the transfer's own IDs in the memo | `odoo shell` |
| `ops/reconciliation` | Turn a line off the bank CSV into a statement line and reconcile it against the receipts it settles | `odoo shell` |
| `ops/provisioning` | First-run configuration: outgoing SMTP, `web.base.url`, invoice terms & conditions | `odoo shell` |
| `integrations/wordpress-lead-form` | The `uf-lead-form` WordPress plugin: form, spam scoring, and the Odoo POST | PHP (WordPress) |
| `integrations/google-contacts` | Business-account Google Contacts: create/update cards, and backfill the whole book from Odoo | Python (People API) |
| `docs/` | Install runbook, the Odoo 19 traps that cost the most time, and backup wiring | Markdown |

## Why `odoo shell` and not the API

Two facts, both verified the hard way:

1. **Odoo 19 users here log in with a passkey**, so `res_users.password` is empty and
   `authenticate()` returns `False` for every password. XML-RPC and
   `/web/session/authenticate` both reject freshly minted API keys on this build.
2. `odoo shell` runs as superuser inside the container: full ORM, all business logic, and
   **nothing persists until `env.cr.commit()`** — an exception rolls the whole thing back,
   which is exactly the guard you want on a script that posts invoices.

Every script in `ops/` therefore assumes it is being fed to
`odoo shell -d <db> --no-http < script.py` inside the container.

## Installation customizations (read this before installing)

These are the places where stock Odoo is not enough, and what this repo changes. Full
commands are in [`docs/INSTALL.md`](docs/INSTALL.md).

1. **`addons_path` must include the custom folder.** The compose file mounts the host
   directory read-only at `/mnt/extra-addons` and lists it in `odoo.conf`. Write addons on
   the host, never inside the container.
2. **The container runs as uid 100.** A config file copied in as root-owned 600 is
   unreadable and Odoo fails with `NoSectionError`. `chown 100:101` the conf, and keep
   `/var/lib/odoo` writable by the same uid or module install dies on
   `PermissionError: '/var/lib/odoo/.local'`.
3. **OCA field-service is a dependency.** `uptown_service_board` `depends` on
   `fieldservice`; clone the 19.0 branch of `OCA/field-service` (plus `date_range` from
   `OCA/server-ux`) before installing.
4. **The lead-intake token is seeded empty and set from the shell.**
   `data/ir_config_parameter.xml` carries `noupdate="1"` so an upgrade never overwrites it;
   the real value is written once with `ir.config_parameter.set_param`. The controller
   **fails closed** on an empty token (`len(expected) > 20`).
5. **Outgoing mail needs an explicit server.** A fresh install has zero `ir.mail_server`
   rows, so invites and password resets silently do nothing. `ops/provisioning/setup_mail.py`
   creates one and pins `web.base.url` (`web.base.url.freeze = True`) so reset links come
   out as `https://`, not `http://`.
6. **Invoice terms are a company field, not an invoice field.** Set
   `account.use_invoice_terms = True`, write `res.company.invoice_terms`, and remember that
   changing it does **not** retrofit invoices already posted.
7. **The invoice report is inherited, never forked.** Totals rows live in the shared
   sub-template `account.document_tax_totals_template`; the invoice document only holds the
   wrapper. `uptown_invoice_report` replaces the `t-call` inside `//div[@id='total']`.
8. **The company settings that drive it** (`uf_split_totals`, `uf_label_*`,
   `uf_line_amount_mode`, `uf_total_font_size`, `uf_terms_font_size`) are on `res.company`
   and mirrored on `res.config.settings`, so they are editable from the UI with no code.
9. **Stripe is the only sane Community payment provider.** If you advertise online payment,
   three gates must all be on or the portal silently refuses: `enable_portal_payment`,
   a container restart, and `payment.provider.is_published`.
10. **Google Contacts uses a separate credential store** (`contacts` scope only). Do not
    point it at a personal account token.

## Design rules the code follows

- **Client-visible text never names licensed trades.** Work orders, lead descriptions and
  invoices describe the visible task ("install the kitchen light"), never the trade. The
  internal partner note holds that detail. Nothing is ever falsified to dodge it.
- **Dates are UTC-naive in Postgres.** 10:00 in Chicago winter is `16:00`. Every script
  that writes a time takes local input and converts; every read-back converts back with
  `(col AT TIME ZONE 'UTC') AT TIME ZONE 'America/Chicago'`.
- **Idempotency keys.** Invoices carry `ref='uptown:<client>-<yyyymmdd>'`; scripts search on
  it before creating, so a re-run cannot double-bill.
- **Verify by reading back.** No script reports success from the create call. Each one
  re-fetches, and the ones that post money also print the journal lines.
- **Dry by default.** Destructive or money-touching scripts require an explicit
  `APPLY=1` environment variable.

## Using the agent prompt

[`AGENT-INSTALL-PROMPT.md`](AGENT-INSTALL-PROMPT.md) is a self-contained brief for a coding
agent (Claude Code, Codex, or similar) that installs this stack against a fresh Odoo 19
instance: clones the repo, wires the addons, installs the modules, seeds the token,
configures mail and terms, and verifies each step with a read-back. It is written to stop
and ask before anything that could destroy data or send client-facing mail.

## License

MIT. The three addons are LGPL-3, matching Odoo's own convention for modules.
