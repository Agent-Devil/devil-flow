"""Why did this case stop? First what we can tell for nothing, then, if somebody wants it, the Troubleshooter agent.

    python -m devil_flow why CASE          the stopped steps, others that stopped for the same reason, systems that are away
    python -m devil_flow why CASE --ask    the agent looks further and answers with a cause, proof and what to do. Costs money

It works through a Session (access.py), so it shows no more than the person who asks may see, and it only reads. The one
thing written is a note in the case: who asked, how many private details were hidden, and what it cost.

The agent is asked only if the server has DEVIL_FLOW_TROUBLESHOOTER=on and a Claude key, and the client agreed
(config ai.troubleshoot). What leaves is masked (privacy.py). The client has to know what it agrees to: error texts go out in
words, and they can repeat what an outside system answered; so do the step settings as written in the flow. What came in with
the case, what its steps gave and what people typed go out as a description only ("text, 12 letters").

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

# What goes out in words, by the kind of event: only what our own code writes. A new kind of event is described until it is added here.
IN_WORDS = {"step_failed": {"error", "kind", "attempt"}, "step_retry_scheduled": {"error", "kind", "attempt", "delay_s"},
            "step_started": {"type", "attempt"}, "step_scheduled": {"type"}, "step_resolved": {"action"}, "case_status": {"status"},
            "effect_abandoned": {"error"}, "clock_failed": {"error"}, "note": {"message"}}
STOPPED = ("needs_human", "blocked")
MOST_EVENTS = 60
FEWEST_WORDS = 3  # of a quote, unless it is the whole text; fewer stand in almost any text
NO_PROOF = {"when", "what", "step", "type", "does", "kind", "action", "status", "this_step", "since", "attempt", "delay_s", "event"}  # names, times and counts
_ONLY_LIKE = re.compile(r"text, \d+ letters|a number|\d+ fields")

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
        out: dict = {}
        for k, v in list(value.items())[:30]:
            out[_field(k, out)] = v if k == "status" and isinstance(v, int) and 100 <= v < 600 else describe(v, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return {"list of": len(value), "the first": describe(value[0], depth + 1)} if value else "list of 0"
    return type(value).__name__


def _field(key, others) -> str:
    """The key if it looks like a field's name. Some answers have people or addresses as keys."""
    if re.fullmatch(r"[a-z_][a-z0-9_]{0,40}", str(key)):
        return str(key)
    return f"a key {1 + sum(o.startswith('a key ') for o in others)}"


