"""Write Reader results as a Tally import file (Purchase vouchers, XML) and a flat CSV.

UNTESTED IN TALLY: the XML follows the common Tally Prime import envelope, but ledger names, voucher type
and company name are guesses from config/client.json and must be matched to the client's own Tally.
Only bills that passed every check go into the XML; the rest wait for a person.
"""
import csv
from collections import defaultdict
from xml.sax.saxutils import escape


def _amt(x):
    return f"{x:.2f}"


def voucher_xml(r, tcfg):
    a = r["amounts"]
    party = escape(r["vendor"]["name"] or "UNKNOWN VENDOR")
    d = r["invoice_date"].replace("-", "")
    inv = escape(r["invoice_number"])
    total = a["total"]
    by_rate = defaultdict(float)
    for li in r["line_items"]:
        by_rate[str(int(li["gst_rate"])) if li.get("gst_rate") is not None else "?"] += li["taxable_value"]
    if "?" in by_rate or abs(sum(by_rate.values()) - a["taxable_value"]) > 1:
        # cannot split by rate safely: book the whole taxable value against one guessed ledger
        rate = next((k for k in by_rate if k != "?"), "18")
        by_rate = {rate: a["taxable_value"]}
    entries = [
        f"""   <LEDGERENTRIES.LIST>
    <LEDGERNAME>{party}</LEDGERNAME>
    <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
    <AMOUNT>{_amt(total)}</AMOUNT>
    <BILLALLOCATIONS.LIST>
     <NAME>{inv}</NAME>
     <BILLTYPE>New Ref</BILLTYPE>
     <AMOUNT>{_amt(total)}</AMOUNT>
    </BILLALLOCATIONS.LIST>
   </LEDGERENTRIES.LIST>"""]

    def debit(ledger, amount):
        if amount:
            entries.append(f"""   <LEDGERENTRIES.LIST>
    <LEDGERNAME>{escape(ledger)}</LEDGERNAME>
    <ISDEEMEDPOSITIVE>{'Yes' if amount > 0 else 'No'}</ISDEEMEDPOSITIVE>
    <AMOUNT>{_amt(-amount)}</AMOUNT>
   </LEDGERENTRIES.LIST>""")

    for rate, amt in sorted(by_rate.items()):
        debit(tcfg["purchase_ledger_by_rate"].get(rate, f"Purchase GST {rate}%"), round(amt, 2))
    debit(tcfg["cgst_ledger"], a["cgst"])
    debit(tcfg["sgst_ledger"], a["sgst"])
    debit(tcfg["igst_ledger"], a["igst"])
    debit(tcfg["round_off_ledger"], a["round_off"])
    narration = escape(f"Supplier bill {r['invoice_number']} dated {r['invoice_date']}. Read by Devil.ai Reader from {r['source']['file'].split('/')[-1]}")
    return f"""  <TALLYMESSAGE xmlns:UDF="TallyUDF">
   <VOUCHER VCHTYPE="{escape(tcfg['voucher_type'])}" ACTION="Create" OBJVIEW="Accounting Voucher View">
   <DATE>{d}</DATE>
   <VOUCHERTYPENAME>{escape(tcfg['voucher_type'])}</VOUCHERTYPENAME>
   <REFERENCE>{inv}</REFERENCE>
   <REFERENCEDATE>{d}</REFERENCEDATE>
   <PARTYLEDGERNAME>{party}</PARTYLEDGERNAME>
   <PARTYGSTIN>{escape(r['vendor']['gstin'] or '')}</PARTYGSTIN>
   <PERSISTEDVIEW>Accounting Voucher View</PERSISTEDVIEW>
   <NARRATION>{narration}</NARRATION>
{chr(10).join(entries)}
   </VOUCHER>
  </TALLYMESSAGE>"""


def write_tally_xml(results, tcfg, path):
    body = "\n".join(voucher_xml(r, tcfg) for r in results)
    xml = f"""<ENVELOPE>
 <HEADER>
  <TALLYREQUEST>Import Data</TALLYREQUEST>
 </HEADER>
 <BODY>
  <IMPORTDATA>
   <REQUESTDESC>
    <REPORTNAME>Vouchers</REPORTNAME>
    <STATICVARIABLES>
     <SVCURRENTCOMPANY>{escape(tcfg['company_name'])}</SVCURRENTCOMPANY>
    </STATICVARIABLES>
   </REQUESTDESC>
   <REQUESTDATA>
{body}
   </REQUESTDATA>
  </IMPORTDATA>
 </BODY>
</ENVELOPE>
"""
    with open(path, "w") as fh:
        fh.write(xml)


def write_csv(results, path):
    cols = ["bill_id", "status", "vendor_name", "vendor_gstin", "invoice_number", "invoice_date", "supply_type",
            "taxable_value", "cgst", "sgst", "igst", "round_off", "total", "flags", "human_reasons", "file"]
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in results:
            w.writerow({"bill_id": r["bill_id"], "status": "needs review" if r["needs_human"] else "ready for Tally",
                        "vendor_name": r["vendor"]["name"], "vendor_gstin": r["vendor"]["gstin"],
                        "invoice_number": r["invoice_number"], "invoice_date": r["invoice_date"],
                        "supply_type": r["supply_type"], **r["amounts"], "flags": ";".join(r["flags"]),
                        "human_reasons": " | ".join(r["human_reasons"]), "file": r["source"]["file"]})
