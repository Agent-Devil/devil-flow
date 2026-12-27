"""Timers: start a flow for every hour (or day, or 15 minutes) without anyone asking.

    Timers(engine).add("kaveri", "data_sync", every_minutes=60, config={...})
    python -m devil_flow timer add kaveri data_sync --every 60 --config kaveri.json

Time is cut into windows that follow each other with no gap: 10:00-11:00, 11:00-12:00 ... When a window is over
(plus ``wait_minutes``, so late records can arrive), the flow starts with this trigger:

    {"window": "2026-12-23T10:00Z", "since": "2026-12-23T10:00:00Z", "until": "2026-12-23T11:00:00Z", "early": "2026-12-23T09:58:00Z"}

`early` is a little before the window. A flow that may see a row twice asks from there: some systems leave out what
happened exactly at the moment asked for, and their clock is not ours.

* No window is missed. The timer remembers the next window, not the last time it looked, so after an outage or a
  pause it starts every window it owes, oldest first, a few at a time (``MAX_AT_ONCE``).
* No window is started twice. Starting the case and moving the timer on are one database transaction, and only
  one worker can move it.
* One broken timer does not hold up the others. Its error is kept, the ops contact is told once, and the same
  window is tried again at the next tick.

``Engine.tick`` runs this, so any running worker keeps the timers going. The settings a case needs (people,
addresses) are stored with the timer; keys and passwords belong in the secrets, not here.
"""
from __future__ import annotations

import datetime as dt
import json

from .contacts import ops
from .store import check_tenant, dumps, loads

EARLY = 120  # seconds
MAX_AT_ONCE = 24  # windows one timer may start per tick, so a long outage does not flood the other systems


def stamp(ts: float, seconds: bool = False) -> str:
    """With seconds where another system reads it: some refuse a time without them (RFC 3339 wants them)."""
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ" if seconds else "%Y-%m-%dT%H:%MZ")


def parse_start(text: str) -> float:
    """'2026-12-23T00:00+05:30' -> seconds. The offset is required: a bare time could mean UTC or India time."""
    when = dt.datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ValueError("give the start with its time zone, for example 2026-12-23T00:00+05:30")
    return when.timestamp() // 60 * 60


