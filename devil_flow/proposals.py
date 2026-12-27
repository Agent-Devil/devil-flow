"""What an agent may change: nothing. It proposes, and each proposal is a case of its own in a published flow, where people
decide and the engine makes the change once. The agent's step (steps/agent.py) waits until that case is over.

* The flow of a proposal needs an approval before everything that reaches outside, and moves no money. This is checked on the
  version that was started, in the same transaction, and again when the step runs (`Engine._execute`).
* Whoever started the agent's case counts as the one who asks, so nobody approves through an agent what is their own request.
* When a proposal is over, its case only leaves a mark. `wake` sets the agent's step ready in a transaction of its own. So locks
  are always taken in this order: the agent's case, the proposal's case, the row here.
"""
from __future__ import annotations

import dataclasses
import hashlib
from typing import Any

from . import expr
from .contacts import contact, not_a_person
from .errors import PermanentError
from .flow import Flow, canonical

AGENT_STEP = "agent.work"
LONGEST_NOTE = 300


class _NotStarted(Exception):
    """Leaves the transaction, so that nothing of the case stays."""


# ---------------------------------------------------------------------- starting one

def why_not(flow: Flow, registry) -> str | None:
    """Why no agent may propose something in this flow, or None."""
    if flow.private:
        return "its cases are private"
    gates = {sid for sid, s in flow.steps.items() if s.type == "approval.gate"}
    for sid in gates:
        if "maker" not in flow.steps[sid].params:
            return f"the approval '{sid}' has no maker, so whoever asked could approve it"
        p = flow.steps[sid].params
        bands = p["policy"]["bands"]
        chosen = {"who may say yes": [[b["approvers"] for b in bands], p.get("escalate_to")], "the maker": p["maker"],
                  "the channel": p.get("channel"), **({"the amount that chooses between the bands": p.get("amount")} if len(bands) > 1 else {})}
        for what, value in chosen.items():
            if not all(_only_ours(expr.parse(e)) for e in expr.expressions_in(value)):
                return f"in the approval '{sid}', {what} would depend on what the AI wrote"
    unasked, changes = _without_a_yes(flow, gates), False
    for sid, step in flow.steps.items():
        st = registry.get(step.type)
        if st is None or step.type == AGENT_STEP or st.side_effect == "money":
            return f"step '{sid}' ({step.type}) may not be part of a proposal"
        if st.side_effect == "pure" and step.type != "human.task":
            continue
        changes = changes or st.side_effect == "write" or step.type == "human.task"
        if sid in unasked:
            return f"step '{sid}' can be reached without an approval that was a yes"
    return None if changes else "nothing in it changes anything"


def _only_ours(node) -> bool:
    """Does it read only the client's settings, and of the case only what the trigger has no part in? The case's key has."""
    if isinstance(node, expr.Attr) and node.obj == expr.Name("case"):
        return node.name in ("started_by", "tenant")
    if isinstance(node, expr.Name):
        return node.name == "config"
    if isinstance(node, (list, tuple)):
        return all(map(_only_ours, node))
    return not dataclasses.is_dataclass(node) or all(_only_ours(getattr(node, f.name)) for f in dataclasses.fields(node))


def _without_a_yes(flow: Flow, gates: set[str]) -> set[str]:
    """The steps that can come up although the last approval on the way didn't say yes, or there was none."""
    found, todo = set(), [*flow.roots(), *gates]
    while todo:
        sid = todo.pop()
        if sid not in found:
            found.add(sid)
            todo += [e.dst for e in flow.outgoing(sid) if not (sid in gates and (e.when or "").replace(" ", "") == f"={sid}.approved")]
    return found


