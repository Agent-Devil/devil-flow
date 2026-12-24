"""Work has one person and a time, and the clock does the chasing."""
import json

import pytest

from devil_flow import AccessDenied, Users, screen
from devil_flow.api import Api
from devil_flow.duties import GRACE, UNSAID, end_of_day
from test_api import call, serve

A = "kaveri"
DAY, HOUR = 86400, 3600


@pytest.fixture
def team(engine):
    users = Users(engine)
    return {who: users.login(users.add(A, who, role)) for who, role in
            {"imran": "member", "raju": "member", "meena": "member", "boss": "owner", "vik": "viewer", "dev": "engineer"}.items()}


def give(engine, team, by="imran", private=False, **task):
    engine.publish({"flow": "repair", "private": private, "config": {"people": {"raju": {"address": "raju"}}, "contacts": {"ops": "desk"}}, "steps": {
        "mend": {"type": "human.task", "params": {"assignee": "raju", "title": "Mend the lamp", "instructions": "Hall 2", **task}}}})
    cid, _ = team[by].start_case("repair", {"where": "hall"}) if by in team else engine.start_case("repair", {"where": "hall"}, tenant=A, actor=by)
    engine.run_until_idle()
    return cid


def wait(engine, seconds):
    engine.clock.advance(seconds)
    engine.tick()


def to(engine, who):
    return [m["body"]["text"] for m in engine.outbox() if m["recipient"] == who]


def heard(s):
    return [n["what"] for n in reversed(s.news())]


def test_reminded_once_then_the_asker_hears_and_then_it_stops(engine, team):
    cid = give(engine, team, due_hours=5)
    assert team["imran"].card(cid)["due"] == engine.clock.now() + 5 * HOUR
    wait(engine, 5 * HOUR - 1)
    assert len(to(engine, "raju")) == 1
    wait(engine, 1)
    wait(engine, 60)
    assert to(engine, "raju")[1:] == ["Still open: Mend the lamp. Is it done, do you need another day, or can't you do it?"] and heard(team["imran"]) == []
    wait(engine, GRACE)
    wait(engine, 30 * DAY)
    (n,) = team["imran"].news()
    assert (n["what"], n["by"]["id"], n["title"]) == ("late", "raju", "Mend the lamp") and len(to(engine, "raju")) == 2
    assert to(engine, "desk") == []


def test_no_date_is_shown_that_nobody_gave_and_ops_hears_when_nobody_asked(engine, team):
    cid = give(engine, team, by="timer:daily")
    assert team["boss"].card(cid)["due"] is None
    wait(engine, UNSAID - 1)
    assert len(to(engine, "raju")) == 1
    wait(engine, 1)
    wait(engine, GRACE)
    assert len(to(engine, "raju")) == 2 and to(engine, "desk") == ["No answer from raju about 'Mend the lamp'"]


def test_a_finished_task_is_never_chased(engine, team):
    cid = give(engine, team, due_hours=5)
    team["raju"].finish_task(cid, "mend", {})
    engine.run_until_idle()
    wait(engine, 30 * DAY)
    assert len(to(engine, "raju")) == 1 and heard(team["imran"]) == ["done"]
    assert engine.store.all("SELECT * FROM duties") == [] and team["imran"].card(cid)["due"] is None


def test_a_new_day_restarts_the_clock_and_a_later_one_needs_a_reason(engine, team):
    cid = give(engine, team, due="2026-01-03")
    assert team["imran"].card(cid)["due"] == end_of_day("2026-01-03")
    with pytest.raises(ValueError, match="reason"):
        team["raju"].new_date(cid, "mend", "2026-01-05")
    team["raju"].new_date(cid, "mend", "2026-01-05", "the part comes on Sunday")
    (n,) = team["imran"].news()
    assert (n["what"], n["day"], n["note"]) == ("new_date", "2026-01-05", "the part comes on Sunday")
    engine.clock.t = end_of_day("2026-01-05") - 1
    engine.tick()
    assert len(to(engine, "raju")) == 1
    wait(engine, 1)
    assert len(to(engine, "raju")) == 2
    for day in ("2025-12-31", "2028-01-01", "Friday", None, 5):
        with pytest.raises(ValueError):
            team["raju"].new_date(cid, "mend", day, "x")
    for who in ("imran", "boss", "meena"):
        with pytest.raises((AccessDenied, KeyError)):
            team[who].new_date(cid, "mend", "2026-01-06", "x")