def _whole(name: str, value, least: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < least:
        raise ValueError(f"{name} must be a whole number, {least} or more")
    return value


class Timers:
    def __init__(self, engine):
        self.engine = engine

    def add(self, tenant: str, flow_id: str, every_minutes: int, config: dict | None = None, start: str | None = None,
            wait_minutes: int = 5, name: str | None = None) -> dict:
        """Add a timer, or change the one with this name (it then goes on from the same window unless start is given).
        start is the beginning of the first window; without it, the window we are in now is the first."""
        eng = self.engine.for_tenant(check_tenant(tenant))
        every = _whole("every_minutes", every_minutes, 1) * 60
        wait = _whole("wait_minutes", wait_minutes, 0) * 60
        if config is not None and not isinstance(config, dict):
            raise ValueError("config must be a JSON object")
        eng.flow(flow_id)  # KeyError if this client has no such flow
        name = name or flow_id
        now = eng.clock.now()
        with eng.store.tx():
            old = self._row(eng, tenant, name)
            if start is not None:
                next_from = parse_start(start)
            elif old:
                next_from = old["next_from"]
            else:
                next_from = now // every * every
            eng.store.run("DELETE FROM timers WHERE tenant = ? AND name = ?", (tenant, name))
            eng.store.run("INSERT INTO timers (tenant, name, flow_id, every_s, wait_s, next_from, config, active, created_at) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
                          (tenant, name, flow_id, every, wait, next_from, dumps(config or {}), now))
            return self._row(eng, tenant, name)

    def list(self, tenant: str | None = None) -> list[dict]:
        if tenant:
            return self.engine.for_tenant(tenant).store.all("SELECT * FROM timers WHERE tenant = ? ORDER BY name", (tenant,))
        self.engine._all_clients_only("listing every client's timers")
        return self.engine.store.all("SELECT * FROM timers ORDER BY tenant, name")

    def pause(self, tenant: str, name: str) -> bool:
        return self._set_active(tenant, name, 0)

    def resume(self, tenant: str, name: str) -> bool:
        """Go on from the window it was paused at, so the hours in between are caught up."""
        return self._set_active(tenant, name, 1)

    def remove(self, tenant: str, name: str) -> bool:
        store = self.engine.for_tenant(tenant).store
        return bool(store.run("DELETE FROM timers WHERE tenant = ? AND name = ?", (tenant, name)))

    def start_due(self) -> list[str]:
        """Start a case for every window that is over. Returns the case ids."""
        self.engine._all_clients_only("running the timers")
        due = self.engine.store.all(
            "SELECT tenant, name FROM timers WHERE active = 1 AND next_from + every_s + wait_s <= ? ORDER BY next_from",
            (self.engine.clock.now(),))
        started = []
        for t in due:
            eng = self.engine.for_tenant(t["tenant"])
            try:
                for _ in range(MAX_AT_ONCE):
                    case_id = self._start_next(eng, t["tenant"], t["name"])
                    if case_id is None:
                        break
                    started.append(case_id)
            except Exception as e:  # noqa: BLE001 - whatever is wrong with this timer, the others must still run
                self._failed(eng, t["tenant"], t["name"], f"{type(e).__name__}: {e}"[:500])
        return started

    # ------------------------------------------------------------------ inside

    @staticmethod
    def _row(eng, tenant: str, name: str) -> dict | None:
        return eng.store.one("SELECT * FROM timers WHERE tenant = ? AND name = ?", (tenant, name))

    def _set_active(self, tenant: str, name: str, active: int) -> bool:
        store = self.engine.for_tenant(tenant).store
        return bool(store.run("UPDATE timers SET active = ? WHERE tenant = ? AND name = ?", (active, tenant, name)))

    def _start_next(self, eng, tenant: str, name: str) -> str | None:
        """Start the timer's next window if it is over. Moving the timer on and starting the case succeed together."""
        with eng.store.tx():
            t = self._row(eng, tenant, name)
            if not t or not t["active"] or t["next_from"] + t["every_s"] + t["wait_s"] > eng.clock.now():
                return None
            since, until = t["next_from"], t["next_from"] + t["every_s"]
            moved = eng.store.run(
                "UPDATE timers SET next_from = ?, last_error = NULL WHERE tenant = ? AND name = ? AND active = 1 AND next_from = ?",
                (until, tenant, name, since))
            if not moved:
                return None  # another worker took this window
            trigger = {"window": stamp(since), "since": stamp(since, True), "until": stamp(until, True), "early": stamp(since - EARLY, True)}
            return eng.start_case(t["flow_id"], trigger, config=loads(t["config"]), actor=f"timer:{name}")[0]

    def _failed(self, eng, tenant: str, name: str, error: str) -> None:
        with eng.store.tx():
            t = self._row(eng, tenant, name)
            if t is None or t["last_error"] == error:
                return  # the ops contact already knows
            eng.store.run("UPDATE timers SET last_error = ? WHERE tenant = ? AND name = ?", (error, tenant, name))
            to = ops(loads(t["config"]))
            if to:
                eng.enqueue_message(None, *to, {
                    "kind": "alert", "text": f"The timer '{name}' could not start {t['flow_id']} for {stamp(t['next_from'])}: {error}"})


def add_commands(add, make_engine) -> None:
    def timer(a):
        timers = Timers(make_engine(a))
        if a.action == "list":
            for t in timers.list(a.tenant):
                print(f"{t['tenant']:<16} {t['name']:<20} {t['flow_id']:<20} every {t['every_s'] / 60:g} min  "
                      f"{'on' if t['active'] else 'paused':<7} next window {stamp(t['next_from'])}"
                      + (f"  ERROR {t['last_error']}" if t["last_error"] else ""))
            return
        if not a.tenant or not a.flow:
            raise SystemExit("say which client and which flow (or timer name)")
        if a.action == "add":
            if a.every is None:
                raise SystemExit("say how often, in minutes: --every 60")
            config = None
            if a.config:
                with open(a.config, encoding="utf-8") as fh:
                    config = json.load(fh)
            try:
                t = timers.add(a.tenant, a.flow, a.every, config, a.start, a.wait, a.name)
            except (KeyError, ValueError) as e:
                raise SystemExit(str(e.args[0]))
            print(f"timer {t['name']} is on; its next window starts at {stamp(t['next_from'])}")
        else:
            done = getattr(timers, a.action)(a.tenant, a.name or a.flow)
            print("ok" if done else "no such timer")

    sp = add("timer", timer, "start a flow for every hour (or any number of minutes) by itself")
    sp.add_argument("action", choices=["add", "list", "pause", "resume", "remove"])
    sp.add_argument("tenant", nargs="?")
    sp.add_argument("flow", nargs="?")
    sp.add_argument("--name", help="needed only for a second timer on the same flow")
    sp.add_argument("--every", type=int, help="length of a window in minutes")
    sp.add_argument("--wait", type=int, default=5, help="minutes to wait after a window ends, for late records")
    sp.add_argument("--start", help="start of the first window with its time zone, e.g. 2026-12-23T00:00+05:30. Without it "
                    "windows are cut in UTC, so a daily timer's day runs from 5:30 am to 5:30 am in India")
    sp.add_argument("--config", help="tenant config JSON file")
