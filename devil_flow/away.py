"""Leave doesn't stop work: who is away, until when, and who stands in.

    session.away("2026-12-30", stand_in="asha")

While someone is away, what they would be asked goes to their stand-in, who answers under their own name, "for ravi".
New tasks go there too. The person who asked sees both names, and until when. These things wait instead:

* a private request, because whoever asked chose who reads it
* a request the stand-in made themselves
* an amount above what the stand-in may decide: their own limit in that flow, or the one the owner gave them for this time

Being away always has an end, at most 60 days ahead, so no such rule is forgotten. A stand-in who is away too is not
asked: it goes one step and no further.
"""
from __future__ import annotations

from .contacts import contact
from .duties import end_of_day
from .limits import may_decide
from .store import loads

LONGEST = 60 * 86400


class Away:
    """Who is away at one client. `engine` is locked to that client, except for `cover_all`."""

    def __init__(self, engine):
        self.engine, self.store = engine, engine.store

    # ------------------------------------------------------------------ the list

    def set(self, user_id: str, until: str, stand_in: str | None, by: str, start: str | None = None, limit: float | None = None) -> dict:
        """The caller checks who may do this and whether the stand-in may decide."""
        now, tenant = self.engine.clock.now(), self.engine.tenant
        starts = max(now, end_of_day(start) - 86399) if start else now
        ends = end_of_day(until)
        if not starts < ends <= now + LONGEST:
            raise ValueError("being away needs an end, after the start and at most 60 days from now")
        if stand_in == user_id:
            raise ValueError("someone can't stand in for themselves")
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, (int, float)) or not 0 <= limit < float("inf")):
            raise ValueError("the limit must be an amount")
        with self.store.tx():
            self.end(user_id)
            self.store.run("INSERT INTO away (tenant, user_id, stand_in, starts_at, ends_at, max_amount, set_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (tenant, user_id, stand_in, starts, ends, limit, by))
            waits, passed = self.pending(user_id), 0
            for r in waits:
                passed += self.pass_on(r)
        return {"passed_on": passed, "waiting": len(waits) - passed}

    def end(self, user_id: str) -> bool:
        """They are back. What the stand-in was asked stays with the stand-in."""
        return self.store.run("DELETE FROM away WHERE tenant = ? AND user_id = ?", (self.engine.tenant, user_id)) > 0

    def list(self) -> list[dict]:
        """Who is away now or will be."""
        return self.store.all("SELECT user_id, stand_in, starts_at, ends_at, max_amount, set_by FROM away WHERE tenant = ? AND ends_at > ? "
                              "ORDER BY starts_at, user_id", (self.engine.tenant, self.engine.clock.now()))

    def now(self) -> dict[str, dict]:
        t = self.engine.clock.now()
        return {r["user_id"]: r for r in self._gone() + self.list() if r["starts_at"] <= t}

    def _gone(self) -> list[dict]:
        """Whoever left the company is away for good, with whoever took over as their stand-in (leaving.py)."""
        return self.store.all("SELECT f.user_id, s.successor AS stand_in, f.removed_at AS starts_at, NULL AS ends_at, NULL AS max_amount, "
                              "s.set_by FROM former_users f LEFT JOIN successors s ON s.tenant = f.tenant AND s.user_id = f.user_id "
                              "WHERE f.tenant = ?", (self.engine.tenant,))

    # ------------------------------------------------------------------ the rule

    def stands_in(self, who: str, amount: float, own_limits: dict, not_by: list, asked: set, given: dict | None = None) -> str | None:
        """Who answers a request for `who` now, or None when it waits for `who`. `own_limits` is the most each person may
        decide in this flow (None: any amount); `given` tries out a stand-in that is not set yet."""
        away = self.now()
        rule = given or away.get(who)
        other = rule and rule["stand_in"]
        if not other or other in not_by or other in asked or other in away or self.engine.lost_the_right(self.engine.tenant, other):
            return None
        return other if abs(amount) <= (rule["max_amount"] or 0) or may_decide(other, amount, own_limits) else None

    # ------------------------------------------------------------------ what is waiting already

    def pending(self, who: str) -> list[dict]:
        """The requests that wait for this person."""
        rows = self.store.all("SELECT * FROM approvals WHERE tenant = ? AND approver = ? AND status = 'pending' AND deadline > ? "
                              "ORDER BY deadline, approval_id", (self.engine.tenant, who, self.engine.clock.now()))
        return [{**r, "request": loads(r["request"])} for r in rows]

    def answerer(self, r: dict, given: dict | None = None) -> str | None:
        """Who could answer this waiting request instead."""
        req = r["request"]
        gone = {g["user_id"] for g in self._gone()}
        if (req.get("for") and r["approver"] not in gone) or self.store.one("SELECT 1 AS x FROM private_cases WHERE case_id = ?", (r["case_id"],)):
            return None
        rows = self.store.all("SELECT approver, request FROM approvals WHERE case_id = ? AND step_id = ? AND round = ?",
                              (r["case_id"], r["step_id"], r["round"]))
        asked = {x["approver"] for x in rows} | {loads(x["request"]).get("for") for x in rows} | set(req.get("agreed") or []) | set(req.get("seats") or [])
        return self.stands_in(r["approver"], (req.get("facts") or {}).get("amount") or 0, req.get("own_limits") or {},
                              req.get("not_by") or [], asked, given)

    def preview(self, who: str, stand_in: str, limit: float | None = None) -> dict:
        """What would happen to the requests that wait now, before anyone presses the button."""
        waits = self.pending(who)
        passed = sum(self.answerer(r, {"stand_in": stand_in, "max_amount": limit}) is not None for r in waits)
        return {"passed_on": passed, "waiting": len(waits) - passed}

    def pass_on(self, r: dict) -> bool:
        """Give one waiting request to the stand-in, if they may answer it. It keeps its deadline."""
        with self.store.tx():
            self.store.one(self.store.lock_case_sql(), (r["case_id"],))
            if self.store.one("SELECT status FROM approvals WHERE approval_id = ?", (r["approval_id"],))["status"] != "pending":
                return False
            other = self.answerer(r)
            if other is None:
                return False
            who, req = r["approver"], r["request"]
            self.store.run("UPDATE approvals SET status = 'closed' WHERE approval_id = ?", (r["approval_id"],))
            self.engine._append(r["case_id"], "passed_to_stand_in", r["step_id"], {"from": who, "to": other})
            self.engine._open_request(r["case_id"], r["step_id"], self.contact(r["case_id"], other), {**req, "for": who}, r["round"], r["deadline"])
            return True

    def contact(self, case_id: str, who: str) -> dict:
        config = loads(self.store.one("SELECT config FROM cases WHERE case_id = ?", (case_id,))["config"]) or {}
        return {**(contact(config, who) or {}), "id": who}

    def cover_all(self) -> int:
        """For the clock: whoever's time away has begun, their requests move. For every client."""
        self.engine._all_clients_only("covering for people")
        t, moved = self.engine.clock.now(), 0
        for a in self.store.all("SELECT DISTINCT a.tenant, a.user_id FROM away a JOIN approvals p ON p.tenant = a.tenant AND p.approver = a.user_id "
                                "WHERE a.stand_in IS NOT NULL AND a.starts_at <= ? AND a.ends_at > ? AND p.status = 'pending'", (t, t)):
            one = Away(self.engine.for_tenant(a["tenant"]))
            for r in one.pending(a["user_id"]):
                try:
                    moved += one.pass_on(r)
                except Exception as e:  # noqa: BLE001 - whatever is wrong with this case, the others must still move
                    print(f"passing on in {r['case_id']}, step {r['step_id']}: {type(e).__name__}: {e}", flush=True)
        return moved
