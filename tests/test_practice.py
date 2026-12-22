"""The practice world: each stand-in behaves like the real service in the ways flows depend on, and a WhatsApp
approval goes all the way round (message out, button pressed, signed webhook back, case carries on)."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from devil_flow.api import Api
from devil_flow.channels import Dispatcher
from devil_flow.practice import PracticeServer


@pytest.fixture
def world():
    srv = PracticeServer().start()
    yield srv
    srv.stop()


def call(url, method="GET", body=None, token="t", key=None, raw=None, ctype="application/json"):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    headers = {"Content-Type": ctype}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            b = r.read()
            return r.status, (json.loads(b) if r.headers.get("Content-Type") == "application/json" else b)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def test_tokens_idempotency_and_faults(world):
    u = world.url + "/crm/v1/contacts"
    assert call(u, token=None)[0] == 401
    assert call(u, token="bad")[0] == 401
    s1, a = call(u, "POST", {"name": "Meera", "email": "m@example.com"}, key="k1")
    s2, b = call(u, "POST", {"name": "Meera", "email": "m@example.com"}, key="k1")  # a retry: same answer
    assert (s1, s2) == (201, 201) and a == b and len(world.world.contacts) == 1
    assert call(u, "POST", {"name": "Meera", "email": "M@example.com"})[0] == 409  # a real duplicate
    call(world.url + "/_control/fail", "POST", {"path": "/crm/", "status": 429, "times": 1}, token=None)
    assert call(u)[0] == 429
    assert call(u + "?email=m@example.com")[1]["data"][0]["id"] == a["id"]


def test_instagram_publishes_a_container_once(world):
    base = world.url + "/instagram/v1/acct1"
    assert call(base + "/media", "POST", {"caption": "x", "image_url": "http://no"})[0] == 400
    _, c = call(base + "/media", "POST", {"caption": "Launch day", "image_url": "https://cdn.example.com/a.jpg"})
    s, m = call(base + "/media_publish", "POST", {"creation_id": c["id"]})
    assert s == 200
    assert call(base + "/media_publish", "POST", {"creation_id": c["id"]})[0] == 400  # already published
    assert [x["id"] for x in call(base + "/media")[1]["data"]] == [m["id"]]


def test_storage_and_database(world):
    s, r = call(world.url + "/storage/v1/reports/2026/12/daily.csv", "PUT", raw=b"a,b\n1,2\n", ctype="text/csv")
    assert s == 200 and r["etag"]
    assert call(world.url + "/storage/v1/reports/2026/12/daily.csv")[1] == b"a,b\n1,2\n"
    assert call(world.url + "/storage/v1/reports?prefix=2026/")[1]["keys"] == ["2026/12/daily.csv"]
    db = world.url + "/db/v1/orders/rows"
    assert call(db, "POST", {"rows": [{"id": 1, "v": "a"}, {"id": 2, "v": "b"}], "key": "id"})[1]["inserted"] == 2
    assert call(db, "POST", {"rows": [{"id": 2, "v": "c"}], "key": "id"})[1] == {
        "table": "orders", "inserted": 0, "updated": 1, "rows_now": 2}
    assert call(db + "?id=2")[1]["rows"] == [{"id": 2, "v": "c"}]


def test_shop_orders_repeat_for_the_same_window(world):
    a = call(world.url + "/shop/v1/orders?since=s&until=u")[1]["orders"]
    b = call(world.url + "/shop/v1/orders?since=s&until=u")[1]["orders"]
    assert a == b and len(a) >= 2


def test_whatsapp_approval_round_trip(engine, world, monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_WA_APP_SECRET", "practice-app-secret")
    api = Api(engine, "admin-token")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), api.handler())
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    world.world.webhook_url = f"http://127.0.0.1:{httpd.server_address[1]}/webhooks/whatsapp"
    world.world.app_secret = "practice-app-secret"
    try:
        engine.secrets.put("brand", "whatsapp_token", "wa-practice-token")
        people = {"asha": {"address": "+919800000011", "channel": "whatsapp"},
                  "kiran": {"address": "+919800000012", "channel": "whatsapp"}}
        doc = {"flow": "ok_to_send", "case_key": "=trigger.id", "steps": {
            "gate": {"type": "approval.gate", "params": {
                "message": "Send the newsletter to 4,200 subscribers?", "maker": "asha",
                "policy": {"bands": [{"up_to": None, "approvers": ["kiran"], "quorum": 1}]}}},
            "done": {"type": "core.set", "params": {"sent": True}}},
            "edges": [{"from": "gate", "to": "done", "when": "=gate.approved"}]}
        fid, _ = engine.publish(doc)
        cid, _ = engine.start_case(fid, {"id": "nl-1"}, tenant="brand",
                                   config={"people": people, **world.config()})
        engine.run_until_idle()
        assert Dispatcher(engine, printer=lambda *_: None).deliver()["sent"] == 1
        msg = world.world.wa_messages[0]
        assert msg["to"] == "919800000012" and msg["type"] == "interactive"
        # someone else's phone cannot approve
        res = world.world.press(msg["id"], "approve", sender="919800000099")
        assert "different phone" in json.dumps(res["response"])
        res = world.world.press(msg["id"], "approve")
        assert res["delivered"] and res["status"] == 200
        engine.run_until_idle()
        assert engine.case(cid)["status"] == "completed"
        assert engine.state(cid).outputs["done"] == {"sent": True}
    finally:
        httpd.shutdown()


def test_resend_safe_write_recovers_and_unsafe_one_asks_a_person(engine, world, clock):
    engine.secrets.put("t", "tok", "x")
    world.world.faults.append({"path": "/db/v1/a/", "status": 503, "times": 1})
    world.world.faults.append({"path": "/db/v1/b/", "status": 503, "times": 1})

    def doc(table, safe):
        return {"flow": "w_" + table, "case_key": "=trigger.id", "steps": {"w": {"type": "http.post", "params": {
            "url": world.url + f"/db/v1/{table}/rows", "auth_secret": "tok", "safe_to_resend": safe,
            "json": {"rows": [{"id": 1}], "key": "id"}}}}, "edges": []}

    out = {}
    for table, safe in (("a", True), ("b", False)):
        fid, _ = engine.publish(doc(table, safe))
        cid, _ = engine.start_case(fid, {"id": "1"}, tenant="t")
        for _ in range(4):
            engine.run_until_idle()
            clock.advance(600)
        out[table] = engine.case(cid)["status"]
    assert out == {"a": "completed", "b": "needs_human"}
    assert len(world.world.tables["a"]) == 1 and "b" not in world.world.tables or world.world.tables["b"] == []
