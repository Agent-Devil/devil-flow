"""Jobs that come back: "Ravi, check the stock every Monday by 11 am".

    GET  /repeats               {repeats: [...]}   what this person set up or was given; the owner sees all
    POST /repeats               {who, what, often, minute?, points?, photo?, send_id} -> {id}
    POST /repeats/{id}/stop     whoever set it up, or the owner

On each of its days the colleague gets an ordinary job (jobs.py), at eight in the morning, or two hours before it is due
if that is earlier. So the last look, the reminder and "I can't" are the same as for a job given once.

* It never piles up. While the last one is still to be done, no new one comes.
* A day that is over is not caught up. After an outage nobody finds five old jobs for days that are gone. (Timers in
  schedule.py do catch up, because data that was missed still matters.)
* It is started once. Moving to the next day and starting the job are one transaction, and only one worker can do it.
* It stops by itself when either of the two can't take or give work any more, and the list says so in `stopped`.
"""
from __future__ import annotations

import datetime as dt
import re

from .discovery.when import IST
from .errors import AccessDenied
from .jobs import FLOW, Jobs, about_money, checked_id, names_of, proof_for, ready
from .often import at, checked, next_day
from .rooms import text
from .sight import person
from .store import dumps, loads

MORNING, AHEAD = 8 * 60, 2 * 60
MANY = 50  # running ones from one person
TO_DO = ("do", "again")  # the steps of quick_job in which the colleague has it


def _begins(day: dt.date, minute: int | None) -> float:
    return at(day, MORNING if minute is None else max(0, min(MORNING, minute - AHEAD)))


def _first(rule: dict, minute: int | None, now: float, after: dt.date | None = None) -> dt.date:
    """The next day on which there is still time, later than `after`."""
    day = dt.datetime.fromtimestamp(now, IST).date()
    if after is not None:
        day = max(day, after + dt.timedelta(days=1))
    day = next_day(rule, day)
    return day if at(day, minute) > now else next_day(rule, day + dt.timedelta(days=1))


