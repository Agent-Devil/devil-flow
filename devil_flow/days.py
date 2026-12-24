"""How the last five weeks went, day by day: how many things were due, and how many were finished.

    due    tasks with a time, on the day they had to be done by in the end (a new date moves them). Tasks to which nobody
           gave a time are left out, and so are cancelled ones that were never done
    done   tasks finished and requests answered, by whoever did it, on the day they did

So on a day more can be done than was due. Counts only: no names, no order of people, nothing about what it was.

A person sees their own numbers and those of the teams they are in, the owner those of every team. A team is a role
(rooms.py). Its numbers come only when it has at least four people, and only when nobody can work out from all the teams
on the same page, by adding and subtracting, what one person did. (What two people did together can sometimes follow.)

What this does not stop: a team's old days are counted with the people who are in it today. So an owner who puts
someone into a team, and compares the page before and after, sees what that one person adds.
"""
from __future__ import annotations

import datetime as dt

from .duties import FARTHEST, end_of_day
from .rooms import not_ours, people_of
from .savings import IST
from .store import loads

DAYS = 35
FEWEST = 4
_PRIME = 2**61 - 1


def gives_away(teams: list[set], me: str) -> bool:
    """Do the sums of these teams, and my own numbers, tell what one other person did? Two who are always in the
    same teams count too. People who are in exactly
    the same teams can't be told apart, so each such group is one unknown. A group's sum follows from the teams if,
    after solving the equations, one line is left with that group alone."""
    groups: dict[tuple, int] = {}
    for p in set().union(*teams) - {me}:
        key = tuple(p in t for t in teams)
        groups[key] = groups.get(key, 0) + 1
    few = [n < 3 for n in groups.values()]
    lines = [[int(key[i]) for key in groups] for i in range(len(teams))]
    top = 0
    for col in range(len(groups)):
        at = next((i for i in range(top, len(lines)) if lines[i][col]), None)
        if at is None:
            continue
        lines[top], lines[at] = lines[at], lines[top]
        inverse = pow(lines[top][col], -1, _PRIME)
        lines[top] = [x * inverse % _PRIME for x in lines[top]]
        for i, line in enumerate(lines):
            if i != top and line[col]:
                lines[i] = [(x - line[col] * y) % _PRIME for x, y in zip(line, lines[top])]
        top += 1
    return any(few[line.index(1)] for line in lines[:top] if sum(map(bool, line)) == 1)


def _day(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, IST).date().isoformat()


class Days:
    """`engine` is locked to the person's client."""

    def __init__(self, engine, user):
        not_ours(user)
        self.engine, self.store, self.user = engine, engine.store, user

    def show(self) -> dict:
        today = dt.datetime.fromtimestamp(self.engine.clock.now(), IST).date()
        days = [(today - dt.timedelta(days=i)).isoformat() for i in reversed(range(DAYS))]
        due, done = self._count(set(days), dt.datetime.combine(today - dt.timedelta(days=DAYS - 1), dt.time(), IST).timestamp())

        def line(count, who):
            return [sum(count.get((p, d), 0) for p in who) for d in days]
        teams = [{"id": t["role_id"], "name": t["name"], "people": len(who),
                  "due": line(due, who) if shown else None, "done": line(done, who) if shown else None} for t, who, shown in self._teams()]
        return {"days": days, "me": {"due": line(due, [self.user.user_id]), "done": line(done, [self.user.user_id])}, "teams": teams}

    def _teams(self) -> list[tuple]:
        inside = {k: set(v) for k, v in people_of(self.store, self.user.tenant).items()}
        rows = self.store.all("SELECT role_id, name FROM chat_roles WHERE tenant = ? ORDER BY everyone DESC, made_at, role_id", (self.user.tenant,))
        mine = [r for r in rows if inside[r["role_id"]] and (self.user.role == "owner" or self.user.user_id in inside[r["role_id"]])]
        shown: list[set] = []
        for r in sorted(mine, key=lambda r: -len(inside[r["role_id"]])):  # the largest first
            who = inside[r["role_id"]]
            if len(who) >= FEWEST and who not in shown and not gives_away([*shown, who], self.user.user_id):
                shown.append(who)
        return [(r, inside[r["role_id"]], inside[r["role_id"]] in shown) for r in mine]

    def _count(self, days: set[str], start: float) -> tuple[dict, dict]:
        """(person, day) -> how many were due, and how many were done."""
        tenant, due, done = self.user.tenant, {}, {}

        def add(count, who, day):
            if day in days:
                count[(who, day)] = count.get((who, day), 0) + 1
        tasks: dict[tuple, dict] = {}
        for e in self.store.all("SELECT j.case_id, j.step_id, j.ts, j.kind, j.actor, j.data, t.status FROM journal j JOIN cases c ON c.case_id = j.case_id "
                                "JOIN tasks t ON t.case_id = j.case_id AND t.step_id = j.step_id WHERE j.tenant = ? AND c.dry_run = 0 "
                                "AND j.kind IN ('step_waiting', 'new_date') AND j.ts >= ? ORDER BY j.case_id, j.n", (tenant, start - FARTHEST)):
            data, key = loads(e["data"]), (e["case_id"], e["step_id"])
            if e["kind"] == "new_date":
                if key in tasks:
                    tasks[key]["due"] = end_of_day(data["day"])
            elif data.get("assignee"):
                was = tasks.get(key) if data.get("from") else None  # handed on: the date goes along, unless it was over (duties.py)
                time = data.get("due") if was is None else was["due"] if was["due"] and was["due"] >= e["ts"] else None
                tasks[key] = {"who": data["assignee"], "due": time, "counts": e["status"] in ("waiting", "done")}
        for t in tasks.values():
            if t["due"] and t["counts"]:
                add(due, t["who"], _day(t["due"]))
        for e in self.store.all("SELECT j.case_id, j.step_id, j.ts, j.kind, j.actor FROM journal j JOIN cases c ON c.case_id = j.case_id "
                                "WHERE j.tenant = ? AND c.dry_run = 0 AND j.kind IN ('step_succeeded', 'approval_given') AND j.actor IS NOT NULL AND j.ts >= ?", (tenant, start)):
            if e["kind"] == "approval_given" or (e["case_id"], e["step_id"]) in tasks:
                add(done, e["actor"], _day(e["ts"]))
        return due, done
