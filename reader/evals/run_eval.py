"""Run the Reader over the test set and score it against the known right answers.

Usage: python3 evals/run_eval.py TESTSET_DIR OUT_DIR [--engine rules|claude]
Writes OUT_DIR/results/*.json, OUT_DIR/tally_import.xml (passed bills only), OUT_DIR/bills.csv,
OUT_DIR/scores.json and OUT_DIR/eval_report.md
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from devil_reader.reader import Reader, load_config  # noqa: E402
from devil_reader.tally import write_tally_xml, write_csv  # noqa: E402

FIELDS = ["vendor_name", "vendor_gstin", "buyer_gstin", "invoice_number", "invoice_date",
          "taxable_value", "cgst", "sgst", "igst", "round_off", "total", "line_items"]
SCORED_FLAGS = {"total_mismatch", "gstin_invalid", "duplicate", "tax_type_mismatch", "wrong_buyer",
                "lines_mismatch", "new_vendor"}
FIELD_NAMES = {"vendor_name": "Vendor name", "vendor_gstin": "Vendor GSTIN", "buyer_gstin": "Buyer GSTIN",
               "invoice_number": "Bill number", "invoice_date": "Bill date", "taxable_value": "Taxable value",
               "cgst": "CGST", "sgst": "SGST", "igst": "IGST", "round_off": "Round off", "total": "Total",
               "line_items": "Line items (count + amounts)"}


def got_value(r, k):
    if k == "vendor_name":
        return r["vendor"]["name"]
    if k == "vendor_gstin":
        return r["vendor"]["gstin"]
    if k == "buyer_gstin":
        return r["buyer"]["gstin"]
    if k in r["amounts"]:
        return r["amounts"][k]
    return r.get(k)


def same(k, want, got):
    if k == "line_items":
        if len(want) != len(got):
            return False
        return all(abs(w["taxable_value"] - (g["taxable_value"] or 0)) <= 0.01 and w["hsn"] == g["hsn"]
                   for w, g in zip(want, got))
    if isinstance(want, (int, float)):
        return got is not None and abs(want - got) <= 0.01
    if k == "invoice_number":
        n = lambda s: re.sub(r"\s", "", (s or "")).upper()  # noqa: E731
        return n(want) == n(got)
    if k == "vendor_name":
        n = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())  # noqa: E731
        return n(want) == n(got)
    return want == got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("testset")
    ap.add_argument("out")
    ap.add_argument("--engine", default="rules")
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__), "..", "config", "client.json"))
    a = ap.parse_args()
    cfg = load_config(a.config)
    reader = Reader(cfg, engine=a.engine, today=date(2026, 12, 14))
    os.makedirs(os.path.join(a.out, "results"), exist_ok=True)
    truths = sorted(os.listdir(os.path.join(a.testset, "truth")))
    rows, results = [], []
    t0 = time.time()
    for tf in truths:
        truth = json.load(open(os.path.join(a.testset, "truth", tf)))
        t1 = time.time()
        r = reader.read(os.path.join(a.testset, truth["file"]), bill_id=truth["id"])
        r["seconds"] = round(time.time() - t1, 2)
        results.append(r)
        with open(os.path.join(a.out, "results", truth["id"] + ".json"), "w") as fh:
            json.dump(r, fh, indent=2, ensure_ascii=False)
        wrong = [k for k in FIELDS if not same(k, truth[k], got_value(r, k))]
        exp = set(truth["expected_flags"])
        raised = set(r["flags"]) & SCORED_FLAGS
        rows.append({"id": truth["id"], "format": truth["format"], "layout": truth["layout"], "wrong": wrong,
                     "expected_flags": sorted(exp), "raised_flags": sorted(r["flags"]),
                     "missed_flags": sorted(exp - raised), "false_flags": sorted(raised - exp),
                     "needs_human": r["needs_human"], "silent_error": bool(wrong) and not r["needs_human"],
                     "should_stop": bool(exp), "seconds": r["seconds"],
                     "detail": {k: {"want": truth[k], "got": got_value(r, k)} for k in wrong if k != "line_items"}})
        print(truth["id"], truth["format"][:5], "OK " if not wrong else "ERR", ",".join(wrong), "| flags", sorted(r["flags"]),
              "| human" if r["needs_human"] else "| auto", flush=True)
    elapsed = time.time() - t0

    passed = [r for r in results if not r["needs_human"]]
    write_tally_xml(passed, cfg["tally"], os.path.join(a.out, "tally_import.xml"))
    write_csv(results, os.path.join(a.out, "bills.csv"))

    n = len(rows)
    scores = {"engine": a.engine, "bills": n, "seconds_total": round(elapsed, 1)}
    scores["field_accuracy"] = {k: round(sum(k not in r["wrong"] for r in rows) / n, 3) for k in FIELDS}
    by_fmt = {}
    for fmt in ("pdf_digital", "pdf_scanned", "photo_whatsapp"):
        sub = [r for r in rows if r["format"] == fmt]
        if sub:
            by_fmt[fmt] = {"bills": len(sub), "all_fields_right": sum(not r["wrong"] for r in sub),
                           "field_accuracy": round(sum(len(FIELDS) - len(r["wrong"]) for r in sub) / (len(sub) * len(FIELDS)), 3)}
    scores["by_format"] = by_fmt
    scores["bills_all_fields_right"] = sum(not r["wrong"] for r in rows)
    exp_total = sum(len(r["expected_flags"]) for r in rows)
    scores["problems_caught"] = f"{exp_total - sum(len(r['missed_flags']) for r in rows)}/{exp_total}"
    scores["false_flags"] = sum(len(r["false_flags"]) for r in rows)
    scores["auto_passed"] = sum(not r["needs_human"] for r in rows)
    scores["sent_to_human"] = sum(r["needs_human"] for r in rows)
    scores["silent_errors"] = sum(r["silent_error"] for r in rows)
    scores["problem_bills_wrongly_auto_passed"] = sum(r["should_stop"] and not r["needs_human"] for r in rows)
    json.dump({"scores": scores, "bills": rows}, open(os.path.join(a.out, "scores.json"), "w"), indent=2, default=str)
    write_report(scores, rows, os.path.join(a.out, "eval_report.md"))
    print(json.dumps(scores, indent=2))


def write_report(s, rows, path):
    L = [f"# Reader eval: {s['engine']} engine on {s['bills']} test bills", ""]
    L += ["| Measure | Result |", "|---|---|",
          f"| Bills with every field right | {s['bills_all_fields_right']} of {s['bills']} |",
          f"| Planted problems caught | {s['problems_caught']} |",
          f"| False alarms (scored problem types) | {s['false_flags']} |",
          f"| Passed straight to Tally | {s['auto_passed']} |",
          f"| Sent to a person | {s['sent_to_human']} |",
          f"| **Silent errors** (wrong field, but passed to Tally) | **{s['silent_errors']}** |",
          f"| Problem bills wrongly passed | {s['problem_bills_wrongly_auto_passed']} |",
          f"| Time for all bills | {s['seconds_total']} s |", ""]
    L += ["## By bill type", "", "| Type | Bills | All fields right | Field accuracy |", "|---|---|---|---|"]
    names = {"pdf_digital": "Digital PDF", "pdf_scanned": "Scanned PDF", "photo_whatsapp": "WhatsApp photo"}
    for k, v in s["by_format"].items():
        L.append(f"| {names[k]} | {v['bills']} | {v['all_fields_right']} | {v['field_accuracy']:.0%} |")
    L += ["", "## By field", "", "| Field | Accuracy |", "|---|---|"]
    for k, v in s["field_accuracy"].items():
        L.append(f"| {FIELD_NAMES[k]} | {v:.0%} |")
    L += ["", "## Every bill", "", "| Bill | Type | Wrong fields | Expected problem | Flags raised | Route |", "|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['id']} | {r['format']} | {', '.join(r['wrong']) or '-'} | {', '.join(r['expected_flags']) or '-'} | "
                 f"{', '.join(r['raised_flags']) or '-'} | {'person' if r['needs_human'] else 'Tally'}{' (SILENT ERROR)' if r['silent_error'] else ''} |")
    with open(path, "w") as fh:
        fh.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
