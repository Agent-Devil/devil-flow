"""The Day Sheet: what needs the owner or a lead this morning, in at most seven lines.

    GET  /day-sheet           {"lines": [...], "more": 0, "keeps_happening": {...} or None}
    POST /day-sheet/opened    the page says that it was read; what to know next time starts from here

An empty list means "Nothing needs you today". The most pressing kind comes first, and within a kind the oldest. Several
cases stuck at the same step are one line, so an outage doesn't fill the sheet.

| kind       | what it says                                                         | who sees it              |
| stuck      | a step failed and a person has to fix it                             | owner; leads, if opened  |
| left       | work still waits for someone who has left                            | owner                    |
| late       | someone was reminded, or their day is over, and it still waits       | owner; leads, their part |
| yours      | what waits for the reader                                            | only the reader          |
| no_cover   | someone who approves is away, now or within three days, with nobody  | owner                    |
| rules      | a private flow is new or was changed; who decides in a flow, or up to how much, was changed | owner |
| joined     | who was let in by someone else; stays until the owner knows them     | owner                    |

A lead doesn't read here that things wait for the owner. Staff get no sheet: they have their own list. Nothing here
counts who is slow, and a line is gone when the work is done.

"This keeps happening" is one thing for the owner: the step that got stuck in the most requests in 30 days, from three on.
"""
from __future__ import annotations

from .away import Away
from .errors import AccessDenied
from .leaving import Leaving
from .sight import person
from .signin import SignIn
from .store import SHARED, loads

DAY = 86400
MOST = 7
SOON = 3 * DAY
KEEPS, KEEPS_DAYS = 3, 30
FIRST_LOOK = 7 * DAY  # how far back the first sheet looks for what is new
SHOWN_CASES = 20


