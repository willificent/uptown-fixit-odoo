#!/usr/bin/env python3
"""Record an offline payment (Zelle, Venmo, check, cash) against an invoice.

    MOVE_ID=40 METHOD=Zelle AMOUNT=243.39 PAYMENT_DATE=2026-12-05 \
    MEMO="Zelle ABC123 / bank conf 999888777 - payer name as shown" APPLY=1 \
    docker exec -e MOVE_ID -e METHOD -e AMOUNT -e PAYMENT_DATE -e MEMO -e APPLY \
      -w /var/lib/odoo/tmpx <ctr> sh -c 'odoo shell -d <db> --no-http --log-level=error < book_offline_payment.py'

Why the wizard and not a hand-built reconciliation: account.payment.register posts
Dr Outstanding Receipts / Cr Receivable, updates payment_state, and leaves the receipt
line open in 101403 until the bank statement line matches. That open line is the
checkpoint, not a bug.

The MEMO must carry the rail's own identifiers (transfer id, bank confirmation, the name
the bank shows). Client name plus amount is not unique enough a month later.
"""

import os

APPLY = os.environ.get("APPLY") == "1"
MOVE_ID = int(os.environ["MOVE_ID"])
METHOD = os.environ.get("METHOD", "Zelle")
PAYMENT_DATE = os.environ.get("PAYMENT_DATE")
MEMO = os.environ["MEMO"]

move = env["account.move"].browse(MOVE_ID)
print("INVOICE:", move.name, move.state, move.payment_state, "| residual", move.amount_residual)
amount = float(os.environ.get("AMOUNT") or move.amount_residual)

if not APPLY:
    print("DRY RUN — would book %.2f by %s on %s" % (amount, METHOD, PAYMENT_DATE))
    env.cr.rollback()
    raise SystemExit

bank = env["account.journal"].search(
    [("type", "=", "bank"), ("company_id", "=", move.company_id.id)], limit=1)
Method = env["account.payment.method"].search([("code", "=", "manual")], limit=1)
line = env["account.payment.method.line"].sudo().search(
    [("journal_id", "=", bank.id), ("name", "=", METHOD)], limit=1)
if not line:
    line = env["account.payment.method.line"].sudo().create({
        "name": METHOD, "journal_id": bank.id, "payment_method_id": Method.id,
    })
    env.cr.commit()
print("journal", bank.code, "| method line", line.id, METHOD)

wiz = env["account.payment.register"].with_context(
    active_model="account.move", active_ids=move.ids).create({
        "journal_id": bank.id, "payment_method_line_id": line.id,
        "amount": amount, "payment_date": PAYMENT_DATE, "communication": MEMO,
    })
pay = wiz._create_payments()
env.cr.commit()

print("PAYMENT:", pay.id, pay.name, pay.state, pay.amount, pay.date, "| memo:", pay.memo)
for l in pay.move_id.line_ids:
    print("   ", l.account_id.code, l.account_id.name, "| D", l.debit, "C", l.credit,
          "| reconciled", l.reconciled)
move.invalidate_recordset()
print("AFTER:", move.name, move.payment_state, "| residual", move.amount_residual)
print("NOTE: settled on the invoice; still in Outstanding Receipts until the bank matches.")
