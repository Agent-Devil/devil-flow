"""Approval codes, where keys may go, our own people's keys, wrong keys, and addresses inside the network."""
import json
import contextlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from devil_flow import our_people, outgoing
from devil_flow.access import Users
from devil_flow.api import Api
from devil_flow.channels import Dispatcher
from devil_flow.errors import TenantBreach
from devil_flow.our_people import OurPeople, WrongKeys
from devil_flow.practice import PracticeServer
from devil_flow.security import sign
from devil_flow.store import dumps
from test_api import call, serve

KEY = "their-real-key-123"


@pytest.fixture
def there():
    """An address that writes down which keys it was sent."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            srv.got.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")
        do_POST = do_GET

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    srv.got, srv.url = [], f"http://127.0.0.1:{srv.server_port}"
    Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()


@pytest.fixture
def web(engine):
    srv, base = serve(Api(engine, "master-token").handler())
    yield lambda key, method, path, body=None: call(base, method, path, body, {"Authorization": f"Bearer {key}"})
    srv.shutdown()


# ------------------------------------------------------------------ approval codes

GATE = {"flow": "pay", "case_key": "=trigger.id", "steps": {"g": {"type": "approval.gate", "params": {
    "amount": 1, "message": "Ok?", "facts": {"who": "Meera Nair"}, "policy": {"bands": [{"up_to": None, "approvers": ["asha"]}]}}}}}


def test_no_code_in_the_log_or_the_database(engine, capsys):
    engine.publish(GATE)
    engine.start_case("pay", {"id": "1"}, config={"people": {"asha": {"address": "asha", "channel": "console"}}})
    engine.run_until_idle()
    Dispatcher(engine).deliver()
    (a,) = engine.approvals()
    codes = [sign(a["approval_id"], d) for d in ("approve", "reject")]
    kept = "".join(dumps(engine.store.all(f"SELECT * FROM {t}")) for t in ("outbox", "approvals", "journal", "tasks", "cases"))
    said = capsys.readouterr().out
    assert a["approval_id"] in said and "Meera" not in said and not any(c in kept + said for c in codes)


def test_codes_kept_by_an_earlier_version_are_taken_out(tmp_path):
    from devil_flow import SQLiteStore
    path = str(tmp_path / "old.db")
    s = SQLiteStore(path)
    body = {"kind": "approval_request", "approval_id": "apr_1", "text": "Ok?", "facts": {"a": 1}, "approve": {"decision": "approve", "sig": "abc123"}}
    s.run("INSERT INTO outbox (tenant, msg_id, case_id, channel, recipient, body, status, created_at) VALUES ('a', 'm', NULL, 'whatsapp', 'x', ?, 'pending', 0)", (dumps(body),))
    s.close()
    kept = json.loads(SQLiteStore(path).one("SELECT body FROM outbox")["body"])
    assert kept == {"kind": "approval_request", "approval_id": "apr_1", "text": "Ok?", "approve": {"decision": "approve"}}


def test_what_stands_after_the_question_mark_is_not_logged(web, capsys):
    web("x", "GET", "/approve?id=apr_1&d=approve&sig=abcdef")
    out = capsys.readouterr().out
    assert "/approve?***" in out and "abcdef" not in out


# ------------------------------------------------------------------ where a key may go

@contextlib.contextmanager
def _asking(engine, url):
    engine.secrets.put("kaveri", "crm", KEY)
    engine.for_tenant("kaveri").publish({"flow": "f", "case_key": "=trigger.id", "steps": {"s": {"type": "http.get", "params": {"url": url + "/x", "auth_secret": "crm"}}}})
    yield


def _run(engine, n):
    cid, _ = engine.start_case("f", {"id": n}, tenant="kaveri")
    engine.run_until_idle()
    return engine.case(cid)["status"]


def test_a_key_goes_nowhere_before_the_owner_said_yes(engine, there, web):
    owner, engineer, boss = (Users(engine).add("kaveri", n, r) for n, r in (("asha", "owner"), ("dev", "engineer"), ("mana", "manager")))
    stranger = Users(engine).add("lotus", "bala", "owner")
    with _asking(engine, there.url):
        assert _run(engine, "1") == "blocked" and there.got == []
        (asked,) = web(owner, "GET", "/key-places")[1]["places"]
        assert (asked["name"], asked["place"], asked["state"]) == ("crm", there.url, "asked")
        yes = {"name": "crm", "place": there.url, "allow": True}
        assert [web(k, "POST", "/key-places", yes)[0] for k in (engineer, boss, stranger)] == [403, 403, 400]
        assert web(stranger, "GET", "/key-places")[1]["places"] == [] and _run(engine, "2") == "blocked" and there.got == []
        assert web(owner, "POST", "/key-places", {**yes, "place": "https://made.up"})[0] == 400
        assert web(owner, "POST", "/key-places", yes)[0] == 200
        assert _run(engine, "3") == "completed" and there.got == [f"Bearer {KEY}"]
        assert web(owner, "GET", "/people/log")[1]["log"][0]["what"] == "key_allowed"
        web(owner, "POST", "/key-places", {**yes, "allow": False})
        assert _run(engine, "4") == "blocked" and len(there.got) == 1


def test_an_engineer_can_not_move_claude_or_whatsapp_to_another_address(engine, there):
    from devil_flow.key_places import KeyPlaces, place_of
    from devil_flow.errors import PermanentError
    Users(engine).add("kaveri", "asha", "owner")
    places = KeyPlaces(engine.for_tenant("kaveri"), "kaveri")
    places.check("anthropic_api_key", KEY, "https://api.anthropic.com")
    places.check("whatsapp_token", KEY, "https://graph.facebook.com/v21.0")
    for name, url in (("anthropic_api_key", there.url), ("anthropic_api_key", "https://api.anthropic.com.evil.example"), ("whatsapp_token", "https://api.anthropic.com"),
                      ("anthropic_api_key", "http://api.anthropic.com"), ("anthropic_api_key", "https://api.anthropic.com@evil.example")):
        with pytest.raises(PermanentError):
            places.check(name, KEY, url)
    assert place_of("https://A.example:443/x?y") == "https://a.example"
    engine.secrets.put("kaveri", "whatsapp_token", KEY)
    engine.enqueue_message(None, "whatsapp", "+919800000001", {"text": "hi", "via": {"phone_number_id": "1", "api_base": there.url}}, tenant="kaveri")
    assert Dispatcher(engine, printer=lambda *_: None).deliver()["sent"] == 0 and there.got == []


def test_a_trial_without_people_asks_nobody(engine, there):
    with _asking(engine, there.url):
        assert _run(engine, "1") == "completed" and there.got == [f"Bearer {KEY}"]


# ------------------------------------------------------------------ our own keys

def test_our_own_people_have_a_key_with_their_name_that_ends(engine, clock, web, monkeypatch):
    ours = OurPeople(engine)
    key = ours.add("dev", 10)
    assert key not in dumps(ours.store.all("SELECT * FROM our_people"))
    engine.publish(GATE)
    code, res = web(key, "POST", "/cases", {"flow": "pay", "trigger": {"id": "1"}, "actor": "asha", "tenant": "kaveri",
                                            "config": {"people": {"asha": {"address": "asha"}}}})
    assert code == 201 and engine.journal(res["case_id"])[0]["actor"] == "devil.ai:dev"
    engine.run_until_idle()
    (a,) = engine.approvals()
    assert web(key, "POST", f"/approvals/{a['approval_id']}/decide", {"approver": "asha", "decision": "approve", "sig": sign(a["approval_id"], "approve")})[0] == 403
    seen = web("master-token", "GET", "/our/people")[1]["log"]
    assert {"dev", "master"} <= {x["name"] for x in seen} and any(x["what"] == "POST /cases" and x["client"] == "kaveri" for x in seen)
    assert key not in dumps(seen)
    clock.advance(11 * 86400)
    assert web(key, "GET", "/cases")[0] == 401
    key = ours.add("dev", 10)
    assert web(key, "GET", "/cases")[0] == 200 and ours.remove("dev") and web(key, "GET", "/cases")[0] == 401
    for name, days in (("master", 3), ("Dev", 3), ("dev", 91), ("dev", 0)):
        with pytest.raises(ValueError):
            ours.add(name, days)


def test_the_master_key_can_be_shut_out(engine, monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_MASTER_LOGIN", "off")
    srv, base = serve(Api(engine, "master-token").handler())
    try:
        assert call(base, "GET", "/cases", headers={"Authorization": "Bearer master-token"})[0] == 401
        assert call(base, "GET", "/cases", headers={"Authorization": f"Bearer {OurPeople(engine).add('dev')}"})[0] == 200
    finally:
        srv.shutdown()


def test_a_client_can_not_reach_our_tables(engine):
    for sql in ("SELECT * FROM our_people", "SELECT * FROM our_log", "SELECT * FROM our_wrong_keys"):
        with pytest.raises(TenantBreach):
            engine.for_tenant("kaveri").store.all(sql)
    with pytest.raises(Exception):
        OurPeople(engine.for_tenant("kaveri"))


# ------------------------------------------------------------------ wrong keys

def test_wrong_keys_are_counted_slowed_and_told_but_a_right_key_still_works(engine, web, monkeypatch, capsys):
    slept = []
    monkeypatch.setattr(our_people.time, "sleep", slept.append)
    monkeypatch.setenv("DEVIL_FLOW_ALERT", "devil,file,ops")
    right = Users(engine).add("kaveri", "asha", "owner")
    assert {web(f"dfu_wrong{n}", "GET", "/cases")[0] for n in range(60)} == {401}
    assert len(slept) == 40 and web(right, "GET", "/cases")[0] == 200
    (hour,) = web("master-token", "GET", "/wrong-keys")[1]["hours"]
    assert hour["times"] == 50 and web(right, "GET", "/wrong-keys")[0] == 404  # saved in steps, so that it isn't a write for each
    told = [m for m in engine.outbox() if m["body"]["kind"] == "alert"]
    assert len(told) == 1 and "50 wrong keys" in told[0]["body"]["text"] and capsys.readouterr().out.count("WARNING") == 1


def test_made_up_addresses_do_not_fill_the_database(engine, monkeypatch):
    monkeypatch.setattr(our_people.time, "sleep", lambda s: None)
    w = WrongKeys(engine)
    for n in range(500):
        w.one_more("10.0.0.1", f"made-up, {n}")
    assert len(w.report()) == our_people.MOST_ADDRESSES + 1


# ------------------------------------------------------------------ inside the network

@pytest.mark.parametrize("setting,ok", [(None, False), ("10.0.0.0/8", False), ("nonsense", False), ("127.0.0.1", True)])
def test_inside_only_what_the_server_names(there, monkeypatch, setting, ok):
    monkeypatch.delenv("DEVIL_FLOW_PRIVATE_OK")
    if setting:
        monkeypatch.setenv("DEVIL_FLOW_PRIVATE_OK", setting)
    with contextlib.nullcontext() if ok else pytest.raises(outgoing.NotAllowed):
        outgoing.call("GET", there.url, {}, None, 5)
    with contextlib.nullcontext() if ok else pytest.raises(outgoing.NotAllowed):
        outgoing.look_up(there.url)
    assert len(there.got) == ok
    if ok:
        monkeypatch.setenv("DEVIL_FLOW_ONLY_PUBLIC", "on")
        with pytest.raises(outgoing.NotAllowed):
            outgoing.call("GET", there.url, {}, None, 5)


def test_the_practice_world_in_this_program_can_be_reached_and_nothing_beside_it(there, monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_ONLY_PUBLIC", "on")
    world = PracticeServer().start()
    with contextlib.suppress(outgoing.urllib.error.HTTPError):
        outgoing.call("GET", world.url, {}, None, 5)
    with pytest.raises(outgoing.NotAllowed):
        outgoing.call("GET", there.url, {}, None, 5)
    with pytest.raises(outgoing.NotAllowed):
        outgoing.fetch("GET", world.url, {}, None, 5, public=True)
    world.stop()
    assert not outgoing.STAND_INS
