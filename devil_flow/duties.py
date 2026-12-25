"""Work is given to one person, with a time, and nobody has to chase by hand.

A `human.task` may say when it is needed: "due_hours": 24, or "due": "2026-12-30" (the end of that day in India).
Whoever has the task can answer with

    new_date   "I'll do it by Friday". A later date than the one before needs a reason
    cannot     "I can't, because..." The asker hears it and may give the task to someone else
    hand_on    give it to a colleague, with a word on why

and if they say nothing, the clock (Engine.tick) does the asking:

    the time is up          the person who has it is reminded once
    a day later, no word    the asker hears that it is late; with no asker, our ops contact does. Then it stops

A step may set "tell_after_hours" when a day is too long to wait for that second message: 2 for a call to a new customer.

With the client's working hours in the settings, "work_hours": {"from": "09:30", "to": "18:30", "days": ["mon", "tue"]}
(India's time; Monday to Saturday when no days are given; 22:00 to 06:00 is a night shift, and its day is the one it
begins on), due_hours and tell_after_hours count only those hours. A call
wanted within 2 hours of an enquiry at 11 pm is then due at 11:30 the next morning, and nobody hears from us at 1 am.

A task without a time counts as due after two days, but nobody is shown a date that no one gave. Someone who is asked
for a yes is reminded once, halfway through the time they have.

What was promised and why is in the journal. `duties` only holds what the clock needs to find the next one quickly.
"""
from __future__ import annotations

import datetime as dt

from .contacts import contact, ops
from .errors import AccessDenied
from .savings import IST

UNSAID = 48 * 3600      # a task that came without a time
GRACE = 24 * 3600       # from the reminder to telling the asker
SHORTEST = 4 * 3600     # who has less time than this to say yes is not reminded halfway
FARTHEST = 366 * 86400
FARTHEST_DAYS = 3660  # that a time in working hours may be ahead
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

REMIND, TELL = "remind", "tell"


def end_of_day(day: str) -> float:
    """The last second of a day written as 2026-12-30, in India."""
    try:
        d = dt.date.fromisoformat(day)
    except (TypeError, ValueError):
        raise ValueError("the day must be written like 2026-12-30") from None
    return dt.datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=IST).timestamp()


def work_hours(config: dict) -> tuple[int, int, set[int], set[dt.date]] | None:
    """The client's working hours as (from, to: seconds into the day; days of the week, Monday is 0; holidays). ValueError when unclear."""
    w = config.get("work_hours")
    if w is None:
        return None
    if not isinstance(w, dict) or set(w) - {"from", "to", "days", "holidays"}:
        raise ValueError('work_hours must be like {"from": "09:30", "to": "18:30", "days": ["mon", "tue"], "holidays": ["2027-01-26"]}')
    try:
        begin, end = ((t.hour * 60 + t.minute) * 60 for t in (dt.time.fromisoformat(w["from"]), dt.time.fromisoformat(w["to"])))
        days = {DAYS.index(d) for d in w.get("days", DAYS[:6])}
    except (KeyError, TypeError, ValueError):
        raise ValueError("work_hours: from and to are times like 09:30, and days are mon, tue, wed, thu, fri, sat or sun") from None
    away = w.get("holidays") or []
    try:
        if not isinstance(away, list):
            raise ValueError
        holidays = {dt.date.fromisoformat(d) for d in away}
    except (TypeError, ValueError):
        raise ValueError("work_hours: holidays is a list of dates like 2027-01-26") from None
    if begin == end or not days:
        raise ValueError("work_hours: `from` and `to` must differ, and at least one day is needed")
    return begin, end if end > begin else end + 86400, days, holidays  # 22:00 to 06:00 ends on the next morning


def after_hours(now: float, hours: float, work: tuple[int, int, set[int], set[dt.date]] | None) -> float:
    """The moment `hours` from now, counting only working hours when they are known."""
    left = hours * 3600
    if not work or left <= 0:
        return now + left
    begin, end, days, holidays = work
    if left > FARTHEST:
        raise ValueError("the time is more than a year")
    local = dt.datetime.fromtimestamp(now, IST)
    midnight = dt.datetime(local.year, local.month, local.day, tzinfo=IST).timestamp()  # India's days all have 24 hours
    for k in range(-1, FARTHEST_DAYS):  # from yesterday, because its night shift may still be on
        start, stop = midnight + k * 86400 + begin, midnight + k * 86400 + end
        if (local.weekday() + k) % 7 in days and stop > now and local.date() + dt.timedelta(days=k) not in holidays:
            start = max(start, now)
            if start + left <= stop:
                return start + left
            left -= stop - start
    raise ValueError("with these working hours it takes more than ten years")


def due_of(params: dict, now: float, work: tuple[int, int, set[int], set[dt.date]] | None = None) -> float | None:
    """When a task is needed, from the settings of its step."""
    if params.get("due"):
        return end_of_day(params["due"])
    if params.get("due_hours") is not None:
        return after_hours(now, float(params["due_hours"]), work)
    return None


