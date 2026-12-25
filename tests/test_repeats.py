"""Jobs that come back: read by rules, handed out once on their day, never piled up."""
import datetime as dt

import pytest

from devil_flow import AccessDenied, Users
from devil_flow.api import Api
from devil_flow.jobs import Jobs
from devil_flow.often import falls_on, how_often
from devil_flow.discovery.when import IST
from devil_flow.repeats import MANY, Repeats
from test_api import call, serve
from test_jobs import A, keys, place, shop, team  # noqa: F401 - fixtures

ALL = {"week": [0, 1, 2, 3, 4, 5, 6]}


@pytest.mark.parametrize("words, rule, unclear", [
    ("check the stock every Monday", {"week": [0]}, False), ("every Monday, Thursday and Saturday", {"week": [0, 3, 5]}, False),
    ("har somvar stock dekho", {"week": [0]}, False), ("on Fridays", {"week": [4]}, False), ("roz dukaan kholo", ALL, False), ("daily by 9 am", ALL, False),
    ("every morning", ALL, False), ("every weekday", {"week": [0, 1, 2, 3, 4]}, False), ("on the 5th of every month", {"month": 5}, False),
    ("every month on the 31st", {"month": 31}, False), ("last day of every month", {"month": 31}, False),
    ("every two weeks", None, True), ("every other Monday", None, True), ("every day except Sunday", None, True), ("weekly", None, True), ("every month", None, True),
    ("every Monday or Tuesday", None, True), ("every Monday until March", None, True), ("every 1st and 15th", None, True),
    ("on the 1st and 15th of every month", None, True), ("every Monday morning and Thursday evening", None, True), ("every Monday for 3 weeks", None, True),
    ("twice a week", None, True), ("Mondays", None, True), ("3 times a day", None, True), ("once every month", None, True),
    ("every Monday until 5 pm", {"week": [0]}, False), ("every Monday collect boxes from Lotus", {"week": [0]}, False),
    ("on Monday", None, False), ("check every shelf", None, False), ("tell everyone", None, False), ("each box by Friday", None, False)])
def test_how_often_is_read_and_never_guessed(words, rule, unclear):
    assert how_often(words) == (rule, unclear)


def test_the_31st_is_the_last_day_of_a_short_month():
    assert falls_on({"month": 31}, dt.date(2027, 2, 28)) and not falls_on({"month": 31}, dt.date(2027, 3, 30))


def test_a_draft_says_that_it_comes_back(shop):  # noqa: F811
    d = Jobs(shop["boss"]).read("Ravi, check the stock every Monday by 11 am")["drafts"][0]
    assert (d["who"]["id"], d["often"], d["minute"], d["due_at"], d["unsure"]) == ("ravi", {"week": [0]}, 660, None, [])
    d = Jobs(shop["boss"]).read("Ravi, check the stock every two weeks")["drafts"][0]
    assert d["often"] is None and d["unsure"] == ["when"]
    d = Jobs(shop["boss"]).read("Ravi, check the stock every Monday by 11")["drafts"][0]
    assert d["often"] == {"week": [0]} and d["minute"] is None and d["unsure"] == ["when"]  # morning or evening?
    d = Jobs(shop["boss"]).read("Ravi, check the stock on Monday")["drafts"][0]
    assert d["often"] is None and d["due_at"]


def go(clock, engine, day, hour, minute=0):
    clock.t = dt.datetime(2026, 12, day, hour, minute, tzinfo=IST).timestamp()
    engine.tick()
    engine.run_until_idle()


def open_jobs(engine, who="ravi"):
    eng = engine.for_tenant(A)
    return [c["case_id"] for c in eng.cases() if c["flow_id"] == "quick_job" and any(
        t["status"] == "waiting" and eng.assignee(c["case_id"], t["step_id"]) == who for t in eng.tasks(c["case_id"]))]


def add(session, n=1, **kw):
    return Repeats(session).add(**{"who": "ravi", "what": "Check the stock", "often": {"week": [3, 5]}, "send_id": f"send-rep-{n}", "minute": 660, **kw})["id"]


def test_it_goes_out_on_its_day_once_with_its_time(shop, engine, clock):  # noqa: F811
    add(shop["imran"])  # made on Wednesday the 23rd, for Thursdays and Saturdays by 11
    go(clock, engine, 24, 7, 59)
    assert open_jobs(engine) == []
    go(clock, engine, 24, 8)
    go(clock, engine, 24, 8, 1)
    [cid] = open_jobs(engine)
    assert shop["ravi"].card(cid)["due"] == dt.datetime(2026, 12, 24, 11, tzinfo=IST).timestamp()
    shop["ravi"].finish_task(cid, "do", {})
    engine.run_until_idle()
    assert engine.for_tenant(A).assignee(cid, "check") == "imran"  # whoever set it up has the last look
    go(clock, engine, 25, 12)
    assert open_jobs(engine) == []
    go(clock, engine, 26, 8)  # also when nobody has looked at the last one yet
    assert len(open_jobs(engine)) == 1


