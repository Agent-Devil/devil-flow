"""Generate the Reader test set: 50 synthetic Indian GST vendor bills with known right answers.

All companies, GSTINs and amounts are FICTIONAL. Re-running with the same seed gives the same set.

Usage:  python3 testset/generate.py OUT_DIR [SEED]   (default seed = the main test set; any other seed = a fresh held-out set)
Writes: OUT_DIR/bills/BILL-xxx.(pdf|jpg)  and  OUT_DIR/truth/BILL-xxx.json  and  OUT_DIR/index.csv
"""
import csv
import io
import json
import os
import random
import sys
from datetime import date, timedelta

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from devil_reader.gstin import make_gstin, STATES  # noqa: E402
from devil_reader.money import r2, inr, words  # noqa: E402
from testset.layout import Page  # noqa: E402

SEED = 20261214
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# ---------------------------------------------------------------- fictional parties
BUYER = {"name": "Kaveri Spice Works Pvt Ltd", "address": "Plot 14, IDA Cherlapally, Hyderabad 500051",
         "gstin": make_gstin("36", "AAKCK4821M"), "state": "36"}
OTHER_BUYER = {"name": "Kaveri Foods & Beverages", "address": "22 MG Road, Secunderabad 500003",
               "gstin": make_gstin("36", "AAGFK7310Q"), "state": "36"}

ITEMS = {
    "packaging": [("Corrugated Box 5-Ply 18x12x10", "4819", "NOS", (18, 46), 18),
                  ("Carton Sealing Tape 2in", "3919", "ROLL", (32, 55), 18),
                  ("Kraft Paper Bag 1kg", "4819", "NOS", (3, 7), 18)],
    "spices": [("Dry Red Chilli Teja Stemless", "0904", "KG", (180, 260), 5),
               ("Turmeric Fingers Salem", "0910", "KG", (120, 170), 5),
               ("Coriander Seeds Eagle", "0909", "KG", (95, 140), 5),
               ("Cumin Seeds Singapore Grade", "0909", "KG", (260, 340), 5)],
    "polymer": [("LDPE Printed Pouch 500g", "3923", "NOS", (1.2, 3.1), 18),
                ("Laminated Roll 12mic PET", "3920", "KG", (210, 290), 18)],
    "labels": [("Printed Labels 50x75mm", "4821", "NOS", (0.4, 1.2), 18),
               ("Barcode Ribbon 110mm", "9612", "ROLL", (240, 380), 18)],
    "transport": [("Freight charges Hyderabad to Guntur", "996511", "TRIP", (6500, 14500), 5),
                  ("Loading and unloading charges", "996719", "TRIP", (800, 2200), 18)],
    "electrical": [("LED Tube Light 20W", "8539", "NOS", (140, 260), 18),
                   ("Copper Wire 2.5 sqmm FR", "8544", "MTR", (28, 44), 18),
                   ("MCB 32A Double Pole", "8536", "NOS", (380, 620), 18)],
    "stationery": [("A4 Copier Paper 75 GSM Ream", "4802", "REAM", (230, 290), 18),
                   ("Ball Pen Blue (Box of 10)", "9608", "BOX", (60, 110), 18),
                   ("Box File Foolscap", "4820", "NOS", (55, 90), 18)],
    "machine": [("Pulverizer Blade Set SS", "8208", "SET", (3800, 7200), 18),
                ("Sieve Mesh 40 No. SS", "7314", "NOS", (900, 1700), 18),
                ("Annual maintenance of grinders", "998719", "JOB", (9000, 22000), 18)],
    "chemicals": [("Food Grade Sanitizer 5L", "3808", "CAN", (650, 980), 18),
                  ("Floor Cleaner Concentrate 5L", "3402", "CAN", (380, 560), 18)],
    "software": [("ERP subscription - quarterly (10 users)", "997331", "QTR", (18000, 36000), 18),
                 ("Implementation support hours", "998313", "HRS", (1200, 1800), 18)],
    "jute": [("Jute Bag 50kg HDPE lined", "6305", "NOS", (38, 62), 5)],
    "pallet": [("Wooden Pallet 1200x1000 Heat Treated", "4415", "NOS", (750, 1150), 18)],
    "hardware": [("Stainless Steel Scoop 500ml", "7323", "NOS", (90, 160), 18),
                 ("Storage Bin 60L with lid", "3923", "NOS", (420, 690), 18)],
}

