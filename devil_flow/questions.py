"""A question about a piece of work, from one person to another, that does not get lost.

"Is it for three chairs or four?" stays with the person who owes the answer until they answer it, or tap "answered
elsewhere" or "not me", or whoever asked takes it back. Someone who can't answer now can say which day they will. Only the two of them see that an answer is late. Whoever sees
the whole case can read the question there, without that.

Both must already see the case, and the request in it: a question never shows anyone something new. Nothing of the
words leaves the app: the message says only that a question waits, and comes at most once a day. The words are not in
the journal either, which can't forget; it notes who asked whom and when. So a question can be erased.

    after a day     `late`: the asker sees that there is no answer yet
    after a week    `old`: the app asks the asker, "Do you still need this?" Asking again starts it afresh
    after 14 days   it closes by itself
"""
from __future__ import annotations

from .contacts import contact
from .duties import end_of_day
from .errors import AccessDenied
from .sight import OPEN, Sight, person

DAY = 86400
LATE, OLD, CLOSES = DAY, 7 * DAY, 14 * DAY
LONGEST = 1000
MANY = 20  # open questions from one person about one case


def _text(words) -> str:
    if not isinstance(words, str) or not words.strip():
        raise ValueError("write something first")
    if len(words) > LONGEST:
        raise ValueError(f"at most {LONGEST} characters")
    return words.strip()


def decided(engine, case_id: str) -> bool:
    """Has anyone answered a request in this case, or is it over? Then what they went by stays, unless the owner erases it."""
    return engine.store.one("SELECT 1 AS x FROM approvals WHERE case_id = ? AND status IN ('approved', 'rejected')", (case_id,)) is not None \
        or engine.case(case_id)["status"] not in OPEN


