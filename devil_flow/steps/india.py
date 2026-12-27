"""Indian back-office step types: Reader, GST checks, payables planning, Tally, payouts, messages.

Rates and rules that depend on law (TDS rates, MSME payment days) are NOT hard-coded here: they come from
the tenant config, which the client's CA should confirm. The defaults in examples are placeholders.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.error
from xml.sax.saxutils import escape

from .. import outgoing
from ..contacts import contact
from ..errors import DataError, PermanentError, Suspend, TransientError
from ..security import client_file
from .base import StepType

# ------------------------------------------------------------------------------------------------ GSTIN

_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def gstin_check_char(first14: str) -> str:
    """The 15th character of a GSTIN: a weighted mod-36 sum of the first 14."""
    total = 0
    for i, c in enumerate(first14):
        v = _CHARS.index(c) * (2 if i % 2 else 1)
        total += v // 36 + v % 36
    return _CHARS[(36 - total % 36) % 36]


def gstin_valid(g: str | None) -> bool:
    return bool(g) and bool(_GSTIN_RE.match(g)) and gstin_check_char(g[:14]) == g[14]


# ------------------------------------------------------------------------------------------------ Reader

class ReaderStep(StepType):
    """Runs the Devil.ai Reader (reader-demo/devil_reader) on one bill file and returns reader.vendor_bill.v1 JSON."""

    name = "reader.extract"
    side_effect = "read"
    connector = "reader"
    params = {
        "path": {"type": "string", "required": True},
        "reader_dir": {"type": "string"},
        "reader_config": {"type": "string"},
        "engine": {"type": "string", "choices": ["rules", "claude"]},
        "bill_id": {"type": "string"},
    }
    description = "Read a vendor bill (PDF or photo) into fixed JSON with checks (the Reader agent)."

    def _reader(self, memory: dict, reader_dir: str, config_path: str, engine: str, today: dt.date):
        # The Reader remembers bills it has seen (to flag duplicates), so each client has its own.
        readers = memory.setdefault("readers", {})
        key = (reader_dir, config_path, engine, today)
        r = readers.get(key)
        if r is None:
            if reader_dir not in sys.path:
                sys.path.insert(0, reader_dir)
            try:
                from devil_reader.reader import Reader, load_config
            except ImportError as e:
                raise PermanentError(f"Reader is not installed at {reader_dir}: {e}")
            r = Reader(load_config(config_path), engine=engine, today=today)
            readers[key] = r
        return r

    def run(self, ctx, p):
        reader_dir = p.get("reader_dir") or ctx.config.get("reader_dir") or os.environ.get("DEVIL_READER_DIR", "")
        config_path = p.get("reader_config") or ctx.config.get("reader_config") or os.path.join(reader_dir, "config", "client.json")
        path = client_file(ctx.tenant, p["path"])
        if not os.path.exists(path):
            raise DataError(f"bill file not found: {p['path']}")
        if p.get("engine") == "claude" and (ctx.config.get("ai") or {}).get("allow_documents") is not True:
            raise PermanentError("the claude engine sends the whole bill to an AI model and a bill image cannot be masked; "
                                 "the client must agree first (config ai.allow_documents)")
        reader = self._reader(ctx.memory, reader_dir, config_path, p.get("engine") or "rules", ctx.now.date())
        try:
            result = reader.read(path, bill_id=p.get("bill_id"))
        except (OSError, RuntimeError) as e:
            raise TransientError(f"Reader failed: {e}")
        return result


# ------------------------------------------------------------------------------------------------ GST

class GstChecksStep(StepType):
    """Independent GST checks on a bill in reader.vendor_bill.v1 shape (a second line of defence)."""

    name = "gst.checks"
    side_effect = "pure"
    params = {
        "bill": {"type": "object", "required": True},
        "client_gstin": {"type": "string", "required": True},
        "tolerance": {"type": "number"},
        "stop_on_problem": {"type": "bool"},
    }
    description = "Check vendor GSTIN checksum, buyer GSTIN, CGST/SGST vs IGST by state, and that totals add up."

    def run(self, ctx, p):
        b = p["bill"] or {}
        tol = float(p.get("tolerance") if p.get("tolerance") is not None else 0.05)
        a = b.get("amounts") or {}
        vg = (b.get("vendor") or {}).get("gstin")
        bg = (b.get("buyer") or {}).get("gstin")
        problems = []
        if not gstin_valid(vg):
            problems.append({"code": "vendor_gstin", "message": f"vendor GSTIN {vg!r} is not valid"})
        if bg != p["client_gstin"]:
            problems.append({"code": "buyer_gstin", "message": f"bill is addressed to {bg!r}, not this client"})
        inter = bool(vg and vg[:2] != p["client_gstin"][:2])
        cg, sg, ig = (float(a.get(k) or 0) for k in ("cgst", "sgst", "igst"))
        if inter and (cg or sg):
            problems.append({"code": "tax_type", "message": "vendor is in another state but charged CGST/SGST"})
        if not inter and ig:
            problems.append({"code": "tax_type", "message": "vendor is in the same state but charged IGST"})
        if abs(cg - sg) > tol:
            problems.append({"code": "cgst_sgst", "message": f"CGST {cg} and SGST {sg} differ"})
        calc = float(a.get("taxable_value") or 0) + cg + sg + ig + float(a.get("round_off") or 0)
        if abs(calc - float(a.get("total") or 0)) > tol:
            problems.append({"code": "total", "message": f"parts add to {calc:.2f} but total is {float(a.get('total') or 0):.2f}"})
        lines = b.get("line_items") or []
        if lines:
            ls = sum(float(li.get("taxable_value") or 0) for li in lines)
            if abs(ls - float(a.get("taxable_value") or 0)) > 1.0:
                problems.append({"code": "lines", "message": f"line items add to {ls:.2f}, taxable value is {a.get('taxable_value')}"})
        out = {"ok": not problems, "problems": problems, "inter_state": inter,
               "tax_total": round(cg + sg + ig, 2), "total": float(a.get("total") or 0)}
        if problems and p.get("stop_on_problem", True):
            raise DataError("GST checks failed: " + "; ".join(x["message"] for x in problems), problems=problems)
        return out


class PayablesPlanStep(StepType):
    """Works out when to pay and how much, from the bill and the vendor record. Rates come from config."""

    name = "payables.plan"
    side_effect = "pure"
    params = {
        "bill": {"type": "object", "required": True},
        "vendor": {"type": "object"},
        "rules": {"type": "object"},
    }
    description = "Due date (vendor terms, MSME limit), TDS to deduct (rates from config) and net payable."

    def run(self, ctx, p):
        b = p["bill"] or {}
        v = p.get("vendor") or {}
        rules = p.get("rules") or ctx.config.get("payables") or {}
        bill_date = dt.date.fromisoformat(b.get("invoice_date") or ctx.now.date().isoformat())
        terms = int(v.get("terms_days", rules.get("default_terms_days", 30)))
        notes = []
        if v.get("msme"):
            limit = int(rules.get("msme_max_days", 45))
            if terms > limit:
                notes.append(f"MSME vendor: terms {terms} days capped at {limit}")
                terms = limit
        due = bill_date + dt.timedelta(days=terms)
        taxable = float((b.get("amounts") or {}).get("taxable_value") or 0)
        total = float((b.get("amounts") or {}).get("total") or 0)
        section = v.get("tds_section")
        tds = 0.0
        if section:
            rate = (rules.get("tds_rates") or {}).get(section)
            if rate is None:
                raise DataError(f"no TDS rate configured for section {section}")
            threshold = float((rules.get("tds_thresholds") or {}).get(section, 0))
            if taxable >= threshold:
                tds = round(taxable * float(rate) / 100, 2)
        return {"due_date": due.isoformat(), "terms_days": terms, "tds_section": section, "tds": tds,
                "net_payable": round(total - tds, 2), "notes": notes}


# ------------------------------------------------------------------------------------------------ Tally

def purchase_voucher_xml(bill: dict, tally: dict, remote_id: str) -> str:
    """One Purchase voucher in Tally's XML import format. Ledger names come from the client's Tally config.
    UNTESTED against a live Tally: match ledger names to the client's books before the first real post."""
    a = bill["amounts"]
    party = escape(bill["vendor"]["name"] or "UNKNOWN VENDOR")
    d = bill["invoice_date"].replace("-", "")
    ref = escape(str(bill["invoice_number"]))
    by_rate: dict[str, float] = {}
    for li in bill.get("line_items") or []:
        r = li.get("gst_rate")
        key = str(int(r)) if r is not None else "?"
        by_rate[key] = by_rate.get(key, 0.0) + float(li.get("taxable_value") or 0)
    if "?" in by_rate or abs(sum(by_rate.values()) - float(a["taxable_value"])) > 1:
        by_rate = {next((k for k in by_rate if k != "?"), "18"): float(a["taxable_value"])}
    ledgers = tally.get("purchase_ledger_by_rate") or {}

    def entry(name, amount, party_entry=False):
        # Tally convention: credit (party) is positive with ISDEEMEDPOSITIVE No; debits negative with Yes
        deemed = "No" if party_entry else "Yes"
        amt = amount if party_entry else -amount
        return (f"<LEDGERENTRIES.LIST><LEDGERNAME>{escape(name)}</LEDGERNAME>"
                f"<ISDEEMEDPOSITIVE>{deemed}</ISDEEMEDPOSITIVE><AMOUNT>{amt:.2f}</AMOUNT></LEDGERENTRIES.LIST>")

    rows = [entry(bill["vendor"]["name"], float(a["total"]), party_entry=True)]
    for rate, amt in sorted(by_rate.items()):
        rows.append(entry(ledgers.get(rate, f"Purchase GST {rate}%"), amt))
    for k, ledger in (("cgst", "cgst_ledger"), ("sgst", "sgst_ledger"), ("igst", "igst_ledger")):
        if float(a.get(k) or 0):
            rows.append(entry(tally.get(ledger, k.upper()), float(a[k])))
    if float(a.get("round_off") or 0):
        rows.append(entry(tally.get("round_off_ledger", "Round Off"), float(a["round_off"])))
    return (
        f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER REMOTEID="{escape(remote_id)}" '
        f'VCHTYPE="{escape(tally.get("voucher_type", "Purchase"))}" ACTION="Create">'
        f"<DATE>{d}</DATE><REFERENCE>{ref}</REFERENCE><REFERENCEDATE>{d}</REFERENCEDATE>"
        f"<VOUCHERTYPENAME>{escape(tally.get('voucher_type', 'Purchase'))}</VOUCHERTYPENAME>"
        f"<PARTYLEDGERNAME>{party}</PARTYLEDGERNAME><PARTYGSTIN>{escape(bill['vendor'].get('gstin') or '')}</PARTYGSTIN>"
        f"<NARRATION>Bill {ref} posted by Devil Flow</NARRATION>{''.join(rows)}</VOUCHER></TALLYMESSAGE>"
    )