# (name, address, state, PAN, category, template, invoice-number style, in_master)
VENDORS = [
    ("Deccan Packaging Industries", "Survey 112, Jeedimetla, Hyderabad 500055", "36", "AAHFD3127K", "packaging", "classic", "DPI/{fy}/{n:04d}", True),
    ("Sai Ram Transport Co.", "Shop 7, Auto Nagar, Hyderabad 500070", "36", "BQRPS6614H", "transport", "service", "SRT-{n}", True),
    ("Golconda Electricals", "4-1-22 Abids Road, Hyderabad 500001", "36", "AAJFG2290B", "electrical", "memo", "{n}", True),
    ("Banjara Stationery Mart", "Road No. 3, Banjara Hills, Hyderabad 500034", "36", "CNXPB8851L", "stationery", "memo", "BSM{n}", True),
    ("Krishna Agro Traders", "Mirchi Yard, Enumamula, Warangal 506015", "36", "AAEFK5512R", "spices", "classic", "KAT/{fy}/{n}", True),
    ("Nandi Polymers Pvt Ltd", "B-41 Peenya Industrial Area, Bengaluru 560058", "29", "AADCN7741F", "polymer", "modern", "NP/{fy2}/{n}", True),
    ("Mysore Label Works", "18 Hebbal Industrial Area, Mysuru 570016", "29", "ABMFM3306D", "labels", "modern", "MLW-{y}-{n:04d}", True),
    ("Coimbatore Machine Tools", "45 Avinashi Road, Coimbatore 641018", "33", "AACFC9902N", "machine", "service", "CMT/{n}/{fy2}", True),
    ("Chettinad Chillies Exporters", "12 Market Street, Virudhunagar 626001", "33", "AAKFC4417P", "spices", "classic", "CCE{n:05d}", True),
    ("Western Ghats Logistics LLP", "Unit 9, Chakan MIDC, Pune 410501", "27", "AAGFW1180C", "transport", "service", "WGL/{fy}/{n:05d}", True),
    ("Sahyadri Chemicals", "W-63 TTC Industrial Area, Navi Mumbai 400705", "27", "AATFS6623J", "chemicals", "modern", "SC-{n}", True),
    ("Unjha Seeds & Spices Co.", "APMC Yard, Unjha 384170", "24", "AAEFU2205G", "spices", "memo", "U{n}", True),
    ("Guntur Mirchi Traders", "Mirchi Yard Road, Guntur 522004", "37", "AAPFG8812E", "spices", "classic", "GMT/{fy}/{n}", True),
    ("Capital Cloud Software Pvt Ltd", "3rd Floor, Okhla Phase II, New Delhi 110020", "07", "AAICC5519A", "software", "modern", "CCS/INV/{n:06d}", True),
    # new vendors: not in the client's vendor master
    ("Charminar Hardware Stores", "Pathergatti, Hyderabad 500002", "36", "BKLPC4471T", "hardware", "memo", "CHS{n}", False),
    ("Hubli Jute Bags", "APMC Yard, Hubballi 580025", "29", "AAOFH9103K", "jute", "classic", "HJB/{n}", False),
    ("Nashik Pallet Works", "Plot 77, Ambad MIDC, Nashik 422010", "27", "AAMFN2264W", "pallet", "service", "NPW-{y}-{n}", False),
]


def fy_of(d):
    s = d.year if d.month >= 4 else d.year - 1
    return f"{s}-{str(s + 1)[2:]}", f"{str(s)[2:]}-{str(s + 1)[2:]}"


def vendor_dict(v):
    name, addr, st, pan, cat, tpl, style, in_master = v
    return {"name": name, "address": addr, "state": st, "gstin": make_gstin(st, pan), "category": cat,
            "template": tpl, "style": style, "in_master": in_master}


# ---------------------------------------------------------------- amounts
def compute(bill):
    intra = bill["supply_type"] == "intra"
    groups = {}
    for li in bill["line_items"]:
        li["taxable_value"] = r2(li["qty"] * li["rate"])
        groups[li["gst_rate"]] = r2(groups.get(li["gst_rate"], 0) + li["taxable_value"])
    taxes = []  # (label kind, rate, amount)
    for rate, base in sorted(groups.items()):
        if intra:
            half = r2(base * rate / 200)
            taxes += [("CGST", rate / 2, half), ("SGST", rate / 2, half)]
        else:
            taxes.append(("IGST", rate, r2(base * rate / 100)))
    bill["tax_lines"] = taxes
    bill["taxable_value"] = r2(sum(groups.values()))
    bill["cgst"] = r2(sum(a for k, _, a in taxes if k == "CGST"))
    bill["sgst"] = r2(sum(a for k, _, a in taxes if k == "SGST"))
    bill["igst"] = r2(sum(a for k, _, a in taxes if k == "IGST"))
    raw = r2(bill["taxable_value"] + bill["cgst"] + bill["sgst"] + bill["igst"])
    if bill["rounds"]:
        bill["total"] = float(int(raw + 0.5))
        bill["round_off"] = r2(bill["total"] - raw)
    else:
        bill["total"], bill["round_off"] = raw, 0.0