class Duties:
    """`engine` is locked to one client, except for `chase`, which looks after all of them."""

    def __init__(self, engine):
        self.engine, self.store = engine, engine.store

    # ------------------------------------------------------------------ kept by the engine

    def given(self, case_id: str, step_id: str, holder: str, due: float | None, chase_at: float | None = None) -> None:
        """Start the clock for this person and this step."""
        if not self.store.one("SELECT dry_run FROM cases WHERE case_id = ?", (case_id,))["dry_run"]:
            self.store.run("DELETE FROM duties WHERE case_id = ? AND step_id = ? AND holder = ?", (case_id, step_id, holder))
            self.store.run("INSERT INTO duties (tenant, case_id, step_id, holder, due_at, chase_at, next) "
                           "VALUES ((SELECT tenant FROM cases WHERE case_id = ?), ?, ?, ?, ?, ?, ?)",
                           (case_id, case_id, step_id, holder, due, chase_at or due or self.engine.clock.now() + UNSAID, REMIND))

    def of(self, case_id: str) -> dict[tuple[str, str], dict]:
        return {(r["step_id"], r["holder"]): r for r in self.store.all(
            "SELECT step_id, holder, due_at, chase_at, next, cannot FROM duties WHERE case_id = ?", (case_id,))}

    # ------------------------------------------------------------------ what the person who has it can say

    def _open(self, case_id: str, step_id: str) -> tuple[dict, str]:
        """The newest hand-out of a task that is still waiting: what was said, and who has it."""
        self.engine._own_case(case_id)
        task = self.store.one("SELECT status FROM tasks WHERE case_id = ? AND step_id = ?", (case_id, step_id))
        given = next((e["data"] for e in reversed(self.engine.journal(case_id))
                      if e["step_id"] == step_id and e["kind"] == "step_waiting" and e["data"].get("assignee")), None)
        if not task or task["status"] != "waiting" or not given:
            raise ValueError("this task is not waiting for anyone")
        return given, given["assignee"]

    def new_date(self, case_id: str, step_id: str, by: str, day: str, reason: str | None = None) -> None:
        due, now = end_of_day(day), self.engine.clock.now()
        if not now < due < now + FARTHEST:
            raise ValueError("choose a day from today, at most a year from now")
        with self.store.tx():
            task, holder = self._open(case_id, step_id)
            if holder != by:
                raise AccessDenied("this task was given to someone else")
            was = (self.of(case_id).get((step_id, holder)) or {}).get("due_at")
            if was and due > was and not reason:
                raise ValueError("a later day needs a reason")
            event = self.engine._append(case_id, "new_date", step_id, {"title": task.get("title"), "day": day, "note": reason}, by)
            self.given(case_id, step_id, holder, due)
            self.engine._tell(case_id, "new_date", by=by, event=event)

    def cannot(self, case_id: str, step_id: str, by: str, reason: str) -> None:
        if not reason:
            raise ValueError("say why, so that the person who asked knows what to do next")
        with self.store.tx():
            task, holder = self._open(case_id, step_id)
            if holder != by:
                raise AccessDenied("this task was given to someone else")
            event = self.engine._append(case_id, "cannot_do", step_id, {"title": task.get("title"), "note": reason}, by)
            if (step_id, holder) not in self.of(case_id):
                self.given(case_id, step_id, holder, None)
            self.store.run("UPDATE duties SET cannot = 1, next = NULL WHERE case_id = ? AND step_id = ? AND holder = ?", (case_id, step_id, holder))
            self.engine._tell(case_id, "cannot", by=by, event=event)
            self._tell_ops_if_nobody_asked(case_id, f"'{task.get('title')}' came back: {reason}")

    def hand_on(self, case_id: str, step_id: str, by: str, to: str, note: str | None = None) -> None:
        """Give a waiting task to someone else. The caller checks that `by` may do it and that `to` can finish it."""
        with self.store.tx():
            task, holder = self._open(case_id, step_id)
            if holder == to:
                raise ValueError("this person already has it")
            due = (self.of(case_id).get((step_id, holder)) or {}).get("due_at")
            if due and due < self.engine.clock.now():
                due = None  # the old time is over; the new person gives their own
            self.engine._append(case_id, "step_waiting", step_id, {**task, "reason": f"handed on by {by}", "assignee": to, "from": holder, "note": note}, by)
            self.engine._involve(case_id, to, "does", step_id)
            self.store.run("DELETE FROM duties WHERE case_id = ? AND step_id = ? AND holder = ?", (case_id, step_id, holder))
            self.given(case_id, step_id, to, due)
            self._send_again(case_id, step_id, to)

    def to_stand_in(self, case_id: str, step_id: str, holder: str) -> None:
        """A new task for someone who is away goes to their stand-in, unless it is about a private request."""
        from .away import Away
        away = Away(self.engine).now()
        other = (away.get(holder) or {}).get("stand_in")
        if (other and other not in away and self.engine.may_take(other)
                and not self.store.one("SELECT 1 AS x FROM private_cases WHERE case_id = ?", (case_id,))):
            self.hand_on(case_id, step_id, holder, other, f"{holder} is away" if away[holder]["ends_at"] else f"{holder} has left")

    def _send_again(self, case_id: str, step_id: str, to: str) -> None:
        from .screen import task_message
        body = task_message(self.engine, case_id, step_id)
        self._message(case_id, to, body or {"kind": "human_task", "case_id": case_id, "step": step_id, "text": "A task was handed to you."})

    def _message(self, case_id: str, who: str, body: dict) -> None:
        to = contact(self.engine.case(case_id)["config"], who) or {}
        self.engine.enqueue_message(case_id, to.get("channel", "console"), to.get("address", who), body)

    def _tell_ops_if_nobody_asked(self, case_id: str, text: str) -> None:
        from .answers import askers
        to = ops(self.engine.case(case_id)["config"])
        if to and not askers(self.store, case_id):
            self.engine.enqueue_message(case_id, *to, {"kind": "alert", "case_id": case_id, "text": text})

    # ------------------------------------------------------------------ the clock

    def chase(self) -> int:
        """Remind, or tell the asker, wherever the time has come. For every client. Returns how many."""
        self.engine._all_clients_only("chasing")
        rows = self.store.all("SELECT tenant, case_id, step_id, holder, next FROM duties WHERE next IS NOT NULL AND chase_at <= ? "
                              "ORDER BY chase_at LIMIT 500", (self.engine.clock.now(),))
        for r in rows:
            one = Duties(self.engine.for_tenant(r["tenant"]))
            try:
                one._chase(r)
            except Exception as e:  # noqa: BLE001 - whatever is wrong with this case, the others must still be chased
                print(f"chasing in {r['case_id']}, step {r['step_id']}: {type(e).__name__}: {e}", flush=True)
                one._next((r["case_id"], r["step_id"], r["holder"]), r["next"], self.engine.clock.now() + GRACE)
        return len(rows)

    def _chase(self, r: dict) -> None:
        case_id, step_id, holder, now = r["case_id"], r["step_id"], r["holder"], self.engine.clock.now()
        with self.store.tx():
            self.store.one(self.store.lock_case_sql(), (case_id,))
            at = (case_id, step_id, holder)
            current = self.store.one("SELECT next, chase_at FROM duties WHERE case_id = ? AND step_id = ? AND holder = ?", at)
            if not current or current["next"] != r["next"] or current["chase_at"] > now:
                return  # another worker was first, or the person has just answered
            task = self.store.one("SELECT status FROM tasks WHERE case_id = ? AND step_id = ?", (case_id, step_id))
            ask = self.store.one("SELECT approval_id FROM approvals WHERE case_id = ? AND step_id = ? AND approver = ? "
                                 "AND status = 'pending' AND deadline > ?", (*at, now))
            open_task = task["status"] == "waiting" and self.engine.assignee(case_id, step_id) == holder
            if not ask and not open_task:
                self.store.run("DELETE FROM duties WHERE case_id = ? AND step_id = ? AND holder = ?", at)
            elif ask:
                self.engine._remind_approver(ask["approval_id"])
                self._next(at, None, now)
            elif r["next"] == REMIND:
                task = self._open(case_id, step_id)[0]
                title = task.get("title")
                self.engine._append(case_id, "reminded", step_id, {"who": holder})
                self._message(case_id, holder, {"kind": "human_task", "case_id": case_id, "step": step_id, "reminder": True,
                                                "text": f"Still open: {title}. Is it done, do you need another day, or can't you do it?"})
                self._next(at, TELL, self._tell_at(case_id, task, now))
            else:
                title = self._open(case_id, step_id)[0].get("title")
                event = self.engine._append(case_id, "late", step_id, {"who": holder, "title": title})
                self.engine._tell(case_id, "late", by=holder, event=event)
                self._tell_ops_if_nobody_asked(case_id, f"No answer from {holder} about '{title}'")
                self._next(at, None, now)

    def _tell_at(self, case_id: str, task: dict, now: float) -> float:
        if task.get("tell_after_hours") is None:
            return now + GRACE
        hours = float(task["tell_after_hours"])
        try:
            return after_hours(now, hours, work_hours(self.engine.case(case_id)["config"]))
        except ValueError:
            return after_hours(now, hours, None)  # a slip in the settings doesn't stop the clock

    def _next(self, at: tuple, what: str | None, when: float) -> None:
        self.store.run("UPDATE duties SET next = ?, chase_at = ? WHERE case_id = ? AND step_id = ? AND holder = ?", (what, when, *at))
