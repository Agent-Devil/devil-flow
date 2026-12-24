"""The demo key opens the made-up company and nothing else."""
import pytest

from devil_flow.access import Users
from devil_flow.api import Api
from devil_flow.demo_login import MIN_KEY, VARIABLE, DemoLogin

from devil_flow.signin import hashed

from test_api import call, serve
from test_away import DAY
from test_lock import Phone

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
    for who in ("marketing_head", "ravi", "asha", "ops"):
        code, d = call(base, "GET", "/app/data", headers=bearer(f"{KEY}-{who}"))
        assert code == 200 and d["me"]["user_id"] == who
    assert call(base, "GET", "/app/data", headers=bearer(f"{KEY}-ravi"))[1]["stuck"]


@pytest.mark.parametrize("wrong", ["", KEY[:-1], KEY + "-", KEY + "-nobody", KEY + "x", "dfu_" + KEY])
def test_anything_else_is_refused_and_starts_nothing(site, wrong):
    _, base, _, demo = site
    assert call(base, "GET", "/app/data", headers=bearer(wrong))[0] == 401
    assert demo._demo is None


def test_nobody_in_the_demo_can_add_people_set_keys_or_publish(site):
    engine, base, _, _ = site
    before = tables(engine)
    for who in ("", "-marketing_head", "-ravi", "-asha", "-ops"):
        for path, body in (("/people", {"user_id": "x", "role": "viewer"}), ("/people/asha/remove", {}),
                           ("/secrets", {"name": "crm_token", "value": "x"}), ("/flows", {"flow": "x", "steps": {}})):
            assert call(base, "POST", path, body, bearer(KEY + who))[0] == 403, (who, path)
        assert call(base, "GET", "/people", headers=bearer(KEY + who))[0] == 403
    assert tables(engine) == before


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


# ---------------------------------------------------------------- the owner, and coming in the real way

def post(base, path, body, key=None):
    return call(base, "POST", path, body, bearer(key) if key else {})


def signed_in(base, who, by=f"{KEY}-owner"):
    code = post(base, "/sign-in/codes", {"user_id": who}, by)[1]["code"]
    assert post(base, "/codes/look", {"code": code})[1]["for"] == "sign_in"
    return post(base, "/sign-in", {"code": code, "device": "a phone"})[1]["token"]


def test_a_code_from_the_made_up_owner_signs_a_phone_in_there_and_only_there(site):
    engine, base, real, demo = site
    before = everything(engine)
    phone = signed_in(base, "ravi")
    me = call(base, "GET", "/me", headers=bearer(phone))[1]
    assert (me["user_id"], me["name"], me["role"]) == ("ravi", "Ravi", "manager")
    assert "REAL WORK" not in str(call(base, "GET", "/app/data", headers=bearer(phone))[1])
    assert Users(engine).login(phone) is None and everything(engine) == before
    assert post(base, "/sign-out", {}, phone)[0] == 200 and call(base, "GET", "/me", headers=bearer(phone))[0] == 401


def test_joining_the_made_up_company(site):
    engine, base, *_ = site
    before, owner = everything(engine), f"{KEY}-owner"
    wall = post(base, "/join-code", {}, owner)[1]["code"]
    asked = post(base, "/join", {"code": wall, "name": "Devi", "job": "Packing", "device": "a phone"})[1]
    assert post(base, "/join/check", {"token": asked["token"]})[1] == {"state": "waiting"}
    [j] = call(base, "GET", "/joining", headers=bearer(owner))[1]["joining"]
    assert post(base, f"/joining/{j['id']}/let-in", {"number": asked["number"], "role": "member"}, owner)[0] == 200
    assert post(base, "/join/check", {"token": asked["token"]})[1] == {"state": "in"}
    assert call(base, "GET", "/me", headers=bearer(asked["token"]))[1]["name"] == "Devi"
    assert everything(engine) == before


def test_a_wrong_number_ends_joining_there_too(site):
    _, base, *_ = site
    owner = f"{KEY}-owner"
    asked = post(base, "/join", {"code": post(base, "/join-code", {}, owner)[1]["code"], "name": "Devi"})[1]
    [j] = call(base, "GET", "/joining", headers=bearer(owner))[1]["joining"]
    for _ in range(3):
        assert post(base, f"/joining/{j['id']}/let-in", {"number": "00"}, owner)[0] == 400
    assert post(base, f"/joining/{j['id']}/let-in", {"number": asked["number"]}, owner)[0] == 400
    assert post(base, "/join/check", {"token": asked["token"]})[1] == {"state": "over"}