class Questions:
    """One person's questions. `engine` is locked to their client and `sight` is theirs."""

    def __init__(self, engine, user, sight):
        self.engine, self.store, self.user, self.sight = engine, engine.store, user, sight

    def _may_ask(self, case_id: str, to: str) -> None:
        from .access import User
        if not self.sight.may_read_request(case_id):
            raise KeyError(f"no case {case_id}")
        row = isinstance(to, str) and self.store.one("SELECT role FROM users WHERE tenant = ? AND user_id = ?", (self.user.tenant, to))
        if not row or row["role"] == "viewer" or to == self.user.user_id or not Sight(self.engine, User(self.user.tenant, to, row["role"])).may_read_request(case_id):
            raise ValueError(f"'{to}' can't be asked about this, because they don't see it")

    def ask(self, case_id: str, to: str, words: str) -> str:
        from .engine import new_id
        words = _text(words)
        self._may_ask(case_id, to)
        now, qid = self.engine.clock.now(), new_id("que")
        with self.store.tx():
            if self.store.one("SELECT COUNT(*) AS n FROM questions WHERE case_id = ? AND asker = ? AND state = 'open' AND asked_at > ?",
                              (case_id, self.user.user_id, now - CLOSES))["n"] >= MANY:
                raise ValueError(f"you already have {MANY} open questions about this")
            self.store.run("INSERT INTO questions (tenant, question_id, case_id, asker, answerer, words, state, asked_at) VALUES (?, ?, ?, ?, ?, ?, 'open', ?)",
                           (self.user.tenant, qid, case_id, self.user.user_id, to, words, now))
            self._note(case_id, "question_asked", qid, to, "A question is waiting for you. Open the app to read it.")
        return qid

    def _mine(self, question_id: str, column: str) -> dict:
        """An open question where this person is the asker or the one who answers. Anything else does not exist for them."""
        q = self.store.one(f"SELECT * FROM questions WHERE tenant = ? AND question_id = ? AND {column} = ?",
                           (self.user.tenant, question_id, self.user.user_id))
        if q is None or self.sight.level(q["case_id"]) is None:
            raise AccessDenied("this question is not yours")
        if q["state"] != "open" or self._closed(q):
            raise ValueError("this question is closed")
        return q

    def _end(self, q: dict, state: str, answer: str | None = None) -> None:
        if not self.store.run("UPDATE questions SET state = ?, answer = ?, ended_at = ? WHERE question_id = ? AND state = 'open'",
                              (state, answer, self.engine.clock.now(), q["question_id"])):
            raise ValueError("this question is closed")

    def answer(self, question_id: str, words: str | None = None, elsewhere: bool = False) -> None:
        """Answer it here, or say that it was answered elsewhere, for example face to face."""
        words = None if elsewhere else _text(words)
        with self.store.tx():
            q = self._mine(question_id, "answerer")
            self._end(q, "elsewhere" if elsewhere else "answered", words)
            self._note(q["case_id"], "question_answered", question_id, q["asker"], None if elsewhere else "Your question has an answer. Open the app to read it.")

    def later(self, question_id: str, day: str) -> None:
        """They will answer on that day, at most a week from now. Until its end it is not late, and it is not asked for again."""
        until, now = end_of_day(day), self.engine.clock.now()
        if not now < until <= now + OLD + DAY:
            raise ValueError("choose a day from today, at most a week from now")
        with self.store.tx():
            q = self._mine(question_id, "answerer")
            if until > q["asked_at"] + CLOSES:
                raise ValueError("this question closes before that day; answer it, or tap 'not me'")
            self.store.run("UPDATE questions SET later = ? WHERE question_id = ?", (until, question_id))
            self._note(q["case_id"], "question_later", question_id, q["asker"], None)

    def not_me(self, question_id: str) -> None:
        """Someone else has to answer this. It goes back to the asker, who picks another person."""
        with self.store.tx():
            q = self._mine(question_id, "answerer")
            self._end(q, "not_me")
            self._note(q["case_id"], "question_answered", question_id, q["asker"], "Your question came back. Open the app to ask someone else.")

    def withdraw(self, question_id: str) -> None:
        with self.store.tx():
            self._end(self._mine(question_id, "asker"), "withdrawn")

    def erase(self, question_id: str) -> None:
        """Take one's own words back: the question of the asker, or the answer of whoever gave it. Not once the request is
        decided, because somebody may have said yes for this answer."""
        with self.store.tx():
            q = self.store.one("SELECT * FROM questions WHERE tenant = ? AND question_id = ?", (self.user.tenant, question_id))
            if q is None or self.user.user_id not in (q["asker"], q["answerer"]) or self.sight.level(q["case_id"]) is None:
                raise AccessDenied("this question is not yours")
            self.store.one(self.store.lock_case_sql(), (q["case_id"],))  # a yes that comes at this moment is before or after
            if decided(self.engine, q["case_id"]):
                raise AccessDenied("only the owner can erase this now")
            if q["asker"] == self.user.user_id:
                n = self.store.run("UPDATE questions SET words = '', ended_at = COALESCE(ended_at, ?), state = CASE WHEN state = 'open' THEN 'withdrawn' "
                                   "ELSE state END WHERE question_id = ? AND words <> ''", (self.engine.clock.now(), question_id))
            else:
                n = self.store.run("UPDATE questions SET answer = NULL WHERE question_id = ? AND answer IS NOT NULL", (question_id,))
            if n:
                self.engine._append(q["case_id"], "words_erased", None, {"count": n, "question": question_id}, self.user.user_id)

    def again(self, question_id: str) -> None:
        """The asker still needs it: the time starts afresh."""
        with self.store.tx():
            q = self._mine(question_id, "asker")
            self.store.run("UPDATE questions SET asked_at = ?, later = NULL WHERE question_id = ?", (self.engine.clock.now(), question_id))
            self._note(q["case_id"], "question_asked", question_id, q["answerer"], "A question is still waiting for you. Open the app to read it.")

    def _note(self, case_id: str, kind: str, qid: str, to: str, text: str | None) -> None:
        self.engine._append(case_id, kind, None, {"question": qid, "to": to}, self.user.user_id)
        if kind == "question_asked" and self.store.one(
                "SELECT 1 AS x FROM questions WHERE tenant = ? AND answerer = ? AND question_id <> ? AND asked_at > ?",
                (self.user.tenant, to, qid, self.engine.clock.now() - DAY)):
            return  # they have heard today that questions wait
        reach = contact(self.engine.case(case_id)["config"], to)
        if text and reach:
            self.engine.enqueue_message(case_id, reach.get("channel", "console"), reach.get("address", to), {"kind": "question", "text": text})

    # ------------------------------------------------------------------ lists

    def _closed(self, q: dict) -> bool:
        return q["state"] == "open" and self.engine.clock.now() - q["asked_at"] >= CLOSES

    def _card(self, q: dict) -> dict:
        age = self.engine.clock.now() - q["asked_at"] if q["state"] == "open" and self.user.user_id in (q["asker"], q["answerer"]) else 0
        return {"id": q["question_id"], "case_id": q["case_id"], "asker": person(q["asker"]), "to": person(q["answerer"]), "words": q["words"] or None,
                "answer": q["answer"], "state": "closed" if self._closed(q) else q["state"], "asked_at": q["asked_at"], "ended_at": q["ended_at"],
                "later": q["later"], "late": LATE <= age < CLOSES and (q["later"] or 0) < self.engine.clock.now(), "old": OLD <= age < CLOSES}

    def open(self) -> dict:
        """What this person owes an answer to, and what they wait for, the oldest first. `answered`: their own questions
        that ended and that they haven't marked as read, the newest first."""
        out = {}
        for name, column in (("for_me", "answerer"), ("mine", "asker")):
            rows = self.store.all(f"SELECT * FROM questions WHERE tenant = ? AND {column} = ? AND state = 'open' AND asked_at > ? "
                                  "ORDER BY asked_at, question_id LIMIT 100",
                                  (self.user.tenant, self.user.user_id, self.engine.clock.now() - CLOSES))
            out[name] = self._titled(rows)
        out["answered"] = self._titled(self.store.all(
            "SELECT * FROM questions q WHERE tenant = ? AND asker = ? AND (state IN ('elsewhere', 'not_me') OR state = 'answered' AND answer IS NOT NULL) "
            "AND words <> '' AND NOT EXISTS (SELECT 1 FROM questions_read r WHERE r.tenant = q.tenant AND r.question_id = q.question_id) "
            "ORDER BY ended_at DESC, question_id LIMIT 100", (self.user.tenant, self.user.user_id)))
        return out

    def _titled(self, rows: list[dict]) -> list[dict]:
        levels = self.sight.levels(q["case_id"] for q in rows)
        return [{**self._card(q), "title": self.sight.title(q["case_id"], levels[q["case_id"]])} for q in rows if q["case_id"] in levels]

    def seen(self, ids: list[str]) -> int:
        """The asker has read how these ended. Other people's and open ones are passed over."""
        n = 0
        for i in dict.fromkeys(ids):
            n += self.store.run("INSERT INTO questions_read (tenant, question_id) SELECT tenant, question_id FROM questions "
                                "WHERE tenant = ? AND question_id = ? AND asker = ? AND state <> 'open' ON CONFLICT DO NOTHING", (self.user.tenant, i, self.user.user_id))
        return n

    def may_be_asked(self, case_id: str) -> list[dict]:
        """Who sees this request and so can be asked about it."""
        from .access import User
        if not self.sight.may_read_request(case_id):
            raise KeyError(f"no case {case_id}")
        rows = self.store.all("SELECT user_id, role FROM users WHERE tenant = ? AND user_id <> ? ORDER BY user_id", (self.user.tenant, self.user.user_id))
        return [person(r["user_id"]) for r in rows
                if r["role"] != "viewer" and Sight(self.engine, User(self.user.tenant, r["user_id"], r["role"])).may_read_request(case_id)]

    def about(self, case_id: str) -> list[dict]:
        """The questions about one case: this person's own, or all for whoever sees the whole case."""
        level = self.sight.level(case_id)
        if level is None:
            raise KeyError(f"no case {case_id}")
        rows = self.store.all("SELECT * FROM questions WHERE tenant = ? AND case_id = ? ORDER BY asked_at, question_id", (self.user.tenant, case_id))
        return [self._card(q) for q in rows if level == "full" or self.user.user_id in (q["asker"], q["answerer"])]
