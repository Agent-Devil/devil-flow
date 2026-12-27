"""Practice run: play a draft on its example trigger in a throwaway database, reaching no real system.

Reads answer with the sample on the company's record; writes, messages and payments only note what they would
do. Every draft is played with all approvals given, then with all refused; when refused, nothing that needs
approval may happen and somebody must hear about it. Then each lookup is played finding nothing: a system that has no
such record often answers "fine" with an empty answer, and without this the flow would go on with gaps in its words.
"""
from __future__ import annotations

import copy

from .. import expr
from ..engine import Engine, FakeClock
from ..flow import Flow, parse_flow
from ..security import sign
from ..steps import Registry, StepType
from ..store import SQLiteStore
from .checks import Report
from .company import Company

MAX_ROUNDS = 50
TELLS = ("notify.message", "human.task")


class _Rehearsed(StepType):
    """Stands in for a step type that reaches outside; keeps its rules but never its effects."""

    def __init__(self, real: StepType, report: Report, company: Company, would_do: list, finds_nothing: str | None):
        for a in ("name", "version", "side_effect", "connector", "params", "open_params", "description"):
            setattr(self, a, getattr(real, a))
        self.real, self.report, self.company, self.would_do = real, report, company, would_do
        self.finds_nothing = finds_nothing

    def check(self, step, flow):
        return self.real.check(step, flow)

    def run(self, ctx, p):
        act = self.company.actions.get(self.report.actions.get(ctx.step_id, ""))
        if self.side_effect != "read":
            shown = p.get("json") if self.connector == "http" else p
            self.would_do.append({"step": ctx.step_id, "does": (act or {}).get("does") or self.description,
                                  "system": (act or {}).get("system"), "with": shown})
        if act and act.get("returns") is not None:
            sample = {} if ctx.step_id == self.finds_nothing else copy.deepcopy(act["returns"])
            return {"status": 200, "json": sample, "text": None} if self.connector == "http" else sample
        return self.real.simulate(ctx, p) if self.side_effect != "read" else {"simulated": True}

    simulate = run


def _play(doc, company: Company, trigger, person_enters, report: Report, decision: str,
          finds_nothing: str | None = None) -> dict:
    would_do: list[dict] = []
    reg = Registry()
    for name in company.registry.names():
        st = company.registry.get(name)
        reg.add(st if st.side_effect == "pure" else _Rehearsed(st, report, company, would_do, finds_nothing))
    config = copy.deepcopy(company.config)
    for name, act in company.actions.items():
        if act.get("url"):
            *parents, leaf = act["url"].split(".")
            node = config
            for part in parents:
                node = node.setdefault(part, {})
            node[leaf] = f"https://practice.invalid/{name}"
    config["people"] = {pid: {"address": pid, "channel": "console"} for pid in company.people}

    eng = Engine(SQLiteStore(":memory:"), reg, FakeClock(), worker_id="practice", seed=0)
    fid, _ = eng.publish(doc, by="practice")
    case_id, _ = eng.start_case(fid, trigger, tenant="practice", config=config, dry_run=True)
    types = {sid: s.type for sid, s in parse_flow(doc).steps.items()}
    problems = []
    for _ in range(MAX_ROUNDS):
        eng.run_until_idle()
        moved = False
        for a in eng.approvals(case_id, "pending"):
            current = eng.store.one("SELECT status FROM approvals WHERE approval_id = ?", (a["approval_id"],))
            if current["status"] == "pending":  # an earlier answer in this round may have settled it
                eng.decide(a["approval_id"], a["approver"], decision, sign(a["approval_id"], decision),
                           note="practice run", lock="practice run")
                moved = True
        for t in eng.tasks(case_id):
            if t["status"] == "waiting" and types[t["step_id"]] == "human.task":
                eng.complete_human(case_id, t["step_id"], person_enters.get(t["step_id"]) or {}, actor="practice", practice=True)
                moved = True
        if not moved:
            break
    status = eng.case(case_id)["status"]
    for e in eng.journal(case_id):
        if e["kind"] == "step_failed":
            problems.append(f"practice run ({decision}): step '{e['step_id']}' failed: {e['data'].get('error')}")
    if status != "completed" and not problems:
        problems.append(f"practice run ({decision}): the case ended as '{status}' instead of completed")
    done = {t["step_id"] for t in eng.tasks(case_id) if t["status"] == "done"}
    env = eng._env(eng.case(case_id), eng.state(case_id))
    return {"status": status, "would_do": would_do, "ran": done, "problems": problems, "env": env}


