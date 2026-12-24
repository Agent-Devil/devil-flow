"""Learning from corrections: a person's fix is saved for that client, used on the next similar case,
and kept as a test that a new flow version must pass before release. No model is trained.

The pieces
----------
* ``learn.recall`` (a step) looks for a saved fix before a judgement step runs. "Similar" is not a guess:
  the flow lists the facts that make two cases alike (``about``), and only an exact match on those facts,
  ignoring case and spacing, is used. Near matches come back as ``hints`` for a person or an AI to read;
  they are never applied.
* ``learn.remember`` (a step) saves what a person answered in a human task.
* ``Learning.harvest`` saves results people typed in with ``resolve ... output``. Recall runs it first, so
  the next case already knows.
* ``Learning.correct`` fixes a case that finished with a wrong answer.
* ``Learning.check_release`` replays the case behind every active fix against a new version.
  ``release`` publishes only if that passes.

Walls
-----
Every row carries its tenant and every query filters on it. There is no call that reads fixes without
naming a client. Fixes only ever stand in for judgement steps: never a payment, a write, an approval,
a person's task or a duplicate check.
"""
from __future__ import annotations

import collections
import copy
import hashlib
import re
import unicodedata
from typing import Any

from .errors import DataError, FlowInvalid
from .flow import Flow, canonical, validate
from .security import mask
from .store import SQLiteStore, dumps, loads

RECALL = "learn.recall"
REMEMBER = "learn.remember"
NOT_TEACHABLE = {"approval.gate", "human.task", "core.claim_keys", "core.fail", RECALL, REMEMBER}
MAX_BYTES = 20_000
HINT_SCORE = 0.5
RANK = {"not_run": 0, "wrong": 0, "unsure": 1, "right": 2}


class ReleaseBlocked(FlowInvalid):
    """The new version gets a past mistake wrong. ``problems`` says which; ``report`` has every test."""

    def __init__(self, report: dict):
        super().__init__([t["reason"] for t in report["tests"] if not t["ok"]])
        self.report = report
        self.args = ("release stopped by past corrections:\n- " + "\n- ".join(self.problems),)