def test_the_real_database_is_asked_first_and_its_own_codes_stay_its_own(site):
    engine, base, real, demo = site
    call(base, "GET", "/me", headers=bearer(KEY))  # the made-up company is running
    code = post(base, "/sign-in/codes", {}, real)[1]["code"]
    before = everything(demo.engine)
    phone = post(base, "/sign-in", {"code": code})[1]["token"]
    assert "REAL WORK" in str(call(base, "GET", "/app/data", headers=bearer(phone))[1])
    assert demo.engine and Users(demo.engine).login(phone) is None
    assert "work any more" in str(post(base, "/sign-in", {"code": code}))
    wall = post(base, "/join-code", {}, real)[1]["code"]  # used the wrong way, it is still the real database that answers
    assert "asking to join" in str(post(base, "/sign-in", {"code": wall}))
    # the same code in both, which nobody can bring about: the real one wins
    demo.engine.store.run("INSERT INTO codes (code_hash, tenant, user_id, made_by, expires_at) SELECT ?, 'kaveri', 'owner', 'owner', 9e12", (hashed(wall.replace("-", "")),))
    assert post(base, "/codes/look", {"code": wall})[1]["for"] == "join"
    demo.engine.store.run("DELETE FROM codes")
    assert everything(demo.engine) == before


def everything(engine):
    return {t: engine.store.one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("users", "devices", "codes", "joins", "locks", "people_log", "cases", "outbox", "secrets", "money_lock")}


@pytest.mark.parametrize("body", [{}, {"code": None}, {"code": 5}, {"code": "x" * 500}, {"code": "AAAA-BBBB-CCCC"}, {"token": ["x"]}, {"token": "dfu_x"}])
def test_an_unknown_code_is_refused_and_starts_nothing(site, body):
    _, base, _, demo = site
    for path in ("/codes/look", "/sign-in", "/join/check"):
        assert post(base, path, body)[0] in (400, 403)
    assert demo.engine is None
    call(base, "GET", "/me", headers=bearer(KEY))
    for path in ("/codes/look", "/sign-in", "/join/check"):
        assert post(base, path, body)[0] in (400, 403)


def test_whoever_the_owner_removed_or_changed_is_so_for_the_key_too(site):
    _, base, *_ = site
    owner = f"{KEY}-owner"
    assert post(base, "/people/asha/role", {"role": "viewer"}, owner)[0] == 200
    assert call(base, "GET", "/me", headers=bearer(f"{KEY}-asha"))[1]["role"] == "viewer"
    assert post(base, "/people/asha/remove", {}, owner)[0] == 200
    assert call(base, "GET", "/me", headers=bearer(f"{KEY}-asha"))[0] == 401


def test_the_made_up_owner_still_builds_nothing(site):
    engine, base, *_ = site
    before, owner = everything(engine), f"{KEY}-owner"
    assert post(base, "/flows", {"flow": "x", "steps": {}}, owner)[0] == 403
    assert post(base, "/secrets", {"name": "crm_token", "value": "x"}, owner)[0] in (200, 201)  # in the throwaway database
    assert everything(engine) == before


def test_a_lock_counts_after_a_minute_there_and_a_day_everywhere_else(site, monkeypatch):
    monkeypatch.delenv("DEVIL_FLOW_ORIGIN", raising=False)
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    engine, base, real, demo = site
    owner = f"{KEY}-owner"
    assert call(base, "GET", "/locks", headers=bearer(owner))[1]["waits"] == 60
    assert call(base, "GET", "/locks", headers=bearer(real))[1]["waits"] == DAY
    for key, wait in ((owner, 60), (real, DAY)):
        phone = Phone()
        made = post(base, "/locks", phone.make(post(base, "/locks/new", {"waits": 1}, key)[1]) | {"waits": 1}, key)
        assert made[0] in (200, 201)
        [k] = call(base, "GET", "/locks", headers=bearer(key))[1]["locks"]
        assert not k["counts"] and round(k["counts_from"] - k["created_at"]) == wait
    demo.engine.clock.skipped += 61
    engine.clock.advance(61)
    assert call(base, "GET", "/locks", headers=bearer(owner))[1]["locks"][0]["counts"]
    assert not call(base, "GET", "/locks", headers=bearer(real))[1]["locks"][0]["counts"]


def test_its_messages_reach_nobody(site):
    engine, base, _, demo = site
    before = everything(engine)
    signed_in(base, "ravi")
    assert {m["channel"] for m in demo.engine.store.all("SELECT channel FROM outbox")} == {"console"}
    assert everything(engine) == before
