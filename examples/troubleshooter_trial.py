"""Three stopped jobs of a made-up company, each with a known cause, to see how the Troubleshooter does.

    python examples/troubleshooter_trial.py          what it says for nothing, without a model
    python examples/troubleshooter_trial.py --ask    asks real Claude; needs ANTHROPIC_API_KEY and costs money (at most about $0.50 a case)

The practice world plays the shop and the warehouse. A cause counts as found when it names one of the expected words
and has at least one proven quote. That is a rough check: read the answers too.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from devil_flow import demo  # noqa: E402
from devil_flow.access import Users  # noqa: E402
from devil_flow.engine import Engine, FakeClock  # noqa: E402
from devil_flow.errors import StepError  # noqa: E402
from devil_flow.practice import PracticeServer  # noqa: E402
from devil_flow.security import new_master_key  # noqa: E402
from devil_flow.store import SQLiteStore  # noqa: E402
from devil_flow.troubleshooter import Troubleshooter, in_words  # noqa: E402

HOUR = {"window": "2026-12-23T10", "since": "2026-12-23T10:00", "until": "2026-12-23T11:00"}


def wrong_key(engine, world):
    engine.secrets.put(demo.TENANT, "warehouse_token", "bad")


def warehouse_away(engine, world):
    world.faults.append({"path": "/db/", "status": 503, "times": 1000})


def no_list(engine, world):
    world.orders = lambda since, until: None


CASES = {"The warehouse's key has run out": (wrong_key, ("key", "token", "401", "access")),
         "The warehouse is down": (warehouse_away, ("503", "down", "away", "unavailable", "not reachable")),
         "The shop answers without an order list": (no_list, ("order list", "without", "no orders field", "missing"))}


def main(ask: bool) -> None:
    os.environ.setdefault("DEVIL_FLOW_MASTER_KEY", new_master_key())
    if ask:
        os.environ["DEVIL_FLOW_TROUBLESHOOTER"] = "on"
    right, cost = 0, 0.0
    for name, (break_it, words) in CASES.items():
        server, clock = PracticeServer().start(), FakeClock()
        engine = Engine(SQLiteStore(":memory:"), clock=clock, worker_id="trial", seed=7)
        demo.prepare(engine)
        break_it(engine, server.world)
        case, _ = engine.start_case("data_sync", HOUR, tenant=demo.TENANT, config={**demo.config(server), "ai": {"troubleshoot": True}})
        for _ in range(24):
            engine.run_until_idle()
            clock.advance(3600)
        users = Users(engine)
        t = Troubleshooter(users.login(users.add(demo.TENANT, "kavya", "owner")), case)
        print(f"\n=== {name}")
        known, answer = t.known(), None
        if ask:
            try:
                answer = t.ask()
                right += answer["found"] and any(w in answer["cause"].lower() for w in words)
                cost += answer["cost_usd"] or 0
            except StepError as e:
                print(f"no answer: {e}")
        print(in_words(known, answer))
        server.stop()
    if ask:
        print(f"\n{right} of {len(CASES)} causes found, about ${cost:.2f}")


if __name__ == "__main__":
    main("--ask" in sys.argv[1:])
