# Backups

A business ERP without a restore test is a business with a backup-shaped file. The artefact
here is one tarball, and the restore test is part of the job.

## What goes in the tarball

- `odoo-db.sql` — `pg_dump --no-owner --no-privileges` of the database
- `data/` — the filestore: invoice PDFs, attachments, the company logo
- `config/odoo.conf`
- `addons/` — **the custom modules.** Losing these loses the invoice layout and the lead
  endpoint, and the database alone will not tell you they are gone.
- `docker-compose.yml` and `.env` (secrets stay out of the repo; the tarball is the only
  place they live)

## Why `sudo` is required

The filestore and `odoo.conf` are uid 100; the backup runs as the host user. A plain `tar`
dies with `Permission denied` on `data/.local/share/Odoo/addons`.

## Integrity checks inside the job

- ≥ 200 `CREATE TABLE` statements in the dump (proves a dump, not an empty file)
- ≥ 20 members in the tar
- at least one real invoice string (`INV/`) in the dump — the books are in the file, not just
  the schema

## Restore test (run after any change to the job)

```bash
createdb odoo_restoretest
psql odoo_restoretest -f odoo-db.sql
psql odoo_restoretest -c "select count(*) from account_move; select count(*) from fsm_order;"
psql postgres -c "select pg_terminate_backend(pid) from pg_stat_activity where datname='odoo_restoretest';"
dropdb odoo_restoretest
```

Compare the counts against the live database, not against a number written down months ago.

## Reporting

The suite posts one message per night: green when every job reported success, red when any
job exited without recording a result. **A job that dies silently counts as a failure** —
check that the green message exists for tonight rather than assuming silence means success.
