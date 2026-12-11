# uf-lead-form (WordPress)

A single-file plugin that renders the quote form, stores submissions in `wp_uf_leads`,
scores them for spam, emails the office, and POSTs to Odoo.

## Install

1. Copy `uf-lead-form.php` to `wp-content/plugins/uf-lead-form/uf-lead-form.php`.
2. Activate **UF Lead Form**.
3. **Leads → Settings**: Odoo URL (full `/uptownfixit/lead`), shared token (must equal
   `uptown_lead_intake.token` in Odoo), notify email, SMTP credentials, Turnstile keys.
4. Submit one real form and confirm: a row in `wp_uf_leads`, an email, a lead in Odoo.

## Spam scoring (v1.1)

Every submission is scored; nothing is rejected. At or above the threshold (default 5) the
row is stored `status='spam'`, the office is **not** emailed, and the Odoo lead is created
straight into the folded **Spam** stage with `SPAM SCORE n — reasons` at the top of its
description. Both lists and the threshold are editable in the settings page.

Weights: no Turnstile token 3 · each scam phrase 2 (cap 4) · mail-drop street address 3 ·
`team.`/`info.`/`mail.`/`contact.`/`sales.` subdomain 2 + cheap TLD 1 · phone reused under a
different name 3 · no service word in the message 1.

The threshold is shaped so a **real** tokenless submission (a browser whose Turnstile never
solved) scores 3 and still emails, while the known business-credit campaigns score 13–14.

## The open door, and why it stays open

The plugin accepts a tokenless POST at a hard throttle (5/hr/IP) so a real customer is never
lost — and that is exactly the path bulk spam takes, because spam arrives as a raw JSON POST
to `/wp-json/uf/v1/lead`, never a browser. If spam volume becomes a problem, the cheap next
step is a signed page token rendered into the form (HMAC of render time + IP), which kills
direct POSTs and leaves the honeypot and per-IP limits untouched.

## Notes

- SMTP is wired through `phpmailer_init`, not another plugin.
- `wp_uf_leads.turnstile_state` records which path each submission took
  (`passed` / `none-allowed` / `unreachable-allowed` / `off`) — read it before blaming the
  honeypot.
- Never reply to a spam sender: a reply confirms a monitored inbox.