def propose(ctx, n: int, name: str, flow_id: str, fields: dict, most: int) -> tuple[str | None, str]:
    """(the case, "") or (None, why it was not started). The n-th proposal of this step is the same one after a restart."""
    eng, store = ctx.engine, ctx.engine.store
    what = hashlib.sha256(canonical([flow_id, fields]).encode()).hexdigest()
    try:
        with store.tx():
            store.one(store.lock_case_sql(), (ctx.case_id,))
            eng._owned({"case_id": ctx.case_id, "step_id": ctx.step_id, "attempt": ctx.attempt})
            rows = store.all("SELECT * FROM agent_proposals WHERE case_id = ? AND step_id = ? ORDER BY n", (ctx.case_id, ctx.step_id))
            mine = next((r for r in rows if r["n"] == n), None)
            if mine:
                return mine["child"], ""
            if len(rows) >= most:
                return None, f"this job may make at most {most} proposals"
            before = next((r["result"] for r in rows if r["what"] == what and r["result"] in ("refused", "done", "partly done")), None)
            if before:
                return None, f"exactly this was {before} before"
            child, created = eng.start_case(flow_id, fields, config=_config(ctx, eng), actor=ctx.env["case"]["started_by"])
            if not created:
                raise _NotStarted("a case for the same thing exists already")
            no = why_not(eng._case_flow(child), eng.registry)
            if no:
                raise PermanentError(f"an agent can't propose anything in the flow '{flow_id}': {no}")
            store.run("INSERT INTO agent_proposals (tenant, case_id, step_id, n, child, name, what, state, created_at) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)",
                      (ctx.tenant, ctx.case_id, ctx.step_id, n, child, name, what, eng.clock.now()))
            eng._append(ctx.case_id, "agent_proposed", ctx.step_id, {"proposal": n, "name": name, "case": child, "flow": flow_id})
            eng._append(child, "proposed_by_agent", None, {"case": ctx.case_id, "step": ctx.step_id})
            return child, ""
    except _NotStarted as e:
        return None, str(e)
    except (KeyError, ValueError) as e:
        raise PermanentError(f"the flow '{flow_id}' can't be started: {e}") from e


def _config(ctx, engine) -> dict:
    """The client's settings, without what only the agent's own flow brought along."""
    start = next(e["data"] for e in engine.journal(ctx.case_id) if e["kind"] == "case_started")
    return {k: v for k, v in ctx.case["config"].items() if k not in start.get("flow_settings", ())}


def of(engine, case_id: str) -> dict | None:
    """The row of this case, if an agent proposed it."""
    return engine.store.one("SELECT * FROM agent_proposals WHERE child = ?", (case_id,))


def on_the_card(ctx, asked: dict) -> dict:
    """An approval of a proposal says who really wrote it, and shows every field as it will be used."""
    if not of(ctx.engine, ctx.case_id):
        return asked
    who = ctx.env["case"]["started_by"]
    whom = f"for {who}" if who and not str(who).startswith("timer:") and not not_a_person(who) else "no person asked for it"
    person = contact(ctx.config, who) if who else None
    if person and person.get("name"):
        whom = f"for {person['name']}"
    wrote = {**{f"AI wrote: {k}": v for k, v in ctx.trigger.items()}, "What you write": "is shown to the AI with your answer"}
    return {**asked, "message": f"Proposed by an AI, {whom}. {asked['message']}", "facts": {**wrote, **asked["facts"], **wrote}}


# ---------------------------------------------------------------------- how it ended

def outcome(engine, child: str) -> dict | None:
    """What became of it, or None while it is open. "Completed" alone says nothing: a refused case is completed too. And a no
    alone says nothing either: another approval may have said yes after it."""
    flow, state, status = engine._case_flow(child), engine.state(child), engine.case(child)["status"]
    if status == "cancelled":
        done = _outside(engine, flow, state, child)[0]
        return {"result": "partly done" if done else "cancelled", **({"steps": done} if done else {})}
    if status != "completed":
        return None
    done, missing = _outside(engine, flow, state, child)
    said = {sid: state.outputs[sid] for sid, s in flow.steps.items() if s.type == "approval.gate" and state.status.get(sid) == "done"}
    yes = {sid for sid, a in said.items() if a.get("approved") is True}
    no = next((a for sid, a in said.items() if sid not in yes and not any(sid in flow.ancestors(y) for y in yes)), None)  # and no yes came after it
    if not done and no is None:
        return {"result": "not done"}
    return {"result": "refused" if not done else "partly done" if missing or no is not None else "done", **({"steps": done} if done else {}),
            **({"not_made": missing} if missing and done else {}), **({"what_the_person_wrote": str(no["note"])[:LONGEST_NOTE]} if no and no.get("note") else {})}


