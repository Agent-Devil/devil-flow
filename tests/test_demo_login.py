"""The demo key opens the made-up company and nothing else."""
import pytest

from devil_flow.access import Users
from devil_flow.api import Api
from devil_flow.demo_login import MIN_KEY, VARIABLE, DemoLogin
from devil_flow.signin import hashed

from test_api import call, serve
from test_lock import HOME, Phone

KEY = "a-long-made-up-demo-key-0123456789+/="


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture
def site(engine):
    engine.publish({"flow": "real", "case_key": "=trigger.id", "steps": {"look": {"type": "human.task", "params": {
        "assignee": "asha", "title": "REAL WORK", "instructions": "x"}}}})
    engine.start_case("real", {"id": "R1"}, tenant="kaveri")  # a real client with the same name as the made-up one
    engine.run_until_idle()
    real = Users(engine).add("kaveri", "asha", "owner")
    demo = DemoLogin(KEY)
    srv, base = serve(Api(engine, token="t0ken", demo=demo).handler())
    yield engine, base, real, demo
    srv.shutdown()
    demo.close()


def tables(engine):
    return {t: engine.store.one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("users", "flows", "cases", "secrets", "approvals")}


def test_the_key_shows_the_made_up_company_and_leaves_the_real_one_alone(site):
    engine, base, real, _ = site
    before = tables(engine)
    code, d = call(base, "GET", "/app/data", headers=bearer(KEY))
    assert code == 200 and d["me"]["user_id"] == "brand_manager"
    assert len(d["mine"]) == 2 and "REAL WORK" not in str(d)
    approval = d["mine"][0]["approval_id"]
    assert call(base, "POST", f"/approvals/{approval}/decide", {"decision": "approve"}, bearer(KEY))[0] == 200
    assert len(call(base, "GET", "/app/data", headers=bearer(KEY))[1]["mine"]) == 1
    assert "REAL WORK" in str(call(base, "GET", "/app/data", headers=bearer(real))[1])
    assert tables(engine) == before


def test_a_name_after_the_key_shows_another_person(site):
    _, base, _, _ = site
    for who in ("marketing_head", "ravi", "asha", "ops", "kavya"):
        code, d = call(base, "GET", "/app/data", headers=bearer(f"{KEY}-{who}"))
        assert code == 200 and d["me"]["user_id"] == who
    assert call(base, "GET", "/app/data", headers=bearer(f"{KEY}-ravi"))[1]["stuck"]


@pytest.mark.parametrize("wrong", ["", KEY[:-1], KEY + "-", KEY + "-nobody", KEY + "x", "dfu_" + KEY])
def test_anything_else_is_refused_and_starts_nothing(site, wrong):
    _, base, _, demo = site
    assert call(base, "GET", "/app/data", headers=bearer(wrong))[0] == 401
    assert demo._demo is None


def test_only_the_owner_in_the_demo_can_add_people_and_nobody_sets_keys_or_publishes(site):
    engine, base, _, _ = site
    before = tables(engine)
    for who in ("", "-marketing_head", "-ravi", "-asha", "-ops"):
        for path, body in (("/people", {"user_id": "x", "role": "viewer"}), ("/people/asha/remove", {}),
                           ("/secrets", {"name": "crm_token", "value": "x"}), ("/flows", {"flow": "x", "steps": {}})):
            assert call(base, "POST", path, body, bearer(KEY + who))[0] == 403, (who, path)
        assert call(base, "GET", "/people", headers=bearer(KEY + who))[0] == 403
    for path, body in (("/secrets", {"name": "crm_token", "value": "x"}), ("/flows", {"flow": "x", "steps": {}})):
        assert call(base, "POST", path, body, bearer(KEY + "-kavya"))[0] == 403
    assert tables(engine) == before