def test_it_never_piles_up_and_old_days_are_not_caught_up(shop, engine, clock):  # noqa: F811
    add(shop["imran"], often=ALL)
    go(clock, engine, 24, 9)
    [first] = open_jobs(engine)
    go(clock, engine, 25, 9)
    go(clock, engine, 26, 9)
    assert open_jobs(engine) == [first]
    shop["ravi"].finish_task(first, "do", {})
    engine.run_until_idle()
    go(clock, engine, 30, 12)  # the server was away, and today's time is over too
    assert open_jobs(engine) == [] and Repeats(shop["imran"]).list()[0]["next"] == "2026-12-31"
    go(clock, engine, 31, 9)
    assert len(open_jobs(engine)) == 1


def test_an_early_job_and_one_made_on_its_day(shop, engine, clock):  # noqa: F811
    add(shop["imran"], often=ALL, minute=7 * 60)
    add(shop["imran"], 2, who="hr", often=ALL, minute=None)  # made at 11 on the 23rd: there is still time today
    go(clock, engine, 23, 11, 1)
    assert open_jobs(engine) == [] and len(open_jobs(engine, "hr")) == 1
    go(clock, engine, 24, 5)
    assert len(open_jobs(engine)) == 1


def test_who_sees_and_stops_it(shop, engine, clock):  # noqa: F811
    rid = add(shop["imran"], often=ALL)
    seen = {who: [r["may_stop"] for r in Repeats(shop[who]).list()] for who in ("imran", "ravi", "hr", "boss")}
    assert seen == {"imran": [True], "ravi": [False], "hr": [], "boss": [True]}
    with pytest.raises(AccessDenied):
        Repeats(shop["ravi"]).stop(rid)
    with pytest.raises(KeyError):
        Repeats(shop["hr"]).stop(rid)
    Repeats(shop["boss"]).stop(rid)
    go(clock, engine, 24, 9)
    assert open_jobs(engine) == [] and Repeats(shop["imran"]).list()[0]["stopped"] == "stopped"


@pytest.mark.parametrize("gone", ["ravi", "imran"])
def test_it_stops_when_one_of_the_two_has_left(shop, engine, clock, gone):  # noqa: F811
    add(shop["imran"], often=ALL)
    Users(engine).remove(A, gone)
    go(clock, engine, 24, 9)
    assert open_jobs(engine) == [] and [(r["stopped"], r["next"]) for r in Repeats(shop["boss"]).list()] == [("left", None)]


def test_a_broken_one_does_not_stop_the_others(shop, engine, clock, store):  # noqa: F811
    add(shop["imran"], often=ALL)
    add(shop["imran"], 2, who="hr", often=ALL)
    store.run("UPDATE repeats SET often = '{}' WHERE who = 'ravi'")
    go(clock, engine, 24, 9)
    assert len(open_jobs(engine, "hr")) == 1


def test_adding_is_checked(shop, monkeypatch):  # noqa: F811
    r = Repeats(shop["imran"])
    for bad in ({"often": {}}, {"often": {"week": []}}, {"often": {"week": [7]}}, {"often": {"week": [True]}}, {"often": {"month": 0}}, {"often": None}, {"often": {"week": [1], "month": 2}},
                {"minute": 1440}, {"minute": "11"}, {"who": "vik"}, {"who": None}, {"what": ""}, {"what": "Pay the driver 500"}, {"send_id": "x"}):
        with pytest.raises(ValueError):
            add(shop["imran"], **bad)
    assert r.list() == []
    assert add(shop["imran"]) == add(shop["imran"]) and len(r.list()) == 1
    with pytest.raises(AccessDenied):
        add(shop["vik"])
    monkeypatch.setattr("devil_flow.repeats.MANY", 1)
    with pytest.raises(ValueError, match="at most"):
        add(shop["imran"], 2)
    assert MANY == 50


def test_over_http(engine, shop):  # noqa: F811
    srv, base = serve(Api(engine, token="t0ken").handler())
    try:
        me = {"Authorization": "Bearer " + Users(engine).add(A, "imran", "member")}
        body = {"who": "ravi", "what": "Check the stock", "often": {"week": [0]}, "minute": 660, "send_id": "send-http-9"}
        code, made = call(base, "POST", "/repeats", body, me)
        assert code == 201 and call(base, "POST", "/repeats", body, me)[0] == 200
        code, out = call(base, "GET", "/repeats", None, me)
        assert code == 200 and out["repeats"][0]["who"]["name"] == "Ravi Kumar" and out["repeats"][0]["next"] == "2026-12-28"
        assert call(base, "POST", f"/repeats/{made['id']}/stop", {}, me)[0] == 200
    finally:
        srv.shutdown()