def test_cannot_goes_back_to_the_asker_who_may_then_give_it_to_someone_else(engine, team):
    cid = give(engine, team, due_hours=5)
    with pytest.raises(AccessDenied):
        team["imran"].hand_on(cid, "mend", "meena")
    with pytest.raises(ValueError):
        team["raju"].cannot(cid, "mend", None)
    team["raju"].cannot(cid, "mend", "I have no ladder")
    (n,) = team["imran"].news()
    assert (n["what"], n["note"]) == ("cannot", "I have no ladder")
    wait(engine, 30 * DAY)
    assert len(to(engine, "raju")) == 1  # it came back, so nobody is chased
    team["imran"].hand_on(cid, "mend", "meena", "you have a ladder")
    assert to(engine, "meena") == ["Hall 2"] and [p["id"] for p in team["imran"].card(cid)["with"]] == ["meena"]
    assert team["imran"].card(cid)["since"] == engine.clock.now()
    (task,) = screen.data(team["meena"])["stuck"]
    assert task["mine"] and task["title"] == "Mend the lamp" and not task["cannot"]
    with pytest.raises(AccessDenied):
        team["raju"].finish_task(cid, "mend", {})
    team["meena"].finish_task(cid, "mend", {})
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed" and engine.verify_chain(cid)[0]
    with pytest.raises(ValueError):
        team["meena"].hand_on(cid, "mend", "raju")


def test_who_may_hand_on_and_to_whom(engine, team):
    cid = give(engine, team, due_hours=5)
    for who in ("nobody", "vik", "dev", "raju", None):
        with pytest.raises(ValueError):
            team["raju"].hand_on(cid, "mend", who)
    with pytest.raises((AccessDenied, KeyError)):
        team["meena"].hand_on(cid, "mend", "meena")
    due = team["imran"].card(cid)["due"]
    team["boss"].hand_on(cid, "mend", "meena")
    assert team["imran"].card(cid)["due"] == due
    wait(engine, 5 * HOUR)
    assert len(to(engine, "meena")) == 2 and len(to(engine, "raju")) == 1


def test_hand_over_all_my_work_leaves_private_things(engine, team):
    open_, private = [give(engine, team) for _ in range(2)], give(engine, team, private=True)
    assert team["raju"].hand_over("meena") == {"moved": 2, "kept_private": 1}
    assert {s["case_id"] for s in screen.data(team["meena"])["stuck"]} == set(open_)
    assert team["meena"].card(private)["sees"] == "none"
    assert team["raju"].hand_over("meena") == {"moved": 0, "kept_private": 1}


def test_who_is_asked_for_a_yes_is_reminded_once_halfway(engine, team):
    gate = {"type": "approval.gate", "params": {"message": "Buy a ladder?", "policy": {"bands": [{"up_to": None, "approvers": ["raju", "meena"]}]}}}
    people = {"people": {"raju": {"address": "raju"}, "meena": {"address": "meena"}}}
    for hours, name in ((24, "buy"), (3, "quick")):
        engine.publish({"flow": name, "config": people, "steps": {"g": {**gate, "params": {**gate["params"], "timeout_hours": hours}}}})
    cid, _ = team["imran"].start_case("buy", {})
    team["imran"].start_case("quick", {})
    engine.run_until_idle()
    assert len(to(engine, "raju")) == 2
    wait(engine, 2 * HOUR)
    assert len(to(engine, "raju")) == 2  # too short to nag halfway
    wait(engine, 10 * HOUR)
    wait(engine, HOUR)
    assert to(engine, "raju")[-1] == "[Reminder] Buy a ladder?" and len(to(engine, "raju")) == 3 and engine.case(cid)["status"] == "waiting"


def test_a_bad_date_from_a_form_stops_for_a_person(engine, team):
    cid = give(engine, team, due="next week")
    assert engine.case(cid)["status"] == "needs_human" and heard(team["imran"]) == ["held_up"]


def test_over_http(engine, team):
    cid = give(engine, team, due_hours=5)
    raju = {"Authorization": "Bearer " + Users(engine).add(A, "raju", "member")}
    srv, base = serve(Api(engine, "admin-token").handler())
    try:
        at = f"/cases/{cid}/steps/mend/"
        assert call(base, "POST", at + "new-date", {"day": "2026-01-04"}, raju)[0] == 400
        assert call(base, "POST", at + "new-date", {"day": "2026-01-04", "reason": "rain"}, raju) == (200, {"ok": True})
        assert call(base, "POST", at + "cannot", {"reason": " "}, raju)[0] == 400
        assert call(base, "POST", at + "cannot", {"reason": 5}, raju)[0] == 400
        assert call(base, "POST", at + "cannot", {"reason": "no ladder"}, raju)[0] == 200
        assert call(base, "POST", at + "hand-on", {"to": ["meena"]}, raju)[0] == 400
        assert call(base, "POST", at + "new-date", {"day": ["2026-01-04"]}, raju)[0] == 400
        assert call(base, "POST", at + "hand-on", {"to": "meena"}, raju)[0] == 200
        assert call(base, "POST", at + "hand-on", {"to": "meena"}, raju)[0] == 403
        assert call(base, "POST", "/hand-over", {"to": "meena"}, raju) == (200, {"moved": 0, "kept_private": 0})
        assert "no ladder" in json.dumps(team["boss"].journal(cid)) and "Can't do it: no ladder" in team["boss"].audit(cid)
    finally:
        srv.shutdown()
