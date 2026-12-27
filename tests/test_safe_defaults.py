"""What holds on a server where nobody has set anything special."""
import datetime as dt
import re
import socket

import pytest

from devil_flow import api as api_module
from devil_flow import cli
from devil_flow.admin_keys import AdminKeys, make
from devil_flow.api import Api, _for_the_log
from devil_flow.crowd import Crowd, address
from devil_flow.errors import ApprovalError
from devil_flow.lock import money_lock
from devil_flow.signin import DEVICE_ENDS, DEVICE_LASTS
from devil_flow.access import Users
from tests.test_api import call, serve
from tests.test_lock import ask, one, say, with_lock
from tests.test_signin import A, phone, team  # noqa: F401
from tests.test_patient_server import raw


@pytest.fixture
def at(engine):
    servers = []

    def start(**kw):
        api = Api(engine, **{"token": "t0ken", **kw})
        srv, base = serve(api.handler())
        servers.append(srv)
        return api, base
    yield start
    for srv in servers:
        srv.shutdown()


def test_named_keys_replace_the_shared_one(at, engine, monkeypatch):
    key, entry = make("asha", 30)
    old, gone = make("old", 1, dt.date(2020, 1, 1))
    monkeypatch.setenv("DEVIL_FLOW_ADMIN_KEYS", f"{entry}, {gone},")
    _, base = at()
    for bad in ("t0ken", old, key + "x", "", entry.rpartition(":")[2]):
        assert call(base, "GET", "/cases", headers={"Authorization": f"Bearer {bad}"})[0] == 401
    assert call(base, "GET", "/cases", headers={"Authorization": f"Bearer {key}"})[0] == 200


def test_keys_that_can_not_be_read_open_nothing(at, monkeypatch, capsys):
    monkeypatch.setenv("DEVIL_FLOW_ADMIN_KEYS", "asha:2099-01-01:abc, b:2099-02-31:" + "0" * 64)
    _, base = at()
    assert call(base, "GET", "/cases", headers={"Authorization": "Bearer t0ken"})[0] == 401
    assert capsys.readouterr().out.count("opens nothing") == 2


def test_the_last_day_counts():
    key, entry = make("asha", 2, dt.date(2026, 12, 27))
    keys = AdminKeys(entry)
    assert [keys.who(key, dt.date(2026, 12, d)) for d in (27, 29, 30)] == ["asha", "asha", None]
    for name, days in (("Asha", 5), ("a:b", 5), ("a", 0), ("a", 5000)):
        with pytest.raises(ValueError):
            make(name, days)


def test_a_case_says_which_key_was_used(at, engine, team, monkeypatch, capsys):  # noqa: F811
    one(engine)
    key, entry = make("asha", 30)
    monkeypatch.setenv("DEVIL_FLOW_ADMIN_KEYS", entry)
    _, base = at()
    cid = ask(engine, team)
    code, _ = call(base, "POST", f"/cases/{cid}/cancel", {"actor": "somebody else", "reason": "test"}, {"Authorization": f"Bearer {key}"})
    assert code == 200 and "cancel: done with the admin key asha" in api_module.audit.report(engine, cid) and engine.verify_chain(cid)[0]
    assert "key=asha" in capsys.readouterr().out


def test_the_command_that_makes_a_key(capsys):
    cli.main(["admin-key", "asha", "--days", "5"])
    out = capsys.readouterr().out
    assert AdminKeys(re.search(r"asha:\S+", out)[0]).who(re.search(r"dfa_\S+", out)[0]) == "asha"


def test_money_needs_the_lock_until_the_owner_says_otherwise(engine, team, monkeypatch):  # noqa: F811
    monkeypatch.delenv("DEVIL_FLOW_MONEY_LOCK")
    one(engine, amount="=trigger.amount")
    with pytest.raises(ApprovalError, match="phone's lock"):
        say(engine, "ravi", ask(engine, team, amount=1))
    assert say(engine, "ravi", ask(engine, team, amount=0))["approved"]  # no money in it
    boss = team["boss"]
    mine = with_lock(engine, boss)
    boss.set_money_lock(None, mine.answer(boss.lock_question(for_="money")))
    assert money_lock(engine.store, A) is None and say(engine, "ravi", ask(engine, team, amount=1))["approved"]


@pytest.mark.parametrize("said,wanted", [("off", None), ("OFF ", None), ("5000", 5000), ("", 0), ("of", 0), ("-1", 0), ("nan", 0)])
def test_the_servers_own_start(engine, monkeypatch, said, wanted):
    monkeypatch.setenv("DEVIL_FLOW_MONEY_LOCK", said)
    assert money_lock(engine.store, A) == wanted


