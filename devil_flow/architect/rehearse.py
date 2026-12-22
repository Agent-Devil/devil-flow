"""Practice run: play a draft on its example trigger in a throwaway database, reaching no real system.

Reads answer with the sample on the company's record; writes, messages and payments only note what they would
do. Every draft is played with all approvals given, then with all refused; when refused, nothing that needs
approval may happen.
"""
from __future__ import annotations

import copy

from ..engine import Engine, FakeClock
from ..flow import parse_flow
from ..security import sign
from ..steps import Registry, StepType
from ..store import SQLiteStore
from .checks import Report
from .company import Company

MAX_ROUNDS = 50


class _Rehearsed(StepType):
    """Stands in for a step type that reaches outside; keeps its rules but never its effects."""

    def __init__(self, real: StepType, report: Report, company: Company, would_do: list):
        for a in ("name", "version", "side_effect", "connector", "params", "open_params", "description"):
            setattr(self, a, getattr(real, a))
        self.real, self.report, self.company, self.would_do = real, report, company, would_do

    def check(self, step, flow):
        return self.real.check(step, flow)

    def run(self, ctx, p):
        act = self.company.actions.get(self.report.actions.get(ctx.step_id, ""))
        if self.side_effect != "read":
            shown = p.get("json") if self.connector == "http" else p
            self.would_do.append({"step": ctx.step_id, "does": (act or {}).get("does") or self.description,
                                  "system": (act or {}).get("system"), "with": shown})
        if act and act.get("returns") is not None:
            sample = copy.deepcopy(act["returns"])
            return {"status": 200, "json": sample, "text": None} if self.connector == "http" else sample
        return self.real.simulate(ctx, p) if self.side_effect != "read" else {"simulated": True}

    simulate = run


def _play(doc, company: Company, trigger, person_enters, report: Report, decision: str) -> dict:
    would_do: list[dict] = []
    reg = Registry()
    for name in company.registry.names():
        st = company.registry.get(name)
        reg.add(st if st.side_effect == "pure" else _Rehearsed(st, report, company, would_do))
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
                           note="practice run")
                moved = True
        for t in eng.tasks(case_id):
            if t["status"] == "waiting" and types[t["step_id"]] == "human.task":
                eng.complete_human(case_id, t["step_id"], person_enters.get(t["step_id"]) or {}, actor="practice")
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
    return {"status": status, "would_do": would_do, "ran": done, "problems": problems}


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
    leaked = sorted({w["step"] for w in no["would_do"]} & report.gated)
    if leaked:
        problems.append(f"practice run: {', '.join(leaked)} still ran after every approval was refused")
    return {"approved": yes["would_do"], "refused": no["would_do"], "problems": problems,
            "never_ran": sorted(set(doc["steps"]) - yes["ran"] - no["ran"])}