def fmt_rate(r):
    return f"{r:g}%"


# ---------------------------------------------------------------- templates
def tpl_classic(b, cur="Rs."):
    p = Page()
    v = b["vendor"]
    p.text(297, 50, v["name"].upper(), "sans-b", 17, "c")
    p.text(297, 66, v["address"], "sans", 8.5, "c")
    p.text(297, 79, f"GSTIN: {v['gstin_printed']}   State: {STATES[v['state']]} ({v['state']})   Ph: +91 9{b['phone']}", "sans", 8.5, "c")
    p.line(40, 90, 555, 90, 1)
    p.text(297, 106, "TAX INVOICE", "sans-b", 12, "c")
    p.line(40, 113, 555, 113, 1)
    p.text(45, 132, "Bill To:", "sans-b", 9)
    p.text(45, 146, b["buyer"]["name"], "sans-b", 9.5)
    p.text(45, 159, b["buyer"]["address"], "sans", 8.5)
    p.text(45, 172, f"GSTIN: {b['buyer']['gstin']}", "sans", 8.5)
    p.text(45, 185, f"Place of Supply: {STATES[b['buyer']['state']]} ({b['buyer']['state']})", "sans", 8.5)
    p.text(360, 132, "Invoice No:", "sans", 9)
    p.text(430, 132, b["invoice_number"], "sans-b", 9)
    p.text(360, 147, "Invoice Date:", "sans", 9)
    d = b["date_obj"]
    p.text(430, 147, f"{d.day:02d}/{d.month:02d}/{d.year}", "sans-b", 9)
    p.text(360, 162, "Terms:", "sans", 9)
    p.text(430, 162, f"{b['terms']} days", "sans", 9)
    y = 205
    p.rect(40, y, 515, 18, 0.8, (0.92, 0.92, 0.92))
    cols = [(45, "S.No", "l"), (75, "Description of Goods", "l"), (300, "HSN", "l"), (385, "Qty", "r"),
            (392, "Unit", "l"), (475, "Rate", "r"), (550, "Amount", "r")]
    for x, t, a in cols:
        p.text(x, y + 12.5, t, "sans-b", 8.5, a)
    y += 18
    for i, li in enumerate(b["line_items"], 1):
        y += 16
        p.text(45, y, str(i), "sans", 8.5)
        p.text(75, y, li["description"], "sans", 8.5)
        p.text(300, y, li["hsn"], "sans", 8.5)
        p.text(385, y, f"{li['qty']:g}", "sans", 8.5, "r")
        p.text(392, y, li["unit"], "sans", 8.5)
        p.text(475, y, inr(li["rate"]), "sans", 8.5, "r")
        p.text(550, y, inr(li["printed_amount"]), "sans", 8.5, "r")
    y += 10
    p.line(40, y, 555, y, 0.8)
    rows = [("Taxable Value", b["taxable_value"])]
    rows += [(f"{k} @ {fmt_rate(r)}", a) for k, r, a in b["tax_lines"]]
    if b["round_off"]:
        rows.append(("Round Off", b["round_off"]))
    for lab, val in rows:
        y += 15
        p.text(360, y, lab, "sans", 9)
        p.text(550, y, inr(val), "sans", 9, "r")
    y += 8
    p.line(355, y, 555, y, 0.8)
    y += 16
    p.text(360, y, "Grand Total", "sans-b", 10.5)
    p.text(550, y, f"{cur} {inr(b['printed_total'])}", "sans-b", 10.5, "r")
    y += 8
    p.line(355, y, 555, y, 0.8)
    y += 22
    p.text(45, y, f"Amount in words: Rupees {words(b['printed_total'])} Only", "sans", 8.5)
    y += 30
    p.text(45, y, f"Bank: State Bank of India, A/c {b['acct']}, IFSC SBIN000{b['phone'][:4]}", "sans", 8)
    p.text(550, y, f"For {v['name']}", "sans-b", 9, "r")
    p.text(550, y + 40, "Authorised Signatory", "sans", 8.5, "r")
    p.text(45, y + 15, "Goods once sold will not be taken back. Subject to local jurisdiction.", "sans", 7.5)
    return p