def test_joining_and_signing_in_can_be_tried_in_the_demo_and_stay_there(site):
    engine, base, real, demo = site
    before = tables(engine) | {t: engine.store.one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("codes", "devices", "joins")}
    owner = bearer(KEY + "-kavya")
    # the wall code: ask, show the number, be let in
    code = call(base, "POST", "/join-code", {}, owner)[1]["code"]
    assert call(base, "POST", "/codes/look", {"code": code})[1]["for"] == "join"
    asked = call(base, "POST", "/join", {"code": code, "name": "Raju", "device": "a phone"})[1]
    assert call(base, "POST", "/join/check", {"token": asked["token"]})[1]["state"] == "waiting"
    (waiting,) = call(base, "GET", "/joining", headers=owner)[1]["joining"]
    assert call(base, "POST", f"/joining/{waiting['id']}/let-in", {"number": asked["number"], "role": "member"}, owner)[0] < 300
    assert call(base, "POST", "/join/check", {"token": asked["token"]})[1]["state"] == "in"
    assert call(base, "GET", "/me", headers=bearer(asked["token"]))[1]["name"] == "Raju"
    # a second phone for someone who is already here
    code = call(base, "POST", "/sign-in/codes", {"user_id": "asha"}, owner)[1]["code"]
    token = call(base, "POST", "/sign-in", {"code": code, "device": "a phone"})[1]["token"]
    d = call(base, "GET", "/app/data", headers=bearer(token))[1]
    assert d["me"]["user_id"] == "asha" and "REAL WORK" not in str(d)
    assert call(base, "POST", "/secrets", {"name": "crm_token", "value": "x"}, bearer(token))[0] == 403
    assert tables(engine) | {t: engine.store.one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("codes", "devices", "joins")} == before
    # a real code still opens the real company, also while the demo runs
    code = call(base, "POST", "/sign-in/codes", {}, bearer(real))[1]["code"]
    token = call(base, "POST", "/sign-in", {"code": code, "device": "a phone"})[1]["token"]
    assert "REAL WORK" in str(call(base, "GET", "/app/data", headers=bearer(token))[1])
    # when the demo stops, so do its phones
    demo.close()
    assert call(base, "GET", "/me", headers=bearer(asked["token"]))[0] == 401


def test_the_real_cases_cannot_be_reached_with_the_demo_key(site):
    engine, base, _, _ = site
    cid = engine.cases()[0]["case_id"]
    for path in (f"/cases/{cid}", f"/cases/{cid}/journal", f"/cases/{cid}/audit"):
        assert call(base, "GET", path, headers=bearer(KEY))[0] in (400, 403, 404)
    assert call(base, "POST", f"/cases/{cid}/cancel", {"reason": "x"}, bearer(KEY))[0] in (400, 403, 404)
    assert engine.case(cid)["status"] != "cancelled"


def test_without_the_variable_there_is_no_demo(engine, monkeypatch):
    monkeypatch.delenv(VARIABLE, raising=False)
    assert DemoLogin.from_env("t0ken") is None
    srv, base = serve(Api(engine, token="t0ken").handler())
    assert call(base, "GET", "/app/data", headers=bearer(KEY))[0] == 401
    srv.shutdown()


def test_a_short_key_or_the_admin_token_turns_the_demo_off(monkeypatch, capsys):
    monkeypatch.setenv(VARIABLE, "x" * (MIN_KEY - 1))
    assert DemoLogin.from_env("t0ken") is None
    monkeypatch.setenv(VARIABLE, KEY)
    assert DemoLogin.from_env(KEY) is None
    assert capsys.readouterr().out.count("the demo is off") == 2
    assert DemoLogin.from_env("t0ken").key == KEY


