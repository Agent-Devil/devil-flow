"""Timers: every window starts once, none is missed, and one broken timer does not stop the others."""
import threading

import pytest

from devil_flow import Engine, SQLiteStore, cli, demo
from devil_flow.practice import PracticeServer
from devil_flow.schedule import EARLY, MAX_AT_ONCE, Timers, stamp

HOUR = 3600
DOC = {"flow": "hourly", "case_key": "=trigger.window", "edges": [],
       "steps": {"note": {"type": "core.set", "params": {"until": "=trigger.until", "who": "=config.who"}}}}


@pytest.fixture
def timers(engine):
    engine.publish(DOC)
    return Timers(engine)


def windows(engine, tenant="acme"):
    return sorted(c["case_key"] for c in engine.for_tenant(tenant).cases(limit=1000))


def test_a_window_starts_once_after_it_is_over_and_the_wait(engine, clock, timers):
    first = clock.now()  # the fake clock begins on the hour
    timers.add("acme", "hourly", 60, {"who": "asha"})
    clock.advance(HOUR + 4 * 60)
    engine.tick()
    assert windows(engine) == []  # over, but late orders may still come in
    clock.advance(60)
    for _ in range(3):
        engine.tick()
    engine.run_until_idle()
    assert windows(engine) == [stamp(first)]
    (case,) = engine.cases()
    assert engine.state(case["case_id"]).outputs["note"] == {"until": stamp(first + HOUR, True), "who": "asha"}
    assert engine.journal(case["case_id"])[0]["actor"] == "timer:hourly"


def test_missed_hours_are_caught_up_in_order_without_gaps(engine, clock, timers):
    first = clock.now()
    timers.add("acme", "hourly", 60)
    clock.advance(30 * HOUR + 600)  # nothing was running for 30 hours
    assert len(timers.start_due()) == MAX_AT_ONCE
    timers.start_due()
    assert windows(engine) == [stamp(first + h * HOUR) for h in range(30)]


def test_a_paused_timer_catches_up_when_resumed(engine, clock, timers):
    timers.add("acme", "hourly", 60)
    assert timers.pause("acme", "hourly")
    clock.advance(3 * HOUR + 600)
    assert timers.start_due() == []
    timers.resume("acme", "hourly")
    assert len(timers.start_due()) == 3


def test_a_day_can_begin_at_midnight_in_india(engine, clock, timers):
    timers.add("acme", "hourly", 24 * 60, start="2026-01-01T00:00+05:30")
    clock.advance(24 * HOUR)
    timers.start_due()
    assert windows(engine) == ["2025-12-31T18:30Z"]
    with pytest.raises(ValueError, match="time zone"):
        timers.add("acme", "hourly", 60, start="2026-01-01T00:00")


def test_changing_a_timer_keeps_its_place(engine, clock, timers):
    timers.add("acme", "hourly", 60, {"who": "asha"})
    clock.advance(2 * HOUR + 600)
    timers.add("acme", "hourly", 60, {"who": "ravi"})
    assert len(timers.start_due()) == 2 and len(timers.list("acme")) == 1


def test_a_window_already_started_by_hand_is_not_started_again(engine, clock, timers):
    timers.add("acme", "hourly", 60)
    engine.start_case("hourly", {"window": stamp(clock.now())}, tenant="acme")
    clock.advance(HOUR + 600)
    timers.start_due()
    assert len(engine.cases()) == 1


def test_a_broken_timer_keeps_its_window_tells_ops_once_and_does_not_stop_others(engine, clock, timers):
    engine.publish({**DOC, "flow": "no_key", "case_key": "=trigger.order_id"})  # a timer gives no order_id
    timers.add("bad", "no_key", 60, {"contacts": {"ops": "+910000000001"}})
    timers.add("good", "hourly", 60)
    clock.advance(HOUR + 600)
    engine.tick()
    engine.tick()
    assert len(windows(engine, "good")) == 1 and windows(engine, "bad") == []
    (alert,) = engine.outbox()
    assert alert["tenant"] == "bad" and "could not start no_key" in alert["body"]["text"]
    (t,) = timers.list("bad")
    assert "case_key" in t["last_error"]
    engine.publish({**DOC, "flow": "no_key"})  # fixed: the same window now starts and the error clears
    engine.tick()
    assert len(windows(engine, "bad")) == 1 and timers.list("bad")[0]["last_error"] is None


def test_bad_settings_are_refused(timers):
    for kw in ({"every_minutes": 0}, {"every_minutes": 1.5}, {"every_minutes": 60, "wait_minutes": -1},
               {"every_minutes": 60, "config": "x"}):
        with pytest.raises(ValueError):
            timers.add("acme", "hourly", **kw)
    with pytest.raises(KeyError):
        timers.add("acme", "no_such_flow", 60)


def test_one_client_cannot_see_or_stop_anothers_timer(engine, timers):
    timers.add("acme", "hourly", 60)
    assert timers.list("other") == [] and not timers.pause("other", "hourly") and not timers.remove("other", "hourly")
    assert timers.list("acme")[0]["active"] == 1


def test_many_workers_start_each_window_once(tmp_path, clock):
    path = str(tmp_path / "t.db")
    first = Engine(SQLiteStore(path), clock=clock)
    first.publish(DOC)
    Timers(first).add("acme", "hourly", 60)
    clock.advance(10 * HOUR + 600)
    started, errors = [], []

    def work():
        try:
            started.extend(Timers(Engine(SQLiteStore(path), clock=clock)).start_due())
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=work) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == [] and len(started) == len(set(started)) == 10
    assert all(e["kind"] != "trigger_deduped" for c in started for e in first.journal(c))


def test_the_data_sync_runs_itself_through_an_outage(engine, clock):
    world = PracticeServer().start()
    try:
        demo.prepare(engine)
        Timers(engine).add(demo.TENANT, "data_sync", 60, demo.config(world))
        world.world.faults.append({"path": "/db/", "status": 503, "times": 3})
        since = clock.now()
        for _ in range(8 * 6):  # eight hours, looked at every ten minutes
            clock.advance(600)
            engine.tick()
            engine.run_until_idle()
        want = {o["id"] for h in range(7) for o in world.world.orders(stamp(since + h * HOUR - EARLY, True), stamp(since + (h + 1) * HOUR, True))}
        assert {o["id"] for o in world.world.tables["orders"]} == want
        assert {c["status"] for c in engine.cases()} == {"completed"}
    finally:
        world.stop()


def test_the_command_line(tmp_path, capsys):
    db = ["--db", f"sqlite:///{tmp_path}/c.db"]
    flow = tmp_path / "f.json"
    flow.write_text(__import__("json").dumps(DOC))
    cli.main([*db, "publish", str(flow)])
    cli.main([*db, "timer", "add", "acme", "hourly", "--every", "60", "--start", "2026-12-23T00:00+05:30"])
    cli.main([*db, "timer", "list"])
    assert "next window 2026-12-22T18:30Z" in capsys.readouterr().out
    cli.main([*db, "timer", "pause", "acme", "hourly"])
    cli.main([*db, "timer", "list", "acme"])
    assert "paused" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no published flow"):
        cli.main([*db, "timer", "add", "acme", "nope", "--every", "60"])