class DaySheet:
    """One reader's sheet. `everyone` is the engine for all clients; the rest is locked to the reader's client."""

    def __init__(self, everyone, user, sight):
        if user.role not in ("owner", "manager"):
            raise AccessDenied("the day sheet is for the owner and the leads")
        self.engine, self.store = everyone.for_tenant(user.tenant), everyone.for_tenant(user.tenant).store
        self.user, self.sight, self._signin = user, sight, SignIn(everyone)
        self.boss = user.role == "owner"

    def show(self) -> dict:
        lines = self._stuck()
        lines += self._left() if self.boss else []
        lines += self._late() + self._yours()
        lines += self._no_cover() + self._rules() + self._joined() if self.boss else []
        return {"lines": lines[:MOST], "more": max(0, len(lines) - MOST), "keeps_happening": self._keeps() if self.boss else None}

    def opened(self) -> None:
        self._signin.sheet_opened(self.user.tenant, self.user.user_id)

    # ------------------------------------------------------------------ lines

    def _line(self, kind: str, found: list[dict], who: str | None = None, **more) -> dict:
        """`found`: the cases of this line, with since when. One case has a title; for several the page names the flow."""
        found = sorted(found, key=lambda f: f["since"])
        ids = list(dict.fromkeys(f["case_id"] for f in found))
        return {"kind": kind, "count": len(found), "since": found[0]["since"], "who": person(who), "cases": ids[:SHOWN_CASES],
                "title": self.sight.title(ids[0]) if len(ids) == 1 else None, **more}

    def _grouped(self, kind: str, rows: list[dict], by) -> list[dict]:
        groups: dict[tuple, list] = {}
        for r in rows:
            groups.setdefault(by(r), []).append(r)
        return sorted((self._line(kind, g, g[0].get("who"), flow=g[0]["flow_id"], step=g[0]["step_id"]) for g in groups.values()),
                      key=lambda x: x["since"])

    def _visible(self, rows: list[dict], only_full: bool = False) -> list[dict]:
        levels = self.sight.levels(r["case_id"] for r in rows)
        return [r for r in rows if levels.get(r["case_id"]) in (("full",) if only_full else ("full", "own"))]

    def _stuck(self) -> list[dict]:
        rows = self.store.all("SELECT t.case_id, t.step_id, c.flow_id, COALESCE((SELECT MAX(j.ts) FROM journal j WHERE j.case_id = t.case_id "
                              "AND j.step_id = t.step_id AND j.kind = 'step_failed'), c.updated_at) AS since FROM tasks t "
                              "JOIN cases c ON c.case_id = t.case_id WHERE c.tenant = ? AND c.dry_run = 0 AND c.status IN ('needs_human', 'blocked') "
                              "AND t.status IN ('needs_human', 'blocked') ORDER BY c.updated_at LIMIT 500", (self.user.tenant,))
        return self._grouped("stuck", self._visible(rows, only_full=True), lambda r: (r["flow_id"], r["step_id"]))

    def _left(self) -> list[dict]:
        out: dict[str, list] = {}
        for w in Leaving(self.engine).left_behind():
            out.setdefault(w["who"], []).append({"case_id": w["case_id"], "since": self.engine.case(w["case_id"])["created_at"]})
        return [self._line("left", found, who) for who, found in out.items()]

    def _late(self) -> list[dict]:
        """Whoever was reminded in vain, or whose own day is over. One line for each person."""
        now = self.engine.clock.now()
        rows = self.store.all("SELECT d.case_id, d.step_id, d.holder AS who, c.flow_id, COALESCE(d.due_at, d.chase_at) AS since FROM duties d "
                              "JOIN cases c ON c.case_id = d.case_id JOIN tasks t ON t.case_id = d.case_id AND t.step_id = d.step_id "
                              "WHERE d.tenant = ? AND c.dry_run = 0 AND t.status = 'waiting' AND (d.next IS NULL OR d.due_at < ?) "
                              "ORDER BY since LIMIT 500", (self.user.tenant, now))
        users = {p["user_id"]: p["role"] for p in self.store.all("SELECT user_id, role FROM users WHERE tenant = ?", (self.user.tenant,))}
        gone = {r["user_id"] for r in self.store.all("SELECT user_id FROM former_users WHERE tenant = ?", (self.user.tenant,))}
        hidden = {self.user.user_id, *gone} | ({u for u, role in users.items() if role == "owner"} if not self.boss else set())
        rows = [r for r in self._visible([r for r in rows if r["who"] not in hidden]) if self._still_has(r)]
        out: dict[str, list] = {}
        for r in rows:
            out.setdefault(r["who"], []).append(r)
        return sorted((self._line("late", found, who) for who, found in out.items()), key=lambda x: x["since"])

    def _still_has(self, r: dict) -> bool:
        return self.engine.assignee(r["case_id"], r["step_id"]) == r["who"] or self.store.one(
            "SELECT 1 AS x FROM approvals WHERE case_id = ? AND step_id = ? AND approver = ? AND status = 'pending'",
            (r["case_id"], r["step_id"], r["who"])) is not None

    def _yours(self) -> list[dict]:
        me = self.user.user_id
        found = [{"case_id": r["case_id"], "since": r["deadline"] - r["request"].get("timeout_s", 0)} for r in Away(self.engine).pending(me)]
        found += [{"case_id": t["case_id"], "since": self.engine.case(t["case_id"])["updated_at"]} for t in Leaving(self.engine).tasks(me)]
        return [self._line("yours", found)] if found else []

    def _no_cover(self) -> list[dict]:
        now, away = self.engine.clock.now(), Away(self.engine).list()
        out = []
        for a in away:
            if a["starts_at"] <= now + SOON and not a["stand_in"] and not self.engine.lost_the_right(self.user.tenant, a["user_id"]):
                found = [{"case_id": r["case_id"], "since": a["starts_at"]} for r in Away(self.engine).pending(a["user_id"])]
                out.append({"kind": "no_cover", "count": len(found), "since": a["starts_at"], "until": a["ends_at"], "who": person(a["user_id"]),
                            "cases": [f["case_id"] for f in found][:SHOWN_CASES], "title": None})
        return out

    def _since(self) -> float:
        """When this reader last had a sheet open, on a day before today."""
        now = self.engine.clock.now()
        return max(self._signin.sheet_before(self.user.tenant, self.user.user_id) or 0, now - FIRST_LOOK)

    def _rules(self) -> list[dict]:
        rows = self.store.all("SELECT tenant, flow_id, version, doc, published_at, published_by FROM flows WHERE tenant IN (?, ?) AND published_at > ? "
                              "ORDER BY published_at", (self.user.tenant, SHARED, self._since()))
        out = {}
        for r in rows:
            before = self.store.one("SELECT doc FROM flows WHERE tenant = ? AND flow_id = ? AND version = ?", (r["tenant"], r["flow_id"], r["version"] - 1))
            old, new = loads(before["doc"]) if before else {}, loads(r["doc"])
            was, now, decides = old.get("private") is True, new.get("private") is True, bool(old) and _deciding(old) != _deciding(new)
            if decides and r["tenant"] == SHARED:  # a flow from the library matters to who uses it
                decides = self.store.one("SELECT 1 AS x FROM cases WHERE tenant = ? AND flow_id = ? LIMIT 1", (self.user.tenant, r["flow_id"])) is not None
            if was or now or decides:
                seen = out.get(r["flow_id"])
                out[r["flow_id"]] = {"kind": "rules", "count": 1, "since": r["published_at"], "who": person(r["published_by"]), "cases": [], "title": None,
                                     "flow": r["flow_id"], "new": before is None or bool(seen and seen["new"]),
                                     "opened_up": (was or bool(seen and seen["opened_up"])) and not now,
                                     "decides": decides or bool(seen and seen["decides"])}
        return list(out.values())

    def _joined(self) -> list[dict]:
        """Who a manager let in. The line goes when the owner says they know them (POST /people/{id}/known)."""
        return [{"kind": "joined", "count": 1, "since": r["at"], "who": person(r["user_id"]), "by": person(r["by_user"]), "cases": [], "title": None}
                for r in self._signin.vouched(self.user.tenant)]

    def _keeps(self) -> dict | None:
        row = self.store.one("SELECT c.flow_id, j.step_id, COUNT(DISTINCT j.case_id) AS n FROM journal j JOIN cases c ON c.case_id = j.case_id "
                             "WHERE c.tenant = ? AND c.dry_run = 0 AND j.kind = 'step_failed' AND j.ts > ? GROUP BY c.flow_id, j.step_id "
                             "HAVING COUNT(DISTINCT j.case_id) >= ? ORDER BY n DESC, c.flow_id, j.step_id LIMIT 1",
                             (self.user.tenant, self.engine.clock.now() - KEEPS_DAYS * DAY, KEEPS))
        return row and {"flow": row["flow_id"], "step": row["step_id"], "times": row["n"], "days": KEEPS_DAYS}


def _deciding(doc: dict) -> dict:
    """Who decides in a flow, and up to how much. The settings count too where these are read from them."""
    gates = {sid: {k: (st.get("params") or {}).get(k) for k in ("policy", "escalate_to", "maker", "checks")}
             for sid, st in doc["steps"].items() if st["type"] == "approval.gate"}
    return {"gates": gates, "config": doc.get("config") if "config" in str(gates) else None}
