# addons/

Three Odoo 19 Community modules. They are independent: install any subset.

| Module | Depends on | Purpose |
|---|---|---|
| `uptown_invoice_report` | `account` | Client-facing invoice layout: Purchases / Sales Tax / Labor / Total, all labels editable from Settings |
| `uptown_service_board` | `fieldservice` (OCA) | Service Calls list at the top of Field Service, with client/address columns and schedule tracking |
| `uptown_lead_intake` | `crm`, `utm` | Token-authenticated webhook: website form → CRM lead |

## Install shape

- Host directory mounted read-only at `/mnt/extra-addons`, listed in `odoo.conf` `addons_path`.
- `docker exec <ctr> odoo -c /etc/odoo/odoo.conf -d <db> -i <module> --stop-after-init --no-http`
- **Restart the container afterwards** — the running process has not imported the new Python.
- Upgrades are `-u <module>` plus the same restart; bump `version` in `__manifest__.py` when
  fields or views change.

All three are LGPL-3, matching Odoo's convention for server modules.
