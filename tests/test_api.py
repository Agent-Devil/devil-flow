"""HTTP API, WhatsApp webhook, Tally bridge (against a fake Tally), and many workers at once."""
import hashlib
import hmac
import io
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from devil_flow import Engine, FunctionStep
from devil_flow.api import Api
from devil_flow.bridge import Bridge
from devil_flow.channels import Dispatcher, WhatsAppCloud, approval_payload
from devil_flow.security import sign
from devil_flow.store import dumps

PEOPLE = {"owner": {"address": "+91 90000 00001", "channel": "whatsapp"}}
BILL = {"vendor": {"name": "Golconda Electricals", "gstin": "36AAJFG2290B1ZO"}, "invoice_number": "82",
        "invoice_date": "2026-06-11", "line_items": [{"gst_rate": 18, "taxable_value": 100.0}],
        "amounts": {"taxable_value": 100.0, "cgst": 9.0, "sgst": 9.0, "igst": 0.0, "round_off": 0.0, "total": 118.0}}
TALLY = {"company_name": "Kaveri Spice Works Pvt Ltd", "purchase_ledger_by_rate": {"18": "Purchase GST 18%"},
         "cgst_ledger": "Input CGST", "sgst_ledger": "Input SGST"}


def serve(handler_cls):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def call(base, method, path, body=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            text = r.read().decode()
            return r.status, (json.loads(text) if "json" in r.headers.get("Content-Type", "") else text)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


@pytest.fixture
def api(engine):
    srv, base = serve(Api(engine, token="t0ken").handler())
    yield engine, base
    srv.shutdown()


AUTH = {"Authorization": "Bearer t0ken"}


def test_api_publish_start_decide_audit(api):
    eng, base = api
    doc = {"flow": "pay", "case_key": "=trigger.id", "steps": {
        "gate": {"type": "approval.gate", "params": {"amount": 10, "message": "ok?",
                 "policy": {"bands": [{"up_to": None, "approvers": ["owner"]}]}}}}}
    assert call(base, "POST", "/flows", doc)[0] == 401
    code, res = call(base, "POST", "/flows", doc, AUTH)
    assert code == 201 and res["version"] == 1
    code, res = call(base, "POST", "/flows", {"flow": "bad", "steps": {"x": {"type": "nope"}}}, AUTH)
    assert code == 422
    code, res = call(base, "POST", "/cases", {"flow": "pay", "trigger": {"id": "1"}, "config": {"people": PEOPLE}}, AUTH)
    cid = res["case_id"]
    eng.run_until_idle()
    a = call(base, "GET", f"/approvals?case={cid}&status=pending", headers=AUTH)[1]["approvals"][0]
    code, page = call(base, "GET", f"/approve?id={a['approval_id']}&d=approve&sig={sign(a['approval_id'], 'approve')}")
    assert code == 410 and "Open the app" in page  # nobody answers with a link alone
    assert call(base, "POST", f"/approvals/{a['approval_id']}/decide", {"approver": a["approver"], "decision": "approve",
                "sig": sign(a["approval_id"], "approve")}, AUTH)[0] == 200
    code, case = call(base, "GET", f"/cases/{cid}", headers=AUTH)
    assert case["case"]["status"] == "completed" and case["outputs"]["gate"]["approved"]
    code, md = call(base, "GET", f"/cases/{cid}/audit", headers=AUTH)
    assert "hash chain is intact" in md and "| owner | 1 | approved |" in md


def test_whatsapp_button_reply_approves(api, monkeypatch):
    eng, base = api
    monkeypatch.setenv("DEVIL_FLOW_WA_APP_SECRET", "appsecret")
    eng.publish({"flow": "pay", "case_key": "=trigger.id", "steps": {
        "gate": {"type": "approval.gate", "params": {"amount": 10, "message": "ok?",
                 "policy": {"bands": [{"up_to": None, "approvers": ["owner"]}]}}}}})
    cid, _ = eng.start_case("pay", {"id": "1"}, config={"people": PEOPLE})
    eng.run_until_idle()
    msg = [m for m in eng.outbox() if m["body"]["kind"] == "approval_request"][0]
    wa = WhatsAppCloud("tok", "123").build(msg["recipient"], msg["body"])
    assert wa["to"] == "919000000001" and wa["interactive"]["action"]["buttons"][0]["reply"]["title"] == "Approve"
    payload_id = wa["interactive"]["action"]["buttons"][0]["reply"]["id"]

    def hook(from_phone):
        body = json.dumps({"entry": [{"changes": [{"value": {"messages": [{"from": from_phone, "id": "wamid.1", "type": "interactive",
                          "interactive": {"type": "button_reply", "button_reply": {"id": payload_id, "title": "Approve"}}}]}}]}]}).encode()
        sig = "sha256=" + hmac.new(b"appsecret", body, hashlib.sha256).hexdigest()
        return body, sig

    body, sig = hook("919000000001")
    assert call(base, "POST", "/webhooks/whatsapp", raw=body, headers={"X-Hub-Signature-256": "sha256=bad"})[0] == 401
    body2, sig2 = hook("919999999999")  # someone else forwards the button
    res = call(base, "POST", "/webhooks/whatsapp", raw=body2, headers={"X-Hub-Signature-256": sig2})[1]
    assert "different phone" in res["results"][0]["error"]
    res = call(base, "POST", "/webhooks/whatsapp", raw=body, headers={"X-Hub-Signature-256": sig})[1]
    assert res["results"][0]["result"]["approved"] is True
    assert eng.case(cid)["status"] == "completed"


class FakeTally(BaseHTTPRequestHandler):
    posted: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        FakeTally.posted.append(body)
        reply = "<RESPONSE><CREATED>1</CREATED><ALTERED>0</ALTERED><ERRORS>0</ERRORS><EXCEPTIONS>0</EXCEPTIONS></RESPONSE>"
        self.send_response(200)
        self.end_headers()
        self.wfile.write(reply.encode())


def test_tally_bridge_posts_once_and_resumes_case(api, tmp_path):
    eng, base = api
    FakeTally.posted = []
    tally_srv, tally_url = serve(FakeTally)
    eng.secrets.put("kaveri", "bridge_token", "bt-123")
    eng.publish({"flow": "book", "case_key": "=trigger.id", "steps": {
        "book": {"type": "tally.voucher", "params": {"bill": "=trigger.bill", "mode": "bridge"}},
        "after": {"type": "core.set", "params": {"rid": "=book.remote_id", "created": "=book.created"}}},
        "edges": [{"from": "book", "to": "after"}]})
    cid, _ = eng.start_case("book", {"id": "1", "bill": BILL}, tenant="kaveri", config={"tally": TALLY})
    eng.run_until_idle()
    assert eng.case(cid)["status"] == "waiting"
    bad = Bridge(base, "kaveri", "wrong", tally_url, str(tmp_path / "b0.db"))
    with pytest.raises(urllib.error.HTTPError):
        bad.once()
    b = Bridge(base, "kaveri", "bt-123", tally_url, str(tmp_path / "b.db"))
    assert b.once() == 1
    assert b.once() == 0
    assert len(FakeTally.posted) == 1 and 'REMOTEID="' in FakeTally.posted[0]
    eng.run_until_idle()
    assert eng.case(cid)["status"] == "completed"
    assert eng.state(cid).outputs["after"]["created"] == 1
    tally_srv.shutdown()


def test_one_job_the_server_refuses_does_not_hold_up_the_others(tmp_path, monkeypatch, capsys):
    b = Bridge("http://server", "kaveri", "t", "http://tally", str(tmp_path / "b.db"))
    sent = []

    def api(method, path, body=None):
        if method == "GET":
            return {"jobs": [{"msg_id": m, "xml": "<x/>"} for m in ("msg_1", "msg_2", "msg_3")]}
        sent.append(path[-5:])
        if path.endswith("msg_1"):
            raise urllib.error.HTTPError(path, 409, "Conflict", {}, io.BytesIO(b"{}"))
    posted = []
    monkeypatch.setattr(b, "_api", api)
    monkeypatch.setattr(b, "post_to_tally", lambda xml: posted.append(xml) or {"ok": True})
    assert b.once() == 2 and sent == ["msg_1", "msg_2", "msg_3"]
    assert "msg_1 (HTTP 409)" in capsys.readouterr().out
    b.once()
    assert len(posted) == 3  # told again, but never posted again


def test_tally_direct_http_and_file_modes(engine, tmp_path):
    FakeTally.posted = []
    srv, url = serve(FakeTally)
    engine.publish({"flow": "book", "case_key": "=trigger.id", "steps": {
        "h": {"type": "tally.voucher", "params": {"bill": "=trigger.bill", "mode": "http", "url": url}},
        "f": {"type": "tally.voucher", "params": {"bill": "=trigger.bill", "mode": "file", "dir": str(tmp_path)}}}})
    cid, _ = engine.start_case("book", {"id": "1", "bill": BILL}, config={"tally": TALLY})
    engine.run_until_idle()
    out = engine.state(cid).outputs
    assert out["h"]["created"] == 1 and len(FakeTally.posted) == 1
    xml = open(out["f"]["file"]).read()
    assert "<LEDGERNAME>Input CGST</LEDGERNAME>" in xml and "<AMOUNT>118.00</AMOUNT>" in xml
    srv.shutdown()


def test_console_dispatch_prints_approve_command(engine):
    engine.publish({"flow": "pay", "case_key": "=trigger.id", "steps": {
        "gate": {"type": "approval.gate", "params": {"amount": 10, "message": "Pay?", "facts": {"vendor": "V"},
                 "policy": {"bands": [{"up_to": None, "approvers": ["owner"]}]}}}}})
    engine.start_case("pay", {"id": "1"}, config={"people": {"owner": {"address": "o", "channel": "console"}}})
    engine.run_until_idle()
    printed = []
    assert Dispatcher(engine, printer=printed.append).deliver() == {"sent": 1, "failed": 0}
    (a,) = engine.approvals(status="pending")
    everything = printed[0] + dumps(engine.outbox("sent"))
    assert f"devil_flow decide {a['approval_id']} approve" in printed[0]
    assert "vendor" not in everything and not any(sign(a["approval_id"], d) in everything for d in ("approve", "reject"))


def test_many_workers_never_run_a_step_twice(store, registry, clock):
    if store.kind != "postgres":
        pytest.skip("real parallel workers need Postgres")
    runs = []
    lock = threading.Lock()

    def work(ctx, p):
        with lock:
            runs.append((ctx.case_id, ctx.step_id))
        return {}

    registry.add(FunctionStep("x.count", work, side_effect="read"))
    steps = {f"s{i}": {"type": "x.count"} for i in range(4)}
    steps["end"] = {"type": "x.count"}
    edges = [{"from": f"s{i}", "to": "end"} for i in range(4)]
    eng0 = Engine(store, registry, clock, worker_id="setup")
    eng0.publish({"flow": "par", "case_key": "=trigger.id", "steps": steps, "edges": edges})
    for i in range(20):
        eng0.start_case("par", {"id": str(i)})
    from devil_flow import PostgresStore
    errors = []

    def worker(n):
        try:
            Engine(PostgresStore(store.dsn), registry, clock, worker_id=f"w{n}").run_until_idle()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert len(runs) == 100 and len(set(runs)) == 100
    for c in eng0.cases(limit=100):
        assert c["status"] == "completed"
        assert eng0.verify_chain(c["case_id"])[0]