def test_a_phone_signs_in_again_after_a_while(engine, team):  # noqa: F811
    token, session = phone(engine, team["raju"].sign_in_code()["code"])
    step = DEVICE_LASTS // 2
    for _ in range(DEVICE_ENDS // step - 1):
        engine.clock.advance(step)
        assert Users(engine).login(token)
    engine.clock.advance(step - 1)
    assert Users(engine).login(token) and session.devices()
    engine.clock.advance(1)
    assert Users(engine).login(token) is None and not session.devices()


def test_one_address_can_not_take_everything():
    now = [0.0]
    crowd = Crowd(quick=3, steady=1, now=lambda: now[0])
    assert [crowd.lets_in("a") for _ in range(4)] == [True, True, True, False]
    assert crowd.lets_in("b") and all(crowd.lets_in(None) for _ in range(9))
    now[0] = 1.0
    assert crowd.lets_in("a") and not crowd.lets_in("a")


def test_whose_request_it_is(monkeypatch):
    assert address("203.0.113.9", {}) == "203.0.113.9" and address("127.0.0.1", {}) is None and address("::ffff:127.0.0.1", {}) is None
    assert address("2001:db8::1", {}) == address("2001:db8::2", {})
    assert address("203.0.113.9", {"CF-Connecting-IP": "203.0.113.7"}) == "203.0.113.9"  # not asked for, so not believed
    assert address("10.0.0.1", {}) is None and address("fd00::1", {}) is None  # a proxy, not a caller
    monkeypatch.setenv("DEVIL_FLOW_CLIENT_HEADER", "CF-Connecting-IP")
    assert address("10.0.0.1", {"CF-Connecting-IP": "203.0.113.9"}) == "203.0.113.9"
    assert address("10.0.0.1", {}) is None and address("10.0.0.1", {"CF-Connecting-IP": "x"}) is None


def test_too_many_requests_get_an_answer(at, monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_CLIENT_HEADER", "X-From")
    api, base = at()
    api.crowd = Crowd(quick=2, steady=0)
    flood, other = {"X-From": "203.0.113.9"}, {"X-From": "203.0.113.10"}
    assert [call(base, "GET", "/cases", headers=flood)[0] for _ in range(3)] == [401, 401, 429]
    assert call(base, "GET", "/cases", headers=other)[0] == 401 and call(base, "GET", "/health", headers=flood)[0] == 200


def test_a_full_server_says_so_at_once(engine, monkeypatch):
    import threading
    monkeypatch.setattr(api_module, "MOST_AT_ONCE", 1)
    srv = Api(engine, "t0ken").server(port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        with socket.create_connection(("127.0.0.1", srv.server_port)):
            assert " 503 " in raw(base, b"")
    finally:
        srv.shutdown()


def test_a_stranger_can_not_make_us_take_a_large_body(at):
    _, base = at()
    head = "POST /cases HTTP/1.1\r\nContent-Length: 4000000\r\n"
    assert " 401 " in raw(base, f"{head}\r\n".encode())  # before any of it is there
    assert " 401 " in raw(base, f"{head}Authorization: Bearer wrong\r\n\r\n".encode())
    assert call(base, "POST", "/flows/check", {"x": "y" * 100_000}, {"Authorization": "Bearer t0ken"})[0] != 401


def test_the_log_keeps_no_way_in():
    line = _for_the_log('"GET /approve?id=apr_1&d=approve&sig=abc123 HTTP/1.1" 200 -')
    assert "abc123" not in line and "id=apr_1" in line and line.endswith('HTTP/1.1" 200 -')
    assert _for_the_log("/personal/x /webhooks/whatsapp?hub.verify_token=s3cret") == "/personal/*** /webhooks/whatsapp?hub.verify_token=***"
    assert _for_the_log("a\r\nb\x1b[2Jc") == "a\\x0d\\x0ab\\x1b[2Jc"


def test_whatsapp_set_up_is_closed_without_its_word(at, monkeypatch):
    _, base = at()
    ask_ = "/webhooks/whatsapp?hub.mode=subscribe&hub.challenge=42"
    monkeypatch.delenv("DEVIL_FLOW_WA_VERIFY_TOKEN", raising=False)
    assert call(base, "GET", ask_)[0] == 403
    monkeypatch.setenv("DEVIL_FLOW_WA_VERIFY_TOKEN", "word")
    assert call(base, "GET", ask_)[0] == 403 and call(base, "GET", ask_ + "&hub.verify_token=word")[0] == 200


def test_every_answer_has_the_safe_headers(at):
    _, base = at()
    for path in ("/health", "/cases", "/app", "/approve", "/nothing"):
        got = raw(base, f"GET {path} HTTP/1.1\r\n\r\n".encode()).lower()
        for name in ("x-content-type-options: nosniff", "referrer-policy:", "strict-transport-security:", "cache-control: no-store"):
            assert got.count(name) == 1, (path, name)


def test_the_image_gets_exact_versions():
    """A package that is added to pyproject.toml has to be in constraints.txt too, or the server gets whatever is newest."""
    import pathlib
    import tomllib
    top = pathlib.Path(__file__).parent.parent
    name = lambda line: re.match(r"[A-Za-z0-9_.-]+", line)[0].lower().replace("_", "-")  # noqa: E731
    project = tomllib.loads((top / "pyproject.toml").read_text())["project"]
    extras = re.search(r'"\.\[([a-z,]+)\]"', (top / "Dockerfile").read_text())[1].split(",")
    wanted = [project["dependencies"], (top / "reader/requirements.txt").read_text().split()]
    for e in extras:
        wanted[0] = wanted[0] + project["optional-dependencies"][e]
    for need, where in zip(wanted, ("constraints.txt", "reader/constraints.txt")):
        lines = [x for x in (top / where).read_text().splitlines() if x and not x.startswith("#")]
        assert all("==" in x for x in lines) and {name(x) for x in need} <= {name(x) for x in lines}, where


def test_the_made_up_company_needs_no_lock_to_try_a_yes(engine, monkeypatch):
    from devil_flow.demo import TENANT, prepare
    monkeypatch.delenv("DEVIL_FLOW_MONEY_LOCK")
    prepare(engine)
    assert money_lock(engine.store, TENANT) is None and money_lock(engine.store, "a real one") == 0
