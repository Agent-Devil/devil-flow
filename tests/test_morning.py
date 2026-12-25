"""One line in the morning, for whoever switched it on: numbers only, at the right time, once."""
import datetime as dt

import pytest

from devil_flow import AccessDenied, Users
from devil_flow.api import Api
from devil_flow.delivery import Deliveries
from devil_flow.discovery.when import IST
from devil_flow.morning import STALE, counts
from test_api import call, serve
from test_away import A, ask, team, zero  # noqa: F401 - team is a fixture


def go(clock, engine, day, hour, minute=0):
    clock.t = dt.datetime(2027, 3, day, hour, minute, tzinfo=IST).timestamp()  # the 1st is a Monday
    engine.tick()


def lines(engine):
    return [(m["recipient"], m["body"]["text"]) for m in engine.outbox() if m["body"].get("kind") == "morning"]


@pytest.fixture
def ready(engine, team, clock):  # noqa: F811
    zero(engine)
    go(clock, engine, 1, 7)
    ask(engine, team)
    team["ravi"].morning.set(True, 9 * 60)
    return team


def test_it_comes_once_at_its_time_with_numbers_only(engine, ready, clock):
    go(clock, engine, 1, 8, 59)
    assert lines(engine) == []
    go(clock, engine, 1, 9)
    go(clock, engine, 1, 9, 1)
    assert lines(engine) == [("ravi", "Waiting for you: 1. Late: 0. New answers: 0. Open the app.")]
    go(clock, engine, 2, 9)
    assert len(lines(engine)) == 1  # the request ran out, and its asker was told
    go(clock, engine, 2, 12)
    ask(engine, ready)
    go(clock, engine, 3, 9)
    assert len(lines(engine)) == 2


