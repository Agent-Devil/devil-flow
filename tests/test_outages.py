"""Another system is away for a while: who waits, who doesn't, who hears of it, and what happens when it is back."""
import io
import socket
import urllib.error

import pytest

from devil_flow import Engine, outgoing
from devil_flow.steps.core import _Http

OPS = {"contacts": {"ops": "ops"}}


def flow(name, host, **step):
    return {"flow": name, "case_key": "=trigger.id", "steps": {"s": {"type": "http.post", "params": {"url": f"https://{host}/x?key=k", "json": {}}, **step}}}


@pytest.fixture
def net(store, registry, clock, monkeypatch):
    """crm.in and shop.in. `net.down` maps a host to what a call to it raises; `net.calls` are the hosts called."""
    class Net:
        down, calls, answer = {}, [], None  # `answer` makes an error for every call
        eng = Engine(store, registry, clock, worker_id="w", seed=1)

        def start(self, name, n=1, tag="", **kw):
            return [self.eng.start_case(name, {"id": f"{tag}{i}"}, **kw)[0] for i in range(n)]

        def go_on(self, minutes):
            for _ in range(int(minutes * 6)):
                self.eng.run_until_idle()
                clock.advance(10)

        def status(self, ids):
            return [self.eng.case(i)["status"] for i in ids]

    net = Net()

    def call(method, url, headers, data, timeout):
        host = url.split("/")[2]
        net.calls.append(host)
        if host in net.down:
            raise net.down[host]
        if net.answer:
            raise net.answer()
        return 200, {}, b"{}"
    monkeypatch.setattr(outgoing, "fetch", call)
    net.eng.publish(flow("crm", "crm.in"))
    net.eng.publish(flow("shop", "shop.in"))
    return net


def refused():
    return urllib.error.URLError(ConnectionRefusedError(111, "refused"))


def test_an_hour_away_sends_nobody_to_a_person(net):
    net.down["crm.in"] = refused()
    ids = net.start("crm", 20)
    net.go_on(60)
    assert set(net.status(ids)) == {"running"}
    assert len(net.calls) < 40  # 5 or so until it is clear, then one every two minutes
    del net.down["crm.in"]
    net.go_on(3)
    assert net.status(ids).count("completed") >= 15
    net.go_on(10)  # one that failed itself has its own wait, ten minutes at most
    assert set(net.status(ids)) == {"completed"}


def test_other_systems_go_on_meanwhile(net):
    net.down["crm.in"] = refused()
    net.start("crm", 8)
    net.go_on(5)
    ids = net.start("shop", 3)
    net.eng.run_until_idle()
    assert net.status(ids) == ["completed"] * 3


def test_one_tries_and_when_it_is_back_all_go_on_at_once(net):
    net.down["crm.in"] = refused()
    ids = net.start("crm", 8)
    net.go_on(1)
    waiting = [b for b in net.eng.breakers() if b["open_until"]]
    assert [b["connector"] for b in waiting] == ["https://crm.in"]
    net.eng.clock.t = waiting[0]["open_until"]
    net.calls.clear()
    net.eng.run_until_idle()
    assert net.calls == ["crm.in"]
    started = sum(e["kind"] == "step_started" for i in ids for e in net.eng.journal(i))
    del net.down["crm.in"]
    net.eng.clock.advance(120)
    net.eng.run_until_idle()  # no more waiting: only the ones that have their own wait after a failure are left
    assert net.status(ids).count("completed") >= 3
    net.go_on(10)
    assert set(net.status(ids)) == {"completed"} and started < 20  # waiting leaves no trace in the journal


def test_a_write_that_may_have_arrived_is_not_sent_again(net):
    net.down["crm.in"] = TimeoutError("no answer")
    ids = net.start("crm", 2)
    net.go_on(5)
    assert net.status(ids) == ["needs_human"] * 2 and net.calls == ["crm.in"] * 2


def busy():
    return urllib.error.HTTPError("https://crm.in/x", 503, "", {}, io.BytesIO(b"busy"))  # it may have done it all the same


SAFE = {"params": {"url": "https://crm.in/x", "json": {}, "safe_to_resend": True}}


