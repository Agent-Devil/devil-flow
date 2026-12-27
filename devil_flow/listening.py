"""The Listener's part that is code: which model it may use, what it is asked, and what of its answer is kept.

The agent, its rules and its two skills are files (agents/listener). What must not depend on a model is here: a quote has
to be in the message it names, a person has to be somebody at the company, and a date is read by plain rules (jobs.py).

    GET  /listener       {jobs, ai: {available, on, left}, voice: {the same}, may_set}
    POST /listener {on}  the owner's switch

What people write leaves the app only if three things are true: the server has a Claude key and DEVIL_FLOW_LISTENER=on,
the owner of the company has switched it on, and it has not been used up for today. In all other cases, and whenever
Claude can't be reached, plain rules do a simpler version. The answer says which it was: `read_by` is "rules" or "ai".

A voice note becomes words under the same switch and the same count, through the speech service of the interview calls
(discovery/sarvam.py, needs its own key). There is no simpler version: without it, people type. We don't keep the
recording. The service keeps what it is sent for as long as its own settings say.
"""
from __future__ import annotations

import base64
import binascii
import datetime as dt
import os
import re

from .agents import instructions
from .discovery import sarvam
from .discovery.when import IST
from .errors import AccessDenied, StepError, TransientError

MOST_JOBS, MOST_POINTS = 10, 7
A_DAY = 200  # how often one company may ask the AI in a day

_STR = {"type": "string"}
_MAYBE = {"type": ["string", "null"]}


def _list(**fields) -> dict:
    item = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    return {"type": "object", "properties": {"items": {"type": "array", "items": item}}, "required": ["items"], "additionalProperties": False}


JOBS = _list(who=_MAYBE, what=_STR, when=_MAYBE, quote=_STR)
POINTS = _list(words=_STR, message={"type": "number"}, quote=_STR)


def default_model():
    if os.environ.get("DEVIL_FLOW_LISTENER") != "on" or not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    from .discovery.llm import ClaudeModel
    return ClaudeModel()


def default_ears():
    return sarvam.default_voice() if os.environ.get("DEVIL_FLOW_LISTENER") == "on" else None


