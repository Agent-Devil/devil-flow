"""Rule-based field parser: text lines -> bill fields. Works offline, no AI model.

This is the cheap first engine. The Claude engine (llm.py) is the planned main engine for messy bills;
both produce the same output shape and go through the same checks.
"""
import re
from datetime import date

from . import gstin as G
from .money import parse_amount

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

# amounts with 2 decimals, Indian or western commas; optional currency marks OCR may garble (₹ -> %, #, ¥)
MONEY = r"-?(?:₹|Rs\.?|INR|%|#|¥|€|£|\$)?\s?\d{1,3}(?:,\s?\d{2,3})*\.\d{2}|-?\d+\.\d{2}"
MONEY_RE = re.compile(MONEY)
PCT_RE = re.compile(r"@?\s*\d{1,2}(?:\.\d{1,2})?\s*%")


def money_values(line: str):
    clean = PCT_RE.sub(" ", line)
    vals = []
    for m in MONEY_RE.finditer(clean):
        tok = re.sub(r"^(-?)(₹|Rs\.?|INR|%|#|¥|€|£|\$)\s?", r"\1", m.group(0)).replace(" ", "")
        v = parse_amount(tok)
        if v is not None:
            vals.append(v)
    return vals


def parse_date(s: str):
    d = _parse_date(s)
    return d if d and 2000 <= d.year <= 2099 else None


def _parse_date(s: str):
    s = s.strip()
    m = re.search(r"\b(\d{1,2})\s*[-/. ]\s*([A-Za-z]{3})[A-Za-z]*\s*[-/., ]\s*(\d{2,4})\b", s)
    if m:
        d, mon, y = int(m.group(1)), MONTHS.get(m.group(2).lower()[:3]), int(m.group(3))
        if mon:
            y = y + 2000 if y < 100 else y
            try:
                return date(y, mon, d)
            except ValueError:
                return None
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"\b(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{2,4})\b", s)
    if m:  # Indian order: day / month / year
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        try:
            return date(y, mo, d)
        except ValueError:
            return None
    return None


INV_LABEL = re.compile(r"(?:\w*o[il1]ce\s*(?:no\.?|number|#|dt\b|H\b|4\b)|inv\.?\s*no\.?|bill\s*no\.?)\s*[:.]?\s*[:]?\s*", re.I)
DATE_LABELS = [r"\w*o[il1]ce\s*dat[ae]", r"\bdated\b", r"\bdt\b\.?", r"(?<!due )\bdate\b"]

TOTAL_LABELS = [r"grand\s*total", r"net\s*amount", r"\bn\w{1,2}\s*amount", r"total\s*invoice\s*value", r"invoice\s*total",
                r"total\s*\(inr\)", r"net\s*payable", r"total\s*amount", r"amount\s*payable"]
TAXABLE_LABELS = [r"total\s*taxable\s*value", r"taxable\s*(?:value|amt|amount)", r"sub\s*-?\s*total",
                  r"amount\s*before\s*tax"]
ROUND_LABELS = [r"round\s*-?\s*off", r"rounding", r"r\s*/\s*o\s*f\s*f?"]


def _find_label_amount(lines, patterns, start=0):
    """Last money value on the first line matching any pattern (or on the next line if the label stands alone)."""
    for pat in patterns:
        rx = re.compile(pat, re.I)
        for i in range(start, len(lines)):
            if rx.search(lines[i]):
                after = lines[i][rx.search(lines[i]).end():]
                vals = money_values(after)
                if not vals and i + 1 < len(lines):
                    vals = money_values(lines[i + 1])
                    if vals and re.search(r"[A-Za-z]{3,}", re.sub(MONEY, "", lines[i + 1])):
                        vals = []
                if vals:
                    return vals[-1], i
    return None, None


def _hamming(a, b):
    return sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b))


