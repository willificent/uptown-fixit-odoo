#!/usr/bin/env python3
"""Turn a bank CSV line into a statement line and reconcile it against receipts.

    JOURNAL_CODE=BNK DATE=2026-12-05 REF="Zelle Transfer from <payer>" AMOUNT=243.39 APPLY=1 \
    docker exec -e JOURNAL_CODE -e DATE -e REF -e AMOUNT -e APPLY -w /var/lib/odoo/tmpx <ctr> \
      sh -c 'odoo shell -d <db> --no-http --log-level=error < reconcile_statement_line.py'

The statement line auto-posts Dr <bank> / Cr <suspense>. Swapping the suspense credit onto
Outstanding Receipts lets it reconcile against the payment receipts already sitting there,
so the bank account carries the deposit and 101403 empties by the same amount.

An unequal total is a finding, not an error: reconciling a 327.50 credit against 227.50 of
receipts leaves a -100.00 residual — money that arrived without a booking. Leave it open
and say so; do not force it to zero.
"""

import os

APPLY = os.environ.get("APPLY") == "1"
JOURNAL_CODE = os.environ.get("JOURNAL_CODE", "BNK")
DATE = os.environ["DATE"]
REF = os.environ["REF"]
AMOUNT = float(os.environ["AMOUNT"])

bank = env["account.journal"].search([("code", "=", JOURNAL_CODE)], limit=1)
suspense = env["account.account"].search([("code", "=", os.environ.get("SUSPENSE_CODE", "101402"))], limit=1)
receipts = env["account.account"].search([("code", "=", os.environ.get("RECEIPTS_CODE", "101403"))], limit=1)
if not (bank and suspense and receipts):
    raise SystemExit("resolve journal/accounts first: bank=%s suspense=%s receipts=%s"
                     % (bank, suspense, receipts))

print("journal", bank.id, bank.code, "| suspense", suspense.code, "| receipts", receipts.code)

if not APPLY:
    print("DRY RUN — would post %.2f on %s: %s" % (AMOUNT, DATE, REF))
    env.cr.rollback()
    raise SystemExit

sl = env["account.bank.statement.line"].create({
    "journal_id": bank.id, "date": DATE, "payment_ref": REF, "amount": AMOUNT,
})
credit = sl.move_id.line_ids.filtered(lambda l: l.account_id == suspense)
credit.write({"account_id": receipts.id})
open_receipts = env["account.move.line"].search([
    ("account_id", "=", receipts.id), ("reconciled", "=", False),
    ("debit", ">", 0), ("company_id", "=", bank.company_id.id),
])
print("open receipt debits:", [(l.id, l.name[:40], l.debit) for l in open_receipts])
(credit + open_receipts).reconcile()
env.cr.commit()

sl.invalidate_recordset()
print("statement line reconciled:", sl.is_reconciled,
      "| residual left open:", credit.amount_residual)