class Listener:
    """The switch, and the count for the day. `everyone` is the engine for all clients: a client's own role only reads this."""

    def __init__(self, everyone, user):
        self.store, self.clock, self.user = everyone.store, everyone.clock, user

    def _today(self) -> str:
        return dt.datetime.fromtimestamp(self.clock.now(), IST).date().isoformat()

    def show(self, available: bool) -> dict:
        row = self.store.one("SELECT is_on, day, used FROM listener WHERE tenant = ?", (self.user.tenant,)) or {"is_on": 0, "day": "", "used": 0}
        used = row["used"] if row["day"] == self._today() else 0
        return {"available": available, "on": bool(row["is_on"]), "left": max(0, A_DAY - used)}

    def switch(self, on) -> None:
        if self.user.role != "owner":
            raise AccessDenied("only the owner can change this")
        if not isinstance(on, bool):
            raise ValueError("say whether it is on")
        self.store.run("INSERT INTO listener (tenant, is_on, set_by, set_at) VALUES (?, ?, ?, ?) ON CONFLICT (tenant) DO UPDATE "
                       "SET is_on = excluded.is_on, set_by = excluded.set_by, set_at = excluded.set_at", (self.user.tenant, int(on), self.user.user_id, self.clock.now()))

    def model(self, model=None) -> "Allowed | None":
        model = model or default_model()
        return Allowed(self, model) if model and self.show(True)["on"] else None

    def hear(self, sound, ears=None) -> str:
        """The words of a voice note: base64 of up to half a minute, recorded like on the interview call's page."""
        ears = ears or default_ears()
        if ears is None or not self.show(True)["on"]:
            raise ValueError("voice notes are not switched on here, so please type")
        try:
            clip = base64.b64decode(sound if isinstance(sound, str) else "", validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("not a sound recording") from None
        sarvam.clip_seconds(clip)
        if not self.count():
            raise ValueError("no more voice notes for today, so please type")
        try:
            words = ears.hear(clip, "en-IN")  # it then finds out the language by itself
        except sarvam.VoiceError as e:
            print(f"a voice note: {e}", flush=True)
            words = ""
        if not words.strip():
            raise ValueError("I could not hear that. Please say it again or type")
        return words

    def count(self) -> bool:
        """One more for today, unless it is switched off or used up. One statement, so two phones can't both take the last."""
        day = self._today()
        return self.store.run("UPDATE listener SET used = CASE WHEN day = ? THEN used + 1 ELSE 1 END, day = ? "
                              "WHERE tenant = ? AND is_on = 1 AND (day <> ? OR used < ?)", (day, day, self.user.tenant, day, A_DAY)) > 0


class Allowed:
    """A model that counts each question before it is asked."""

    def __init__(self, listener: Listener, model):
        self.listener, self.inner = listener, model

    def hiding(self, names, key=None) -> "Allowed":
        return Allowed(self.listener, self.inner.hiding(names, key))

    def ask(self, task, system, payload, schema) -> dict:
        if not self.listener.count():
            raise TransientError("no more questions for today")
        return self.inner.ask(task, system, payload, schema)


def _flat(text: str) -> str:
    return " ".join(text.split())


def said(quote: str, words: str) -> bool:
    """Is the quote really in the words? Only spacing may differ."""
    return bool(quote.strip()) and _flat(quote) in _flat(words)


def _ask(model, task: str, schema: dict, names: list[str], **payload) -> list[dict] | None:
    """The agent's items, or None when it could not answer."""
    if model is None:
        return None
    try:
        return model.hiding(names).ask(task, instructions("listener"), {"task": task, **payload}, schema)["items"]
    except StepError as e:
        print(f"the Listener could not answer ({task}): {type(e).__name__}", flush=True)  # never the words themselves
        return None


def jobs(model, words: str, people: list[str], writer: str) -> list[dict] | None:
    items = _ask(model, "jobs", JOBS, people, people=people, writer=writer, message=words)
    if items is None:
        return None
    return [{**i, "when": i["when"] if i["when"] and said(i["when"], words) else None}
            for i in items if i["what"].strip() and said(i["quote"], words)][:MOST_JOBS]


def points(model, messages: list[dict], people: list[str], reader: str) -> list[dict] | None:
    """`messages`: [{n, by, words}]. None when nothing of the answer holds, so that the rules take over."""
    items = _ask(model, "points", POINTS, people, people=people, reader=reader, messages=messages)
    if items is None:
        return None
    words = {m["n"]: m["words"] for m in messages}
    kept = [i for i in items if i["words"].strip() and i["message"] in words and said(i["quote"], words[i["message"]])]
    return None if items and not kept else kept[:MOST_POINTS]


# ------------------------------------------------------------------ finding people in what somebody wrote

_LETTER = r"\w\u0300-\u036f\u0900-\u0dff"  # with the vowel signs of Indian scripts, which \w leaves out


def called(people: list[dict]) -> dict[str, set[str]]:
    """Every way to call each person, in small letters: {"ravi": {"ravi"}}. A name two people share has both."""
    out: dict[str, set[str]] = {}
    for p in people:
        full = _flat(p.get("name") or "").casefold()
        for way in {p["user_id"].casefold(), p["user_id"].replace("_", " ").casefold(), full, full.split(" ")[0]}:
            if len(way) >= 2:
                out.setdefault(way, set()).add(p["user_id"])
    return out


def names_in(words: str, ways: dict[str, set[str]]) -> list[tuple[int, int, set[str]]]:
    """Where people are named: (from, to, who it can be), in order. The longest name wins."""
    if not ways:
        return []
    either = "|".join(re.escape(w) for w in sorted(ways, key=len, reverse=True))
    return [(m.start(), m.end(), ways[m[0].casefold()]) for m in re.finditer(rf"(?<![{_LETTER}.])(?<![{_LETTER}.]@)(?:{either})(?![{_LETTER}])", words, re.I)
            if m[0].casefold() in ways]