def tpl_modern(b, cur="₹"):
    p = Page()
    v = b["vendor"]
    p.rect(0, 0, 595, 10, 0, (0.15, 0.35, 0.55))
    p.text(40, 55, v["name"], "lib-b", 16)
    p.text(40, 71, v["address"], "lib", 8.5)
    p.text(40, 84, f"GSTIN {v['gstin_printed']}", "lib", 8.5)
    p.text(555, 55, "INVOICE", "lib-b", 24, "r")
    d = b["date_obj"]
    meta = [("Invoice #", b["invoice_number"]), ("Invoice Date", f"{d.day:02d}-{MONTHS[d.month-1]}-{d.year}"),
            ("Due Date", (d + timedelta(days=b["terms"])).strftime("%d-%b-%Y"))]
    y = 75
    for lab, val in meta:
        p.text(430, y, lab, "lib", 8.5, "r")
        p.text(555, y, val, "lib-b", 8.5, "r")
        y += 13
    p.text(40, 130, "BILLED TO", "lib-b", 8)
    p.text(40, 144, b["buyer"]["name"], "lib-b", 10)
    p.text(40, 157, b["buyer"]["address"], "lib", 8.5)
    p.text(40, 170, f"GSTIN {b['buyer']['gstin']}", "lib", 8.5)
    p.text(330, 130, "PLACE OF SUPPLY", "lib-b", 8)
    p.text(330, 144, f"{STATES[b['buyer']['state']]} ({b['buyer']['state']})", "lib", 9)
    y = 200
    p.rect(40, y, 515, 20, 0, (0.88, 0.92, 0.96))
    cols = [(46, "Item", "l"), (300, "HSN/SAC", "l"), (390, "Qty", "r"), (450, "Price", "r"), (495, "GST %", "r"), (550, "Amount", "r")]
    for x, t, a in cols:
        p.text(x, y + 13.5, t, "lib-b", 8.5, a)
    y += 20
    for li in b["line_items"]:
        y += 17
        p.text(46, y, li["description"], "lib", 8.5)
        p.text(300, y, li["hsn"], "lib", 8.5)
        p.text(390, y, f"{li['qty']:g} {li['unit'].lower()}", "lib", 8.5, "r")
        p.text(450, y, inr(li["rate"]), "lib", 8.5, "r")
        p.text(495, y, f"{li['gst_rate']}%", "lib", 8.5, "r")
        p.text(550, y, inr(li["printed_amount"]), "lib", 8.5, "r")
        p.line(40, y + 6, 555, y + 6, 0.3)
    rows = [("Subtotal", b["taxable_value"])]
    for k in ("CGST", "SGST", "IGST"):
        if b[k.lower()]:
            rows.append((k, b[k.lower()]))
    y += 12
    for lab, val in rows:
        y += 15
        p.text(440, y, lab, "lib", 9, "r")
        p.text(550, y, inr(val), "lib", 9, "r")
    y += 10
    p.rect(330, y, 225, 24, 0, (0.86, 0.91, 0.96))
    p.text(440, y + 16, "Total (INR)", "lib-b", 10.5, "r")
    p.text(550, y + 16, f"{cur}{inr(b['printed_total'])}", "sans-b", 10.5, "r")
    y += 60
    p.text(40, y, "Payment: NEFT/RTGS to HDFC Bank A/c " + b["acct"], "lib", 8)
    p.text(40, y + 13, "Thank you for your business.", "lib", 8)
    return p


