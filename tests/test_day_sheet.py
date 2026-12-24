"""At most seven lines, for whoever they concern, and nothing when nothing needs a person."""
import pytest

from devil_flow import AccessDenied, FunctionStep, Users
from devil_flow.api import Api
from devil_flow.errors import DataError
from devil_flow.signin import SignIn
from test_api import call, serve
from test_away import DAY, ask, publish, say, team, zero  # noqa: F401  team is a fixture

A = "kaveri"
EMPTY = {"lines": [], "more": 0, "keeps_happening": None}


def lines(s, kind=None):
    return [x for x in s.day_sheet.show()["lines"] if kind in (None, x["kind"])]


def quiet_start(engine, team):  # noqa: F811
    """The flows of the test are not news."""
    team["boss"].day_sheet.opened()
    engine.clock.advance(DAY)


def broken(engine, team, times, flow="post", private=False):  # noqa: F811
    def fail(ctx, p):
        raise DataError("the photo is too small")
    if not engine.registry.get("test.fail"):
        engine.registry.add(FunctionStep("test.fail", fail))
    engine.publish({"flow": flow, "private": private, "steps": {"check": {"type": "test.fail"}}})
    cids = [team["imran"].start_case(flow, {"n": n})[0] for n in range(times)]
    engine.run_until_idle()
    return cids


def test_nothing_needs_you_and_staff_have_no_sheet(engine, team):  # noqa: F811
    for who in ("boss", "ravi"):
        assert team[who].day_sheet.show() == EMPTY
    for who in ("imran", "vik"):
        with pytest.raises(AccessDenied):
            team[who].day_sheet
    dev = Users(engine).login(Users(engine).add(A, "dev", "engineer"))
    with pytest.raises(AccessDenied):
        dev.day_sheet


def test_an_outage_is_one_line_and_only_for_who_may_see_it(engine, team):  # noqa: F811
    cids = broken(engine, team, 25)
    (line,) = lines(team["boss"])
    assert (line["kind"], line["count"], line["flow"], line["step"], line["title"]) == ("stuck", 25, "post", "check", None)
    assert set(line["cases"]) <= set(cids) and len(line["cases"]) == 20
    assert team["boss"].day_sheet.show()["keeps_happening"] == {"flow": "post", "step": "check", "times": 25, "days": 30}
    assert team["ravi"].day_sheet.show() == EMPTY
    team["boss"].open_flow("post", "ravi")
    sheet = team["ravi"].day_sheet.show()
    assert sheet["lines"][0]["count"] == 25 and sheet["keeps_happening"] is None
    broken(engine, team, 1, "secret", private=True)
    assert len(lines(team["boss"], "stuck")) == 2 and len(lines(team["ravi"])) == 1
    engine.clock.advance(31 * DAY)
    assert team["boss"].day_sheet.show()["keeps_happening"] is None


def test_who_is_late_and_what_is_yours(engine, team):  # noqa: F811
    zero(engine)
    quiet_start(engine, team)
    cid = ask(engine, team)
    assert lines(team["boss"]) == []  # it only waits, and there is still time
    (mine,) = lines(team["ravi"])
    assert (mine["kind"], mine["cases"], mine["title"], mine["who"]) == ("yours", [cid], "Buy a ladder?", None)
    engine.clock.advance(DAY / 2 + 1)
    engine.tick()
    (late,) = lines(team["boss"])
    assert (late["kind"], late["who"]["id"], late["count"], late["title"]) == ("late", "ravi", 1, "Buy a ladder?")
    assert lines(team["asha"]) == [] and [x["kind"] for x in lines(team["ravi"])] == ["yours"]
    say(engine, "ravi", cid)
    engine.run_until_idle()
    assert team["boss"].day_sheet.show() == team["ravi"].day_sheet.show() == EMPTY


def test_a_task_whose_day_is_over(engine, team):  # noqa: F811
    engine.publish({"flow": "mend", "steps": {"m": {"type": "human.task", "params": {"assignee": "raju", "title": "Mend it", "due_hours": 5}}}})
    first, _ = team["ravi"].start_case("mend", {"n": 1})
    engine.run_until_idle()
    engine.clock.advance(6 * 3600)
    second, _ = team["imran"].start_case("mend", {"n": 2})
    engine.run_until_idle()
    (late,) = lines(team["boss"])
    assert (late["who"]["id"], late["cases"], late["title"]) == ("raju", [first], "Mend it")
    assert lines(team["ravi"])[0]["cases"] == [first] and lines(team["asha"]) == []
    team["raju"].hand_on(first, "m", "meena")
    engine.clock.advance(6 * 3600)
    assert [(x["who"]["id"], x["cases"]) for x in lines(team["boss"], "late")] == [("raju", [second])]


