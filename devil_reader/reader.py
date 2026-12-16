"""Reader agent: bill file -> fixed JSON (schema reader.vendor_bill.v1) + checks + human gate."""
import json
import re
from datetime import date, timedelta

from . import gstin as G
from .extract import read_file
from .parse import parse

SCHEMA_VERSION = "reader.vendor_bill.v1"
MIN_OCR_CONFIDENCE = 0.80


def _norm_inv(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper()).replace("O", "0")


class Reader:
    def __init__(self, config, engine="rules", today=None):
        self.cfg = config
        self.client = config["client"]
        self.master = config["vendor_master"]
        self.engine = engine
        self.today = today or date.today()
        self.seen = {}  # (vendor gstin, invoice no) -> bill id; in production this is a lookup in Tally
        self.seen_amounts = {}  # (vendor gstin, date, total) -> bill id; catches a re-sent bill whose number was unreadable

    def read(self, path, bill_id=None):
        if self.engine == "claude":
            from .llm import extract_with_claude
            fields = extract_with_claude(path, self.client)
            vrec = {v["gstin"]: v for v in self.master}.get(fields.get("vendor_gstin") or "")
            if vrec:
                fields["vendor_name"] = vrec["ledger_name"]  # use the client's Tally ledger name
            src = {"file": path, "method": "claude_vision", "ocr_confidence": None, "engine": "claude",
                   "model": fields.get("model"), "usage": fields.get("usage")}
        else:
            text = read_file(path)
            ocr = text["method"] == "ocr"
            fields = parse(text["lines"], self.client, self.master, ocr=ocr)
            if ocr and any(fields.get(k) in (None, "") for k in ("vendor_gstin", "invoice_number", "invoice_date", "total")):
                # second look with a different page-layout setting; only fills what is missing
                alt_text = read_file(path, psm=4)
                alt = parse(alt_text["lines"], self.client, self.master, ocr=True)
                for k in ("vendor_gstin", "vendor_name", "buyer_gstin", "buyer_name", "invoice_number", "invoice_date", "total", "taxable_value"):
                    if fields.get(k) in (None, "") and alt.get(k) not in (None, ""):
                        fields[k] = alt[k]
                        fields["notes"].append(f"{k} taken from a second OCR pass")
            src = {"file": path, "method": text["method"], "ocr_confidence": text["ocr_confidence"], "engine": "rules",
                   "pages": text.get("pages", 1)}
        return self.check(fields, src, bill_id or path)

    # ------------------------------------------------------------ checks
    def check(self, f, src, bill_id):
        tol = self.cfg["rules"]["amount_tolerance"]
        checks, flags, reasons = [], [], []

        def add(cid, ok, detail, flag=None):
            checks.append({"id": cid, "ok": bool(ok), "detail": detail})
            if not ok and flag:
                flags.append(flag)

        required = ["vendor_gstin", "invoice_number", "invoice_date", "taxable_value", "total"]
        missing = [k for k in required if f.get(k) in (None, "")]
        add("required_fields", not missing, "missing: " + ", ".join(missing) if missing else "all present",
            "missing_fields")

        vg = f.get("vendor_gstin")
        master_by_g = {v["gstin"]: v for v in self.master}
        if vg:
            add("vendor_gstin_valid", G.is_valid(vg), f"{vg} checksum " + ("ok" if G.is_valid(vg) else "FAILS"),
                "gstin_invalid")
            if G.is_valid(vg):
                known = vg in master_by_g
                add("vendor_in_master", known, "found in vendor master" if known else "not in vendor master",
                    "new_vendor")
        vrec = master_by_g.get(vg or "")
        if vrec and vrec.get("bill_no_pattern") and f.get("invoice_number"):
            ok = re.fullmatch(vrec["bill_no_pattern"], f["invoice_number"]) is not None
            add("bill_no_usual_shape", ok, f"bill number {f['invoice_number']} " +
                ("matches" if ok else "does not match") + " this vendor's usual format", "bill_no_unusual")
        if f.get("vendor_gstin_from_master"):
            reasons.append("vendor GSTIN could not be read on the bill (filled from vendor master)")
        bg = f.get("buyer_gstin")
        if bg:
            add("buyer_is_client", bg == self.client["gstin"],
                f"buyer GSTIN {bg} vs client {self.client['gstin']}", "wrong_buyer")

        vstate = vg[:2] if vg else None
        intra = vstate == self.client["state_code"] if vstate else None
        if intra is not None:
            if intra:
                ok = (f.get("igst") or 0) == 0
                add("tax_type", ok, "same state: expect CGST+SGST" + ("" if ok else ", but IGST charged"),
                    "tax_type_mismatch")
                if ok and (f.get("cgst") or f.get("sgst")):
                    add("cgst_equals_sgst", abs((f.get("cgst") or 0) - (f.get("sgst") or 0)) <= tol,
                        f"CGST {f.get('cgst')} vs SGST {f.get('sgst')}", "tax_split_mismatch")
            else:
                ok = not (f.get("cgst") or f.get("sgst"))
                add("tax_type", ok, "other state: expect IGST" + ("" if ok else ", but CGST/SGST charged"),
                    "tax_type_mismatch")

        if f.get("taxable_value") is not None and f.get("total") is not None:
            calc = round((f["taxable_value"] or 0) + (f.get("cgst") or 0) + (f.get("sgst") or 0) +
                         (f.get("igst") or 0) + (f.get("round_off") or 0), 2)
            add("total_adds_up", abs(calc - f["total"]) <= self.cfg["rules"].get("total_tolerance", 0.05),
                f"taxable + taxes + round off = {calc:.2f}, printed total = {f['total']:.2f}", "total_mismatch")

        items = f.get("line_items") or []
        if items:
            bad = [i + 1 for i, x in enumerate(items)
                   if x.get("qty") and x.get("rate") and abs(x["qty"] * x["rate"] - x["taxable_value"]) > tol]
            s = round(sum(x["taxable_value"] or 0 for x in items), 2)
            sum_ok = f.get("taxable_value") is None or abs(s - f["taxable_value"]) <= tol
            detail = []
            if bad:
                detail.append(f"qty x rate != amount on line(s) {bad}")
            if not sum_ok:
                detail.append(f"lines sum to {s:.2f} but taxable value is {f['taxable_value']:.2f}")
            add("lines_add_up", not bad and sum_ok, "; ".join(detail) or "lines agree", "lines_mismatch")
        else:
            reasons.append("no line items read")

        key = (vg, _norm_inv(f.get("invoice_number")))
        if vg and f.get("invoice_number"):
            prev = self.seen.get(key)
            add("not_duplicate", prev is None, f"same vendor + bill number as {prev}" if prev else "first time seen",
                "duplicate")
            self.seen.setdefault(key, bill_id)

        akey = (vg, f.get("invoice_date"), f.get("total"))
        if vg and f.get("invoice_date") and f.get("total"):
            prev = self.seen_amounts.get(akey)
            if prev and "duplicate" not in flags:
                add("not_duplicate_by_amount", False, f"same vendor, date and total as {prev}", "duplicate")
            self.seen_amounts.setdefault(akey, bill_id)

        if f.get("invoice_date"):
            d = date.fromisoformat(f["invoice_date"])
            ok = self.today - timedelta(days=self.cfg["rules"]["max_bill_age_days"]) <= d <= self.today
            add("date_sensible", ok, f"bill date {d}", "date_suspicious")

        if (src.get("pages") or 1) > 1 and src.get("engine") == "rules":
            reasons.append(f"PDF has {src['pages']} pages; the rule engine reads only page 1")
        conf = src.get("ocr_confidence")
        if conf is not None and conf < MIN_OCR_CONFIDENCE:
            reasons.append(f"photo hard to read (OCR confidence {conf:.0%})")

        reasons = [c["detail"] for c in checks if not c["ok"]] + reasons
        result = {
            "schema_version": SCHEMA_VERSION,
            "bill_id": bill_id,
            "source": src,
            "vendor": {"name": f.get("vendor_name"), "gstin": vg, "state_code": vstate,
                       "in_master": bool(vg and vg in master_by_g)},
            "buyer": {"name": f.get("buyer_name"), "gstin": bg},
            "invoice_number": f.get("invoice_number"),
            "invoice_date": f.get("invoice_date"),
            "supply_type": None if intra is None else ("intra" if intra else "inter"),
            "line_items": items,
            "amounts": {k: f.get(k) for k in ("taxable_value", "cgst", "sgst", "igst", "round_off", "total")},
            "checks": checks,
            "flags": sorted(set(flags)),
            "needs_human": bool(flags or reasons),
            "human_reasons": reasons,
            "guesses": f.get("notes", []),
        }
        return result


def load_config(path):
    with open(path) as fh:
        return json.load(fh)
