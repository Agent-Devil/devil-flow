"""Work has one person and a time, and the clock does the chasing."""
import datetime as dt
import json

import pytest

from devil_flow import AccessDenied, Users, screen
from devil_flow.api import Api
from devil_flow.duties import GRACE, UNSAID, after_hours, end_of_day, work_hours
from devil_flow.savings import IST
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


def ist(text):
    return dt.datetime.fromisoformat(text).replace(tzinfo=IST).timestamp()


OPEN = {"from": "09:30", "to": "18:30"}  # Monday to Saturday


@pytest.mark.parametrize("now, hours, then", [
    ("2026-12-24 11:00", 2, "2026-12-24 13:00"),    # a Thursday
    ("2026-12-24 23:00", 2, "2026-12-25 11:30"),
    ("2026-12-24 06:00", 2, "2026-12-24 11:30"),
    ("2026-12-24 16:30", 2, "2026-12-24 18:30"),    # exactly at the end
    ("2026-12-24 17:30", 2, "2026-12-25 10:30"),
    ("2026-12-26 18:00", 2, "2026-12-28 11:00"),    # over Sunday
    ("2026-12-24 09:30", 18, "2026-12-25 18:30"),   # two whole days
])
def test_only_working_hours_count(now, hours, then):
    assert after_hours(ist(now), hours, work_hours({"work_hours": OPEN})) == ist(then)


@pytest.mark.parametrize("now, hours, then", [
    ("2026-12-24 17:30", 2, "2026-12-26 10:30"),   # Christmas between
    ("2026-12-25 11:00", 2, "2026-12-26 11:30"),   # an enquiry on the holiday itself
    ("2026-12-24 11:00", 2, "2026-12-24 13:00"),
])
def test_a_holiday_does_not_count(now, hours, then):
    assert after_hours(ist(now), hours, work_hours({"work_hours": {**OPEN, "holidays": ["2026-12-25"]}})) == ist(then)


def test_a_night_shift_that_began_before_the_holiday_goes_on():
    night = {"from": "22:00", "to": "06:00", "holidays": ["2026-12-25"]}
    assert after_hours(ist("2026-12-24 23:00"), 6, work_hours({"work_hours": night})) == ist("2026-12-25 05:00")
    assert after_hours(ist("2026-12-24 23:00"), 8, work_hours({"work_hours": night})) == ist("2026-12-26 23:00")


NIGHT = {"work_hours": {"from": "22:00", "to": "06:00", "days": ["mon", "sat"]}}


@pytest.mark.parametrize("now, hours, then", [
    ("2026-12-14 23:00", 2, "2026-12-15 01:00"),  # a Monday
    ("2026-12-15 05:00", 2, "2026-12-19 23:00"),  # the last hour of Monday's shift, then Saturday's
    ("2026-12-14 03:00", 1, "2026-12-14 23:00"),  # Sunday has no shift
    ("2026-12-20 05:30", 0.5, "2026-12-20 06:00"),
])
def test_a_night_shift_belongs_to_the_day_it_begins_on(now, hours, then):
    assert after_hours(ist(now), hours, work_hours(NIGHT)) == ist(then)


def test_hours_that_never_come_are_an_error_and_not_a_crash():
    with pytest.raises(ValueError, match="ten years"):
        after_hours(ist("2026-12-14 23:00"), 8760, work_hours({"work_hours": {"from": "09:00", "to": "09:01", "days": ["mon"]}}))


@pytest.mark.parametrize("bad", ["9 to 5", {"from": "09:30"}, {"from": "09:00", "to": "09:00"}, {**OPEN, "days": []}, {**OPEN, "days": ["Monday"]}, {**OPEN, "till": 1},
                                 {**OPEN, "holidays": "2026-12-25"}, {**OPEN, "holidays": ["25 December"]}, {**OPEN, "holidays": [20261225]}])
def test_unclear_working_hours_are_said_and_the_task_still_goes_out(engine, team, bad):
    with pytest.raises(ValueError, match="work_hours"):
        work_hours({"work_hours": bad})
    engine.publish({"flow": "f", "config": {"people": {"raju": {"address": "raju"}}, "work_hours": bad}, "steps": {
        "s": {"type": "human.task", "params": {"assignee": "raju", "title": "T", "due_hours": 2, "tell_after_hours": 1}}}})
    cid, _ = engine.start_case("f", {}, tenant=A, actor="imran")
    engine.run_until_idle()
    assert team["raju"].card(cid)["due"] == engine.clock.now() + 2 * HOUR
    wait(engine, 2 * HOUR)
    wait(engine, HOUR)
    assert len(to(engine, "raju")) == 2 and heard(team["imran"]) == ["late"]


def test_a_short_task_need_not_wait_a_day_for_the_second_message(engine, team):
    give(engine, team, by="timer:daily", due_hours=2, tell_after_hours=3)
    wait(engine, 2 * HOUR)
    wait(engine, 3 * HOUR - 1)
    assert to(engine, "desk") == []
    wait(engine, 1)
    assert to(engine, "desk") == ["No answer from raju about 'Mend the lamp'"]


