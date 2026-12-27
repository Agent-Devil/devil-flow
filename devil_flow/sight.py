"""Who sees which case. Every list and page a logged-in person gets goes through here.

| level | who                                                                  | sees                                        |
| full  | the owner; our engineer; anyone the owner opened the flow to         | everything, with the whole record           |
| own   | who asked for it, who was asked to decide, who was given a step      | the request, its state and their own part   |
| None  | everyone else at the client                                          | only whether it waits or is settled (card)  |

Someone who only did a step keeps seeing that step. An answer given after they were done with it is not shown to them.

A private flow ("private": true) cannot be opened to anyone. Only the owner has `full`, and someone who does a step
sees that step but not the request. A name typed as the one who asks gives that person no view of it; only the login
that started it does. A case keeps the setting it started with. Our engineer writes the flows, so this protects the
requests that exist, not the ones made after somebody changes the flow.

The engine notes who is involved in `case_people` as it happens. The rule is part of the database query, so a list
that stops at 100 rows stops at 100 rows this person may see.
"""
from __future__ import annotations

from .away import Away
from .lock import needs_lock
from .store import loads

PRIVATE_TITLE = "A private request"
OPEN = ("running", "waiting", "needs_human", "blocked")
ASKER = ("started", "asked")
_IS_PRIVATE = "EXISTS (SELECT 1 FROM private_cases p WHERE p.case_id = c.case_id)"
_IS_OPENED = "EXISTS (SELECT 1 FROM flow_openings o WHERE o.tenant = c.tenant AND o.flow_id = c.flow_id AND o.user_id = ?)"
_COLUMNS = "c.case_id, c.flow_id, c.version, c.tenant, c.case_key, c.status, c.created_at, c.updated_at"


def _involved(parts: tuple = ()) -> str:
    only = f" AND m.part IN ({', '.join('?' * len(parts))})" if parts else ""
    return f"EXISTS (SELECT 1 FROM case_people m WHERE m.case_id = c.case_id AND m.user_id = ?{only})"


def plain(trigger: dict) -> dict:
    """What started the case, without nested data."""
    return {k: v for k, v in trigger.items() if isinstance(v, (str, int, float))}


class Person(dict):
    """A person as the screens get them, so that with_names() can find them again in an answer."""


def person(user_id: str | None, away: dict | None = None, for_: str | None = None) -> Person | None:
    """`away_until` is set while they are away (away.py), `for` when they answer for someone who is. The name and the
    job title are filled in at the very end, by with_names()."""
    return Person(id=user_id, name=None, title=None, away_until=((away or {}).get(user_id) or {}).get("ends_at"),
                  for_name=None, **{"for": for_}) if user_id else None


def with_names(store, tenant: str, answer):
    """Fill in the name and job title of everyone in an answer that goes to a screen."""
    found, todo = [], [answer]
    while todo:
        x = todo.pop()
        if isinstance(x, Person):
            found.append(x)
        elif isinstance(x, dict):
            todo.extend(x.values())
        elif isinstance(x, (list, tuple)):
            todo.extend(x)
    if found:
        names = {r["user_id"]: r for r in store.all("SELECT user_id, name, title FROM profiles WHERE tenant = ?", (tenant,))}
        for p in found:
            known = names.get(p["id"]) or {}
            p.update(name=known.get("name"), title=known.get("title"), for_name=(names.get(p["for"]) or {}).get("name"))
    return answer


def asked_at(row: dict) -> float:
    """When this approval request went out."""
    return row["deadline"] - row["request"].get("timeout_s", 0)


