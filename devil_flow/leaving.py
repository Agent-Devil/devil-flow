"""What happens to the work of someone who leaves, or hands everything over.

Removing a person is never held up by open work (signin.py). Tasks and requests that waited for them go to whoever takes
over, and so does what the flows still send to the old name. These stay where they are, and the owner gets them as a list:

* anything about a private request, because whoever asked chose who reads it
* a request that the new person made themselves, or about more money than they may decide
"""
from __future__ import annotations

from .away import Away
from .duties import Duties


class Leaving:
    """`engine` is locked to one client. The callers in access.py check who may do this."""

    def __init__(self, engine):
        self.engine, self.store = engine, engine.store

    def tasks(self, who: str) -> list[dict]:
        """The tasks that wait for this person, the oldest first."""
        rows = self.store.all("SELECT DISTINCT c.created_at, t.case_id, t.step_id FROM tasks t JOIN cases c ON c.case_id = t.case_id "
                              "JOIN case_people m ON m.case_id = t.case_id AND m.step_id = t.step_id AND m.part = 'does' "
                              "WHERE c.tenant = ? AND m.user_id = ? AND t.status = 'waiting' AND c.dry_run = 0 "
                              "ORDER BY c.created_at, t.case_id, t.step_id", (self.engine.tenant, who))
        private = {r["case_id"] for r in self.store.all("SELECT case_id FROM private_cases WHERE tenant = ?", (self.engine.tenant,))}
        return [{"case_id": r["case_id"], "step": r["step_id"], "private": r["case_id"] in private} for r in rows
                if self.engine.assignee(r["case_id"], r["step_id"]) == who]

    def hand_over(self, who: str, to: str, by: str) -> dict:
        """Give all their tasks to one colleague, except those about private requests."""
        moved = kept = 0
        for t in self.tasks(who):
            if t["private"]:
                kept += 1
                continue
            Duties(self.engine).hand_on(t["case_id"], t["step"], by, to)
            moved += 1
        return {"moved": moved, "kept_private": kept}

    def pass_on(self, who: str, to: str, by: str) -> dict:
        """After someone left: their tasks, and the requests that waited for their yes."""
        done, away = self.hand_over(who, to, by), Away(self.engine)
        waits = away.pending(who)
        passed = sum(away.pass_on(r) for r in waits)
        return {"moved": done["moved"] + passed, "left": done["kept_private"] + len(waits) - passed}

    def left_behind(self) -> list[dict]:
        out = []
        for f in self.store.all("SELECT user_id FROM former_users WHERE tenant = ? ORDER BY removed_at, user_id", (self.engine.tenant,)):
            who = f["user_id"]
            out += [{"who": who, "case_id": t["case_id"], "step": t["step"], "what": "task"} for t in self.tasks(who)]
            out += [{"who": who, "case_id": r["case_id"], "step": r["step_id"], "what": "approval"} for r in Away(self.engine).pending(who)]
        return out