def tally_envelope(company: str, messages: list[str]) -> str:
    return ("<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA><REQUESTDESC>"
            f"<REPORTNAME>Vouchers</REPORTNAME><STATICVARIABLES><SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>"
            f"</STATICVARIABLES></REQUESTDESC><REQUESTDATA>{''.join(messages)}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")


def parse_tally_response(text: str) -> dict:
    def num(tag):
        m = re.search(rf"<{tag}>(\d+)</{tag}>", text)
        return int(m.group(1)) if m else 0
    errs = re.findall(r"<LINEERROR>(.*?)</LINEERROR>", text, re.S)
    return {"created": num("CREATED"), "altered": num("ALTERED"), "errors": num("ERRORS") or len(errs),
            "exceptions": num("EXCEPTIONS"), "line_errors": errs}


class TallyVoucherStep(StepType):
    """Posts a purchase voucher to Tally, once.

    mode file    writes <dir>/<idempotency key>.xml for import by hand (safe default while ledgers are unconfirmed)
    mode http    POSTs to Tally's XML port directly (the worker must reach the client's Tally, e.g. on the same PC)
    mode bridge  queues the voucher for the Tally bridge agent on the client's PC and waits for its report
    """

    name = "tally.voucher"
    side_effect = "write"
    connector = "tally"
    params = {
        "bill": {"type": "object", "required": True},
        "mode": {"type": "string", "choices": ["file", "http", "bridge"]},
        "dir": {"type": "string"},
        "url": {"type": "string"},
        "tally": {"type": "object"},
    }
    description = "Post a purchase voucher to Tally once (file, direct HTTP, or via the bridge agent)."

    def _tally_cfg(self, ctx, p):
        cfg = p.get("tally") or ctx.config.get("tally")
        if not cfg or not cfg.get("company_name"):
            raise PermanentError("tally config (company_name, ledgers) is missing")
        return cfg

    def run(self, ctx, p):
        mode = p.get("mode") or "file"
        cfg = self._tally_cfg(ctx, p)
        bill = p["bill"]
        if mode == "bridge":
            return self._bridge(ctx, p, cfg)

        def post(key):
            xml = tally_envelope(cfg["company_name"], [purchase_voucher_xml(bill, cfg, key)])
            if mode == "file":
                out_dir = p.get("dir") or ctx.config.get("tally_dir") or "tally_out"
                os.makedirs(out_dir, exist_ok=True)
                path = os.path.join(out_dir, f"{key}.xml")
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    fh.write(xml)
                os.replace(tmp, path)
                return {"mode": "file", "file": path, "remote_id": key, "sha256": hashlib.sha256(xml.encode()).hexdigest()}
            url = p.get("url") or ctx.config.get("tally_url") or "http://localhost:9000"
            try:
                res = parse_tally_response(outgoing.call("POST", url, {"Content-Type": "text/xml"}, xml.encode("utf-8"), 60)[1].decode("utf-8", "replace"))
            except outgoing.NotAllowed as e:
                raise PermanentError(f"Tally's address can't be used: {e}", not_applied=True) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                refused = isinstance(getattr(e, "reason", e), ConnectionRefusedError)  # nothing was sent
                raise TransientError(f"Tally is not answering at {url}: {e}", not_applied=refused, away=True)
            if res["errors"] or res["exceptions"]:
                raise DataError("Tally refused the voucher: " + "; ".join(res["line_errors"][:3]), tally=res, answered=True, not_applied=True)
            return {"mode": "http", "remote_id": key, **res}

        return ctx.effect("post_voucher", post)

    def _bridge(self, ctx, p, cfg):
        # The bridge agent reports back through the API, which resumes this step with its result.
        def queue(key):
            xml = tally_envelope(cfg["company_name"], [purchase_voucher_xml(p["bill"], cfg, key)])
            msg = ctx.send("tally_bridge", ctx.tenant, {"kind": "tally_post", "case_id": ctx.case_id, "step": ctx.step_id,
                                                        "remote_id": key, "xml": xml})
            return {"queued": True, "msg_id": msg, "remote_id": key}
        ctx.effect("queue_voucher", queue)
        raise Suspend("waiting for the Tally bridge")

    def reconcile(self, ctx, idem_key, effect):
        if effect == "queue_voucher":
            for r in ctx.engine.store.all("SELECT msg_id, body FROM outbox WHERE case_id = ? AND channel = 'tally_bridge'", (ctx.case_id,)):
                if json.loads(r["body"]).get("remote_id") == idem_key:
                    return {"queued": True, "msg_id": r["msg_id"], "remote_id": idem_key, "reconciled": True}
            return None
        if effect == "post_voucher":
            path = os.path.join(ctx.config.get("tally_dir") or "tally_out", f"{idem_key}.xml")
            if os.path.exists(path):
                return {"mode": "file", "file": path, "remote_id": idem_key, "reconciled": True}
        return None

    def simulate(self, ctx, p):
        cfg = self._tally_cfg(ctx, p)
        xml = purchase_voucher_xml(p["bill"], cfg, "DRY-RUN")
        return {"simulated": True, "mode": p.get("mode") or "file", "voucher_xml_bytes": len(xml)}