def test_a_lead_does_not_read_that_the_owner_is_late(engine, team):  # noqa: F811
    publish(engine, amount=0, policy={"bands": [{"up_to": None, "approvers": ["boss"]}]})
    quiet_start(engine, team)
    ask(engine, team, who="ravi")
    engine.clock.advance(DAY / 2 + 1)
    engine.tick()
    assert lines(team["ravi"]) == [] and [x["kind"] for x in lines(team["boss"])] == ["yours"]


def test_what_someone_left_and_who_is_away_without_cover(engine, team):  # noqa: F811
    zero(engine)
    quiet_start(engine, team)
    cid = ask(engine, team)
    team["ravi"].set_away("2026-01-06", start="2026-01-03")
    (line,) = lines(team["boss"])
    assert (line["kind"], line["who"]["id"], line["count"], line["cases"]) == ("no_cover", "ravi", 1, [cid])
    team["raju"].set_away("2026-01-06")
    assert len(lines(team["boss"])) == 1  # nobody waits for a yes from raju
    team["ravi"].set_away("2026-01-06", "asha", start="2026-01-03")
    assert lines(team["boss"]) == []
    team["ravi"].end_away()
    team["boss"].remove_person("ravi")
    engine.clock.advance(DAY / 2 + 1)
    engine.tick()
    assert [(x["kind"], x["who"]["id"]) for x in lines(team["boss"])] == [("left", "ravi")]
    assert lines(team["asha"]) == []


def test_changes_to_private_flows_and_new_people_until_the_next_day(engine, team):  # noqa: F811
    quiet_start(engine, team)
    doc = {"flow": "advance", "private": True, "steps": {"a": {"type": "core.set", "params": {"x": 1}}}}
    engine.publish(doc, by="dev")
    (line,) = lines(team["boss"])
    assert (line["kind"], line["flow"], line["new"], line["opened_up"], line["who"]["id"]) == ("rules", "advance", True, False, "dev")
    team["boss"].day_sheet.opened()
    assert lines(team["boss"]) == [line]  # it stays for the rest of the day
    engine.clock.advance(DAY)
    assert lines(team["boss"]) == []
    engine.publish({**doc, "private": False}, by="dev")
    engine.publish({"flow": "open", "steps": doc["steps"]}, by="dev")
    (line,) = lines(team["boss"])
    assert (line["flow"], line["new"], line["opened_up"]) == ("advance", False, True)
    door = SignIn(engine)
    wall = team["boss"].join_code()["code"]
    for who, name in (("ravi", "Sunil"), ("boss", "Lata")):
        new = door.ask(wall, name)
        team[who].let_in(team[who].joining()[0]["id"], new["number"])
    (line,) = lines(team["boss"], "joined")
    assert (line["who"]["id"].split("-")[0], line["by"]["id"]) == ("sunil", "ravi")
    assert lines(team["ravi"]) == []
    team["boss"].know(line["who"]["id"])
    assert lines(team["boss"], "joined") == []


def test_a_change_in_who_decides(engine, team):  # noqa: F811
    quiet_start(engine, team)
    engine.clock.advance(1)
    publish(engine, timeout_hours=5)
    assert lines(team["boss"]) == []
    publish(engine, both=("meena",))
    publish(engine, both=("meena",), message="Other words?")
    assert lines(team["boss"]) == []  # a flow from the library that nobody here uses
    ask(engine, team, who="raju", amount=60000)
    say(engine, "boss", team["boss"].approvals(status="pending")[0]["case_id"])
    (line,) = lines(team["boss"])
    assert (line["kind"], line["flow"], line["decides"], line["new"], line["opened_up"]) == ("rules", "ask", True, False, False)
    assert lines(team["ravi"]) == []


def test_never_more_than_seven(engine, team):  # noqa: F811
    for n in range(9):
        broken(engine, team, 1, f"post{n}")
        engine.clock.advance(60)
    sheet = team["boss"].day_sheet.show()
    assert [x["flow"] for x in sheet["lines"]] == [f"post{n}" for n in range(7)] and sheet["more"] == 2


def test_over_http_with_names_and_not_across_clients(engine, team):  # noqa: F811
    zero(engine)
    ask(engine, team)
    engine.clock.advance(DAY / 2 + 1)
    engine.tick()
    team["boss"].name_person("ravi", "Ravi Teja")
    boss, imran, other = ({"Authorization": "Bearer " + Users(engine).add(t, who, role)} for t, who, role in
                          ((A, "boss", "owner"), (A, "imran", "member"), ("lotus", "boss", "owner")))
    srv, base = serve(Api(engine, "admin-token").handler())
    try:
        assert call(base, "GET", "/day-sheet", headers=boss)[1]["lines"][0]["who"]["name"] == "Ravi Teja"
        assert call(base, "GET", "/day-sheet", headers=imran)[0] == 403
        assert call(base, "GET", "/day-sheet", headers=other) == (200, EMPTY)
        assert call(base, "POST", "/day-sheet/opened", {}, boss) == (200, {"ok": True})
    finally:
        srv.shutdown()