def _find_gstins(lines, known=(), ocr=False):
    """All GSTIN-like strings, in order of appearance, repaired for OCR slips.
    For OCR text only, a reading that fails its checksum but is within 2 edits of a GSTIN we already
    know (the client's own, or a vendor in the master) is snapped to it. Digital PDFs are never changed."""
    found = []

    def accept(raw, i):
        for cand in ([raw[:15], raw[:16], raw[:14]] if ocr else [raw[:15]]):
            fixed = G.repair(cand) if len(cand) == 15 else cand
            if ocr and not G.is_valid(fixed):
                near = [k for k in known if _lev(k, cand) <= 2]
                if len(near) == 1:
                    fixed = near[0]
            if re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]", fixed):
                if fixed not in [f for f, _ in found]:
                    found.append((fixed, i))
                return True
        return False

    for i, ln in enumerate(lines):
        up = ln.upper()
        lab = re.search(r"GSTIN(?:\s*/\s*UIN)?\s*[:.]?", up)
        if lab:  # text right after the label, spaces squeezed out (OCR often splits the number)
            raw = re.sub(r"[^0-9A-Z]", "", up[lab.end():lab.end() + 24])
            if accept(raw, i):
                continue
        up = re.sub(r"GSTIN|UIN", lambda m: " " * len(m.group(0)), up)
        for m in re.finditer(r"(?<![0-9A-Z])[0-9A-Z]{2}\s?[A-Z0-9]{5}\s?[0-9A-Z]{4}\s?[A-Z0-9]{4}(?![0-9A-Z])", up):
            accept(m.group(0).replace(" ", ""), i)
    return found


