# uptown_lead_intake

`POST /uptownfixit/lead` — a token-authenticated webhook that turns a website form
submission into a `crm.lead`, with a folded **Spam** stage for scored junk.

## Contract

Request headers: `X-UF-Token: <token>` (mandatory), `Content-Type: application/json`.

```json
{"name":"Jane Client","phone":"5555550100","email":"jane@example.com",
 "address":"Uptown","service_type":"Furniture assembly",
 "message":"I have an IKEA dresser to build.","source_url":"https://example.com/",
 "referrer":"","lead_id":42,"spam":false,"spam_score":0,"spam_reasons":""}
```

Responses: `200 {"ok": true, "lead_id": N}` · `400` missing name/contact · `401` bad token.

## Security shape

- The token lives in `ir.config_parameter: uptown_lead_intake.token`, seeded empty with
  `noupdate="1"` so upgrades never overwrite it, and set once from the shell.
- The controller **fails closed**: an empty expected token rejects everything, and a valid
  token must be longer than 20 characters. A blank parameter cannot make the endpoint open.
- `type="http"`, not `"json"` (the JSON-RPC envelope is not involved), and `csrf=False` is
  mandatory or every POST is rejected before the code runs.
- Flagged spam is created straight into a folded stage (sequence 99, `fold=True`), created
  on first use — never deleted, always reviewable.

## Install

`-i uptown_lead_intake`, then set the token:

```python
env['ir.config_parameter'].sudo().set_param('uptown_lead_intake.token', TOKEN)
env.cr.commit()
```

Verify both paths with curl (401 without the header, 200 with it), then delete the probe
lead.