class Repeats:
    """One person's. `session` is theirs."""

    def __init__(self, session):
        self.s, self.user, self.store = session, session.user, session.sight.store

    def list(self) -> list[dict]:
        rows = self.store.all("SELECT * FROM repeats WHERE tenant = ? AND (by_user = ? OR who = ? OR ? = 1) ORDER BY made_at, repeat_id",
                              (self.user.tenant, self.user.user_id, self.user.user_id, int(self.user.role == "owner")))
        extra = {r["repeat_id"]: r for r in self.store.all("SELECT * FROM repeat_points WHERE tenant = ?", (self.user.tenant,))}
        return [{"id": r["repeat_id"], **_proof(extra.get(r["repeat_id"])), "who": person(r["who"]), "by": person(r["by_user"]), "what": r["what"], "often": loads(r["often"]), "minute": r["minute"],
                 "next": r["next_day"] if not r["stopped"] else None, "stopped": r["stopped"], "may_stop": not r["stopped"] and self._may_stop(r)} for r in rows]

    def _may_stop(self, r: dict) -> bool:
        return self.user.role == "owner" or r["by_user"] == self.user.user_id

    def add(self, who, what, often, send_id, minute=None, points=None, photo=None) -> dict:
        """`send_id` is the phone's own number for this. Sent again with the same one, it is kept once."""
        engine = Jobs(self.s).engine
        if not ready(self.s):
            raise ValueError("handing out jobs is not set up here yet")
        what, often, send_id = text(what, 500), checked(often), checked_id(send_id)
        if about_money(what):
            raise ValueError("this is about paying, and that needs a yes each time. Ask for the money instead")
        if not engine.may_take(who):
            raise ValueError("choose who should do this")
        if minute is not None and (type(minute) is not int or not 0 <= minute < 1440):
            raise ValueError("choose a time of the day")
        extra = proof_for(engine, points, photo)
        from .engine import new_id
        me, now = (self.user.tenant, self.user.user_id), engine.clock.now()
        with self.store.tx():
            old = self.store.one("SELECT repeat_id FROM repeats WHERE tenant = ? AND by_user = ? AND send_id = ?", (*me, send_id))
            if old:
                return {"id": old["repeat_id"], "created": False}
            if self.store.one("SELECT COUNT(*) AS n FROM repeats WHERE tenant = ? AND by_user = ? AND stopped IS NULL", me)["n"] >= MANY:
                raise ValueError(f"there can be {MANY} at most")
            rid, day = new_id("rep"), _first(often, minute, now)
            self.store.run("INSERT INTO repeats (tenant, by_user, repeat_id, send_id, who, what, often, minute, next_day, next_at, made_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (*me, rid, send_id, who, what, dumps(often), minute, day.isoformat(), _begins(day, minute), now))
            if extra:
                self.store.run("INSERT INTO repeat_points (tenant, repeat_id, points, photo) VALUES (?, ?, ?, ?)",
                               (self.user.tenant, rid, dumps(extra.get("points") or []), int("photo" in extra)))
        return {"id": rid, "created": True}

    def stop(self, repeat_id: str) -> None:
        r = self.store.one("SELECT * FROM repeats WHERE tenant = ? AND repeat_id = ?", (self.user.tenant, repeat_id))
        if not r or not (self._may_stop(r) or r["who"] == self.user.user_id):
            raise KeyError("there is no such job")
        if not self._may_stop(r):
            raise AccessDenied("only whoever set this up can stop it, or the owner")
        self.store.run("UPDATE repeats SET stopped = 'stopped' WHERE tenant = ? AND repeat_id = ? AND stopped IS NULL", (self.user.tenant, repeat_id))


def _proof(row: dict | None) -> dict:
    return {"points": loads(row["points"]) if row else [], "photo": bool(row and row["photo"])}


def start_due(everyone) -> list[str]:
    """Hand out what is due, for every client. Called by Engine.tick. Returns the case ids."""
    everyone._all_clients_only("handing out the jobs that come back")
    out = []
    for r in everyone.store.all("SELECT * FROM repeats WHERE stopped IS NULL AND next_at <= ? ORDER BY next_at LIMIT 500", (everyone.clock.now(),)):
        try:
            case_id = _start(everyone.for_tenant(r["tenant"]), r)
        except Exception as e:  # noqa: BLE001 - whatever is wrong with this one, the others must still go out
            print(f"the repeating job {r['repeat_id']}: {type(e).__name__}", flush=True)
            everyone.store.run("UPDATE repeats SET next_at = ? WHERE tenant = ? AND repeat_id = ? AND next_at = ?",
                               (everyone.clock.now() + 3600, r["tenant"], r["repeat_id"], r["next_at"]))
            continue
        if case_id:
            out.append(case_id)
    return out


def _start(engine, r: dict) -> str | None:
    store, now, often = engine.store, engine.clock.now(), loads(r["often"])
    day = dt.date.fromisoformat(r["next_day"])
    key = (r["tenant"], r["repeat_id"], r["next_at"])
    with store.tx():
        if not (engine.may_take(r["who"]) and engine.may_take(r["by_user"])):
            store.run("UPDATE repeats SET stopped = 'left' WHERE tenant = ? AND repeat_id = ? AND next_at = ?", key)
            return None
        after = _first(often, r["minute"], now, day)
        due = at(day, r["minute"])
        skip = due <= now or _still_to_do(engine, r["last_case"])
        if not store.run("UPDATE repeats SET next_day = ?, next_at = ? WHERE tenant = ? AND repeat_id = ? AND next_at = ? AND stopped IS NULL",
                         (after.isoformat(), _begins(after, r["minute"]), *key)) or skip:
            return None  # another worker took it, somebody stopped it, or there is nothing to hand out today
        names = names_of(store, r["tenant"])
        extra = {k: v for k, v in _proof(store.one("SELECT * FROM repeat_points WHERE tenant = ? AND repeat_id = ?", key[:2])).items() if v}
        case_id, _ = engine.start_case(FLOW, {
            "job_id": f"{r['repeat_id']}:{r['next_day']}", "who": r["who"], "what": r["what"], "due_hours": (due - now) / 3600,
            "asked_by": names.get(r["by_user"]) or r["by_user"], **extra}, actor=r["by_user"])
        store.run("UPDATE repeats SET last_case = ? WHERE tenant = ? AND repeat_id = ?", (case_id, *key[:2]))
        return case_id


def _still_to_do(engine, case_id: str | None) -> bool:
    return case_id is not None and any(t["step_id"] in TO_DO and t["status"] in ("ready", "running", "waiting") for t in engine.tasks(case_id))


def person_route(s, method: str, path: str, body: dict) -> tuple | None:
    if path == "/repeats" and method == "GET":
        return 200, {"repeats": Repeats(s).list()}
    if path == "/repeats" and method == "POST":
        made = Repeats(s).add(body.get("who"), body.get("what"), body.get("often"), body.get("send_id"), body.get("minute"), body.get("points"), body.get("photo"))
        return (201 if made["created"] else 200), made
    m = re.fullmatch(r"/repeats/(rep_[0-9a-f]+)/stop", path)
    if m and method == "POST":
        Repeats(s).stop(m[1])
        return 200, {"ok": True}
    return None