def normalise(v: Any) -> Any:
    """Same facts, same key: ignores letter case, spacing, Unicode forms and 1 versus 1.0."""
    if isinstance(v, str):
        return " ".join(unicodedata.normalize("NFKC", v).casefold().split())
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {str(k): normalise(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [normalise(x) for x in v]
    return v


def about_key(about: dict) -> str:
    return hashlib.sha256(canonical(normalise(about)).encode()).hexdigest()


def _words(v: Any) -> set[str]:
    return set(re.findall(r"\w+", canonical(list(normalise(v).values())) if isinstance(v, dict) else str(v)))


def _empty(v: Any) -> bool:
    return v in (None, "", [], {})


def grade(expected: dict, got: Any) -> str:
    """Compare only the fields the person corrected. All of them blank means the step was unsure."""
    got = got if isinstance(got, dict) else {}
    if all(normalise(got.get(k)) == normalise(v) for k, v in expected.items()):
        return "right"
    return "unsure" if all(_empty(got.get(k)) for k in expected) else "wrong"


def teachable(flow: Flow, step_id: str, registry) -> str | None:
    """Why a saved fix may not stand in for this step, or None if it may."""
    step = flow.steps.get(step_id)
    if step is None:
        return f"there is no step '{step_id}'"
    st = registry.get(step.type)
    if step.type in NOT_TEACHABLE or st is None or st.side_effect not in ("pure", "read"):
        return f"step '{step_id}' ({step.type}) is not a judgement step, so a saved fix may not replace it"
    return None


def recall_steps(flow: Flow, skill: str | None = None) -> list:
    return [s for s in flow.steps.values() if s.type == RECALL and (skill is None or s.params.get("skill") == skill)]


class Learning:
    def __init__(self, engine):
        self.engine = engine
        self.store = engine.store

    # ------------------------------------------------------------------ reading

    @staticmethod
    def _row(r: dict) -> dict:
        return {**r, "about": loads(r["about"]), "answer": loads(r["answer"]), "was": loads(r["was"])}

    def corrections(self, tenant: str, skill: str | None = None, status: str | None = "active") -> list[dict]:
        sql, params = "SELECT * FROM corrections WHERE tenant = ?", [_tenant(tenant)]
        for col, v in (("skill", skill), ("status", status)):
            if v:
                sql += f" AND {col} = ?"
                params.append(v)
        return [self._row(r) for r in self.store.all(sql + " ORDER BY created_at, correction_id", tuple(params))]

    def recall(self, tenant: str, skill: str, about: dict) -> dict:
        """The saved fix for exactly these facts, or none plus up to 3 near matches to read."""
        key = about_key(about)
        base = {"skill": skill, "about": about, "key": key}
        row = self.store.one("SELECT * FROM corrections WHERE tenant = ? AND skill = ? AND about_key = ? "
                             "AND status = 'active' ORDER BY created_at DESC, correction_id DESC LIMIT 1",
                             (_tenant(tenant), skill, key))
        if row:
            r = self._row(row)
            return {**base, "found": True, "answer": r["answer"], "correction_id": r["correction_id"],
                    "why": r["why"], "from_case": r["case_id"], "hints": []}
        want, scored = _words(about), []
        for r in self.corrections(tenant, skill):
            have = _words(r["about"])
            score = len(want & have) / len(want | have) if want | have else 0
            if score >= HINT_SCORE:
                scored.append((-score, r["correction_id"], {"about": r["about"], "answer": r["answer"],
                                                            "why": r["why"], "likeness": round(score, 2)}))
        return {**base, "found": False, "answer": None, "correction_id": None,
                "hints": [h for _, _, h in sorted(scored, key=lambda s: s[:2])[:3]]}

    # ------------------------------------------------------------------ saving

    def _save(self, case: dict, recall_step: str, looked_up: dict, answer: Any, was: Any, why: str, actor: str,
              source: str, event_n: int | None = None) -> str:
        """Save one fix. ``event_n`` is the journal event where the person gave it, so saving twice is harmless."""
        if not isinstance(answer, dict) or not answer:
            raise ValueError("a correction needs the right answer as an object, for example {\"team\": \"billing\"}")
        if all(_empty(v) for v in answer.values()):
            raise ValueError("the right answer is blank")
        about = looked_up["about"]
        if len(dumps([about, answer, was])) > MAX_BYTES:
            raise ValueError("this correction is too large to save")
        if mask([about, answer]) != [about, answer]:
            raise ValueError("a correction may not contain passwords, tokens or account numbers")
        from .engine import new_id

        tenant, case_id = case["tenant"], case["case_id"]
        with self.store.tx():
            self.store.one(self.store.lock_case_sql(), (case_id,))  # two workers can't save the same fix twice
            if event_n is not None:
                old = self.store.one("SELECT correction_id FROM corrections WHERE tenant = ? AND case_id = ? AND event_n = ?",
                                     (tenant, case_id, event_n))
                if old:
                    return old["correction_id"]
            cid = new_id("cor")
            key = about_key(about)
            replaced = [r["correction_id"] for r in self.store.all(
                "SELECT correction_id FROM corrections WHERE tenant = ? AND skill = ? AND about_key = ? AND status = 'active'",
                (tenant, looked_up["skill"], key))]
            n = self.engine._append(case_id, "correction_saved", recall_step,
                                    {"correction_id": cid, "skill": looked_up["skill"], "answer": answer, "was": was,
                                     "why": why, "source": source, "replaces": replaced}, actor)
            for r in replaced:
                self.store.run("UPDATE corrections SET status = 'replaced', closed_at = ?, closed_by = ?, closed_reason = ? "
                               "WHERE tenant = ? AND correction_id = ?",
                               (self.engine.clock.now(), actor, f"replaced by {cid}", tenant, r))
            self.store.run(
                "INSERT INTO corrections (correction_id, tenant, skill, about_key, about, answer, was, why, actor, source, "
                "case_id, step_id, flow_id, version, event_n, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                (cid, tenant, looked_up["skill"], key, dumps(about), dumps(answer), dumps(was), why, actor, source,
                 case_id, recall_step, case["flow_id"], case["version"], event_n if event_n is not None else n,
                 self.engine.clock.now()))
        return cid

    def _case(self, tenant: str, case_id: str) -> dict:
        row = self.store.one("SELECT 1 AS x FROM cases WHERE case_id = ? AND tenant = ?", (case_id, _tenant(tenant)))
        if row is None:
            raise KeyError(f"no case {case_id} for this client")
        return self.engine.case(case_id)

    def correct(self, tenant: str, case_id: str, skill: str, answer: dict, actor: str, why: str) -> str:
        """A person says a case got the wrong answer. Does not change the finished case, only the next ones."""
        if not actor or not why:
            raise ValueError("a correction needs who made it and why")
        case = self._case(tenant, case_id)
        if case["dry_run"]:
            raise ValueError("this was a dry run; correct a real case")
        flow = self.engine._case_flow(case_id)
        outputs = self.engine.state(case_id).outputs
        for step in recall_steps(flow, skill):
            looked_up = outputs.get(step.id)
            if looked_up:
                was = looked_up.get("answer") or outputs.get(step.params["for"])
                return self._save(case, step.id, looked_up, answer, was, why, actor, "correction")
        raise ValueError(f"case {case_id} never looked up '{skill}', so there is nothing to correct")

    def remember(self, ctx, recall_step: str, person_step: str, answer: Any, was: Any, why: str | None) -> str:
        """Called by ``learn.remember``. The name of the person comes from the journal, not from the flow."""
        events = [e for e in self.engine.journal(ctx.case_id)
                  if e["step_id"] == person_step and e["kind"] == "step_succeeded" and e["actor"]]
        if not events:
            raise DataError(f"no person has answered step '{person_step}', so there is nothing to remember")
        looked_up = ctx.output(recall_step)
        if not looked_up:
            raise DataError(f"step '{recall_step}' did not run, so there is nothing to match the next case on")
        try:
            return self._save(ctx.case, recall_step, looked_up, answer, was, why or "answered by a person",
                              events[-1]["actor"], "human_task", events[-1]["n"])
        except ValueError as e:
            raise DataError(str(e))

    def harvest(self, tenant: str) -> list[str]:
        """Save results people typed in to unstick a judgement step. Safe to run again and again."""
        rows = self.store.all(
            "SELECT j.case_id, j.n, j.step_id, j.actor, j.data FROM journal j JOIN cases c ON c.case_id = j.case_id "
            "WHERE c.tenant = ? AND c.dry_run = 0 AND j.kind = 'step_resolved' AND NOT EXISTS "
            "(SELECT 1 FROM corrections k WHERE k.tenant = c.tenant AND k.case_id = j.case_id AND k.event_n = j.n) "
            "ORDER BY j.ts, j.case_id, j.n", (_tenant(tenant),))
        saved = []
        for r in rows:
            d = loads(r["data"])
            if d.get("action") != "output":
                continue
            case = self.engine.case(r["case_id"])
            flow = self.engine._case_flow(r["case_id"])
            step = next((s for s in recall_steps(flow) if s.params.get("for") == r["step_id"]), None)
            if step is None:
                continue
            events = self.engine.journal(r["case_id"])
            typed = next((e for e in events if e["n"] > r["n"] and e["step_id"] == r["step_id"]
                          and e["kind"] == "step_succeeded"), None)
            looked_up = self.engine.state(r["case_id"]).outputs.get(step.id)
            if not typed or not looked_up:
                continue
            try:
                saved.append(self._save(case, step.id, looked_up, typed["data"].get("output"), None, d.get("note") or "",
                                        r["actor"], "typed_result", r["n"]))
            except ValueError:
                continue  # blank, too large or holds a secret: the case went on, but it is not a lesson
        return saved

    def retire(self, tenant: str, correction_id: str, actor: str, reason: str) -> None:
        """Stop using a fix, for example when the rule behind it changed. The row stays for the record."""
        if not actor or not reason:
            raise ValueError("say who is retiring this correction and why")
        with self.store.tx():
            row = self.store.one("SELECT * FROM corrections WHERE tenant = ? AND correction_id = ?",
                                 (_tenant(tenant), correction_id))
            if row is None:
                raise KeyError(f"no correction {correction_id} for this client")
            if row["status"] != "active":
                raise ValueError(f"this correction is already {row['status']}")
            self.store.run("UPDATE corrections SET status = 'retired', closed_at = ?, closed_by = ?, closed_reason = ? "
                           "WHERE tenant = ? AND correction_id = ?",
                           (self.engine.clock.now(), actor, reason, tenant, correction_id))
            self.engine._append(row["case_id"], "correction_retired", row["step_id"],
                                {"correction_id": correction_id, "reason": reason}, actor)

    # ------------------------------------------------------------------ release tests

    def check_release(self, doc: dict, registry=None, trials: int = 1) -> dict:
        """Replay the case behind every active fix, for every client this version would reach: on an engine from
        for_tenant() that client alone, otherwise every client that runs the shared flow and has no own version.

        Two questions per fix:
        1. As the client will run it, with their saved fixes: is the answer right? It must be.
        2. On its own, without the saved fix: is the new version at least as good as the published one?
           "Right" beats "unsure, asks a person", which beats "wrong". It must not slip.

        Nothing outside is touched. Reads, approvals and people's answers come from the original case's
        journal; writes and payments are simulated. Only the judgement step really runs. Each replay has its
        own empty database holding one client's fixes. ``registry`` tests new step code; ``trials`` runs each
        question several times and takes the most common result, for steps that call an AI model.
        """
        new_registry = registry or self.engine.registry
        body = {k: v for k, v in doc.items() if k != "version"}
        candidate = validate({**body, "version": 1}, new_registry)
        try:
            current = self.engine.flow(candidate.flow_id)
        except KeyError:
            current = None
        tenants = [self.engine.tenant] if self.engine.tenant else [r["tenant"] for r in self.store.all(
            "SELECT DISTINCT tenant FROM cases c WHERE flow_id = ? AND dry_run = 0 AND NOT EXISTS "
            "(SELECT 1 FROM flows f WHERE f.tenant = c.tenant AND f.flow_id = c.flow_id) ORDER BY tenant", (candidate.flow_id,))]
        tests = []
        for tenant in tenants:
            own = Learning(self.engine.for_tenant(tenant))
            own.harvest(tenant)
            fixes = own.corrections(tenant)
            for c in (f for f in fixes if f["flow_id"] == candidate.flow_id):
                def run(flow, reg, memory):
                    seen = [own._replay(flow, reg, c, memory) for _ in range(max(1, trials))]
                    counts = collections.Counter(s[0] for s in seen)
                    result = min(counts, key=lambda k: (-counts[k], RANK[k]))
                    return result, next(why for r, why in seen if r == result)

                used, why = run(candidate, new_registry, fixes)
                alone, alone_why = run(candidate, new_registry, [])
                before = run(current, self.engine.registry, [])[0] if current else None
                reason = None
                what = f"{c['skill']} for {tenant} (correction {c['correction_id']}, case {c['case_id']})"
                if used != "right":
                    reason = f"{what}: {why}"
                elif before and RANK[alone] < RANK[before]:
                    reason = f"{what}: without the saved fix the published version was {before}, the new one is {alone}: {alone_why}"
                tests.append({"correction_id": c["correction_id"], "case_id": c["case_id"], "tenant": tenant, "skill": c["skill"],
                              "expected": c["answer"], "with_fixes": used, "alone": alone, "alone_before": before,
                              "ok": reason is None, "reason": reason})
        return {"flow": candidate.flow_id, "compared_with_version": current.version if current else None,
                "tests": tests, "passed": sum(t["ok"] for t in tests), "ok": all(t["ok"] for t in tests)}

    def _replay(self, flow: Flow, registry, c: dict, memory: list[dict]) -> tuple[str, str]:
        from .engine import Engine, FakeClock

        step = next(iter(recall_steps(flow, c["skill"])), None)
        if step is None:
            return "not_run", f"this version no longer looks up saved fixes for '{c['skill']}'"
        judge = step.params["for"]
        case = self.engine.case(c["case_id"])
        old_flow = self.engine._case_flow(c["case_id"])
        recorded = {s: (old_flow.steps[s].type, out) for s, out in self.engine.state(c["case_id"]).outputs.items()
                    if out is not None and s in old_flow.steps}
        box = Engine(SQLiteStore(":memory:"), _recorded_registry(registry, recorded, judge),
                     FakeClock(case["created_at"]), worker_id="release-test", seed=0)
        box.secrets = self.engine.secrets  # the judgement step may call an AI model
        for m in memory:
            box.store.run(
                "INSERT INTO corrections (correction_id, tenant, skill, about_key, about, answer, was, why, actor, source, "
                "case_id, step_id, flow_id, version, event_n, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                (m["correction_id"], m["tenant"], m["skill"], m["about_key"], dumps(m["about"]), dumps(m["answer"]),
                 dumps(m["was"]), m["why"], m["actor"], m["source"], m["case_id"], m["step_id"], m["flow_id"],
                 m["version"], m["event_n"], m["created_at"]))
        box.publish(flow.doc)
        try:
            case_id, _ = box.start_case(flow.flow_id, case["trigger"], tenant=case["tenant"], config=case["config"], dry_run=True)
        except Exception as e:  # noqa: BLE001  the new case_key cannot read the old trigger
            return "not_run", f"the old case can't start on this version: {e}"
        for _ in range(500):
            ran = box.run_once()
            st = box.state(case_id)
            hit = st.outputs.get(step.id) or {}
            if hit.get("found"):
                return _explain(c, hit["answer"], "the saved fix")
            if st.status.get(judge) == "done":
                return _explain(c, st.outputs[judge], f"step '{judge}'")
            task = next((t for t in box.tasks(case_id) if t["step_id"] == judge), None)
            if task and task["status"] in ("needs_human", "blocked", "waiting"):
                return "unsure", f"step '{judge}' stopped for a person instead of answering {dumps(c['answer'])}"
            if not ran:
                break
        problems = [e["data"].get("error") for e in box.journal(case_id) if e["kind"] == "step_failed"]
        return "not_run", f"the old case never reached step '{judge}'" + (f": {problems[-1]}" if problems else "")