def _silent_refusals(flow: Flow, refused: dict) -> list[str]:
    """Approvals after which, when refused, no person is told anything."""
    out = []
    for sid, step in flow.steps.items():
        if step.type != "approval.gate" or sid not in refused["ran"]:
            continue
        after, todo = set(), [sid]
        while todo:
            here = todo.pop()
            new = {e.dst for e in flow.edges if e.src == here} & refused["ran"] - after
            after |= new
            todo.extend(new)
        if not any(flow.steps[a].type in TELLS for a in after):
            out.append(f"practice run: when '{sid}' is refused nobody is told; add a message or a task on an edge with "
                       f"when '=not {sid}.approved'")
    return out


def _blank(src: str, env: dict) -> bool:
    try:
        v = expr.evaluate(src, env)
    except expr.ExprError:
        return False  # the step itself would have failed loudly, and a person is called
    return v is None or (isinstance(v, str) and not v.strip())


def _gaps(flow: Flow, lookup: str, system: str, normal: dict, empty: dict) -> list[str]:
    """Steps that still reach a person or a system with words missing when this lookup finds nothing."""
    out = []
    for sid, step in flow.steps.items():
        if sid not in empty["ran"] or step.type in ("core.set", "core.claim_keys"):
            continue
        gaps = [src for src in expr.expressions_in(step.params)
                if _blank(src, empty["env"]) and not _blank(src, normal["env"])]
        if gaps:
            out.append(f"'{sid}' (blank: {', '.join(dict.fromkeys(gaps))})")
    if not out:
        return []
    return [f"practice run: when {system} finds nothing for '{lookup}', these steps still run with gaps: "
            f"{'; '.join(out)}. Send that case down its own edge to a person, or give the value words of its own with "
            "coalesce(value, 'not found')"]


def rehearse(doc: dict, company: Company, trigger: dict, person_enters: dict, report: Report) -> dict:
    """-> {approved: [...what would happen], refused: [...], never_ran: [...], problems: [...]}"""
    sign("practice")  # approvals are signed: a missing master key is a setup error, not a fault in the draft
    try:
        yes = _play(doc, company, trigger, person_enters, report, "approve")
        no = _play(doc, company, trigger, person_enters, report, "reject")
    except (ValueError, KeyError, TypeError) as e:  # e.g. a case key that comes out empty
        return {"approved": [], "refused": [], "never_ran": [],
                "problems": [f"practice run could not start or finish: {type(e).__name__}: {e}"]}
    problems = yes["problems"] + [p for p in no["problems"] if p not in yes["problems"]]
    flow = parse_flow(doc)
    if not problems:
        problems += _silent_refusals(flow, no)
        for sid, name in sorted(report.actions.items()):
            act = company.actions[name]
            if company.registry.get(flow.steps[sid].type).side_effect == "read" and act.get("returns"):
                empty = _play(doc, company, trigger, person_enters, report, "approve", finds_nothing=sid)
                problems += _gaps(flow, sid, act["system"], yes, empty)  # a loud failure here is fine: a person is called
    leaked = sorted({w["step"] for w in no["would_do"]} & report.gated)
    if leaked:
        problems.append(f"practice run: {', '.join(leaked)} still ran after every approval was refused")
    return {"approved": yes["would_do"], "refused": no["would_do"], "problems": problems,
            "never_ran": sorted(set(doc["steps"]) - yes["ran"] - no["ran"])}