def _whole_words(error: str) -> str:
    """What an outside system said is saved up to its 200th letter. Half a number at that end is not recognised as private."""
    return re.sub(r'(it says ")(.{200})"', lambda m: m[1] + re.sub(r"[\d\s()+-]+$", "", re.sub(r"\S+$", "", m[2])) + '…"', error, flags=re.S)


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
        errors = {e["step_id"]: _whole_words(e["data"].get("error") or e["kind"]) for e in self.engine.journal(self.case_id)
                  if e["kind"] in ("step_failed", "approval_timed_out") and e["step_id"] in stopped}
        same = {step: g["count"] - 1 for g in self.session.stopped_steps() for case, step in g["steps"] if case == self.case_id}
        return {"status": self.case["status"], "away": self._away(),
                "steps": [{"step": s, "error": errors.get(s, "no reason on record"), "same_reason": same.get(s, 0)} for s in sorted(stopped)]}

    # ------------------------------------------------------------------ what the agent may look at

    def history(self) -> list[dict]:
        rows = self.engine.journal(self.case_id)
        kept = rows if len(rows) <= MOST_EVENTS else rows[:5] + rows[5 - MOST_EVENTS:]
        return [{**self._told(e["kind"], e["data"] or {}),
                 "event": e["n"], "when": _when(e["ts"]), "what": e["kind"], "step": e["step_id"]} for e in kept]

    @staticmethod
    def _told(kind: str, data: dict) -> dict:
        words = IN_WORDS.get(kind, ())
        return {**describe({k: v for k, v in data.items() if k not in words}), **{k: _whole_words(str(v)) for k, v in data.items() if k in words}}

    def settings(self, step: str) -> dict:
        if step not in self.flow.steps:
            raise ValueError(f"no step '{step}'. The steps are: {', '.join(self.flow.steps)}")
        s = self.flow.steps[step]
        st = self.engine.registry.get(s.type)
        env = self.engine._env(self.case, self.engine.state(self.case_id))
        reads = []
        for ref in sorted({m for x in expressions_in(s.params) for m in re.findall(r"[a-z_]\w*(?:\.\w+)+", x)}):
            value = env
            for part in ref.split("."):
                value = value.get(part) if isinstance(value, dict) else None
            like = describe(value)
            reads.append(f"{ref} is " + ("missing" if value is None else like if isinstance(like, str) else json.dumps(like, ensure_ascii=False)))
        key = s.params.get("auth_secret")
        stored = isinstance(key, str) and not key.startswith("=") and key in self.engine.secrets.names(self.engine.tenant)
        return {"this_step": step, "type": s.type, "does": st.description if st else "not installed on this server",
                "changes_something_outside": bool(st and st.side_effect in ("write", "money")), "as_written": s.params, "reads": reads,
                "runs_after": [f"{e.src} when {e.when}" if e.when else e.src for e in self.flow.edges if e.dst == step],
                **({"its_key": f"the key called {key} is {'' if stored else 'not '}stored"} if isinstance(key, str) and not key.startswith("=") else {})}

    def _away(self) -> list[str]:
        now = self.engine.clock.now()
        return [b["connector"] for b in self.engine.breakers() if b["open_until"] > now]

    def systems(self) -> list[str]:
        away = self._away()
        return [f"{b['connector']}: {b['failures']} failures in a row, " + (f"the engine waits until {_when(b['open_until'])}" if b["connector"] in away
                else "the engine is not waiting for it") for b in self.engine.breakers()]

    def alike(self) -> dict:
        """Other cases of this flow, as far as the person who asks sees them in full."""
        rows = [c for c in self.session.cases(flow_id=self.case["flow_id"]) if c["case_id"] != self.case_id]
        full = self.session._full_ones([c["case_id"] for c in rows])
        ends: dict[str, int] = {}
        for c in rows:
            if c["case_id"] in full:
                ends[c["status"]] = ends.get(c["status"], 0) + 1
        return {"other_cases": [f"{n} other cases of this flow are {status}" for status, n in sorted(ends.items())],
                "stopped_in_this_flow": [{"step": g["step"], "error": _whole_words(g["error"]), "cases": g["count"], "since": _when(g["since"]),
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
        run, how = Run(masker, on_round=lambda line: self._note("the AI model's round", **line)), "no answer"
        try:
            agent_run.ask(instructions("troubleshooter"), question, self.looks(), ANSWER, run,
                          model=os.environ.get("DEVIL_TROUBLESHOOTER_MODEL") or None, limits=limits)
            how = "answered"
        except StepError as e:
            how = e.message
            raise
        finally:
            self._note("the AI model is done", result=how, masked=dict(masker.counts), turns=run.turns or ("not known" if run.asked else 0),
                       cost_usd=("not known" if run.asked else 0) if run.cost_usd is None else
                       run.cost_usd if run.cost_whole else f"at least {run.cost_usd:.6f}")
        evidence = [{**e, "proven": proven(e["look"], e["quote"], run.seen)} for e in run.answer["evidence"]]
        found = run.answer["found"] and any(e["proven"] for e in evidence)
        return {**run.answer, "found": found, "evidence": evidence, "cost_usd": run.cost_usd, "turns": run.turns}

    def _note(self, message: str, **data) -> None:
        with self.engine.store.tx():
            self.engine._append(self.case_id, "note", None, {"message": message, **data}, self.session.user.user_id)


def _texts(value) -> list[str]:
    """The texts that can prove something: not names, times, and descriptions like "a number"."""
    if isinstance(value, dict):
        return [t for k, v in value.items() if k not in NO_PROOF for t in _texts(v)]
    if isinstance(value, (list, tuple)):
        return [t for v in value for t in _texts(v)]
    return [_flat(value)] if isinstance(value, str) and not _ONLY_LIKE.fullmatch(value) else []


def _flat(text: str) -> str:
    return " ".join(text.split())


def proven(look: str, quote: str, seen: list[tuple[str, object]]) -> bool:
    """Does the quote stand inside one text that this look showed the agent? Only spacing may differ."""
    quote = _flat(quote)
    enough = len(re.findall(r"\w+", quote)) >= FEWEST_WORDS
    whole = re.search(r"[^\W\d_]{4}", quote)  # a whole text may be shorter, if there is a real word in it
    return any(whole and quote == text or enough and quote in text for name, shown in seen if name == look for text in _texts(shown))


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