def _explain(c: dict, got: Any, where: str) -> tuple[str, str]:
    result = grade(c["answer"], got)
    shown = {k: (got or {}).get(k) for k in c["answer"]}
    return result, f"{where} answers {dumps(shown)}, the person said {dumps(c['answer'])}"


def _recorded_registry(registry, recorded: dict, judge: str):
    """The same step types, but anything that reaches outside answers from the old case's journal."""
    from .steps.base import Registry

    out = Registry()
    for name in registry.names():
        real = registry.get(name)
        st = copy.copy(real)

        def known(ctx, name=name):
            typ, value = recorded.get(ctx.step_id, (None, None))
            return copy.deepcopy(value) if typ == name else None

        def run(ctx, p, real=real, known=known):
            if ctx.step_id == judge or (real.side_effect == "pure" and real.name not in ("approval.gate", "human.task")):
                return real.run(ctx, p)
            value = known(ctx)
            if value is None:
                raise DataError(f"step '{ctx.step_id}' has no recorded answer in the old case")
            return value

        def simulate(ctx, p, real=real, known=known):
            value = known(ctx)
            return value if value is not None else real.simulate(ctx, p)

        st.run, st.simulate = run, simulate
        out.add(st)
    return out


def _tenant(tenant: str) -> str:
    if not tenant or not isinstance(tenant, str):
        raise ValueError("name the client (tenant)")
    return tenant


def release(engine, doc: dict, by: str | None = None, registry=None, trials: int = 1) -> tuple[str, int]:
    """Publish a flow only if it passes every past correction. Raises ReleaseBlocked if it doesn't.
    On an engine from for_tenant() the flow is private to that client, and only its own corrections count."""
    report = Learning(engine).check_release(doc, registry, trials)
    if not report["ok"]:
        raise ReleaseBlocked(report)
    return engine.publish(doc, by=by)


__all__ = ["Learning", "ReleaseBlocked", "release", "about_key", "normalise", "grade"]
