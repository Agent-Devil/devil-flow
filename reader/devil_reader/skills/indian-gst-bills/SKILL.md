---
description: How Indian GST vendor bills are laid out and written.
---
- Dates are day-first in India (05/11/2026 is 5 November 2026).
- GSTINs are 15 characters.
- The buyer is the party under Bill To / Billed To / Recipient / To. The vendor issued the bill.
- Round off is negative if printed with a minus.
- Pair each GSTIN with its own party block. Ship To is a delivery address, not proof of who was billed.
  If two possible buyers remain, leave the disputed fields null and name the conflicting labels in notes.
- Use the invoice number and issue date, not the purchase order number, due date or date of dispatch.
  Example: Invoice 007/A dated 05/11/2026, due 20/11/2026 gives invoice_number "007/A" and invoice_date "2026-11-05".
- Copy the printed invoice total, not the outstanding balance after a payment. Do not fill a missing tax with zero.
  Count a tax once: use its printed total if present, not that total plus its component rows. Note any conflict.
- On later pages skip repeated headers and carried-forward subtotals. Keep real repeated item rows. If a page
  appears missing, note it and leave any unseen totals null rather than reconstructing them.