def _lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def parse(lines, client, vendor_master, ocr=False):
    out = {"vendor_name": None, "vendor_gstin": None, "buyer_name": None, "buyer_gstin": None,
           "invoice_number": None, "invoice_date": None, "line_items": [],
           "taxable_value": None, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "round_off": 0.0, "total": None,
           "notes": []}

    # ---- GSTINs: buyer is the client (we know their GSTIN); vendor is the other one
    known = [client["gstin"]] + [v["gstin"] for v in vendor_master]
    gs = _find_gstins(lines, known, ocr)
    client_g = client["gstin"]
    others = [g for g, _ in gs if g != client_g]
    buyer_i = next((i for i, ln in enumerate(lines) if re.search(r"bill(?:ed)?\s*to|recipient|^\s*to\s*[:.]", ln, re.I)), None)
    if client_g in [g for g, _ in gs]:
        out["buyer_gstin"] = client_g
        out["vendor_gstin"] = others[0] if others else None
    elif len(gs) >= 2:
        out["vendor_gstin"], out["buyer_gstin"] = gs[0][0], gs[1][0]
    elif gs:
        if buyer_i is not None and gs[0][1] > buyer_i:
            out["buyer_gstin"] = gs[0][0]  # the only GSTIN read sits in the "Bill To" block
        else:
            out["vendor_gstin"] = gs[0][0]

    # ---- vendor name: from the vendor master by GSTIN, else the top line of the bill
    vm = {v["gstin"]: v for v in vendor_master}
    vg = out["vendor_gstin"]
    if vg and vg in vm:
        out["vendor_name"] = vm[vg]["ledger_name"]
        out["vendor_master_match"] = "gstin"
    else:
        top = None
        for ln in lines[:4]:
            cand = re.split(r"\s{3,}", ln)[0].strip(" |:-")
            if len(cand) >= 4 and not re.search(r"tax\s*invoice|^invoice$|gstin|original", cand, re.I):
                top = cand
                break
        # fuzzy match the top line against vendor names (helps when the GSTIN is misprinted)
        best, best_score = None, 0.0
        if top:
            tw = set(re.findall(r"[a-z]{3,}", top.lower()))
            for v in vendor_master:
                vw = set(re.findall(r"[a-z]{3,}", v["ledger_name"].lower()))
                score = len(tw & vw) / max(1, len(vw))
                if score > best_score:
                    best, best_score = v, score
        if best and best_score >= 0.6:
            out["vendor_name"] = best["ledger_name"]
            out["vendor_master_match"] = "name"
            if not out["vendor_gstin"]:
                out["vendor_gstin"] = best["gstin"]
                out["vendor_gstin_from_master"] = True
                out["notes"].append("vendor GSTIN not readable on the bill; filled from the vendor master by name")
        else:
            out["vendor_name"] = top.title() if top and top.isupper() else top
            out["vendor_master_match"] = None

    # ---- buyer name: line after "Bill To / Billed To / Recipient", or "To:" line
    for i, ln in enumerate(lines):
        m = re.search(r"^\s*to\s*[:.]\s*(.+)", ln, re.I)
        if m:
            out["buyer_name"] = re.split(r"\s{3,}", m.group(1))[0].strip()
            break
        if re.search(r"bill(?:ed)?\s*to|recipient", ln, re.I) and i + 1 < len(lines):
            out["buyer_name"] = re.split(r"\s{3,}", lines[i + 1])[0].strip()
            break

    # ---- invoice number
    for ln in lines:
        m = INV_LABEL.search(ln)
        if m:
            rest = ln[m.end():].lstrip(" :.")
            tok = re.split(r"\s{2,}|\s(?=dt|date)", rest, flags=re.I)[0].strip()
            tok = tok.split(" ")[0] if tok else tok
            if tok and re.search(r"\d", tok) and not parse_date(tok):
                out["invoice_number"] = tok.strip(".,;:|")
                break

    # memory: if we know this vendor's bill-number prefix from past bills, fix OCR slips in it
    vrec = vm.get(out["vendor_gstin"] or "")
    if ocr and vrec and vrec.get("bill_no_prefix") and out["invoice_number"]:
        pre = vrec["bill_no_prefix"]
        inv = out["invoice_number"]
        best = min(range(max(1, len(pre) - 2), len(pre) + 3), key=lambda k: _lev(inv[:k].upper(), pre.upper()))
        if inv[:best] != pre and _lev(inv[:best].upper(), pre.upper()) <= 2:
            out["invoice_number"] = pre + inv[best:]
            out["notes"].append(f"bill number prefix corrected to this vendor's usual '{pre}' (OCR read '{inv[:best]}')")

    # ---- invoice date
    for lab in DATE_LABELS:
        rx = re.compile(lab, re.I)
        for ln in lines:
            m = rx.search(ln)
            if m and not re.search(r"due\s*date", ln[max(0, m.start() - 5):m.end()], re.I):
                d = parse_date(ln[m.end():])
                if d:
                    out["invoice_date"] = d.isoformat()
                    break
        if out["invoice_date"]:
            break

    if not out["invoice_date"]:
        for ln in lines[:10]:
            if re.search(r"due", ln, re.I):
                continue
            d = parse_date(ln)
            if d:
                out["invoice_date"] = d.isoformat()
                out["notes"].append("bill date taken from an unlabelled date near the top")
                break

    # ---- summary amounts
    out["total"], total_i = _find_label_amount(lines, TOTAL_LABELS)
    out["taxable_value"], tax_i = _find_label_amount(lines, TAXABLE_LABELS)
    ro, _ = _find_label_amount(lines, ROUND_LABELS, start=tax_i or 0)
    out["round_off"] = ro or 0.0
    summary_start = tax_i if tax_i is not None else 0
    summary_end = total_i if total_i is not None else len(lines)
    for kind in ("cgst", "sgst", "igst"):
        s = 0.0
        for ln in lines[summary_start:summary_end + 1]:
            if re.search(rf"\b{kind}\b", ln, re.I) and not re.search(r"gstin", ln, re.I):
                k = re.search(rf"\b{kind}\b", ln, re.I)
                vals = money_values(ln[k.end():])
                if vals:
                    s += vals[-1]
        out[kind] = round(s, 2)
    if out["total"] and out["taxable_value"] is not None and abs(out["round_off"]) >= 1:
        ro = round(out["total"] - (out["taxable_value"] + out["cgst"] + out["sgst"] + out["igst"]), 2)
        if abs(ro) < 1:
            out["notes"].append(f"round off read as {out['round_off']:.2f} (round off is always under 1 rupee); set to {ro:.2f} so the bill adds up")
            out["round_off"] = ro
    if ocr and out["total"] and out["taxable_value"] is not None and out["round_off"]:
        base = out["taxable_value"] + out["cgst"] + out["sgst"] + out["igst"]
        if abs(base + out["round_off"] - out["total"]) > 0.05 and abs(base - out["round_off"] - out["total"]) <= 0.05:
            out["notes"].append(f"round off sign flipped to {-out['round_off']:.2f} (minus sign lost in the photo)")
            out["round_off"] = round(-out["round_off"], 2)
    if ocr and out["total"] and out["taxable_value"] is not None:
        calc = round(out["taxable_value"] + out["cgst"] + out["sgst"] + out["igst"] + out["round_off"], 2)
        t = out["total"]
        st = f"{t:.2f}"
        if abs(calc - t) > 1 and len(st) > 4:
            alt = float(st[1:])
            if abs(calc - alt) <= 1:
                out["total"] = alt
                out["notes"].append(f"total read as {t:.2f}; the leading '{st[0]}' was the rupee sign misread, corrected to {alt:.2f} because it then adds up")
    if out["total"] is None:
        allv = [v for ln in lines for v in money_values(ln)]
        if allv:
            out["total"] = max(allv)
            out["notes"].append("total guessed as the largest amount on the bill")

    # ---- line items: rows between the table header and the taxable line that carry an HSN and an amount
    hdr = next((i for i, ln in enumerate(lines) if re.search(r"\b(hsn|sac)\b", ln, re.I) and
                re.search(r"amount|amt|qty|rate|price", ln, re.I)), None)
    if hdr is None:
        hdr = next((i for i, ln in enumerate(lines) if re.search(r"\bitem\b|particulars|description", ln, re.I)), -1)
    end = tax_i if tax_i is not None else len(lines)
    i = hdr + 1
    while i < end:
        ln = lines[i]
        vals = money_values(ln)
        cands = list(re.finditer(r"(?<![\d,.\w])(\d{4}|\d{6}|\d{8})(?![\d,.%\w])", PCT_RE.sub(lambda m: " " * len(m.group(0)), ln.replace("HSN", "   "))))
        hsn_m = cands[0] if cands else None
        if vals and hsn_m:
            item = {"description": None, "hsn": hsn_m.group(1), "qty": None, "unit": None, "rate": None,
                    "gst_rate": None, "taxable_value": vals[-1]}
            pre = ln[:ln.find(hsn_m.group(1))]
            pre = re.sub(r"^\s*\d{1,2}\s+", "", pre).replace("HSN", "").strip(" |")
            if len(re.sub(r"[^A-Za-z]", "", pre)) >= 3:
                item["description"] = pre.strip()
            elif i - 1 > hdr and not money_values(lines[i - 1]):
                item["description"] = lines[i - 1].strip()
            post = PCT_RE.sub(" ", ln[ln.find(hsn_m.group(1)) + len(hsn_m.group(1)):])
            rate_m = re.search(r"(\d{1,2}(?:\.\d)?)\s*%", ln)
            if rate_m:
                item["gst_rate"] = float(rate_m.group(1))
            q = re.search(r"(?<![\d,.])(\d+(?:\.\d+)?)\s*([A-Za-z]{2,5})?\s+(?=[\d,]+\.\d{2})", post)
            if q and len(vals) >= 2:
                item["qty"] = float(q.group(1))
                item["unit"] = q.group(2).upper() if q.group(2) else None
                item["rate"] = vals[-2]
            # service layout: "(10 SET x 4,425.00, GST 18%)" on the next line
            if i + 1 < end:
                m2 = re.search(r"\(?\s*(\d+(?:\.\d+)?)\s+([A-Za-z]{2,5})\s*[xX×]\s*([\d,]+\.\d{2})", lines[i + 1])
                if m2:
                    item["qty"], item["unit"] = float(m2.group(1)), m2.group(2).upper()
                    item["rate"] = parse_amount(m2.group(3))
                    r2_ = re.search(r"GST\s*(\d{1,2})\s*%", lines[i + 1], re.I)
                    if r2_:
                        item["gst_rate"] = float(r2_.group(1))
                    i += 1
            out["line_items"].append(item)
        i += 1
    if out["taxable_value"] is None and out["line_items"]:
        out["taxable_value"] = round(sum(x["taxable_value"] for x in out["line_items"]), 2)
        out["notes"].append("taxable value computed from line items")
    return out
