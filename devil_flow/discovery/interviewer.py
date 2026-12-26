"""Agent 1, the Interviewer: one conversation with one person, then one record in a fixed shape.

The AI chooses the questions of the main talk. When it is over, code asks a few set questions about the person's tools, where
the data sits, what is connected and what it costs (tech.py), so these are never forgotten. Code also sends the opening
promise word for word, strips secrets before anything is stored or sent, refuses unsafe questions, ends on time, and removes
numbers and quotes that the person never said from the record.
"""
from __future__ import annotations

import re
from typing import Any

from .. import tech
from . import prompts, replies, sarvam
from .guard import clean, numbers_said, remove_secrets
from .llm import Model
from .openings import OPENINGS
from .schema import RECORD, STRS, _list, _obj

TECH_HEARD = _obj(named=STRS, answered=_list({"type": "string", "enum": ["data", "connections", "costs"]}))
SAFE_QUESTION = "Could you tell me a bit more about how that step works, without sharing any passwords or codes?"
_ASKS_FOR_SECRET = re.compile(
    r"\b(share|send|tell|give|type|what(?:'s| is))\b[^.?!]{0,40}\b(password|otp|pin|cvv|aadhaar|pan number|card number|account number)\b",
    re.I)
_NEGATED = re.compile(r"\b(don't|do not|never|please avoid|without|no need to)\b", re.I)


class InterviewClosed(Exception):
    """The interview has ended; no more messages are taken."""


def _unmarked(text: str) -> str:
    return text.replace(prompts.END, "").replace(prompts.STOP, "")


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
            "open_gaps": "\n".join(f"- {g}" for g in self.setup.get("open_gaps") or []),
        }
        text = re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]), prompts.INTERVIEWER)
        return text + prompts.SPOKEN if self.setup.get("spoken") else text

    def start(self) -> str:
        if self.state["status"] != "not_started":
            raise InterviewClosed("this interview has already started")
        c, p = self.setup["company"], self.setup["person"]
        template = OPENINGS.get(replies.locale(p.get("language") or "English"), prompts.OPENING)
        opening = template.format(first_name=p["name"].split()[0], nominated_by=c["nominated_by"],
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
        text = remove_secrets(_unmarked(text)).strip()
        if not text:
            return self.messages[-1]["content"]
        said = {"role": "user", "content": text}
        usual = replies.locale(self.setup["person"].get("language") or "English")
        first = not any(m["role"] == "user" for m in self.messages)
        if replies.wants_stop(text) or (first and replies.invitation(text) in ("no", "later")):
            bye = "Of course, we'll stop here. Thank you for your time. The map is reviewed before anything changes."
            language = sarvam.language_of(text, usual)
            bye = replies.fixed(usual if language == "en-IN" else language, "stop", bye)
            self.messages.extend([said, {"role": "assistant", "content": bye}])
            # stopping during the last questions does not undo a main talk that was finished
            self._close(self.state.get("main_ended_by") or "person")
            return bye
        if self.state.get("to_ask"):
            return self._next_set_question(said)
        turns = sum(m["role"] == "user" for m in self.messages) + 1
        limit = self.setup.get("max_answers", 50)
        note = None
        if turns >= limit:
            note = (f"The planned time is over. Send your closing message now and end it with {prompts.END}, "
                    f"unless they ask to stop: then use {prompts.STOP} instead.")
        elif turns >= limit - 3:
            note = "Time is nearly over. Finish this step, then close."
        history = self._for_model() + [said]
        answer = self.model.chat(self._system(), history, note)
        wrong = message_problems(_unmarked(answer))
        if wrong:
            again = " ".join(filter(None, [note, "Your draft was not sent: " + "; ".join(wrong) + ". Write it again."]))
            answer = self.model.chat(self._system(), history, again)
            still = message_problems(_unmarked(answer))
            if still:
                self.state["warnings"].append(f"message {len(self.messages) + 1}: {'; '.join(still)}")
                if any("never allowed" in s or "empty" in s for s in still):
                    answer = SAFE_QUESTION
        stopped, ended = answer.rstrip().endswith(prompts.STOP), answer.rstrip().endswith(prompts.END)
        answer = _unmarked(answer).strip()
        if stopped and "?" in answer:
            answer = replies.fixed(usual, "stop", "Thank you. We'll stop here.")
        if (ended or turns >= limit) and not stopped:
            # Follow the language of the closing message when it contains a native script.
            language = sarvam.language_of(answer, usual)
            if language == "en-IN":
                language = usual
            self.state["tool_language"] = language
            if "?" in answer:  # it would run into the first set question and never be answered
                answer = "Thank you, that covers your work." if language == "en-IN" else ""
            heard = self.model.ask("tech_heard", prompts.TECH_HEARD, {"chat": self._chat([said])}, TECH_HEARD)
            intro = replies.fixed(language, "tools", tech.intro(heard["named"]))
            answer = f"{answer}\n\n{intro}".strip()
            self.state["main_ended_by"] = "interviewer" if ended else "limit"
            self.state["to_ask"] = [t for t in tech.TOPICS if t not in heard["answered"]]
            self.state["tech_asked"] = list(heard["answered"])
        self.messages.extend([said, {"role": "assistant", "content": answer}])
        if stopped:
            self._close("person")
        return answer

    def _next_set_question(self, said: dict) -> str:
        """The person has answered the first topic in ``to_ask``: ask the next one, or say goodbye."""
        topic = self.state["to_ask"].pop(0)
        if replies.unanswered(said["content"]):
            self.state.setdefault("tech_unanswered", []).append(topic)
        else:
            self.state["tech_asked"].append(topic)
        left = self.state["to_ask"]
        language = self.state.get("tool_language") or replies.locale(self.setup["person"].get("language") or "English")
        answer = (replies.fixed(language, left[0], tech.ASK_STAFF[left[0]]) if left
                  else replies.fixed(language, "goodbye", prompts.GOODBYE))
        self.messages.extend([said, {"role": "assistant", "content": answer}])
        if not left:
            self._close(self.state["main_ended_by"])
        return answer

    def _chat(self, more: list[dict] = ()) -> list[dict]:
        return [{"from": "person" if m["role"] == "user" else "interviewer", "text": m["content"]}
                for m in [*self.messages, *more]]

    def _close(self, by: str) -> None:
        self.state["status"] = "closed"
        self.state["ended_by"] = by

    def record(self) -> dict:
        """Write the fixed record of a finished interview, then check it against what was really said."""
        if self.state["status"] != "closed":
            raise InterviewClosed("finish the interview before writing its record")
        p = self.setup["person"]
        payload = {"person": {k: p[k] for k in ("role", "department", "reports_to")}, "chat": self._chat()}
        record = self.model.ask("record", prompts.RECORDER, payload, RECORD)
        record = check_record(record, self.messages)
        # facts code already knows are not left to the AI
        if self.state["ended_by"] == "person":
            record["status"] = "stopped_by_interviewee"
        elif self.state["ended_by"] == "limit" and record["status"] == "complete":
            record["status"] = "partial"
        record["tech_asked"] = self.state.get("tech_asked", [])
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

    for t in record["tech"]:
        check(t["cost"], "amount", f"what {t['name']} costs")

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