# ------------------------------------------------------------------------------------------------ payouts

class SandboxPayouts:
    """A pretend payout provider that stores payouts in our own database. No money moves.
    A real provider (a licensed payout API) implements the same two methods."""

    def __init__(self, store, clock, tenant: str = "default"):
        self.store = store
        self.clock = clock
        self.tenant = tenant

    def pay(self, idem_key: str, payee: dict, amount: float, purpose: str) -> dict:
        with self.store.tx():
            row = self.store.one("SELECT * FROM sandbox_payouts WHERE idem_key = ?", (idem_key,))
            if row is None:
                pid = "sbx_" + hashlib.sha256(idem_key.encode()).hexdigest()[:16]
                self.store.run("INSERT INTO sandbox_payouts (tenant, idem_key, payout_id, payee, amount, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                               (self.tenant, idem_key, pid, json.dumps(payee, sort_keys=True), amount, self.clock.now()))
                row = {"payout_id": pid}
        return {"provider": "sandbox", "payout_id": row["payout_id"], "status": "processed", "amount": amount}

    def lookup(self, idem_key: str) -> dict | None:
        row = self.store.one("SELECT * FROM sandbox_payouts WHERE idem_key = ?", (idem_key,))
        if row is None:
            return None
        return {"provider": "sandbox", "payout_id": row["payout_id"], "status": "processed", "amount": row["amount"]}


class PayoutStep(StepType):
    """Pays a vendor through a payout provider. Only the sandbox provider exists in this version: real money
    needs a licensed provider's API, a lawyer's review of our role, and this step's approval gate."""

    name = "payout.transfer"
    side_effect = "money"
    connector = "payout"
    params = {
        "payee": {"type": "object", "required": True},
        "amount": {"type": "number", "required": True},
        "purpose": {"type": "string"},
        "provider": {"type": "string", "choices": ["sandbox"]},
        "max_amount": {"type": "number"},
    }
    description = "Pay a vendor once, only after an approval gate (sandbox provider only for now)."

    def _provider(self, ctx, name):
        if name != "sandbox":
            raise PermanentError(f"payout provider '{name}' is not installed")
        return SandboxPayouts(ctx.engine.store, ctx.engine.clock, ctx.tenant)

    def _checked(self, p):
        amount = round(float(p["amount"]), 2)
        if amount <= 0:
            raise DataError(f"payout amount must be positive, got {amount}")
        if p.get("max_amount") is not None and amount > float(p["max_amount"]):
            raise DataError(f"payout {amount} is above this flow's limit {p['max_amount']}")
        payee = p["payee"] or {}
        if not (payee.get("vpa") or payee.get("beneficiary_id")):
            raise DataError("payee needs a UPI id (vpa) or a provider beneficiary_id")
        return amount, payee

    def run(self, ctx, p):
        amount, payee = self._checked(p)
        prov = self._provider(ctx, p.get("provider") or "sandbox")
        return ctx.effect("payout", lambda key: prov.pay(key, payee, amount, p.get("purpose") or ""))

    def reconcile(self, ctx, idem_key, effect):
        return SandboxPayouts(ctx.engine.store, ctx.engine.clock, ctx.tenant).lookup(idem_key)

    def simulate(self, ctx, p):
        amount, payee = self._checked(p)
        return {"simulated": True, "would_pay": amount, "payee": payee.get("vpa") or payee.get("beneficiary_id")}


# ------------------------------------------------------------------------------------------------ messages

class NotifyStep(StepType):
    name = "notify.message"
    side_effect = "write"
    connector = None
    params = {
        "to": {"type": "string", "required": True},
        "text": {"type": "string", "required": True},
        "channel": {"type": "string"},
        "template": {"type": "string"},
        "data": {"type": "any"},
    }
    description = "Send a message (WhatsApp, console, file) once. 'to' is a person id in config.people or an address."

    def run(self, ctx, p):
        person = contact(ctx.config, p["to"]) or {}
        address = person.get("address", p["to"])
        channel = p.get("channel") or person.get("channel", "console")
        body = {"kind": "notice", "text": p["text"], "template": p.get("template"), "data": p.get("data")}
        return ctx.effect("send", lambda key: {"msg_id": ctx.send(channel, address, {**body, "idem_key": key}),
                                               "channel": channel, "to": address})
