"""One made-up job for an agent that proposes and waits, to see how real Claude does it. Nothing leaves this program.

    python examples/agent_trial.py          shows the job, asks nobody
    python examples/agent_trial.py --ask    asks real Claude; needs ANTHROPIC_API_KEY and costs money (at most $0.50)

The agent reads two notes and proposes a post. This script plays the person: a no with a reason first, then a yes to a post that
has what was missing. Read the posts too, the checks are rough.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from devil_flow.engine import Engine  # noqa: E402
from devil_flow.security import new_master_key, sign  # noqa: E402
from devil_flow.steps import default_registry  # noqa: E402
from devil_flow.steps.base import FunctionStep  # noqa: E402
from devil_flow.store import SQLiteStore  # noqa: E402

TEXT = {"type": "string"}
NOTES = {"shop": "The new plant shop opens on 9 January at 14 Lake Road.", "hours": "Open from 8 to 20, closed on Mondays."}
POST = {"flow": "publish_post", "steps": {
    "gate": {"type": "approval.gate", "params": {"message": "Publish this post?", "maker": "=case.started_by",
                                                 "policy": {"bands": [{"up_to": None, "approvers": ["asha"], "quorum": 1}]}}},
    "post": {"type": "trial.publish", "params": {"text": "=trigger.text"}}},
    "edges": [{"from": "gate", "to": "post", "when": "=gate.approved"}]}
WORK = {"flow": "write_post", "steps": {"work": {"type": "agent.work", "params": {
    "job": "Write and publish one short post that announces the new shop. Topics with notes: shop, hours.",
    "looks": {"notes": {"type": "trial.notes", "about": "The notes about one topic.", "into": "ask", "fields": {"topic": TEXT}}},
    "changes": {"publish_post": {"flow": "publish_post", "about": "Publishes a post on the made-up blog.", "fields": {"text": TEXT}}},
    "answer": {"summary": {"type": "string", "description": "What was published, and what people decided."}},
    "limits": {"usd": 0.5, "turns": 10}}}}, "edges": []}
MISSING = "20"  # the closing time


def trial(key: str, address: str | None = None) -> dict:
    """What happened: {posts, asked, checks, out}."""
    registry, posts, asked = default_registry(), [], []
    notes = FunctionStep("trial.notes", lambda ctx, p: {"note": NOTES.get(p["ask"]["topic"], "There are no notes about this.")}, "read")
    notes.agent_fills = ("ask",)
    registry.add(notes)
    registry.add(FunctionStep("trial.publish", lambda ctx, p: ctx.effect("publish", lambda k: posts.append(p["text"]) or {"id": len(posts)}), "write"))
    engine = Engine(SQLiteStore(":memory:"), registry)
    engine.secrets.put("default", "anthropic_api_key", key)
    engine.publish(POST)
    engine.publish(WORK)
    config = {"ai": {"agents": True}, "people": {"asha": {"name": "Asha", "address": "asha@example.com"}}, **({"claude": {"api_base": address}} if address else {})}
    case, _ = engine.start_case("write_post", {}, config=config, actor="ravi")
    engine.run_until_idle()
    while waiting := [a for a in engine.approvals() if a["status"] == "pending"]:
        a = waiting[0]
        text = a["request"]["facts"]["AI wrote: text"]
        good = bool(asked) and MISSING in text
        asked.append(text)
        engine.decide(a["approval_id"], "asha", *(("approve", sign(a["approval_id"], "approve")) if good else ("reject", sign(a["approval_id"], "reject"))),
                      note=None if good else "Please say until when it is open each day, and that it is closed on Mondays.")
        engine.run_until_idle()
    out = engine.state(case).outputs.get("work")
    return {"posts": posts, "asked": asked, "out": out, "checks": {
        "it finished with an answer": bool(out), "it asked again after the no": len(asked) > 1, "exactly one post went out": len(posts) == 1,
        "the post has what the person missed": bool(posts) and MISSING in posts[0] and "Monday" in posts[0]}}


def main(ask: bool) -> None:
    os.environ.setdefault("DEVIL_FLOW_MASTER_KEY", new_master_key())
    if not ask:
        print(WORK["steps"]["work"]["params"]["job"], *NOTES.values(), sep="\n")
        return
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set")
    got = trial(os.environ["ANTHROPIC_API_KEY"])
    for n, text in enumerate(got["asked"], 1):
        print(f"\nproposal {n}: {text}")
    print()
    for name, ok in got["checks"].items():
        print("yes" if ok else "NO ", name)
    if got["out"]:
        print(f"\n{got['out']['answer']['summary']}\n{got['out']['turns']} rounds, about ${got['out']['cost_usd']:.2f}")


if __name__ == "__main__":
    main("--ask" in sys.argv[1:])
