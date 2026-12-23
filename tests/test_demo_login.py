"""The demo key opens the made-up company and nothing else."""
import pytest

from devil_flow.access import Users
from devil_flow.api import Api
from devil_flow.demo_login import MIN_KEY, VARIABLE, DemoLogin

from test_api import call, serve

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
