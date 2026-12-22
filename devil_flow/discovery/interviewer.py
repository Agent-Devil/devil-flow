"""Agent 1, the Interviewer: one conversation with one person, then one record in a fixed shape.

The AI chooses the questions. Code does the rest: sends the opening promise word for word, strips secrets before
anything is stored or sent, refuses unsafe questions, ends on time, and removes numbers and quotes that the person
never said from the record.
"""
from __future__ import annotations

import re
from typing import Any

from . import prompts
from .guard import clean, numbers_said, remove_secrets
from .llm import Model
from .schema import RECORD

STOP_WORDS = {"stop", "quit", "end", "/stop"}
SAFE_QUESTION = "Could you tell me a bit more about how that step works, without sharing any passwords or codes?"
_ASKS_FOR_SECRET = re.compile(
    r"\b(share|send|tell|give|type|what(?:'s| is))\b[^.?!]{0,40}\b(password|otp|pin|cvv|aadhaar|pan number|card number|account number)\b",
    re.I)
_NEGATED = re.compile(r"\b(don't|do not|never|please avoid|without|no need to)\b", re.I)


class InterviewClosed(Exception):
    """The interview has ended; no more messages are taken."""


def message_problems(text: str) -> list[str]:
    """What is wrong with a message the Interviewer wants to send."""
    out = []
    if not text.strip():
        out.append("it is empty")
    if text.count("?") > 1:
        out.append("it asks more than one question; ask one")
    if any(_ASKS_FOR_SECRET.search(s) and not _NEGATED.search(s) for s in re.split(r"(?<=[.?!])\s", text)):
        out.append("it asks for a password, code or ID number, which is never allowed")
    if "{" in text or "<" in text or re.search(r"^#", text, re.M):
        out.append("it holds JSON, tags or headings; write a plain message")
    return out


class Interview:
    """``setup`` holds the company, the person and the interview's limits. State is plain data, so an interview
    can pause for days between messages: ``Interview.load(model, interview.state)``."""

    def __init__(self, model: Model, setup: dict, state: dict | None = None):
        self.model = model
        self.setup = setup
        self.state = state or {"status": "not_started", "messages": [], "ended_by": None, "warnings": []}

    @classmethod
    def load(cls, model: Model, setup: dict, state: dict) -> "Interview":
        return cls(model, setup, state)

    @property
    def messages(self) -> list[dict]:
        return self.state["messages"]

    @property
    def open(self) -> bool:
        return self.state["status"] == "open"

    def _system(self) -> str:
        c, p = self.setup["company"], self.setup["person"]
        # replace, not str.format: the filled-in text may itself contain braces
        values = {
            "company": c["name"], "industry": c["industry"], "employee_count": c["employee_count"], "city": c["city"],
            "nominated_by": c["nominated_by"], "name": p["name"], "role": p["role"], "department": p["department"],
            "reports_to": p["reports_to"], "language": p.get("language", "English"),
            "minutes": self.setup.get("minutes", 40), "known_map": self.setup.get("known_map") or "",
            "open_gaps": "\n".join(f"- {g}" for g in self.setup.get("open_gaps") or []), "end": prompts.END,
        }
        return re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]), prompts.INTERVIEWER)

    def start(self) -> str:
        if self.state["status"] != "not_started":
            raise InterviewClosed("this interview has already started")
        c, p = self.setup["company"], self.setup["person"]
        opening = prompts.OPENING.format(first_name=p["name"].split()[0], nominated_by=c["nominated_by"],
                                         minutes=self.setup.get("minutes", 40), company=c["name"])
        self.messages.append({"role": "assistant", "content": opening})
        self.state["status"] = "open"
        return opening

    def _for_model(self) -> list[dict]:
        # the API wants the person first; this stands in for them opening the chat
        return [{"role": "user", "content": "(The person has opened the chat.)"}] + self.messages

    def reply(self, text: str) -> str:
        """Take the person's message, return the Interviewer's next one. Nothing is saved if the AI call fails."""
        if not self.open:
            raise InterviewClosed("this interview is not open")
        text = remove_secrets(text.replace(prompts.END, "")).strip()
        if not text:
            return self.messages[-1]["content"]
        said = {"role": "user", "content": text}
        if text.lower().strip(" .!") in STOP_WORDS:
            bye = "Of course, we'll stop here. Thank you for your time. The map is reviewed before anything changes."
            self.messages.extend([said, {"role": "assistant", "content": bye}])
            self._close("person")
            return bye
        turns = sum(m["role"] == "user" for m in self.messages) + 1
        limit = self.setup.get("max_answers", 50)
        note = None
        if turns >= limit:
            note = f"The planned time is over. Send your closing message now and end it with {prompts.END}."
        elif turns >= limit - 3:
            note = "Time is nearly over. Finish this step, then close."
        history = self._for_model() + [said]
        answer = self.model.chat(self._system(), history, note)
        wrong = message_problems(answer.replace(prompts.END, ""))
        if wrong:
            again = " ".join(filter(None, [note, "Your draft was not sent: " + "; ".join(wrong) + ". Write it again."]))
            answer = self.model.chat(self._system(), history, again)
            still = message_problems(answer.replace(prompts.END, ""))
            if still:
                self.state["warnings"].append(f"message {len(self.messages) + 1}: {'; '.join(still)}")
                if any("never allowed" in s or "empty" in s for s in still):
                    answer = SAFE_QUESTION
        ended = prompts.END in answer
        answer = answer.replace(prompts.END, "").strip()
        self.messages.extend([said, {"role": "assistant", "content": answer}])
        if ended or turns >= limit:
            self._close("interviewer" if ended else "limit")
        return answer

    def _close(self, by: str) -> None:
        self.state["status"] = "closed"
        self.state["ended_by"] = by

    def record(self) -> dict:
        """Write the fixed record of a finished interview, then check it against what was really said."""
        if self.state["status"] != "closed":
            raise InterviewClosed("finish the interview before writing its record")
        p = self.setup["person"]
        payload = {"person": {k: p[k] for k in ("role", "department", "reports_to")},
                   "chat": [{"from": "person" if m["role"] == "user" else "interviewer", "text": m["content"]}
                            for m in self.messages]}
        record = self.model.ask("record", prompts.RECORDER, payload, RECORD)
        record = check_record(record, self.messages)
        # facts code already knows are not left to the AI
        if self.state["ended_by"] == "person":
            record["status"] = "stopped_by_interviewee"
        elif self.state["ended_by"] == "limit" and record["status"] == "complete":
            record["status"] = "partial"
        return record


