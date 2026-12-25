"""One line that arrives by itself: how much waits for this person today.

    GET  /morning    {on, minute, week, reach}      this person's own
    POST /morning    {on, minute?, week?}           `minute` of the day in India, `week` as days with Monday 0

"Waiting for you: 3. Late: 1. New answers: 2. Open the app." The full lists stay in the app (screen.py,
day_sheet.py, catch_up.py); this only says when a look is worth it.

* Off until the person switches it on, and only for themselves. Nobody else can see whether they did.
* It has numbers and no words: no names, no titles. So it says nothing about a private request to whoever holds the phone.
* At most one a day. Nothing is sent when nothing is there, while the person is away, or when the hour is long gone after
  an outage, and one that could not go out in two hours is dropped.
* It goes where the company's settings already reach them (config.people). Nobody can type an address here.
* WhatsApp lets a business write first only with a text that Meta approved. TEXT is that text, with its three numbers.
  Without the name of an approved one, in
  DEVIL_FLOW_WA_MORNING, no line goes out by WhatsApp, and `reach` is false for whoever has nothing else.
"""
from __future__ import annotations

import datetime as dt
import os

from .contacts import contact
from .discovery.when import IST
from .often import at, checked, next_day
from .store import dumps, loads

TEXT = "Waiting for you: {}. Late: {}. New answers: {}. Open the app."
EIGHT = 8 * 60
WORKDAYS = [0, 1, 2, 3, 4, 5]
STALE = 2 * 3600  # after that it is no morning line any more
LOOK_BACK = 20  # the newest requests whose settings are searched for an address


def _reach(engine, who: str) -> dict | None:
    """{channel, address, template?} from the newest settings that name this person, or None."""
    for r in engine.store.all("SELECT config FROM cases WHERE tenant = ? AND dry_run = 0 ORDER BY created_at DESC LIMIT ?", (engine.tenant, LOOK_BACK)):
        found = contact(loads(r["config"]), who)
        if not found or not found.get("address"):
            continue
        channel, template = found.get("channel", "console"), os.environ.get("DEVIL_FLOW_WA_MORNING")
        if channel == "console" or channel == "whatsapp" and not template:  # nobody reads the console
            return None
        return {"channel": channel, "address": found["address"], **({"template": template} if channel == "whatsapp" else {})}
    return None


def counts(session) -> dict:
    """What waits for this person, how much of it is late, and what they haven't read yet. From the same lists that the
    start page shows (screen.py), so that the two never say different numbers."""
    from .screen import data
    page = data(session)
    work = [t for t in page["stuck"] if t["mine"]]
    return {"waiting": len(page["mine"]) + len(work) + len(session.questions.open()["for_me"]),
            "late": sum(bool(t["due"]) and t["due"] < session._engine.clock.now() for t in work), "new": len(session.news(unseen=True))}


def _next(week: list[int], minute: int, now: float) -> float:
    day = next_day({"week": week}, dt.datetime.fromtimestamp(now, IST).date())
    return at(day, minute) if at(day, minute) > now else at(next_day({"week": week}, day + dt.timedelta(days=1)), minute)


class Morning:
    """One person's own switch. `engine` is locked to their client."""

    def __init__(self, engine, user):
        self.engine, self.store, self.user = engine, engine.store, user

    def show(self) -> dict:
        r = self.store.one("SELECT is_on, minute, week FROM mornings WHERE tenant = ? AND user_id = ?", (self.user.tenant, self.user.user_id))
        return {"on": bool(r and r["is_on"]), "minute": r["minute"] if r else EIGHT, "week": loads(r["week"]) if r else WORKDAYS,
                "reach": _reach(self.engine, self.user.user_id) is not None}

    def set(self, on, minute=None, week=None) -> dict:
        if not isinstance(on, bool):
            raise ValueError("on must be true or false")
        if not on:
            # the row stays, because it knows whether today's line has gone out
            self.store.run("UPDATE mornings SET is_on = 0 WHERE tenant = ? AND user_id = ?", (self.user.tenant, self.user.user_id))
            return self.show()
        now = self.show()
        minute, week = now["minute"] if minute is None else minute, checked({"week": now["week"] if week is None else week})["week"]
        if type(minute) is not int or not 0 <= minute < 1440:
            raise ValueError("choose a time of the day")
        if not now["reach"]:
            raise ValueError("no messages can reach you outside the app yet")
        self.store.run("INSERT INTO mornings (tenant, user_id, is_on, minute, week, next_at) VALUES (?, ?, 1, ?, ?, ?) ON CONFLICT (tenant, user_id) "
                       "DO UPDATE SET is_on = 1, minute = excluded.minute, week = excluded.week, next_at = excluded.next_at",
                       (self.user.tenant, self.user.user_id, minute, dumps(week), _next(week, minute, self.engine.clock.now())))
        return self.show()


def forget_person(store, tenant: str, user_id: str) -> None:
    store.run("DELETE FROM mornings WHERE tenant = ? AND user_id = ?", (tenant, user_id))


def send_due(everyone) -> int:
    """Queue the lines whose time has come, for every client. Called by Engine.tick. Returns how many."""
    everyone._all_clients_only("the morning lines")
    sent = 0
    for r in everyone.store.all("SELECT * FROM mornings WHERE is_on = 1 AND next_at <= ? ORDER BY next_at LIMIT 500", (everyone.clock.now(),)):
        try:
            sent += _send(everyone, r)
        except Exception as e:  # noqa: BLE001 - whatever is wrong with this one, the others must still go out
            print(f"a morning line for {r['tenant']}: {type(e).__name__}", flush=True)
            everyone.store.run("UPDATE mornings SET next_at = ? WHERE tenant = ? AND user_id = ? AND next_at = ?",
                               (everyone.clock.now() + 600, r["tenant"], r["user_id"], r["next_at"]))
    return sent


def _send(everyone, r: dict) -> bool:
    from .access import Session, User
    from .away import Away
    engine = everyone.for_tenant(r["tenant"])
    store, now, who = engine.store, engine.clock.now(), r["user_id"]
    with store.tx():
        if not store.run("UPDATE mornings SET next_at = ? WHERE tenant = ? AND user_id = ? AND next_at = ? AND is_on = 1",
                         (_next(loads(r["week"]), r["minute"], now), r["tenant"], who, r["next_at"])):
            return False  # another worker was first, or the person has just changed it
        if now - r["next_at"] > STALE or who in Away(engine).now():
            return False
        today = dt.datetime.fromtimestamp(now, IST).date().isoformat()
        role = store.one("SELECT role FROM users WHERE tenant = ? AND user_id = ?", (r["tenant"], who))["role"]
        to, c = _reach(engine, who), counts(Session(everyone, User(r["tenant"], who, role)))
        if r["last_day"] == today or not to or not (c["waiting"] or c["new"]):
            return False
        numbers = [c["waiting"], c["late"], c["new"]]
        store.run("UPDATE mornings SET last_day = ? WHERE tenant = ? AND user_id = ?", (today, r["tenant"], who))
        engine.enqueue_message(None, to["channel"], to["address"], {"kind": "morning", "text": TEXT.format(*numbers), "numbers": numbers,
                                                                    **({"template": to["template"]} if "template" in to else {})})
        return True
