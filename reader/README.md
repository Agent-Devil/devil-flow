# Devil.ai Reader demo: vendor bills to Tally-ready data

First version of the **Reader** agent, the first step of the "vendor bills to payment" operation
(Reader → Matcher → Approver → Data sync to Tally → Reminder → Reporter).

It takes an Indian GST vendor bill (digital PDF, scanned PDF, or a WhatsApp photo), pulls out the fields,
checks them, and either passes the bill to a Tally import file or stops it for a person with a plain reason.

Everything here ran inside the project. Nothing was sent to any outside service.

## What is in this folder

| Path | What it is |
|---|---|
| `testset/out/bills/` | **The 50 test bills**: 21 digital PDFs, 6 scanned PDFs, 23 WhatsApp-style phone photos |
| `testset/out/truth/` | The right answer for each bill (JSON), including which problem it should be stopped for |
| `testset/out/index.csv` | One-line summary of every test bill |
| `devil_reader/` | The Reader: `extract.py` (PDF text / OCR), `parse.py` (fields), `reader.py` (checks, human gate, fixed JSON), `tally.py` (Tally XML + CSV), `llm.py` (Claude engine, not run yet), `agents/` and `skills/` (what that engine is told: who it is, its rules, and what it knows about bills) |
| `config/client.json` | The client profile: their GSTIN, vendor master (as it would come from Tally), Tally ledger names |
| `evals/run_eval.py` | Runs the Reader on a test set and scores it (offline) |
| `app/main.py`, `Dockerfile` | The Reader as a web service (upload a bill, get JSON + Tally XML). Hosting is set in the repo's root `render.yaml` (service `devil-reader`, root directory `reader/`) |
| `../.github/workflows/reader-live-test.yml` | On every push that touches `reader/`, GitHub builds this Docker image, starts it and runs `evals/live_test.py` against it; the report is on the run page |
| `evals/live_test.py` | Tests a **deployed** Reader over HTTP: accuracy, speed, cost, many-at-once, bad and oversized files |
| `DEPLOY.md` | Step-by-step deploy on Render and how to run the live test |
| `results/main-50/` | Results on the 50 bills: `eval_report.md`, `bills.csv`, `tally_import.xml`, one JSON per bill |
| `results/fresh-50/` | Results on a second set of 50 bills the Reader was never tuned on (the honest number) |
| `results/holdout-50/` | Results on a third set (used once to find two bugs, so no longer "untouched") |

## Results

| | Main 50 (tuned on) | **Fresh 50 (untouched)** |
|---|---|---|
| Bills with every field right | 49 | **45** |
| Digital PDFs, every field right | 21 of 21 | **21 of 21** |
| Scanned PDFs, every field right | 6 of 6 | **6 of 6** |
| WhatsApp photos, every field right | 22 of 23 | **18 of 23** |
| Planted problems caught (wrong total, bad GSTIN, duplicate, IGST vs CGST, wrong buyer, line error, new vendor) | 9 of 9 | **8 of 9** on first run, 9 of 9 after one fix |
| False alarms | 0 | 2 |
| Passed straight to the Tally file | 40 | 36 |
| **Silent errors** (a wrong field that still went to Tally) | **0** | **0** |
| Time per bill | under 1 second, no API cost | same |

The number that matters most is **silent errors**: every bill the Reader got wrong was stopped for a person,
never posted. The cost is that about 1 in 4 bills still goes to a person, mostly blurry photos.

The one miss on the fresh set: a bill sent twice (once as PDF, once as photo) where the first copy's bill
number could not be read, so the duplicate check had nothing to compare. Fixed by also matching
vendor + date + total; that fix is in the code now.

## The fixed output (what the next agent gets)

Each bill becomes one JSON (`schema_version: reader.vendor_bill.v1`): vendor (name as the Tally ledger, GSTIN, state),
buyer, bill number, date, intra/inter-state, line items (HSN, qty, rate, GST %, amount), amounts
(taxable, CGST, SGST, IGST, round off, total), every check with pass/fail and a reason,
`flags`, `needs_human`, `human_reasons`, and `guesses` (any value the Reader corrected, and why).

## Checks the Reader runs (the human gate)

Stops the bill when: a required field is missing · vendor GSTIN fails its checksum · vendor not in the vendor master ·
bill addressed to someone else's GSTIN · same-state vendor charged IGST (or other-state charged CGST/SGST) ·
CGST ≠ SGST · total does not add up to the paisa · lines don't add up · same bill seen before (by number, or by vendor+date+total) ·
bill number doesn't match the vendor's usual format · date in the future or over 400 days old ·
GSTIN unreadable and filled from the vendor master · photo OCR confidence under 80%.

## How to run

```
sudo apt install tesseract-ocr        # Mac: brew install tesseract
cd reader                              # every command below runs from the reader/ folder
pip install -r requirements-dev.txt
python3 testset/generate.py testset/out            # rebuild the 50 bills (same seed = same bills)
python3 testset/generate.py testset/fresh 4242     # any other number = a new set of 50
python3 evals/run_eval.py testset/out results/main-50
python3 -m devil_reader.cli /path/to/real/bills out/   # read a folder of real bills
```

## Guesses and limits (please read)

1. **The test bills are synthetic.** I drew them in 4 layouts (classic GST invoice, modern invoice, kirana-style memo,
   service invoice) and made the photos by tilting, shading, blurring and compressing them the way WhatsApp does.
   Real bills are messier: handwriting, stamps over text, folded paper, multi-page bills, Hindi/Telugu text,
   e-invoice QR codes. Expect real-world numbers to be lower until we test on real bills.
2. **All companies and GSTINs are made up** (GSTINs have valid checksums but belong to no one).
   GST rates on the bills are illustrative, not tax advice.
3. **The Tally file has not been imported into Tally.** It follows the common Tally Prime XML import format
   and every voucher balances, but ledger names ("Purchase GST 18%", "Input CGST", …) are guesses
   to be matched to the client's own ledgers in `config/client.json`.
4. **Vendor memory is assumed.** The Reader uses the client's vendor list (name, GSTIN) and the usual shape of each
   vendor's bill numbers, which in real use we would read from their Tally and past bills.
5. **The Claude engine (`llm.py`) is written but has never been run**, because it sends bills outside the project
   and costs money. It returns the same fields and goes through the same checks. It should do much better on
   messy real photos than this rule engine; the eval will tell us.
6. The rule engine was tuned while looking at the main 50 bills, which is why the "fresh 50" column is the honest one.