class Sight:
    """One person's view of their client's cases. `engine` is already locked to that client."""

    def __init__(self, engine, user):
        self.engine, self.store, self.user = engine, engine.store, user

    # ------------------------------------------------------------------ the rule

    def _full(self) -> tuple[str, list]:
        if self.user.role == "owner":
            return "1 = 1", []
        if self.user.role == "engineer":
            return f"NOT {_IS_PRIVATE}", []
        return f"({_IS_OPENED} AND NOT {_IS_PRIVATE})", [self.user.user_id]

    def _seen(self) -> tuple[str, list]:
        full, params = self._full()
        return f"({full} OR {_involved()})", [*params, self.user.user_id]

    def level(self, case_id: str) -> str | None:
        return self.levels([case_id]).get(case_id)

    def levels(self, case_ids) -> dict[str, str]:
        """The level for each of these cases this person may see. The others are left out."""
        (full, a), (seen, b) = self._full(), self._seen()
        ids, out = list(dict.fromkeys(case_ids)), {}
        for i in range(0, len(ids), 200):
            part = ids[i:i + 200]
            for r in self.store.all(f"SELECT c.case_id, CASE WHEN {full} THEN 'full' ELSE 'own' END AS level FROM cases c "
                                    f"WHERE c.tenant = ? AND {seen} AND c.case_id IN ({', '.join('?' * len(part))})",
                                    (*a, self.user.tenant, *b, *part)):
                out[r["case_id"]] = r["level"]
        return out

    def private(self, case_id: str) -> bool:
        return self.store.one("SELECT 1 AS x FROM private_cases WHERE case_id = ?", (case_id,)) is not None

    def parts(self, case_id: str) -> set[str]:
        return {r["part"] for r in self.store.all("SELECT part FROM case_people WHERE case_id = ? AND user_id = ?",
                                                  (case_id, self.user.user_id))}

    def may_read_request(self, case_id: str, level: str | None = None) -> bool:
        """Someone who only does a step of a private case does not get to read what was asked."""
        level = level or self.level(case_id)
        return level == "full" or (level == "own" and (not self.private(case_id) or bool(self.parts(case_id) - {"does"})))

    def _only_did_a_step(self, case_id: str, level: str) -> float | None:
        """When this person last got a step of the case, if that is their only part in it."""
        if level == "full":
            return None
        rows = self.store.all("SELECT part, since FROM case_people WHERE case_id = ? AND user_id = ?", (case_id, self.user.user_id))
        return max(r["since"] for r in rows) if rows and all(r["part"] == "does" for r in rows) else None

    # ------------------------------------------------------------------ lists

    def _where(self, status, flow_id, parts) -> tuple[str, list]:
        seen, params = self._seen()
        sql, params = f"FROM cases c WHERE c.tenant = ? AND {seen}", [self.user.tenant, *params]
        if status:
            statuses = (status,) if isinstance(status, str) else tuple(status)
            sql += f" AND c.status IN ({', '.join('?' * len(statuses))})"
            params += statuses
        if flow_id:
            sql += " AND c.flow_id = ?"
            params.append(flow_id)
        if parts:
            sql += f" AND {_involved(parts)}"
            params += [self.user.user_id, *parts]
        return sql, params

    def which(self) -> tuple[str, list]:
        """For find.py: the FROM and WHERE of the cases this person may see (as `c`)."""
        return self._where(None, None, ())

    def cases(self, status=None, flow_id=None, limit: int = 100, parts: tuple = (), oldest_first: bool = False) -> list[dict]:
        """`parts`: only cases where this person has one of these parts (started, asked, decides, does).
        The case key can hold anything from the request, so below `full` it is left out."""
        sql, params = self._where(status, flow_id, parts)
        order = "c.created_at, c.case_id" if oldest_first else "c.created_at DESC, c.case_id"
        rows = self.store.all(f"SELECT {_COLUMNS} {sql} ORDER BY {order} LIMIT ?", (*params, limit))
        levels = self.levels(r["case_id"] for r in rows)
        return [r if levels.get(r["case_id"]) == "full" else {**r, "case_key": None} for r in rows]

    def count(self, status=None, flow_id=None, parts: tuple = ()) -> int:
        sql, params = self._where(status, flow_id, parts)
        return self.store.one(f"SELECT COUNT(*) AS n {sql}", tuple(params))["n"]

    def approvals(self, case_id=None, status=None) -> list[dict]:
        """Requests in the cases this person may see. The facts are for whoever decides, and for `full`."""
        rows = self.engine.approvals(case_id, status)
        levels = self.levels(r["case_id"] for r in rows)
        readable: dict[str, bool] = {}
        until: dict[str, float | None] = {}
        out = []
        for r in rows:
            cid, level = r["case_id"], levels.get(r["case_id"])
            if level is None:
                continue
            asked_me = r["approver"] == self.user.user_id
            if cid not in readable:
                readable[cid] = self.may_read_request(cid, level)
                until[cid] = self._only_did_a_step(cid, level)
            if until[cid] is not None and not (r["decided_at"] and r["decided_at"] <= until[cid]):
                continue
            lock = asked_me and r["status"] == "pending" and needs_lock(self.store, self.user.tenant, r["request"])
            r["request"] = {k: v for k, v in r["request"].items() if k in ("message", "facts", "quorum", "maker", "for", "line", "failed")}
            r["request"]["lock"] = lock
            if not (level == "full" or asked_me):
                for k in ("facts", "line", "failed"):
                    r["request"].pop(k, None)
            if not (readable[cid] or asked_me):
                r["request"].update(message=PRIVATE_TITLE, maker=None)
                r["note"] = None
            out.append(r)
        return out

    # ------------------------------------------------------------------ one case

    def card(self, case_id: str) -> dict:
        """What this person may know about one case. Anyone at the client gets the state, and no more unless they may."""
        case = self.engine.case(case_id)
        level = self.level(case_id)
        rounds = self._last_round(case_id)
        state = _state(case["status"], rounds)
        if level is None:
            return {"case_id": case_id, "sees": "none", "state": state}
        reads = self.may_read_request(case_id, level)
        until = self._only_did_a_step(case_id, level)
        answer = _answer(rounds) if reads else None
        if answer and until is not None and answer["at"] > until:
            answer = None
        waiting = self._with(case_id, rounds)
        away = Away(self.engine).now() if waiting else {}
        stands_for = {r["approver"]: r["request"].get("for") for r in rounds}
        asker = self.store.one("SELECT user_id FROM case_people WHERE case_id = ? AND part = 'started'", (case_id,))
        card = {"case_id": case_id, "sees": level, "state": state, "private": self.private(case_id), "title": self.title(case_id, level),
                "flow": case["flow_id"], "asked_by": person(asker["user_id"]) if asker and reads else None, "asked_at": case["created_at"],
                "updated_at": case["updated_at"], "with": [person(who, away, stands_for.get(who)) for who in waiting],
                "since": min(waiting.values()) if waiting else None, "answer": answer, "due": self._due(case_id, waiting),
                "originals": self.store.one("SELECT COUNT(*) AS n FROM originals WHERE case_id = ? AND erased_at IS NULL", (case_id,))["n"] if reads else 0}
        parts = self.parts(case_id)
        mine = next((r for r in rounds if r["approver"] == self.user.user_id), None)
        if rounds and (level == "full" or mine):
            asked = (mine or rounds[0])["request"]
            card.update(facts=asked.get("facts") or {}, line=asked.get("line"), failed=asked.get("failed") or [])
        elif level == "full" or parts & set(ASKER):
            card["facts"] = plain(case["trigger"])
        return card

    def _due(self, case_id: str, waiting: dict) -> float | None:
        """The day someone promised or was given, for what it waits for now."""
        rows = self.store.all("SELECT d.holder, d.due_at FROM duties d JOIN tasks t ON t.case_id = d.case_id AND t.step_id = d.step_id "
                              "WHERE d.case_id = ? AND d.due_at IS NOT NULL AND t.status = 'waiting'", (case_id,)) if waiting else []
        return min((r["due_at"] for r in rows if r["holder"] in waiting), default=None)

    def title(self, case_id: str, level: str | None = None) -> str:
        """The request in words: what the approver was asked, else the last task given to a person, else the flow's name."""
        level = level or self.level(case_id)
        reads = self.may_read_request(case_id, level)
        own_step = self._only_did_a_step(case_id, level) is not None
        if reads and not own_step:
            rounds = self._last_round(case_id)
            if rounds and rounds[0]["request"].get("message"):
                return rounds[0]["request"]["message"]
        for e in reversed(self.engine.journal(case_id)):
            if e["kind"] == "step_waiting" and e["data"].get("title") and (
                    reads and not own_step or e["data"].get("assignee") == self.user.user_id):
                return e["data"]["title"]
        return self.engine.case(case_id)["flow_id"].replace("_", " ") if reads else PRIVATE_TITLE

    def _last_round(self, case_id: str) -> list[dict]:
        """The newest group of people who were asked for a yes in this case."""
        rows = self.engine.approvals(case_id)
        if not rows:
            return []
        last = max(rows, key=lambda r: (r["deadline"], r["round"]))
        return [r for r in rows if (r["step_id"], r["round"]) == (last["step_id"], last["round"])]

    def _with(self, case_id: str, rounds: list[dict]) -> dict[str, float]:
        """The people it waits for now, and since when."""
        waiting = {r["approver"]: asked_at(r) for r in rounds if r["status"] == "pending"}
        open_steps = {t["step_id"] for t in self.engine.tasks(case_id) if t["status"] == "waiting"}
        given = {e["step_id"]: e for e in self.engine.journal(case_id) if e["kind"] == "step_waiting" and e["step_id"] in open_steps} if open_steps else {}
        for e in given.values():
            if e["data"].get("assignee"):
                waiting.setdefault(e["data"]["assignee"], e["ts"])
        return waiting