def test_an_unclear_write_goes_to_a_person_at_once_and_never_tries_again(net):
    net.answer = busy
    ids = net.start("crm", 1)
    net.eng.run_until_idle()
    assert net.status(ids) == ["needs_human"] and net.calls == ["crm.in"]
    (said,) = [e["data"]["error"] for e in net.eng.journal(ids[0]) if e["kind"] == "step_failed"]
    assert "HTTP 503" in said and "check https://crm.in" in said
    net.eng.resolve(ids[0], "s", "clear_effect", "me", note="it is not there")
    net.answer = None
    net.go_on(1)
    assert net.status(ids) == ["completed"]


def test_such_writes_try_less_and_less_often(net):
    net.answer = busy
    ids = net.start("crm", 40)
    net.go_on(90)
    assert net.status(ids).count("needs_human") == len(net.calls) <= 5 + 5  # after 4, 8, 16, 30 and 30 minutes, not every two
    net.answer = None
    net.go_on(31)
    assert net.status(ids).count("completed") == 40 - net.status(ids).count("needs_human")
    assert net.status(ids).count("needs_human") <= 11


def test_a_step_that_can_be_repeated_tries_first(net):
    net.eng.publish(flow("safe", "crm.in", **SAFE))
    net.answer = busy
    ids = net.start("crm", 20)
    net.eng.run_until_idle()
    safe = net.start("safe", 2)  # they come last, and still go first
    net.go_on(60)
    assert net.status(ids).count("needs_human") == 5 and net.status(safe) == ["running"] * 2
    assert len(net.calls) > 20  # every two minutes, as before
    net.answer = None
    net.go_on(12)
    assert net.status(ids).count("completed") == 15 and net.status(safe) == ["completed"] * 2


@pytest.mark.parametrize("params, settles", [({}, False), ({"safe_to_resend": True}, True), ({"safe_to_resend": "=trigger.x"}, False),
                                             ({"check_done": {"url": "u"}}, True)])
def test_which_writes_settle_themselves(registry, params, settles):
    assert registry.get("http.post").settles(params) is settles and registry.get("http.get").settles({})


def test_after_four_hours_a_person_is_asked(net):
    net.down["crm.in"] = refused()
    ids = net.start("crm")
    net.go_on(3.8 * 60)
    assert net.status(ids) == ["running"]
    net.go_on(30)
    assert net.status(ids) == ["needs_human"]


def test_a_retry_by_hand_has_all_its_tries_again(net):
    net.down["crm.in"] = urllib.error.URLError(socket.gaierror(socket.EAI_NONAME, "no such name"))
    ids = net.start("crm")
    net.go_on(2)
    assert net.status(ids) == ["needs_human"]  # no such name: a typing mistake is not worth four hours
    n = len(net.calls)
    net.eng.resolve(ids[0], "s", "retry", "me", note="the name is there now")
    net.eng.run_until_idle()
    assert net.status(ids) == ["running"] and len(net.calls) == n + 1
    del net.down["crm.in"]
    net.go_on(5)
    assert net.status(ids) == ["completed"]


def test_ops_hears_it_once(net):
    net.down["crm.in"] = refused()
    net.start("crm", 6, config=OPS)
    alerts = lambda: [m["body"] for m in net.eng.store.all("SELECT body FROM outbox") if "has not worked" in str(m["body"])]
    net.go_on(8)
    assert alerts() == []
    net.go_on(60)
    assert len(alerts()) == 1 and "https://crm.in" in str(alerts()[0]) and "key=k" not in str(alerts()[0])
    del net.down["crm.in"]
    net.go_on(15)
    net.down["crm.in"] = refused()
    net.start("crm", 6, tag="b", config=OPS)
    net.go_on(30)
    assert len(alerts()) == 2


def test_a_few_failures_far_apart_are_not_an_outage(net):
    for i in range(12):
        net.down["crm.in"] = refused()
        ids = net.start("crm", tag=str(i))
        net.eng.run_until_idle()
        net.down.clear()
        net.go_on(2)
        assert net.status(ids) == ["completed"]
    assert not any(b["open_until"] for b in net.eng.breakers())


