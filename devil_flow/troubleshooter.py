"""Why did this case stop? First what we can tell for nothing, then, if somebody wants it, the Troubleshooter agent.

    python -m devil_flow why CASE          the stopped steps, others that stopped for the same reason, systems that are away
    python -m devil_flow why CASE --ask    the agent looks further and answers with a cause, proof and what to do. Costs money

It works through a Session (access.py), so it shows no more than the person who asks may see, and it only reads. The one
thing written is a note in the case: who asked, how many private details were hidden, and what it cost.

The agent is asked only if the server has DEVIL_FLOW_TROUBLESHOOTER=on and a Claude key, and the client agreed
(config ai.troubleshoot). What leaves is masked (privacy.py). Error texts go out in words. What came in with the case and
what its steps gave go out as a description only ("text, 12 letters"), because a customer may have written it.

NOT RUN AGAINST REAL CLAUDE YET: the tests use the real SDK with a stand-in for the model, which proves the plumbing only.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re

from . import agent_run
from .agent_run import Limits, Look, Run
from .agents import instructions
from .errors import AccessDenied, StepError
from .expr import expressions_in
from .privacy import Masker

IN_WORDS = {"error", "kind", "attempt", "reason", "message", "action", "note", "delay_s", "type"}  # of an event; the rest is described
STOPPED = ("needs_human", "blocked")
MOST_EVENTS = 60
SHORTEST_QUOTE = 8  # letters; a shorter one stands in almost any text

_STR = {"type": "string"}
ANSWER = {
    "type": "object", "additionalProperties": False, "required": ["found", "cause", "evidence", "what_to_do"],
    "properties": {
        "found": {"type": "boolean"},
        "cause": _STR,
        "evidence": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["look", "quote"],
            "properties": {"look": {"type": "string", "enum": ["history", "settings", "systems", "alike"]}, "quote": _STR}}},
        "what_to_do": {"type": "array", "items": _STR},
    },
}


def describe(value, depth: int = 0):
    """What a value is like, without what it says."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return 0 if value == 0 else "a number"
    if isinstance(value, str):
        return f"text, {len(value)} letters" if value.strip() else "empty text"
    if isinstance(value, dict):
        if depth >= 3:
            return f"{len(value)} fields"
        return {str(k): v if k == "status" and isinstance(v, int) and 100 <= v < 600 else describe(v, depth + 1) for k, v in list(value.items())[:30]}
    if isinstance(value, (list, tuple)):
        return {"list of": len(value), "the first": describe(value[0], depth + 1)} if value else "list of 0"
    return type(value).__name__


