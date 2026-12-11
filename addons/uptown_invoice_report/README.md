# uptown_invoice_report

Rewrites the invoice totals block as four plain rows — **Purchases / Sales Tax / Labor /
Total** — and makes the labels, the total's size and the line amount column editable from
**Settings → Invoicing → Invoice Appearance**. No code edit to change a word.

## What it touches

- `res.company` gains `uf_split_totals`, `uf_label_purchases`, `uf_label_tax`,
  `uf_label_labor`, `uf_line_amount_mode`, `uf_total_font_size`, `uf_terms_font_size`,
  mirrored on `res.config.settings` so they appear as settings.
- `account.report_invoice_document` is inherited, never forked: the `t-call` to
  `account.document_tax_totals` inside `//div[@id='total']` is replaced with explicit rows
  computed from `o.tax_totals` at render time.

## Why it is built this way

Odoo's subtotal rows are keyed by `account.tax.group.preceding_subtotal`, and each
subtotal's base is a *running* total, so no configuration produces a clean
taxable/non-taxable split. The totals also live in the shared sub-template, so an xpath
aimed at `tr.o_total` in the invoice document fails with "cannot be located in parent
view". Replacing the call is the only honest route.

Amounts are never stored: the block cannot drift from the accounting entries.

## Install

Drop into the addons path, `-i uptown_invoice_report`, restart the container. The settings
page appears under Invoicing (Settings → Invoicing → Invoice Appearance).

## Verify

Render any invoice PDF and check the four rows and that the Total is the largest, darkest
element. An unmodified Odoo total row is ~11.5pt body grey; this module's is 17pt at weight
800 with rules above and below.