def test_a_system_that_says_no_is_not_away(net):
    net.down["crm.in"] = refused()
    net.start("crm", 8)
    net.go_on(1)
    net.down["crm.in"] = urllib.error.HTTPError("https://crm.in/x", 422, "", {}, __import__("io").BytesIO(b"no"))
    net.go_on(3)
    assert not any(b["open_until"] for b in net.eng.breakers())


def test_a_practice_run_does_not_touch_the_breaker(net):
    net.down["crm.in"] = refused()
    net.start("crm", 8)
    net.go_on(1)
    ids = net.start("crm", tag="dry", dry_run=True)
    net.eng.run_until_idle()
    assert any(b["open_until"] for b in net.eng.breakers()) and net.status(ids) == ["completed"]


def test_the_system_is_the_host():
    assert _Http().line({"url": "https://me:pw@CRM.in:8443/a?key=k"}) == "https://crm.in:8443"


def test_a_row_left_by_the_version_before_stops_nobody(net):
    """It had one breaker "http" for all web calls, and left the time in it when all was well again."""
    net.eng.store.run("INSERT INTO breakers (tenant, connector, failures, window_start, open_until) VALUES ('default', 'http', 0, ?, ?)",
                      (net.eng.clock.now() - 200, net.eng.clock.now() - 60))
    ids = net.start("crm", 11)
    net.eng.run_until_idle()
    assert net.status(ids) == ["completed"] * 11


def test_a_step_that_turns_out_to_call_another_system_is_no_trial(net, registry):
    net.down["crm.in"] = refused()
    ids = net.start("crm", 6)
    net.go_on(1)
    row = next(b for b in net.eng.breakers() if b["open_until"])
    shop = net.start("shop")
    net.eng.store.run("UPDATE tasks SET connector = ?, available_at = 0 WHERE case_id = ?", (row["connector"], shop[0]))
    net.eng.clock.t = row["open_until"]
    net.down.clear()
    net.eng.run_until_idle()
    assert net.status(shop) == ["completed"] and net.status(ids).count("completed") >= 1


def test_workers_that_fail_at_the_same_moment_all_count(net, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from devil_flow import SQLiteStore, open_store
    eng = net.eng
    if isinstance(eng.store, SQLiteStore):
        eng = Engine(open_store(str(tmp_path / "f.db")), eng.registry, eng.clock, breaker_threshold=99)
    own = eng.for_tenant("default")
    with ThreadPoolExecutor(6) as pool:
        for i in range(10):
            list(pool.map(lambda _: own._breaker_failure(f"https://{i}.in", {}), range(6)))  # raises what a worker raised
    assert [b["failures"] for b in eng.breakers()] == ([6] * 10 if eng.breaker_threshold == 99 else [5] * 10)


def test_many_workers_do_not_wait_for_each_other(net, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from devil_flow import SQLiteStore, open_store
    eng = net.eng
    if isinstance(eng.store, SQLiteStore):
        eng = Engine(open_store(str(tmp_path / "m.db")), eng.registry, eng.clock, worker_id="w", seed=1)
        eng.publish(flow("crm", "crm.in"))
    eng.publish(flow("safe", "crm.in", **SAFE))
    net.eng = eng
    ids = net.start("crm", 80) + net.start("safe", 40)
    crm = "https://crm.in"
    eng.store.run("UPDATE tasks SET connector = ?", (crm,))
    workers = [Engine(eng.store, eng.registry, eng.clock, worker_id=f"w{i}", seed=1) for i in range(6)]
    now = eng.clock.now()

    def one(k):
        w = workers[k % 6]
        if k % 7 == 3:
            return w.for_tenant("default")._breaker_success(crm)
        return w.claim()
    with ThreadPoolExecutor(6) as pool:
        for k in range(12):
            eng.store.run("DELETE FROM breakers")
            eng.store.run("INSERT INTO breakers (tenant, connector, failures, window_start, open_until) VALUES ('default', ?, 5, ?, ?)", (crm, now, now + 50))
            eng.store.run("UPDATE tasks SET status = 'ready', available_at = 0")
            if k % 2:  # the pause is over, so somebody may try
                eng.store.run("UPDATE breakers SET open_until = ?", (now - 1,))
            list(pool.map(one, range(12)))  # raises what a worker raised, a deadlock too
    assert len(ids) == 120