def test_nothing_is_sent_when_it_makes_no_sense(engine, ready, clock):
    go(clock, engine, 1, 9 + STALE // 3600, 1)  # the server was down
    assert lines(engine) == []
    ask(engine, ready)
    ready["ravi"].set_away("2027-03-04", None)
    go(clock, engine, 2, 9)
    assert lines(engine) == []
    ready["asha"].morning.set(True, 10 * 60)
    go(clock, engine, 2, 10)
    assert lines(engine) == []  # nothing waits for asha


def test_the_days_are_kept_and_it_can_be_switched_off(engine, ready, clock):
    assert ready["ravi"].morning.show() == {"on": True, "minute": 540, "week": [0, 1, 2, 3, 4, 5], "reach": True}
    assert ready["asha"].morning.show()["on"] is False
    ready["ravi"].morning.set(True, week=[2])
    go(clock, engine, 1, 9)
    ask(engine, ready)
    go(clock, engine, 2, 9)
    assert lines(engine) == []
    go(clock, engine, 3, 8)
    ask(engine, ready)
    go(clock, engine, 3, 9)
    assert len(lines(engine)) == 1
    assert ready["ravi"].morning.set(False)["on"] is False
    go(clock, engine, 10, 9)
    assert len(lines(engine)) == 1


def test_one_a_day_also_when_the_time_is_changed(engine, ready, clock):
    go(clock, engine, 1, 9)
    ready["ravi"].morning.set(True, 10 * 60)
    go(clock, engine, 1, 10)
    ready["ravi"].morning.set(False)
    ready["ravi"].morning.set(True, 11 * 60)
    go(clock, engine, 1, 11)
    assert len(lines(engine)) == 1
    ask(engine, ready)
    go(clock, engine, 2, 10, 59)
    go(clock, engine, 2, 11, 1)
    assert len(lines(engine)) == 1  # the request of 11 o'clock has just run out
    ask(engine, ready)
    go(clock, engine, 3, 10)
    ask(engine, ready)
    go(clock, engine, 3, 11)
    assert len(lines(engine)) == 2


def test_the_numbers_are_those_of_the_start_page(engine, team, clock):  # noqa: F811
    from devil_flow.screen import data
    engine.publish({"flow": "job", "steps": {"do": {"type": "human.task", "params": {"assignee": "raju", "title": "The secret plan", "due_hours": 2}}}})
    cid, _ = team["imran"].start_case("job", {})
    engine.run_until_idle()
    team["imran"].questions.ask(cid, "raju", "Which one?")
    assert counts(team["raju"]) == {"waiting": 2, "late": 0, "new": 0}
    clock.advance(3 * 3600)
    assert counts(team["raju"]) == {"waiting": 2, "late": 1, "new": 0}
    page = data(team["raju"])
    assert len(page["mine"]) + sum(t["mine"] for t in page["stuck"]) + len(team["raju"].questions.open()["for_me"]) == 2
    team["raju"].cannot(cid, "do", "no key")
    assert counts(team["imran"])["new"] == 1


def test_whatsapp_gets_the_three_numbers_apart():
    from devil_flow.channels import WhatsAppCloud
    msg = WhatsAppCloud("t", "1").build("+910000000000", {"kind": "morning", "text": "x", "numbers": [3, 1, 0], "template": "morning_line"})
    assert [p["text"] for p in msg["template"]["components"][0]["parameters"]] == ["3", "1", "0"]


def test_only_where_the_person_can_be_reached(engine, ready, monkeypatch):
    with pytest.raises(ValueError, match="reach"):
        ready["raju"].morning.set(True)  # no address in the settings
    for bad in ({"on": 1}, {"on": True, "minute": 1440}, {"on": True, "minute": True}, {"on": True, "week": []}, {"on": True, "week": [7]}, {"on": True, "week": "mon"}):
        with pytest.raises(ValueError):
            ready["ravi"].morning.set(**bad)
    with pytest.raises(AccessDenied):
        ready["vik"].morning
    engine.publish({"flow": "log", "config": {"people": {"ravi": {"address": "ravi"}}}, "steps": {"do": {"type": "human.task", "params": {"assignee": "raju", "title": "x"}}}})
    engine.clock.advance(1)
    ready["imran"].start_case("log", {})
    assert ready["ravi"].morning.show()["reach"] is False  # the server's own console, which nobody reads
    engine.publish({"flow": "wa", "config": {"people": {"ravi": {"address": "+910000000000", "channel": "whatsapp"}}},
                    "steps": {"do": {"type": "human.task", "params": {"assignee": "raju", "title": "x"}}}})
    engine.clock.advance(1)
    ready["imran"].start_case("wa", {})
    assert ready["ravi"].morning.show()["reach"] is False
    monkeypatch.setenv("DEVIL_FLOW_WA_MORNING", "morning_line")
    assert ready["ravi"].morning.show()["reach"] is True


def test_it_goes_with_the_person(engine, ready, clock, store):
    Users(engine).remove(A, "ravi")
    assert store.all("SELECT * FROM mornings") == []


def test_one_that_could_not_be_sent_is_dropped_later(engine, ready, clock):
    go(clock, engine, 1, 9)
    post = Deliveries(engine)
    m = next(x for x in post.due(50) if x["body"]["kind"] == "morning")
    turn = post.take(m)
    post.failed(m, turn, "the network is down", "passing")
    clock.advance(STALE + 60)
    assert post.take(m) is None
    go(clock, engine, 2, 8)
    ask(engine, ready)
    go(clock, engine, 2, 9)
    late = next(x for x in post.due(50) if x["body"]["kind"] == "morning")
    clock.advance(STALE + 60)  # the sender itself was asleep, so this is its first try
    assert post.take(late) is None
    assert engine.store.one("SELECT status FROM outbox WHERE msg_id = ?", (m["msg_id"],))["status"] == "dropped"


def test_a_broken_one_does_not_stop_the_others(engine, ready, clock, monkeypatch):
    from devil_flow import morning
    ready["boss"].morning.set(True, 9 * 60)
    engine.for_tenant(A).enqueue_message(None, "console", "x", {"kind": "alert", "text": "x"})
    real = morning.counts
    monkeypatch.setattr(morning, "counts", lambda s: 1 / 0 if s.user.user_id == "boss" else real(s))
    go(clock, engine, 1, 9)
    assert [r for r, _ in lines(engine)] == ["ravi"]


def test_over_http(engine, ready):
    ravi = {"Authorization": "Bearer " + Users(engine).add(A, "ravi", "manager")}
    srv, base = serve(Api(engine, token="t0ken").handler())
    try:
        assert call(base, "GET", "/morning", None, ravi)[1]["on"] is True
        assert call(base, "POST", "/morning", {"on": True, "minute": 480, "week": [0]}, ravi) == (200, {"on": True, "minute": 480, "week": [0], "reach": True})
        assert call(base, "POST", "/morning", {"on": "yes"}, ravi)[0] == 400
        assert call(base, "GET", "/morning", None)[0] == 401
    finally:
        srv.shutdown()
