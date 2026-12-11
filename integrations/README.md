# integrations/

The two systems that sit either side of Odoo.

| Folder | Direction | Stack |
|---|---|---|
| `wordpress-lead-form/` | website → Odoo (`POST /uptownfixit/lead`) | PHP, WordPress plugin |
| `google-contacts/` | Odoo → Google Contacts (business account) | Python, People API |

Both are deliberately thin: the website never writes the ORM directly, and the contacts
sync is a manual/periodic backfill rather than a two-way sync, because two systems that
both believe they own a phone number will eventually disagree.