@pytest.mark.parametrize("late", [0, -1, 9000])
def test_a_strange_time_goes_to_a_person(engine, team, late):
    cid = give(engine, team, due_hours=2, tell_after_hours=late)
    assert engine.case(cid)["status"] == "needs_human"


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


def test_a_slip_in_the_settings_stops_neither_the_clock_nor_a_decision(engine, team):
    steps = {"g": {"type": "approval.gate", "params": {"message": "Buy a lamp?", "timeout_hours": 48, "policy": {"bands": [{"up_to": None, "approvers": ["boss"]}]}}}}
    engine.publish({"flow": "buy", "config": {"people": {"boss": "+91900", "imran": "+91901"}}, "steps": steps})
    cid, _ = team["imran"].start_case("buy", {})
    engine.run_until_idle()
    (a,) = team["boss"].approvals(cid, "pending")
    team["boss"].decide(a["approval_id"], "approve")
    assert engine.case(cid)["status"] in ("running", "completed") and heard(team["imran"]) == ["yes"]
    assert len(to(engine, "+91900")) == 1 and "boss said yes" in to(engine, "+91901")[0]
    for people in ({"imran": 91900}, {"imran": ["x"], "raju": {"address": {}}}, "nobody", ["raju"], {"raju": None}):
        engine.publish({"flow": "mend", "config": {"people": people, "contacts": "desk", "channels": 3}, "steps": {
            "mend": {"type": "human.task", "params": {"assignee": "raju", "title": "Mend it", "due_hours": 1}}}})
        cid, _ = team["imran"].start_case("mend", {"n": str(people)})
        engine.run_until_idle()
        wait(engine, 2 * HOUR)
        wait(engine, GRACE + 1)
        assert engine.case(cid)["status"] == "waiting" and heard(team["imran"])[-1] == "late"


def test_one_broken_case_does_not_stop_the_clock_for_the_others(engine, team, monkeypatch, capsys):
    from devil_flow import Engine
    from devil_flow.duties import Duties
    bad, good = give(engine, team, due_hours=1), give(engine, team, by="meena", due_hours=1)
    message, overdue = Duties._message, Engine._approval_overdue

    def broken(self, case_id, *a):
        if case_id == bad:
            raise RuntimeError("broken")
        return message(self, case_id, *a)
    monkeypatch.setattr(Duties, "_message", broken)
    wait(engine, 2 * HOUR)
    assert "Still open" in to(engine, "raju")[-1] and capsys.readouterr().out.count(bad) == 1
    engine.tick()
    assert bad not in capsys.readouterr().out  # it doesn't come back every minute
    wait(engine, GRACE + 1)
    assert heard(team["meena"]) == ["late"] and heard(team["imran"]) == [] and good != bad
    monkeypatch.undo()
    wait(engine, GRACE + 1)
    wait(engine, GRACE + 1)
    assert heard(team["imran"]) == ["late"]

    gate = {"type": "approval.gate", "params": {"message": "Yes?", "timeout_hours": 1, "policy": {"bands": [{"up_to": None, "approvers": ["boss"]}]}}}
    engine.publish({"flow": "ask", "config": {"people": {"boss": {}}, "contacts": {"ops": "ops"}}, "steps": {"g": gate}})
    bad, good = (team[w].start_case("ask", {"who": w})[0] for w in ("imran", "meena"))
    engine.run_until_idle()

    def also_broken(self, case_id, *a):
        self._append(case_id, "half", None, {})
        if case_id == bad:
            raise RuntimeError("broken")
        return overdue(self, case_id, *a)
    monkeypatch.setattr(Engine, "_approval_overdue", also_broken)
    wait(engine, 2 * HOUR)
    assert engine.case(good)["status"] == "needs_human" and engine.case(bad)["status"] == "waiting"
    assert "half" not in [e["kind"] for e in engine.journal(bad)]
    engine.tick()
    failed = lambda: [e["data"]["told"] for e in engine.journal(bad) if e["kind"] == "clock_failed"]  # noqa: E731
    ops = lambda: [m for m in to(engine, "ops") if bad in m]  # noqa: E731
    assert failed() == [False] and ops() == []
    wait(engine, HOUR), engine.tick()  # still wrong an hour later: ops hears it, once
    assert failed() == [False, True] and len(ops()) == 1 and "RuntimeError" in ops()[0]
    wait(engine, 23 * HOUR), engine.tick()
    assert len(failed()) == 2
    wait(engine, HOUR)
    assert failed() == [False, True, True] and len(ops()) == 2 and engine.verify_chain(bad)[0]
    wait(engine, 72 * HOUR)
    assert failed() == [False, True, True, False]  # after a long pause it counts as a new trouble
    monkeypatch.undo()
    engine.tick()
    assert engine.case(bad)["status"] == "needs_human"
