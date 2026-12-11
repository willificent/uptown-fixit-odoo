# provisioning/

First-run configuration that the UI makes awkward or that fails silently when skipped.

| Script | Does | Fails silently if skipped |
|---|---|---|
| `setup_mail.py` | Creates the `ir.mail_server` row, pins `web.base.url`, freezes it, tests SMTP | Invites and password resets do nothing at all |
| `install_terms.py` | Turns on `account.use_invoice_terms`, writes company terms, proves they reach a new invoice | Every invoice prints with no terms and nothing looks broken |

Both run as `odoo shell` with environment variables; read the docstring at the top of each.

## Secrets

The SMTP password is read from a file you copy into the container, never from the command
line or the repo. `docker cp` keeps the host uid, so `chmod 600` and `chown` it, use it, then
delete it.

## Order of operations

1. `setup_mail.py` — mail first, because the password-reset path is how the owner claims
   their account.
2. `install_terms.py` — terms second: they are copied onto invoices at creation time, so
   anything posted before this runs needs its `narration` written individually.