def tpl_memo(b, cur="₹"):
    v = b["vendor"]
    n = len(b["line_items"])
    h = 330 + n * 26 + (12 if b["round_off"] else 0) + 13 * len(b["tax_lines"])
    p = Page(320, h)
    p.text(160, 30, v["name"].upper(), "mono-b", 10.5, "c")
    p.text(160, 43, v["address"], "mono", 6.6, "c")
    p.text(160, 55, f"GSTIN:{v['gstin_printed']}", "mono", 7.5, "c")
    p.text(160, 72, "TAX INVOICE / CREDIT MEMO", "mono-b", 8.5, "c")
    d = b["date_obj"]
    p.text(20, 92, f"Bill No.: {b['invoice_number']}", "mono", 8)
    p.text(300, 92, f"Dt.: {d.day}.{d.month}.{str(d.year)[2:]}", "mono", 8, "r")
    p.text(20, 106, f"To: {b['buyer']['name']}", "mono", 8)
    p.text(20, 118, f"GSTIN: {b['buyer']['gstin']}", "mono", 8)
    p.line(20, 126, 300, 126, 0.6, dash=True)
    p.text(20, 138, "Item", "mono-b", 8)
    p.text(200, 138, "Qty", "mono-b", 8, "r")
    p.text(245, 138, "Rate", "mono-b", 8, "r")
    p.text(300, 138, "Amt", "mono-b", 8, "r")
    p.line(20, 144, 300, 144, 0.6, dash=True)
    y = 144
    for li in b["line_items"]:
        y += 13
        p.text(20, y, li["description"][:26], "mono", 7.8)
        y += 12
        p.text(28, y, f"HSN {li['hsn']} @{li['gst_rate']}%", "mono", 7)
        p.text(200, y, f"{li['qty']:g}", "mono", 7.8, "r")
        p.text(245, y, inr(li["rate"]), "mono", 7.8, "r")
        p.text(300, y, inr(li["printed_amount"]), "mono", 7.8, "r")
    y += 8
    p.line(20, y, 300, y, 0.6, dash=True)
    rows = [("Taxable Amt", b["taxable_value"])] + [(f"{k} {fmt_rate(r)}", a) for k, r, a in b["tax_lines"]]
    if b["round_off"]:
        rows.append(("R/Off", b["round_off"]))
    for lab, val in rows:
        y += 13
        p.text(150, y, lab, "mono", 8)
        p.text(300, y, inr(val), "mono", 8, "r")
    y += 8
    p.line(20, y, 300, y, 0.6, dash=True)
    y += 16
    p.text(20, y, "NET AMOUNT", "mono-b", 10)
    p.text(300, y, f"{cur}{inr(b['printed_total'])}", "mono-b", 10, "r")
    y += 8
    p.line(20, y, 300, y, 0.6, dash=True)
    y += 18
    p.text(160, y, "E.& O.E.  Thank You! Visit Again", "mono", 7, "c")
    return p


def tpl_service(b, cur="Rs."):
    p = Page()
    v = b["vendor"]
    p.text(40, 60, v["name"], "serif-b", 15)
    p.text(40, 76, v["address"], "serif", 8.5)
    p.text(40, 89, f"GSTIN/UIN: {v['gstin_printed']}  |  State Code: {v['state']}", "serif", 8.5)
    p.text(555, 60, "TAX INVOICE", "serif-b", 13, "r")
    p.text(555, 76, "(Original for Recipient)", "serif", 7.5, "r")
    p.line(40, 100, 555, 100, 1.2)
    d = b["date_obj"]
    p.text(40, 120, "Recipient:", "serif-b", 9)
    p.text(40, 134, b["buyer"]["name"], "serif", 9.5)
    p.text(40, 147, b["buyer"]["address"], "serif", 8.5)
    p.text(40, 160, f"GSTIN/UIN: {b['buyer']['gstin']}", "serif", 8.5)
    p.text(360, 120, "Invoice No.", "serif", 9)
    p.text(440, 120, ": " + b["invoice_number"], "serif-b", 9)
    p.text(360, 134, "Dated", "serif", 9)
    p.text(440, 134, f": {d.day:02d} {MONTHS[d.month-1]} {d.year}", "serif-b", 9)
    p.text(360, 148, "Ref.", "serif", 9)
    p.text(440, 148, f": PO-{b['po']}", "serif", 9)
    y = 185
    p.rect(40, y, 515, 18, 0.8)
    p.text(46, y + 12.5, "Particulars", "serif-b", 9)
    p.text(360, y + 12.5, "SAC/HSN", "serif-b", 9)
    p.text(550, y + 12.5, "Amount", "serif-b", 9, "r")
    y += 18
    for li in b["line_items"]:
        y += 18
        p.text(46, y, li["description"], "serif", 9)
        p.text(360, y, li["hsn"], "serif", 9)
        p.text(550, y, inr(li["printed_amount"]), "serif", 9, "r")
        y += 12
        p.text(58, y, f"({li['qty']:g} {li['unit']} x {inr(li['rate'])}, GST {li['gst_rate']}%)", "serif", 7.5)
    y += 14
    p.line(40, y, 555, y, 0.8)
    rows = [("Total Taxable Value", b["taxable_value"])]
    rows += [(f"Add: {k} @ {fmt_rate(r)}", a) for k, r, a in b["tax_lines"]]
    if b["round_off"]:
        rows.append(("Rounding", b["round_off"]))
    for lab, val in rows:
        y += 15
        p.text(330, y, lab, "serif", 9)
        p.text(550, y, inr(val), "serif", 9, "r")
    y += 9
    p.line(325, y, 555, y, 0.8)
    y += 16
    p.text(330, y, "Total Invoice Value", "serif-b", 10)
    p.text(550, y, f"{cur} {inr(b['printed_total'])}", "serif-b", 10, "r")
    y += 26
    p.text(40, y, f"Rupees {words(b['printed_total'])} Only", "serif", 8.5)
    p.text(40, y + 30, "Declaration: We declare that this invoice shows the actual price of the services described.", "serif", 7.5)
    p.text(555, y + 60, f"for {v['name']}", "serif-b", 9, "r")
    p.text(555, y + 95, "Authorised Signatory", "serif", 8.5, "r")
    return p