def _answer(rounds: list[dict]) -> dict | None:
    if any(r["status"] == "pending" for r in rounds):
        return None
    given = [r for r in rounds if r["status"] in ("approved", "rejected")]
    if not given:
        return None
    r = next((r for r in given if r["status"] == "rejected"), None) or max(given, key=lambda r: r["decided_at"])
    return {"by": person(r["approver"], for_=r["request"].get("for")), "yes": r["status"] == "approved", "note": r["note"], "at": r["decided_at"]}


def _state(status: str, rounds: list[dict]) -> str:
    if status == "completed":
        answer = _answer(rounds)
        return "finished" if answer is None else "approved" if answer["yes"] else "refused"
    return {"running": "working", "waiting": "waiting", "cancelled": "cancelled"}.get(status, "stuck")


def note_people_of_old_cases(store) -> None:
    """Fill `case_people` for cases from before it existed."""
    add = ("INSERT INTO case_people (tenant, case_id, user_id, part, step_id, since) VALUES (?, ?, ?, ?, ?, ?) "
           "ON CONFLICT DO NOTHING")
    for r in store.all("SELECT tenant, case_id, step_id, kind, actor, data, ts FROM journal WHERE kind IN ('case_started', 'step_waiting')"):
        who, part = (r["actor"], "started") if r["kind"] == "case_started" else (loads(r["data"]).get("assignee"), "does")
        if who and isinstance(who, str):
            store.run(add, (r["tenant"], r["case_id"], who, part, r["step_id"] or "", r["ts"]))
    for r in store.all("SELECT tenant, case_id, step_id, approver, deadline FROM approvals"):
        store.run(add, (r["tenant"], r["case_id"], r["approver"], "decides", r["step_id"], r["deadline"]))
