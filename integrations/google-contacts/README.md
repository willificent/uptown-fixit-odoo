# google-contacts/

The business Google account's contact book, driven from Odoo.

- `gpeople.py` — minimal People API client: enumerate (`connections`, never `search`,
  which lags writes), `find()`, `ensure_group()`, `create()`, `update()`.
- `backfill_from_odoo.py` — matches every Odoo customer to a card on `odoo:<id>` → phone →
  email → display name, and fills only the gaps. Idempotent; `--dry` previews.

## Credentials

A **separate** OAuth client for the business account, scope `contacts` only (no Gmail, no
calendar). Keep it in its own token file; never point it at a personal account token. If the
grant is in "Testing" mode the refresh token expires in 7 days — the correct configuration
is a Personal-mode client, where `refresh_token_expires_in` is absent from the token file.

## Trap worth knowing

`update()` must carry the record's `etag` in the body, and the read mask controls what you
can see: a mask without `addresses` made every contact look like it had no address, when
every PATCH had in fact succeeded. Verify by re-GET with the field named in `personFields`.