TEMPLATES = {"classic": tpl_classic, "modern": tpl_modern, "memo": tpl_memo, "service": tpl_service}


# ---------------------------------------------------------------- degradations
def as_whatsapp_photo(img, rng):
    """Simulate a phone photo sent on WhatsApp: tilt, perspective, uneven light, noise, blur, JPEG."""
    W, H = img.size
    pad = int(0.06 * W)
    bg = Image.new("RGB", (W + 2 * pad, H + 2 * pad), tuple(int(c) for c in rng.integers(70, 130, 3)))
    bg.paste(img, (pad, pad))
    img = bg.rotate(float(rng.uniform(-3.5, 3.5)), resample=Image.BICUBIC, expand=False, fillcolor=bg.getpixel((2, 2)))
    W2, H2 = img.size
    j = lambda s: float(rng.uniform(-s, s))  # noqa: E731
    k = 0.025
    quad = (j(k) * W2, j(k) * H2, j(k) * W2, H2 + j(k) * H2, W2 + j(k) * W2, H2 + j(k) * H2, W2 + j(k) * W2, j(k) * H2)
    img = img.transform((W2, H2), Image.QUAD, quad, resample=Image.BICUBIC)
    a = np.asarray(img).astype(np.float32)
    yy, xx = np.mgrid[0:H2, 0:W2].astype(np.float32)
    cx, cy = rng.uniform(0, W2), rng.uniform(0, H2)
    light = 1.0 - 0.28 * (((xx - cx) ** 2 + (yy - cy) ** 2) ** 0.5 / max(W2, H2))
    a = a * light[..., None] * np.array([1.0, 0.98, 0.93]) + rng.normal(0, 6, a.shape)
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    img = img.filter(ImageFilter.GaussianBlur(float(rng.uniform(0.4, 1.0))))
    scale = 1600 / max(img.size)
    img = img.resize((int(img.size[0] * scale), int(img.size[1] * scale)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=int(rng.integers(58, 75)))
    return buf.getvalue()


def as_scanned_pdf(img, rng, path):
    import fitz
    g = img.convert("L").rotate(float(rng.uniform(-1.5, 1.5)), resample=Image.BICUBIC, fillcolor=250)
    a = np.asarray(g).astype(np.int16) + rng.normal(0, 4, (g.size[1], g.size[0])).astype(np.int16)
    g = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    buf = io.BytesIO()
    g.save(buf, "JPEG", quality=70)
    doc = fitz.open()
    w, h = img.size[0] / 2, img.size[1] / 2
    page = doc.new_page(width=w, height=h)
    page.insert_image(fitz.Rect(0, 0, w, h), stream=buf.getvalue())
    doc.save(path)


# ---------------------------------------------------------------- build the set
SCANNED = {9, 18, 29, 36, 41, 48}
EDGE = {
    7: ("total_mismatch", "Grand total printed Rs.100 higher than its own sum (vendor typo)"),
    19: ("gstin_invalid", "Vendor GSTIN printed with a wrong last (check) character"),
    23: ("duplicate", "Same bill as BILL-004, sent again as a WhatsApp photo"),
    31: ("tax_type_mismatch", "Telangana vendor charged IGST to a Telangana buyer (should be CGST+SGST)"),
    38: ("wrong_buyer", "Bill addressed to a different company (GSTIN is not the client's)"),
    46: ("lines_mismatch", "One line's amount does not equal qty x rate; taxable value uses the printed lines"),
}
NEW_VENDOR_BILLS = {12: 14, 27: 15, 44: 16}


def main(out, seed=SEED):
    rng = np.random.default_rng(seed)
    rnd = random.Random(seed)
    vendors = [vendor_dict(v) for v in VENDORS]
    os.makedirs(os.path.join(out, "bills"), exist_ok=True)
    os.makedirs(os.path.join(out, "truth"), exist_ok=True)
    counters = {v["name"]: rnd.randint(40, 900) for v in vendors}
    regular = [i for i in range(14)]
    bills = {}
    index_rows = []
    for i in range(1, 51):
        bid = f"BILL-{i:03d}"
        if i == 23:
            src = bills[4]
            b = json.loads(json.dumps(src, default=str))
            b["date_obj"] = src["date_obj"]
            b["id"], b["format"] = bid, "photo_whatsapp"
            b["expected_flags"] = ["duplicate"]
            b["note"] = EDGE[23][1]
            bills[i] = b
            render(b, out, rng, index_rows)
            continue
        vi = NEW_VENDOR_BILLS.get(i, regular[(i * 5 + i // 3) % len(regular)])
        if i == 31:
            vi = 0  # Deccan Packaging (Telangana)
        v = dict(vendors[vi])
        v["gstin_printed"] = v["gstin"]
        d = date(2026, 1, 5) + timedelta(days=rnd.randint(0, 335))
        counters[v["name"]] += rnd.randint(3, 40)
        fy, fy2 = fy_of(d)
        inv = v["style"].format(fy=fy, fy2=fy2, y=d.year, n=counters[v["name"]])
        buyer = OTHER_BUYER if i == 38 else BUYER
        intra = v["state"] == buyer["state"]
        if i == 31:
            intra = False
        pool = ITEMS[v["category"]]
        nlines = 1 if v["category"] in ("software", "transport", "pallet", "jute") and rnd.random() < 0.6 else rnd.randint(1, min(4, len(pool)) + 1)
        nlines = min(nlines, len(pool)) if v["template"] != "classic" else min(nlines, 5)
        chosen = rnd.sample(pool, min(nlines, len(pool)))
        lines = []
        for desc, hsn, unit, (lo, hi), gst in chosen:
            if unit in ("TRIP", "JOB", "QTR"):
                qty = 1
            elif unit == "HRS":
                qty = rnd.randint(4, 20)
            elif hi < 5:
                qty = rnd.choice([1000, 2000, 2500, 5000, 10000])
            elif hi < 100:
                qty = rnd.choice([50, 100, 120, 200, 250, 500])
            elif unit == "KG":
                qty = rnd.choice([25, 50, 100, 150, 200, 500])
            else:
                qty = rnd.randint(1, 30)
            rate = round(rnd.uniform(lo, hi), 2 if hi < 50 else 0)
            lines.append({"description": desc, "hsn": hsn, "qty": qty, "unit": unit, "rate": rate, "gst_rate": gst})
        b = {"id": bid, "vendor": v, "buyer": buyer, "invoice_number": inv, "date_obj": d,
             "supply_type": "intra" if intra else "inter", "line_items": lines,
             "rounds": v["template"] != "modern", "terms": rnd.choice([7, 15, 30, 45]),
             "phone": str(rnd.randint(100000000, 999999999)), "acct": str(rnd.randint(10**10, 10**11)),
             "po": rnd.randint(1000, 9999)}
        compute(b)
        for li in b["line_items"]:
            li["printed_amount"] = li["taxable_value"]
        b["printed_total"] = b["total"]
        flags, note = [], ""
        if i in EDGE:
            flags, note = [EDGE[i][0]], EDGE[i][1]
        if i in NEW_VENDOR_BILLS:
            flags, note = ["new_vendor"], "Vendor is not in the client's vendor master yet"
        if i == 7:
            b["printed_total"] = b["total"] = b["total"] + 100
        if i == 19:
            g = v["gstin"]
            v["gstin_printed"] = g[:14] + ("7" if g[14] != "7" else "8")
        if i == 46:
            # line 1 printed amount is wrong by +250; vendor summed the printed lines
            li = b["line_items"][0]
            li["printed_amount"] = r2(li["taxable_value"] + 250)
            li["taxable_value"] = li["printed_amount"]
            keep_qty = [(x["qty"], x["rate"]) for x in b["line_items"]]
            # recompute taxes on printed lines without touching line amounts
            saved = [x["printed_amount"] for x in b["line_items"]]
            compute(b)
            for x, s in zip(b["line_items"], saved):
                x["taxable_value"] = x["printed_amount"] = s
            groups = {}
            for x in b["line_items"]:
                groups[x["gst_rate"]] = r2(groups.get(x["gst_rate"], 0) + x["printed_amount"])
            b["taxable_value"] = r2(sum(groups.values()))
            tl = []
            for rate, base in sorted(groups.items()):
                if b["supply_type"] == "intra":
                    h = r2(base * rate / 200)
                    tl += [("CGST", rate / 2, h), ("SGST", rate / 2, h)]
                else:
                    tl.append(("IGST", rate, r2(base * rate / 100)))
            b["tax_lines"] = tl
            for k in ("cgst", "sgst", "igst"):
                b[k] = r2(sum(a for kk, _, a in tl if kk.lower() == k))
            raw = r2(b["taxable_value"] + b["cgst"] + b["sgst"] + b["igst"])
            b["total"] = float(int(raw + 0.5)) if b["rounds"] else raw
            b["round_off"] = r2(b["total"] - raw) if b["rounds"] else 0.0
            b["printed_total"] = b["total"]
            del keep_qty
        b["expected_flags"] = flags
        b["note"] = note
        b["format"] = "pdf_scanned" if i in SCANNED else ("photo_whatsapp" if i % 2 == 0 else "pdf_digital")
        bills[i] = b
        render(b, out, rng, index_rows)
    with open(os.path.join(out, "index.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(index_rows[0].keys()))
        w.writeheader()
        w.writerows(index_rows)
    # client profile: who the client is and which vendors are already in Tally
    master = []
    for v in vendors:
        if v["in_master"]:
            pre = v["style"].split("{")[0]
            master.append({"ledger_name": v["name"], "gstin": v["gstin"], "state_code": v["state"],
                           "bill_no_prefix": pre or None, "bill_no_pattern": style_to_regex(v["style"])})
    return BUYER, master


def style_to_regex(style):
    """What we'd learn from a vendor's past bills: the shape of their bill numbers."""
    import re as _re
    parts = _re.split(r"(\{[^}]*\})", style)
    rx = ""
    for p in parts:
        if p == "{fy}":
            rx += r"\d{4}-\d{2}"
        elif p == "{fy2}":
            rx += r"\d{2}-\d{2}"
        elif p == "{y}":
            rx += r"\d{4}"
        elif p.startswith("{n:0"):
            rx += r"\d{%s}" % p[4:-2]
        elif p == "{n}":
            rx += r"\d+"
        else:
            rx += _re.escape(p)
    return rx


def render(b, out, rng, index_rows):
    page = TEMPLATES[b["vendor"]["template"]](b)
    ext = "jpg" if b["format"] == "photo_whatsapp" else "pdf"
    path = os.path.join(out, "bills", f"{b['id']}.{ext}")
    if b["format"] == "pdf_digital":
        page.to_pdf(path)
    elif b["format"] == "pdf_scanned":
        as_scanned_pdf(page.to_image(2.0), rng, path)
    else:
        with open(path, "wb") as f:
            f.write(as_whatsapp_photo(page.to_image(2.0), rng))
    d = b["date_obj"]
    truth = {
        "id": b["id"], "file": f"bills/{b['id']}.{ext}", "format": b["format"], "layout": b["vendor"]["template"],
        "vendor_name": b["vendor"]["name"], "vendor_gstin": b["vendor"]["gstin_printed"],
        "vendor_state_code": b["vendor"]["state"],
        "buyer_name": b["buyer"]["name"], "buyer_gstin": b["buyer"]["gstin"],
        "invoice_number": b["invoice_number"], "invoice_date": d.isoformat(),
        "supply_type": b["supply_type"],
        "line_items": [{k: li[k] for k in ("description", "hsn", "qty", "unit", "rate", "gst_rate", "taxable_value")}
                       for li in b["line_items"]],
        "taxable_value": b["taxable_value"], "cgst": b["cgst"], "sgst": b["sgst"], "igst": b["igst"],
        "round_off": b["round_off"], "total": b["printed_total"],
        "expected_flags": b["expected_flags"], "note": b.get("note", ""),
    }
    with open(os.path.join(out, "truth", f"{b['id']}.json"), "w") as f:
        json.dump(truth, f, indent=2, ensure_ascii=False)
    index_rows.append({"id": b["id"], "file": truth["file"], "format": b["format"], "layout": truth["layout"],
                       "vendor": truth["vendor_name"], "invoice_number": truth["invoice_number"],
                       "date": truth["invoice_date"], "total": truth["total"],
                       "expected_flags": ";".join(b["expected_flags"]), "note": truth["note"]})


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "testset/out"
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else SEED
    buyer, master = main(out, seed)
    cfg_path = os.path.join(os.path.dirname(__file__), "..", "config", "client.json")
    with open(cfg_path) as f:
        cfg = json.load(f)
    cfg["client"] = {"name": buyer["name"], "gstin": buyer["gstin"], "state_code": buyer["state"]}
    cfg["vendor_master"] = master
    with open(cfg_path, "w") as f:
        json.dump(cfg, f, indent=2)
    print("wrote", out)
