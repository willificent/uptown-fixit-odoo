# reconciliation/

`reconcile_statement_line.py` — take a line off the monthly bank CSV and close it against
the receipts it settles.

## Inputs

`JOURNAL_CODE` (default `BNK`), `DATE`, `REF` (exactly as the bank wrote it), `AMOUNT`,
optional `SUSPENSE_CODE` (101402) / `RECEIPTS_CODE` (101403), `APPLY=1`.

## Mechanism

The statement line auto-posts **Dr bank / Cr suspense**. The script moves that credit onto
Outstanding Receipts and reconciles it against the open receipt debits there, so the bank
account carries the deposit and 101403 falls by the same amount.

## Reading the result

- **Unequal is a finding, not a failure.** Reconciling a 327.50 deposit against 227.50 of
  receipts leaves a −100.00 residual: money that arrived without a booking. Leave it open.
- A processor pays out **net** — a 192.50 charge arriving as 186.62 is a fee, not a missing
  deposit. Book the fee; do not match gross to net.
- A wallet (Venmo) is not a bank: receipts sit in the balance and leave in **batches**, so
  one deposit can cover several receipts from two months. Rebuild the running balance from
  the statement's printed opening and closing figures and allocate FIFO.
- A `paid` payment is not necessarily in the bank: read the receipt line, not the label.

## When the money is not business

Personal money mixed into a business deposit gets cleared to equity —
`Dr 101403 / Cr 301000`, with a reference saying what it actually was — never left open and
never deleted.
