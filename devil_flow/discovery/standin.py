"""A stand-in for the AI, so everything around it can be tested without a Claude key.

It isn't intelligent, and passing with it says nothing about how well Claude will do:

* as the Interviewer it asks the sample company's questions in order;
* as the record writer it copies the prepared facts for the answers that were really given in the chat;
* as the Mapper and Diagnoser it uses simple word overlap and keyword rules.
"""
from __future__ import annotations

import copy
import re

from .guard import remove_secrets
from .llm import Model
from .mapper import mentions, overlap
from .prompts import END
from .sample import NOT_SOFTWARE, PEOPLE, tool_talk
from .schema import tool

_PHYSICAL = re.compile(r"\b(fit|pack|count the racks|walk|install)\w*", re.I)
_JUDGEMENT = re.compile(r"\b(complaint|angry|hire|negotiate)\w*", re.I)


class StandIn:
    name = "stand-in (no AI)"

    def __init__(self, people: list[dict] = PEOPLE):
        self.people = people
        self.calls: list[tuple[str, object]] = []  # everything "sent to the AI", so tests can look for leaks

    def hiding(self, names, key=None):
        return self  # nothing leaves this machine, and the scripts are looked up by name

    # ---------------------------------------------------------------- the Interviewer

    def chat(self, system: str, messages: list[dict], note: str | None = None) -> str:
        self.calls.append(("chat", {"system": system, "messages": messages, "note": note}))
        answers = sum(m["role"] == "user" for m in messages) - 1  # the first is not the person's
        script = next(p["script"] for p in self.people if f"Person: {p['name']}," in system)
        over = note is not None and END in note
        if answers <= 0 or answers >= len(script) + 1 or over:
            return f"Thank you, that helps a lot. The map is reviewed before anything changes. {END}"
        return script[answers - 1]["ask"] if answers <= len(script) else END

    # ---------------------------------------------------------------- everything with a fixed shape

    def ask(self, task: str, system: str, payload: dict, schema: dict) -> dict:
        self.calls.append((task, payload))
        return getattr(self, "_" + task)(payload)

    def _record(self, payload: dict) -> dict:
        role = payload["person"]["role"]
        person = next(p for p in self.people if p["role"] == role)
        script = person["script"] + tool_talk(person["id"])
        heard = [m["text"] for m in payload["chat"] if m["from"] == "person"]
        out: dict = {"status": "complete", "language": "English", "operations": [], "tech": [], "people_to_interview": [], "gaps": [],
                     "skipped_topics": [], "flags_for_coo": [], "key_quotes": []}
        for turn in script:
            if remove_secrets(turn["say"]) not in heard:
                continue  # not said, so not recorded
            facts = copy.deepcopy(turn["facts"])
            ops = out["operations"]
            if "operation" in facts:
                ops.append({**facts["operation"], "pain_points": [], "steps": []})
            if "step" in facts:
                ops[-1]["steps"].append(facts["step"])
            named = [tool(n) for n in facts.get("step", {}).get("tools", []) if n not in NOT_SOFTWARE]
            for t in named + facts.get("tech", []):
                old = next((x for x in out["tech"] if x["name"] == t["name"]), None)
                if old is None:
                    out["tech"].append(t)
                elif t not in named:
                    old.update({k: v for k, v in t.items() if v not in ("", [], {"amount": None, "per": None})})
            if "pains" in facts:
                ops[-1]["pain_points"] += facts["pains"]
            if "confirm" in facts:
                for s in ops[-1]["steps"]:
                    s["confidence"] = "confirmed"
            out["flags_for_coo"] += facts.get("flags", [])
            out["gaps"] += facts.get("gaps", [])
            out["key_quotes"] += facts.get("quotes", [])
        return out

    def _tech_heard(self, payload: dict) -> dict:
        heard = " ".join(m["text"] for m in payload["chat"] if m["from"] == "person")
        names = {n for p in self.people for t in p["script"] for n in t["facts"].get("step", {}).get("tools", [])}
        return {"named": sorted(n for n in names - NOT_SOFTWARE if n in heard), "answered": []}

    def _same_work(self, payload: dict) -> dict:
        out = []
        for p in payload["pairs"]:
            a, b = p["a"], p["b"]
            name = overlap(a["name"], b["name"])
            ends = min(overlap(a["trigger"], b["trigger"]), overlap(a["end_point"], b["end_point"]))
            if a["department"] != b["department"]:
                verdict = "different"
            elif name >= 0.5 and ends >= 0.5:
                verdict = "same"
            elif name >= 0.5 or ends >= 0.6:
                verdict = "unsure"
            else:
                verdict = "different"
            out.append({"pair_id": p["pair_id"], "verdict": verdict, "reason": f"name overlap {name:.2f}, start and end {ends:.2f}"})
        return {"answers": out}

    def _same_steps(self, payload: dict) -> dict:
        # a step that hands work over is never the step that receives it
        a_to_b = lambda a, b: bool(a["handoff_to"]) and mentions(a["handoff_to"], b["actor"])  # noqa: E731
        scored = sorted(((overlap(a["action"], b["action"]), i, j) for i, a in enumerate(payload["a"])
                         for j, b in enumerate(payload["b"]) if not a_to_b(a, b) and not a_to_b(b, a)), key=lambda x: (-x[0], x[1], x[2]))
        pairs: list[dict] = []
        for s, i, j in scored:
            if s >= 0.5 and all(p["a"] != i and p["b"] != j for p in pairs):
                pairs.append({"a": i, "b": j})
        return {"pairs": pairs, "contradictions": []}

    def _fit_and_risk(self, payload: dict) -> dict:
        out = []
        for o in payload["operations"]:
            hand = [s for s in o["steps"] if s["is_manual"] is not False]
            hard = [s for s in hand if s["is_field_work"] or _PHYSICAL.search(s["action"]) or _JUDGEMENT.search(s["action"])]
            fit = "good" if not hard else "poor" if len(hard) == len(hand) else "partly"
            out.append({
                "id": o["id"], "fit": fit,
                "fit_reason": f"Needs hands or judgement: {hard[0]['action']}" if hard else "Every step works on data that is already digital",
                "risk": "low", "risk_reason": "Stays inside the company and is easy to undo",
                "keep_a_person_for": [s["action"] for s in hand if re.search(r"approve|complaint", s["action"], re.I)]})
        return {"answers": out}


class ScriptedStaff:
    """Plays one made-up person: gives their prepared answers in order, whatever is asked."""

    def __init__(self, person: dict):
        self.lines = ["Yes, happy to."] + [t["say"] for t in person["script"] + tool_talk(person["id"])]

    def answer(self, question: str) -> str:
        return self.lines.pop(0) if self.lines else "That's all from me, thank you."


class RolePlayStaff:
    """Plays one made-up person with a real AI, so a real Interviewer can ask anything. Needs a Claude key; not run yet."""

    def __init__(self, model: Model, person: dict):
        self.model = model
        facts = "\n".join(f"- {t['say']}" for t in person["script"] + tool_talk(person["id"]))
        self.system = (
            f"You play {person['name']}, {person['role']} at a small lamp company, in a test interview. Answer like a busy "
            "person at work: one to three short sentences, only what was asked. Everything you know is below. If asked "
            "something it does not cover, say you don't know. Never make up a number. If a line below is only 'stop', "
            f"say you must go and end the talk once you have covered the lines before it.\n\n{facts}")
        self.messages: list[dict] = []

    def answer(self, question: str) -> str:
        self.messages.append({"role": "user", "content": question})
        said = self.model.chat(self.system, self.messages)
        self.messages.append({"role": "assistant", "content": said})
        return said