def test_a_new_lock_counts_after_a_minute_here_and_after_a_day_in_a_real_company(site, monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_ORIGIN", HOME)
    _, base, real, demo = site
    made = {}
    for who, key in (("made up", KEY + "-kavya"), ("real", real)):
        options = call(base, "POST", "/locks/new", {}, bearer(key))[1]
        code, made[who] = call(base, "POST", "/locks", Phone().make(options), bearer(key))
        assert code == 201
        (lock,) = call(base, "GET", "/locks", headers=bearer(key))[1]["locks"]
        assert ("a minute after" if who == "made up" else "a day after") in str(call(base, "POST", "/locks/question", {"for": "older"}, bearer(key)))
        assert not lock["counts"] and round(lock["counts_from"] - lock["created_at"]) == (60 if who == "made up" else 86400)
    assert call(base, "GET", "/locks", headers=bearer(real))[1]["waits"] == 86400


def test_no_message_leaves_the_made_up_company(site):
    _, base, _, demo = site
    call(base, "POST", "/sign-in/codes", {}, bearer(KEY + "-kavya"))
    messages = demo._demo.engine.store.all("SELECT channel, recipient FROM outbox")
    assert messages and {m["channel"] for m in messages} == {"console"}


def test_the_real_database_answers_for_its_own_codes_whatever_is_in_the_demo(site):
    engine, base, real, demo = site
    call(base, "GET", "/me", headers=bearer(KEY))  # the made-up company is running
    code = call(base, "POST", "/sign-in/codes", {}, bearer(real))[1]["code"]
    phone = call(base, "POST", "/sign-in", {"code": code})[1]["token"]
    made_up = demo._demo.engine
    assert Users(made_up).login(phone) is None
    assert "work any more" in str(call(base, "POST", "/sign-in", {"code": code}))
    wall = call(base, "POST", "/join-code", {}, bearer(real))[1]["code"]
    assert "asking to join" in str(call(base, "POST", "/sign-in", {"code": wall}))
    # the same code in both, which nobody can bring about: the real one wins
    made_up.store.run("INSERT INTO codes (code_hash, tenant, user_id, made_by, expires_at) VALUES (?, 'kaveri', 'kavya', 'kavya', 9e12)", (hashed(wall.replace("-", "")),))
    assert call(base, "POST", "/codes/look", {"code": wall})[1]["for"] == "join"


@pytest.mark.parametrize("body", [{}, {"code": None}, {"code": 5}, {"code": "x" * 500}, {"code": "AAAA-BBBB-CCCC"}, {"token": ["x"]}, {"token": "dfu_x"}])
def test_an_unknown_code_is_refused_and_starts_nothing(site, body):
    _, base, _, demo = site
    for running in (False, True):
        assert bool(demo._demo) is running
        for path in ("/codes/look", "/sign-in", "/join/check"):
            assert call(base, "POST", path, body)[0] in (400, 403)
        if not running:
            call(base, "GET", "/me", headers=bearer(KEY))


def test_a_wrong_number_ends_joining_there_too(site):
    _, base, *_ = site
    owner = bearer(KEY + "-kavya")
    asked = call(base, "POST", "/join", {"code": call(base, "POST", "/join-code", {}, owner)[1]["code"], "name": "Raju"})[1]
    [j] = call(base, "GET", "/joining", headers=owner)[1]["joining"]
    for number in ("00", "00", "00", asked["number"]):
        assert call(base, "POST", f"/joining/{j['id']}/let-in", {"number": number}, owner)[0] == 400
    assert call(base, "POST", "/join/check", {"token": asked["token"]})[1] == {"state": "over"}


def test_everyone_there_has_a_name_and_the_key_follows_what_the_owner_did(site):
    _, base, *_ = site
    owner, asha = bearer(KEY + "-kavya"), bearer(KEY + "-asha")
    me = call(base, "GET", "/me", headers=asha)[1]
    assert (me["name"], me["title"], me["role"]) == ("Asha", "Designer", "member")
    assert all(p["person"]["name"] for p in call(base, "GET", "/people", headers=owner)[1]["people"])
    assert call(base, "POST", "/people/asha/role", {"role": "viewer"}, owner)[0] == 200
    assert call(base, "GET", "/me", headers=asha)[1]["role"] == "viewer"
    assert call(base, "POST", "/people/asha/remove", {}, owner)[0] == 200
    assert call(base, "GET", "/me", headers=asha)[0] == 401