def _when(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


class Troubleshooter:
    def __init__(self, session, case_id: str):
        self.engine = session.engine_for("fix")
        session.need_full(case_id)
        self.session, self.case_id = session, case_id
        self.case = self.engine.case(case_id)
        self.flow = self.engine._case_flow(case_id)

    # ------------------------------------------------------------------ for nothing

    def known(self) -> dict:
        """{status, steps: [{step, error, same_reason}], away: [system]} without asking a model."""
        stopped = {t["step_id"] for t in self.engine.tasks(self.case_id) if t["status"] in STOPPED}
        errors = {e["step_id"]: e["data"].get("error") or e["kind"] for e in self.engine.journal(self.case_id)
                  if e["kind"] in ("step_failed", "approval_timed_out") and e["step_id"] in stopped}
        same = {step: g["count"] - 1 for g in self.session.stopped_steps() for case, step in g["steps"] if case == self.case_id}
        return {"status": self.case["status"], "away": [s["system"] for s in self.systems() if s["waiting_until"]],
                "steps": [{"step": s, "error": errors.get(s, "no reason on record"), "same_reason": same.get(s, 0)} for s in sorted(stopped)]}

    # ------------------------------------------------------------------ what the agent may look at

    def history(self) -> list[dict]:
        rows = self.engine.journal(self.case_id)
        kept = rows if len(rows) <= MOST_EVENTS else rows[:5] + rows[5 - MOST_EVENTS:]
        return [{"event": e["n"], "when": _when(e["ts"]), "what": e["kind"], "step": e["step_id"],
                 **{k: str(v)[:1000] if k in IN_WORDS else describe(v) for k, v in (e["data"] or {}).items()}} for e in kept]

    def settings(self, step: str) -> dict:
        if step not in self.flow.steps:
            raise ValueError(f"no step '{step}'. The steps are: {', '.join(self.flow.steps)}")
        s = self.flow.steps[step]
        st = self.engine.registry.get(s.type)
        env = self.engine._env(self.case, self.engine.state(self.case_id))
        reads = {}
        for ref in sorted({m for x in expressions_in(s.params) for m in re.findall(r"[a-z_]\w*(?:\.\w+)+", x)}):
            value = env
            for part in ref.split("."):
                value = value.get(part) if isinstance(value, dict) else None
            reads[ref] = "missing" if value is None else describe(value)
        key = s.params.get("auth_secret")
        return {"step": step, "type": s.type, "does": st.description if st else "not installed on this server",
                "changes_something_outside": bool(st and st.side_effect in ("write", "money")), "as_written": s.params, "reads": reads,
                "runs_after": [f"{e.src} when {e.when}" if e.when else e.src for e in self.flow.edges if e.dst == step],
                **({"its_key_is_stored": key in self.engine.secrets.names(self.engine.tenant)} if isinstance(key, str) and not key.startswith("=") else {})}

    def systems(self) -> list[dict]:
        now = self.engine.clock.now()
        return [{"system": b["connector"], "failures_in_a_row": b["failures"],
                 "waiting_until": _when(b["open_until"]) if b["open_until"] > now else None} for b in self.engine.breakers()]

    def alike(self) -> dict:
        """Other cases of this flow, as far as the person who asks sees them in full."""
        rows = [c for c in self.session.cases(flow_id=self.case["flow_id"]) if c["case_id"] != self.case_id]
        full = self.session._full_ones([c["case_id"] for c in rows])
        ends: dict[str, int] = {}
        for c in rows:
            if c["case_id"] in full:
                ends[c["status"]] = ends.get(c["status"], 0) + 1
        return {"other_cases_by_status": ends,
                "stopped_in_this_flow": [{"step": g["step"], "error": g["error"][:500], "cases": g["count"], "since": _when(g["since"]),
                                          "this_case_too": any(c == self.case_id for c, _ in g["steps"])}
                                         for g in self.session.stopped_steps() if g["flow"] == self.case["flow_id"]][:10]}

    def looks(self) -> list[Look]:
        return [Look("history", "What happened in this case, event by event. Values that people or outside systems gave are described, not shown.",
                     {}, lambda a: self.history()),
                Look("settings", "One step as it was set up: what it does, what it reads and whether that is there.", {"step": _STR},
                     lambda a: self.settings(a["step"])),
                Look("systems", "The outside systems this company's flows have called: failures in a row, and whether the engine waits for them.",
                     {}, lambda a: self.systems()),
                Look("alike", "Other cases of the same flow: how many ended how, and what else stopped for which reason.", {}, lambda a: self.alike())]

    # ------------------------------------------------------------------ the agent

    def why_not(self) -> str | None:
        """Why the agent may not be asked here, or None."""
        if os.environ.get("DEVIL_FLOW_TROUBLESHOOTER") != "on":
            return "the Troubleshooter is not switched on here (DEVIL_FLOW_TROUBLESHOOTER=on)"
        if ((self.case["config"] or {}).get("ai") or {}).get("troubleshoot") is not True:
            return "this client has not agreed that an AI looks at stopped cases (config ai.troubleshoot, as it was when the case started)"
        return None

    def ask(self, limits: Limits = Limits()) -> dict:
        """{found, cause, evidence: [{look, quote, proven}], what_to_do, cost_usd, turns}"""
        no = self.why_not()
        if no:
            raise AccessDenied(no)
        known = self.known()
        if not known["steps"]:
            raise ValueError("nothing has stopped in this case")
        masker = Masker.for_client(self.case["config"], self.engine.secrets.values(self.engine.tenant))
        about = {"flow": self.case["flow_id"], "what_it_does": self.flow.name, "steps_in_order": list(self.flow.steps), "stopped": known["steps"]}
        question = "Why did this work stop, and what should a person do?\n\n" + json.dumps(masker.mask(about), ensure_ascii=False)
        self._note("asked an AI model why this stopped")
        run, how = Run(masker), "no answer"
        try:
            agent_run.ask(instructions("troubleshooter"), question, self.looks(), ANSWER, run,
                          model=os.environ.get("DEVIL_TROUBLESHOOTER_MODEL") or None, limits=limits)
            how = "answered"
        except StepError as e:
            how = e.message
            raise
        finally:
            self._note("the AI model is done", result=how, masked=dict(masker.counts), turns=run.turns, cost_usd=run.cost_usd)
        evidence = [{**e, "proven": proven(e["look"], e["quote"], run.seen)} for e in run.answer["evidence"]]
        found = run.answer["found"] and any(e["proven"] for e in evidence)
        return {**run.answer, "found": found, "evidence": evidence, "cost_usd": run.cost_usd, "turns": run.turns}

    def _note(self, message: str, **data) -> None:
        with self.engine.store.tx():
            self.engine._append(self.case_id, "note", None, {"message": message, **data}, self.session.user.user_id)


def _texts(value) -> list[str]:
    """Every way the agent may have read this: as JSON, and each text on its own."""
    if isinstance(value, dict):
        return [t for v in value.values() for t in _texts(v)]
    if isinstance(value, (list, tuple)):
        return [t for v in value for t in _texts(v)]
    return [value] if isinstance(value, str) else []


def _flat(text: str) -> str:
    return " ".join(text.split())


def proven(look: str, quote: str, seen: list[tuple[str, object]]) -> bool:
    """Does the quote stand in what this look showed the agent? Only spacing may differ."""
    quote = _flat(quote)
    return len(quote) >= SHORTEST_QUOTE and any(
        quote in _flat(text) for name, shown in seen if name == look
        for text in (json.dumps(shown, ensure_ascii=False, default=str), *_texts(shown)))


def in_words(known: dict, answer: dict | None = None) -> str:
    """For the terminal."""
    out = []
    for s in known["steps"]:
        out.append(f"Stopped at {s['step']}: {s['error']}")
        if s["same_reason"]:
            out.append(f"  {s['same_reason']} more stopped for the same reason. See: python -m devil_flow stopped")
    if not known["steps"]:
        out.append(f"Nothing has stopped here. The case is {known['status']}.")
    if known["away"]:
        out.append("Not reachable right now: " + ", ".join(known["away"]))
    if answer:
        out += ["", ("Cause: " if answer["found"] else "No proven cause. Its best guess: ") + answer["cause"]]
        out += [f"  {'proof' if e['proven'] else 'NOT PROVEN'} ({e['look']}): \"{e['quote']}\"" for e in answer["evidence"]]
        out += ["What to do:"] + [f"  {i}. {w}" for i, w in enumerate(answer["what_to_do"], 1)]
        out.append("Written by an AI. Check it before you act."
                   + (f" About ${answer['cost_usd']:.3f}, {answer['turns']} turns." if answer["cost_usd"] is not None else ""))
    return "\n".join(out)