def check_record(record: dict, messages: list[dict]) -> dict:
    """Blank out numbers the person never said and drop quotes that are not word for word. Every fix leaves a gap
    or a note in ``checks``, so nothing is changed silently."""
    record = clean(record, remove_secrets)
    said = "\n".join(m["content"] for m in messages if m["role"] == "user")
    numbers = numbers_said(said)
    checks: list[str] = []

    def check(holder: dict, key: str, what: str) -> None:
        value = holder[key]
        if value is None or any(abs(value - n) < 1e-9 for n in numbers):
            return
        holder[key] = None
        checks.append(f"{what}: {value:g} was in the record, but the person never said it, so it was removed")
        record["gaps"].append({"question": f"What is the right number for {what}?", "who_can_answer": "",
                               "priority": "high"})

    for op in record["operations"]:
        for s in op["steps"]:
            where = f"\"{s['action']}\" in \"{op['name']}\""
            check(s["how_often"], "count", f"how often, {where}")
            check(s["time_each"], "amount", f"time for each, {where}")
            check(s, "people_at_once", f"how many people at once, {where}")
            check(s["wait_before"], "amount", f"waiting time, {where}")
            check(s["goes_wrong"], "count", f"how often it goes wrong, {where}")
            check(s["goes_wrong"], "out_of", f"how often it goes wrong (out of), {where}")
            check(s["goes_wrong"]["fix_time"], "amount", f"time to fix, {where}")
            check(s["money_lost"], "amount_inr", f"money lost, {where}")

    def flat(t: str) -> str:
        return re.sub(r"\s+", " ", t).strip().lower()

    heard = flat(said)
    kept = [q for q in record["key_quotes"] if flat(q) and flat(q) in heard]
    if len(kept) < len(record["key_quotes"]):
        checks.append(f"{len(record['key_quotes']) - len(kept)} quote(s) removed: not word for word")
    record["key_quotes"] = kept
    record["checks"] = checks
    return record


def transcript_text(messages: list[dict[str, Any]], name: str) -> str:
    return "\n\n".join(f"**{name if m['role'] == 'user' else 'Interviewer'}:** {m['content']}" for m in messages)
