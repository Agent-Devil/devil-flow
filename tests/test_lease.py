"""Slow, stuck and crashing steps: who holds a step, and for how long."""
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from devil_flow import Engine, FunctionStep, SQLiteStore, open_store
from devil_flow.api import Api
from devil_flow.cli import Worker
from devil_flow.engine import MAX_LAPSES, Clock

FLOW = {"flow": "slow", "case_key": "=trigger.id", "steps": {"s": {"type": "x.slow"}}}


@pytest.fixture
def two(store, registry, tmp_path):
    """Two workers with a real clock and a lease of 0.6 seconds, each with its own connections."""
    if isinstance(store, SQLiteStore):
        store = open_store(str(tmp_path / "w.db"))
    ran = []

    def slow(ctx, p):
        ran.append(ctx.engine.worker_id)
        if ctx.engine.worker_id == "a":
            time.sleep(slow.for_s)
        return ctx.effect("do", lambda key: {"by": ctx.engine.worker_id})
    slow.for_s = 1.5
    registry.add(FunctionStep(name="x.slow", fn=slow, side_effect="write", connector="x"))
    a, b = (Engine(store, registry, Clock(), worker_id=w, lease_s=0.6) for w in "ab")
    a.publish(FLOW)
    cid, _ = a.start_case("slow", {"id": "1"})
    return a, b, cid, ran, slow


def both(a, b, seconds):
    t = threading.Thread(target=a.run_once)
    t.start()
    time.sleep(0.1)
    end = time.time() + seconds
    while time.time() < end:
        b.run_once()
        time.sleep(0.05)
    t.join()


def test_a_slow_step_is_not_run_twice(two):
    a, b, cid, ran, _ = two
    both(a, b, 1.8)
    assert ran == ["a"] and a.case(cid)["status"] == "completed"
    assert "lease_expired" not in [e["kind"] for e in a.journal(cid)]


def test_a_stuck_step_is_given_up_and_can_do_nothing_when_it_wakes(two):
    a, b, cid, ran, _ = two
    a.longest_s = 0.3
    both(a, b, 1.8)
    assert ran == ["a", "b"] and a.state(cid).outputs["s"] == {"by": "b"}
    did = [e for e in a.journal(cid) if e["kind"] == "effect_committed"]
    assert len(did) == 1 and a.verify_chain(cid)[0]


def test_no_connection_is_left_behind(two):
    a, b, cid, _, _ = two
    both(a, b, 1.6)
    assert not [t for t in threading.enumerate() if t.name == "lease"]


def test_two_workers_with_the_same_name(store, registry, clock):
    """After a deploy the old and the new one are both "web-worker" for a moment."""
    registry.add(FunctionStep(name="x.slow", fn=lambda ctx, p: {"ok": 1}, side_effect="pure"))
    old, new = (Engine(store, registry, clock, worker_id="web-worker", lease_s=60) for _ in range(2))
    fid, _ = old.publish(FLOW)
    cid, _ = old.start_case(fid, {"id": "1"})
    task = old.claim()
    clock.advance(61)
    again = new.claim()
    assert again["attempt"] == task["attempt"] + 1
    old._succeed(task, old.flow(fid), {"late": True}, {})
    assert new.state(cid).outputs == {}
    new._succeed(again, new.flow(fid), {"ok": True}, {})
    assert new.state(cid).outputs["s"] == {"ok": True}


def test_a_step_that_brings_its_worker_down_goes_to_a_person(engine, registry, clock):
    ran = []
    registry.add(FunctionStep(name="x.slow", fn=lambda ctx, p: ran.append(1) or {"ok": 1}, side_effect="pure"))
    engine.publish(FLOW)
    cid, _ = engine.start_case("slow", {"id": "1"}, config={"contacts": {"ops": "desk"}})
    for _ in range(MAX_LAPSES):
        assert engine.claim()  # and the worker is gone
        clock.advance(301)
    engine.run_until_idle()
    assert ran == [] and engine.case(cid)["status"] == "needs_human"
    assert "stopped 3 times" in engine.outbox()[-1]["body"]["text"]
    engine.resolve(cid, "s", "retry", "devil", note="more memory now")
    engine.run_until_idle()
    assert ran == [1] and engine.case(cid)["status"] == "completed"


def test_health_says_when_the_worker_is_stuck(engine, tmp_path):
    w = Worker(str(tmp_path / "h.db"), 1)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Api(engine, token="t0ken", worker=w).handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def health():
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/health", timeout=5) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)
    try:
        assert health() == (200, {"ok": True})  # starting
        w.began -= 601
        assert health() == (503, {"ok": False})  # it never got to the database
        w.engine = engine
        engine.claim()
        assert health()[0] == 200
        engine.seen_at -= engine.longest_s + 100  # a long step is fine
        assert health()[0] == 200
        engine.seen_at -= 1000
        assert health()[0] == 503
    finally:
        srv.shutdown()


def test_health_gives_a_step_the_time_it_asked_for(engine, registry, tmp_path):
    w = Worker(str(tmp_path / "h.db"), 1)
    w.engine = engine
    registry.add(FunctionStep(name="x.slow", fn=lambda ctx, p: {}, side_effect="read"))
    for name, lease in (("long", 7200), ("short", None)):
        engine.publish({**FLOW, "flow": name, "steps": {"s": {"type": "x.slow", **({"lease_s": lease} if lease else {})}}})
        engine.start_case(name, {"id": "1"})
        engine.claim()
        engine.seen_at -= 7000
        assert w.alive() == bool(lease)
