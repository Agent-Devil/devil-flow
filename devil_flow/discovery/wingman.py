"""The wingman: after the interview, it takes a question from our engine to the right staff member on WhatsApp and
brings the answer back.

    Architect's proposal needs answers -> route() picks a person -> "may I ask you something?" -> question -> answer

* One person gets one question at a time, at most 3 in a row, in working hours, and is reminded once.
* Only people who finished their interview are asked. Anyone who says no is not asked again.
* A question never names a colleague. If two people disagree, neither is told so; their department's lead is asked.
* What nobody suitable can answer goes to our team (status "team"), with the reason.

Booking (booking.py) owns the chat and calls this once the person's interview is done.
"""
from __future__ import annotations

import re
import uuid

from ..store import dumps, loads
from .guard import remove_secrets
from .interviewer import message_problems
from .replies import invitation, unanswered

IN_A_ROW = 3
OPEN = ("waiting", "asked")
_SKIP = re.compile(r"\b(don'?t know|do not know|no idea|not sure|skip|pata nahi+n?)\b", re.I)


class Wingman:
    def __init__(self, desk):
        self.desk = desk  # the client's Booking
        self.store, self.tenant = desk.store, desk.tenant

    # ---------------------------------------------------------------- questions in

    def for_proposal(self, proposal: dict, problem_id: str) -> list[dict]:
        """Send out what an Architect proposal still needs to know. ``problem_id`` is the one in its brief.
        Calling it again adds only new questions."""
        if proposal["status"] != "needs_answers":
            return self.questions(proposal["proposal_id"])
        operation = problem_id.replace("prob_", "op_")
        for q in proposal["design"]["questions"]:
            self.ask(q["question"], operation, proposal["proposal_id"], q.get("about", "other"))
        return self.questions(proposal["proposal_id"])

    def ask(self, question: str, operation: str, source: str, about: str = "other") -> str:
        """Queue one question for whoever knows this work best. Returns its status: waiting or team."""
        desk = self.desk
        with desk._locked():
            old = self.store.one("SELECT status FROM discovery_questions WHERE tenant = ? AND source = ? AND question = ?",
                                 (self.tenant, source, question))
            if old:
                return old["status"]
            text = desk.discovery._no_names()(question).strip()
            unsafe = [p for p in message_problems(text) if "more than one" not in p]
            person, why = (None, "not safe to send: " + "; ".join(unsafe)) if unsafe or len(text) > 700 else \
                self.route(question, operation, about)
            status = "waiting" if person else "team"
            n = self.store.one("SELECT COUNT(*) AS n FROM discovery_questions WHERE tenant = ?", (self.tenant,))["n"]
            self.store.run(
                "INSERT INTO discovery_questions (tenant, question_id, source, operation, person_id, question, sent_text, status, "
                "why, answer, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)",
                (self.tenant, f"q_{n:06d}_{uuid.uuid4().hex[:12]}", source, operation, person, question, text, status, why,
                 desk.clock.now(), desk.clock.now()))
            if person:
                b = desk._of(person)
                if b["next_at"] is None:
                    b["next_at"] = desk._next_open(desk.clock.now())
                    desk._save(b)
            return status

    def route(self, question: str, operation: str, about: str = "other") -> tuple[str | None, str | None]:
        """(person, None), or (None, why nobody fits)."""
        d = self.desk.discovery
        m = d._need("map")
        op = next((o for o in m["operations"] if o["id"] == operation), None)
        if op is None:
            return None, "this work is not in the current map"
        people = d._need("company")["people"]
        teller = {r["session_id"]: r["person_id"] for r in self.store.all(
            "SELECT session_id, person_id FROM discovery_interviews WHERE tenant = ?", (self.tenant,))}
        told = list(dict.fromkeys(teller[s] for s in op["sources"]))
        bosses = {p["reports_to"].lower() for p in people if p["department"] in op["departments"]}
        leads = [p["id"] for p in people if p["department"] in op["departments"] and p["role"].lower() in bosses]
        no_names = d._no_names()
        clash = next((c for c in m["contradictions"] + m["maybe_same"] if no_names(c["question"]) == no_names(question)), None)
        if clash:  # asking either side again only repeats what they said
            sides = {teller[s] for v in clash["values"] for s in v["sources"]}
            order = leads + ([p for p in told if p not in sides] if sides else [])
        elif about in ("success", "costs"):  # a lead is more likely to know than whoever does the work
            order = leads + told
        else:
            order = told + leads
        for person in order:
            b = self.desk._of(person)
            if b and b["status"] == "done" and not b["state"].get("no_questions"):
                return person, None
        return None, "staff disagree and no department lead can be asked" if clash else "nobody who does this work can be asked"

    # ---------------------------------------------------------------- answers out

    def questions(self, source: str | None = None) -> list[dict]:
        """For our team: every question, who has it and where it stands."""
        sql, args = "SELECT * FROM discovery_questions WHERE tenant = ?", [self.tenant]
        if source:
            sql, args = sql + " AND source = ?", args + [source]
        return self.store.all(sql + " ORDER BY question_id", tuple(args))

    def answers(self, source: str, only: list[str] | None = None) -> list[dict] | None:
        """[{question, answer}] for ArchitectDesk.answer once every question has an answer, else None. No names.
        ``only`` keeps it to these questions: a proposal can ask in rounds, and takes only the answers to its last one."""
        rows = [r for r in self.questions(source) if only is None or r["question"] in only]
        if not rows or any(r["status"] != "answered" for r in rows):
            return None
        no_names = self.desk.discovery._no_names()
        return [{"question": r["question"], "answer": no_names(r["answer"])} for r in rows]

    def answer_for(self, question_id: str, answer: str) -> None:
        """Our team answers a question that staff could not."""
        n = self.store.run("UPDATE discovery_questions SET status = 'answered', answer = ?, updated_at = ? "
                           "WHERE tenant = ? AND question_id = ? AND status <> 'answered'",
                           (remove_secrets(answer), self.desk.clock.now(), self.tenant, question_id))
        if n != 1:
            raise LookupError("no open question with that id")

    # ---------------------------------------------------------------- the chat, called by Booking

    def _mine(self, b: dict, *statuses: str) -> list[dict]:
        marks = ", ".join("?" * len(statuses))
        return self.store.all(f"SELECT * FROM discovery_questions WHERE tenant = ? AND person_id = ? AND status IN ({marks}) "
                              "ORDER BY question_id", (self.tenant, b["person_id"], *statuses))

    def _set(self, q: dict, status: str, answer: str | None = None, why: str | None = None) -> None:
        self.store.run("UPDATE discovery_questions SET status = ?, answer = ?, why = ?, updated_at = ? "
                       "WHERE tenant = ? AND question_id = ?",
                       (status, answer, why, self.desk.clock.now(), self.tenant, q["question_id"]))

    def due(self, b: dict) -> None:
        s = b["state"]
        waiting = self._mine(b, *OPEN)
        if not waiting:
            b["next_at"] = None
        elif s.get("q_nudged"):
            for q in waiting:
                self._set(q, "team", why="did not reply")
            s.pop("q_nudged")
            b["next_at"] = None
        else:
            if s.get("q_invited"):
                s["q_nudged"] = True
            s["q_invited"], s["q_row"] = True, 0
            b["next_at"] = self.desk._next_working_day()
            self.desk._send_template(b, "interview_question", self.desk._person(b["person_id"])["name"].split()[0])

    def press(self, b: dict, action: str) -> None:
        if action == "ask":
            self._next(b)
        elif action == "later":
            self._later(b)
        elif action == "no":
            self._no_more(b)
        else:
            self._idle(b)

    def typed(self, b: dict, text: str | None, *, stop: bool, later: bool, thanks: bool) -> None:
        s = b["state"]
        if stop:
            return self._no_more(b)
        asked = self._mine(b, "asked")
        if text is None:
            if asked or self._mine(b, "waiting"):
                self.desk._say(b, "I can only read typed messages. Could you type it instead?")
            return
        if asked:
            if thanks:
                return
            said = remove_secrets(text.strip())[:2000]
            if unanswered(text) or (_SKIP.search(text) and len(text) < 60):
                self._set(asked[0], "team", why=f"replied: {said}")
            else:
                self._set(asked[0], "answered", said)
                s["q_last"], s["q_last_at"] = asked[0]["question_id"], self.desk.clock.now()
            return self._next(b, "Thank you, noted.")
        if self._mine(b, "waiting") and s.get("q_invited"):
            choice = invitation(text)
            if choice == "no":
                return self._no_more(b)
            if later or choice == "later":
                return self._later(b)
            if choice == "yes":
                return self._next(b)
            # An ambiguous reply is not consent to send the question. Keep the original choices open.
            return None
        if thanks:
            return
        if s.get("q_last") and self.desk.clock.now() - s["q_last_at"] < 3600:  # they are adding to the last answer
            self.store.run("UPDATE discovery_questions SET answer = answer || ?, updated_at = ? WHERE tenant = ? AND question_id = ?",
                           ("\n" + remove_secrets(text.strip())[:2000], self.desk.clock.now(), self.tenant, s["q_last"]))
            return
        self._idle(b, text)

    def _next(self, b: dict, first: str = "") -> None:
        s = b["state"]
        s.pop("q_nudged", None)
        asked, waiting = self._mine(b, "asked"), self._mine(b, "waiting")
        if asked:
            return self.desk._say(b, asked[0]["sent_text"])
        if not waiting:
            s.pop("q_invited", None)
            b["next_at"] = None
            return self.desk._say(b, f"{first} That's all for now. If you want to add something, just type it.".strip())
        if s.get("q_row", 0) >= IN_A_ROW:
            s.pop("q_invited", None)
            b["next_at"] = self.desk._next_working_day()
            return self.desk._say(b, f"{first} I have a little more to ask, but I'll leave that for another day.".strip())
        q = waiting[0]
        self._set(q, "asked")
        s["q_row"] = s.get("q_row", 0) + 1
        b["next_at"] = self.desk._next_working_day()
        if not s.get("q_told"):
            s["q_told"] = True
            first = ("Your answer goes to the Devil.ai team and into the plan for the automation, without your name. "
                     "If you don't know, just say so.")
        self.desk._say(b, f"{first}\n\n{q['sent_text']}".strip())

    def _later(self, b: dict) -> None:
        s = b["state"]
        s["q_later"] = s.get("q_later", 0) + 1
        if s["q_later"] > 2:
            for q in self._mine(b, *OPEN):
                self._set(q, "team", why="put it off more than twice")
            b["next_at"] = None
            return self.desk._say(b, "No problem, I'll ask the Devil.ai team instead.")
        for k in ("q_invited", "q_nudged"):
            s.pop(k, None)
        b["next_at"] = self.desk._next_working_day()
        self.desk._say(b, "No problem, I'll ask again on the next working day.")

    def _no_more(self, b: dict) -> None:
        if b["state"].get("no_questions"):
            return
        b["state"]["no_questions"], b["next_at"] = True, None
        for q in self._mine(b, *OPEN):
            self._set(q, "team", why="does not want to be asked")
        self.desk._say(b, "That's fine, and I won't ask again. Thank you for your help.")

    def _idle(self, b: dict, text: str | None = None) -> None:
        s = b["state"]
        if text:
            s["last_words"], s["why"] = remove_secrets(text)[:300], "wrote after the interview"
        if not s.get("q_idle"):
            s["q_idle"] = True
            self.desk._say(b, "Your interview is finished, thank you. I've passed your message to the Devil.ai team."
                           if text else "Your interview is finished, thank you. There's nothing more to do.")
