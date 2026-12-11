# payments/

`book_offline_payment.py` — record a payment that arrived outside the provider: Zelle,
Venmo, check, cash.

## Inputs

`MOVE_ID`, `METHOD` (default `Zelle`), `AMOUNT` (default: full residual), `PAYMENT_DATE`,
`MEMO`, `APPLY=1`.

## What it does, and why it is the wizard

It creates the payment method line if the journal does not have one, then runs
`account.payment.register` against the invoice. The wizard posts
**Dr Outstanding Receipts / Cr Receivable**, settles the invoice, and leaves the receipt
line open in `101403` until the bank statement line matches it. That open line is the
checkpoint doing its job — report it as *settled on the invoice, waiting for the bank
match*, never as "reconciled".

## The MEMO

Put the rail's own identifiers in it: the transfer id, the bank confirmation number, and
**the name the bank shows**. The payer name in a bank notice is frequently not the CRM name
(a married name, a legal name, a spouse's account). That divergence is what makes a
deposit look like a stranger paying someone else's invoice three weeks later — write it down
the first time you see it.

## Traps

- `account.payment` has no `ref` field; the memo is `memo`.
- An `AMOUNT` above the residual becomes an **unapplied partner credit**, not revenue.
  Book only the invoiced amount and post any surplus separately if the client meant it as
  income.
- Commit the method line before the wizard, and the payment before the note: one shell
  transaction means a late exception rolls back everything, including a payment that looked
  successful.