def _outside(engine, flow: Flow, state, child: str) -> tuple[dict[str, Any], list[str]]:
    """(what the steps that change something gave back, those of them a person skipped)"""
    by_hand = {e["step_id"]: e["data"].get("action") for e in engine.journal(child) if e["kind"] == "step_resolved"}
    done, missing = {}, []
    for sid, step in flow.steps.items():
        st = engine.registry.get(step.type)
        if step.type != "human.task" and (st is None or st.side_effect in ("pure", "read")):
            continue
        if state.status.get(sid) == "done":
            typed = by_hand.get(sid) in ("output", "confirm_effect")
            done[sid] = {"a person says": state.outputs[sid]} if typed else state.outputs[sid]
        elif by_hand.get(sid) == "skip":
            missing.append(sid)
    return done, missing


def taken(ctx, n: int, result: str) -> None:
    """The agent's step knows how it ended, so it needs no wake-up any more."""
    with ctx.engine.store.tx():
        ctx.engine.store.run("UPDATE agent_proposals SET state = 'told', result = ? WHERE case_id = ? AND step_id = ? AND n = ?",
                             (result, ctx.case_id, ctx.step_id, n))


# ---------------------------------------------------------------------- called by the engine

def mark(engine, case_id: str) -> None:
    """This case has come to rest. If an agent proposed it and it is decided, leave a mark."""
    row = of(engine, case_id)
    if row and row["state"] == "open" and outcome(engine, case_id):
        engine.store.run("UPDATE agent_proposals SET state = 'over' WHERE child = ? AND state = 'open'", (case_id,))


def wake(engine, tell: bool = False) -> int:
    """Set the steps ready whose proposal is over. Works for all clients. A step that is still on its way to waiting is
    found the next time. What goes wrong with one of them doesn't hold up the others; with `tell` our ops contact hears it."""
    n = 0
    for r in engine.store.all("SELECT * FROM agent_proposals WHERE state = 'over' ORDER BY created_at"):
        try:
            one = engine.for_tenant(r["tenant"])
            with one.store.tx():
                n += _wake_one(one, r)
        except Exception as e:  # noqa: BLE001
            if tell:
                print(f"waking the agent in {r['case_id']}, step {r['step_id']}: {type(e).__name__}: {e}", flush=True)
                engine.for_tenant(r["tenant"])._keeps_failing(r["case_id"], r["step_id"], "going on after a proposal was decided", e)
    return n


def _wake_one(engine, r: dict) -> bool:
    store = engine.store
    store.one(store.lock_case_sql(), (r["case_id"],))
    status = store.one("SELECT status FROM tasks WHERE case_id = ? AND step_id = ?", (r["case_id"], r["step_id"]))["status"]
    if status == "waiting":
        store.run("UPDATE tasks SET status = 'ready', available_at = ? WHERE case_id = ? AND step_id = ?",
                  (engine.clock.now(), r["case_id"], r["step_id"]))
        engine._append(r["case_id"], "step_woken", r["step_id"], {"proposal": r["n"], "case": r["child"]})
        engine._refresh_case(r["case_id"])
    if status not in ("ready", "running"):
        store.run("UPDATE agent_proposals SET state = 'told' WHERE child = ? AND state = 'over'", (r["child"],))
    return status == "waiting"


def drop(engine, case_id: str, step_id: str | None, actor: str) -> None:
    """The agent's work was called off: cancel what it proposed, unless something outside has begun. Then that goes on to its end."""
    rows = engine.store.all("SELECT * FROM agent_proposals WHERE case_id = ? AND state = 'open'", (case_id,))
    for r in rows:
        if step_id not in (None, r["step_id"]):
            continue
        with engine.store.tx():
            engine.store.one(engine.store.lock_case_sql(), (r["child"],))
            status = engine.store.one("SELECT status FROM cases WHERE case_id = ?", (r["child"],))["status"]
            begun = engine.store.one("SELECT 1 AS x FROM effects WHERE case_id = ?", (r["child"],))
            if status not in ("completed", "cancelled") and not begun:
                engine.cancel(r["child"], actor, "the agent's work that proposed this was called off")


def forget(engine, case_id: str, step_id: str | None = None) -> None:
    """The step is over, so the place it had kept goes (agent_graph.py)."""
    engine.store.run("DELETE FROM agent_places WHERE case_id = ?" + (" AND step_id = ?" if step_id else ""),
                     (case_id, step_id) if step_id else (case_id,))


