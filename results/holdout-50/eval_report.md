# Reader eval: rules engine on 50 test bills

| Measure | Result |
|---|---|
| Bills with every field right | 44 of 50 |
| Planted problems caught | 9/9 |
| False alarms (scored problem types) | 4 |
| Passed straight to Tally | 35 |
| Sent to a person | 15 |
| **Silent errors** (wrong field, but passed to Tally) | **0** |
| Problem bills wrongly passed | 0 |
| Time for all bills | 40.1 s |

## By bill type

| Type | Bills | All fields right | Field accuracy |
|---|---|---|---|
| Digital PDF | 21 | 21 | 100% |
| Scanned PDF | 6 | 5 | 99% |
| WhatsApp photo | 23 | 18 | 97% |

## By field

| Field | Accuracy |
|---|---|
| Vendor name | 100% |
| Vendor GSTIN | 98% |
| Buyer GSTIN | 98% |
| Bill number | 98% |
| Bill date | 98% |
| Taxable value | 100% |
| CGST | 96% |
| SGST | 96% |
| IGST | 100% |
| Round off | 100% |
| Total | 100% |
| Line items (count + amounts) | 98% |

## Every bill

| Bill | Type | Wrong fields | Expected problem | Flags raised | Route |
|---|---|---|---|---|---|
| BILL-001 | pdf_digital | - | - | - | Tally |
| BILL-002 | photo_whatsapp | vendor_gstin | - | gstin_invalid | person |
| BILL-003 | pdf_digital | - | - | - | Tally |
| BILL-004 | photo_whatsapp | - | - | - | Tally |
| BILL-005 | pdf_digital | - | - | - | Tally |
| BILL-006 | photo_whatsapp | - | - | - | Tally |
| BILL-007 | pdf_digital | - | total_mismatch | total_mismatch | person |
| BILL-008 | photo_whatsapp | - | - | - | Tally |
| BILL-009 | pdf_scanned | - | - | - | Tally |
| BILL-010 | photo_whatsapp | - | - | - | Tally |
| BILL-011 | pdf_digital | - | - | - | Tally |
| BILL-012 | photo_whatsapp | cgst, sgst, line_items | new_vendor | lines_mismatch, new_vendor, total_mismatch | person |
| BILL-013 | pdf_digital | - | - | - | Tally |
| BILL-014 | photo_whatsapp | - | - | - | Tally |
| BILL-015 | pdf_digital | - | - | - | Tally |
| BILL-016 | photo_whatsapp | - | - | - | Tally |
| BILL-017 | pdf_digital | - | - | - | Tally |
| BILL-018 | pdf_scanned | - | - | - | Tally |
| BILL-019 | pdf_digital | - | gstin_invalid | gstin_invalid | person |
| BILL-020 | photo_whatsapp | - | - | - | Tally |
| BILL-021 | pdf_digital | - | - | - | Tally |
| BILL-022 | photo_whatsapp | - | - | - | Tally |
| BILL-023 | photo_whatsapp | - | duplicate | duplicate | person |
| BILL-024 | photo_whatsapp | invoice_date | - | date_suspicious | person |
| BILL-025 | pdf_digital | - | - | - | Tally |
| BILL-026 | photo_whatsapp | - | - | - | Tally |
| BILL-027 | pdf_digital | - | new_vendor | new_vendor | person |
| BILL-028 | photo_whatsapp | - | - | - | Tally |
| BILL-029 | pdf_scanned | - | - | - | Tally |
| BILL-030 | photo_whatsapp | - | - | - | Tally |
| BILL-031 | pdf_digital | - | tax_type_mismatch | tax_type_mismatch | person |
| BILL-032 | photo_whatsapp | - | - | - | Tally |
| BILL-033 | pdf_digital | - | - | - | Tally |
| BILL-034 | photo_whatsapp | - | - | - | person |
| BILL-035 | pdf_digital | - | - | - | Tally |
| BILL-036 | pdf_scanned | - | - | - | person |
| BILL-037 | pdf_digital | - | - | - | Tally |
| BILL-038 | photo_whatsapp | buyer_gstin | wrong_buyer | wrong_buyer | person |
| BILL-039 | pdf_digital | - | - | - | Tally |
| BILL-040 | photo_whatsapp | cgst, sgst | - | total_mismatch | person |
| BILL-041 | pdf_scanned | invoice_number | - | bill_no_unusual | person |
| BILL-042 | photo_whatsapp | - | - | - | Tally |
| BILL-043 | pdf_digital | - | - | - | Tally |
| BILL-044 | photo_whatsapp | - | new_vendor | new_vendor | person |
| BILL-045 | pdf_digital | - | - | - | Tally |
| BILL-046 | photo_whatsapp | - | lines_mismatch | lines_mismatch | person |
| BILL-047 | pdf_digital | - | - | - | Tally |
| BILL-048 | pdf_scanned | - | - | - | Tally |
| BILL-049 | pdf_digital | - | - | - | Tally |
| BILL-050 | photo_whatsapp | - | - | - | Tally |
