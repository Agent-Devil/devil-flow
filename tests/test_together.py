"""Many steps stopped for the same reason: one group, one retry. And what must not be in it."""
import pytest

from devil_flow import FunctionStep, together
from devil_flow.access import Session, User
from devil_flow.errors import AccessDenied, DataError, PermanentError, TransientError

A, B = "kaveri", "sundar"


@pytest.fixture
def world(engine, registry):
    """A flow whose step does what `world.does(case number)` says."""
    class World:
        eng = engine.for_tenant(A)
        done = []

        @staticmethod
        def does(n):
            raise PermanentError(f"HTTP 401: not allowed for order {n}")

        def start(self, n, tenant=A, flow="orders", first=0, **kw):
            ids = [engine.start_case(flow, {"id": str(i)}, tenant=tenant, **kw)[0] for i in range(first, first + n)]
            engine.run_until_idle()
            return ids

        def status(self, ids):
            return [engine.case(i)["status"] for i in ids]
    w = World()

    def step(ctx, p):
        w.does(int(p["n"]))
        w.done.append(p["n"])
        return {}
    registry.add(FunctionStep("x.do", step, side_effect="write", connector="x", params={"n": {"type": "string"}}))
    registry.add(FunctionStep("x.effect", lambda ctx, p: ctx.effect("send", lambda key: w.does(int(p["n"])) or {}), side_effect="write",
                              params={"n": {"type": "string"}}))
    for name, kind in (("orders", "x.do"), ("sends", "x.effect")):
        engine.publish({"flow": name, "case_key": "=trigger.id", "steps": {"s": {"type": kind, "params": {"n": "=trigger.id"}}}})
    return w


def test_one_group_and_one_retry(engine, world):
    ids = world.start(12)
    g, = together.groups(world.eng)
    assert (g["flow"], g["step"], g["count"]) == ("orders", "s", 12)
    world.does = lambda n: None
    assert together.retry(world.eng, g["group"], "asha", "new key") == {"sent": 12, "left": 0}
    engine.run_until_idle()
    assert world.status(ids) == ["completed"] * 12 and together.groups(world.eng) == []
    assert all(any(e["kind"] == "step_resolved" and e["actor"] == "asha" and e["data"]["note"] == "new key" for e in engine.journal(i)) for i in ids)
    with pytest.raises(ValueError, match="any more"):
        together.retry(world.eng, g["group"], "asha", "again")


def test_another_error_is_another_group(world):
    def does(n):
        raise DataError("HTTP 404" if n % 3 == 0 else f"no price for 'item {n}'")
    world.does = does
    world.start(9)
    assert [(g["count"], g["error"][:8]) for g in together.groups(world.eng)] == [(6, "no price"), (3, "HTTP 404")]


def test_what_may_have_happened_is_left_for_a_person(world):
    def does(n):
        raise DataError("no answer", not_applied=n == 0)
    world.does = does
    ids = world.start(3, flow="sends")
    assert world.status(ids) == ["needs_human"] * 3
    g, = together.groups(world.eng)
    assert g["steps"] == [(ids[0], "s")]


def test_money_goes_one_by_one(engine, world, registry, monkeypatch):
    monkeypatch.setattr(type(engine), "_check_money_guard", lambda *a: None)  # this flow is about what comes after the yes
    monkeypatch.setattr("devil_flow.engine.validate", lambda *a, **kw: [])

    def pay(ctx, p):
        raise TransientError("the bank is away", not_applied=True)
    registry.add(FunctionStep("x.pay", pay, side_effect="money", connector="bank"))
    engine.publish({"flow": "pay", "case_key": "=trigger.id", "steps": {"p": {"type": "x.pay"}}})
    ids = world.start(2, flow="pay")
    assert world.status(ids) == ["needs_human"] * 2 and together.groups(world.eng) == []


def test_a_step_that_pays_only_in_the_new_version(engine, world, registry, monkeypatch):
    monkeypatch.setattr(type(engine), "_check_money_guard", lambda *a: None)
    monkeypatch.setattr("devil_flow.engine.validate", lambda *a, **kw: [])

    def no(ctx, p):
        raise DataError("no", not_applied=True)
    registry.add(FunctionStep("x.call", no, side_effect="write"))
    registry.add(FunctionStep("x.pay", no, side_effect="money"))
    ids = []
    for i, kind in enumerate(("x.call", "x.pay")):
        engine.publish({"flow": "pay", "case_key": "=trigger.id", "steps": {"p": {"type": kind}}})
        ids += world.start(1, flow="pay", first=i)
    g, = together.groups(world.eng)
    assert g["steps"] == [(ids[0], "p")]


def test_clients_and_roles(engine, world):
    ids, theirs = world.start(2), world.start(2, tenant=B)
    boss, staff = (Session(engine, User(A, n, role)) for n, role in (("boss", "owner"), ("ravi", "staff")))
    g, = boss.stopped()
    assert g["count"] == 2 and set(g["cases"]) == set(ids) and "steps" not in g
    for ask in (staff.stopped, lambda: staff.retry_stopped(g["group"], "x")):
        with pytest.raises(AccessDenied):
            ask()
    with pytest.raises(ValueError, match="note"):
        boss.retry_stopped(g["group"], None)
    world.does = lambda n: None
    assert boss.retry_stopped(g["group"], "fixed")["sent"] == 2
    engine.run_until_idle()
    assert world.status(ids) == ["completed"] * 2 and world.status(theirs) == ["blocked"] * 2


def test_someone_who_may_fix_but_not_see_a_case_does_not_retry_it(engine, world):
    world.start(3)
    helper = Session(engine, User(A, "mira", "manager"))
    seen = {i for i, level in helper.sight.levels(c["case_id"] for c in engine.cases()).items() if level == "full"}
    if helper.can("fix"):
        assert sum(g["count"] for g in helper.stopped()) == len(seen) < 3
