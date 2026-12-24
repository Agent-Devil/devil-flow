"""Who may do what: people, their roles, and sessions limited to one client.

    token = Users(engine).add("kaveri", "asha", "owner")      # shown once; only its hash is stored
    session = Users(engine).login(token)                      # what a login screen will hold
    session.decide(approval_id, "approve")

| role     | who                          | may                                                              |
| viewer   | client staff, auditors       | look at cases, approvals and the record                          |
| member   | client staff                 | also start cases and finish the tasks given to them              |
| manager  | client team leads            | also approve what was sent to them, finish anyone's task, fix    |
|          |                              | stuck steps, cancel, correct wrong answers                       |
| owner    | the client's owner           | also set passwords and keys, add or remove people, see savings,  |
|          |                              | pick which problem to fix                                        |
| engineer | Devil.ai's engineer          | build flows and settings, start and fix cases, follow the        |
|          |                              | interviews. Never approves or picks, and cannot add people       |

Looking is limited to the cases a person is involved in, plus the flows the owner opened to them; the owner sees all
(sight.py). Fixing, cancelling and finishing someone else's task need the whole view of that case, not only the role.

A session belongs to one client and uses an engine locked to that client. The name written in the record is
always the logged-in person, never one they typed. For someone to approve, their user id must be the approver
id used in the flow (config.people).

This is the engine's side only. There is no login page, password or one-time code yet: whatever checks who the
person is (the interface, later) then gives them a token from here.
"""
from __future__ import annotations

import hashlib
import re
import secrets as random_secrets
from dataclasses import dataclass

from .answers import News
from .away import Away
from .duties import Duties
from .errors import AccessDenied
from .questions import Questions
from .security import client_file, sign
from .sight import ASKER, Sight, plain
from .store import check_tenant

_LOOK = {"look"}
_DO = _LOOK | {"start", "finish_task"}
ROLES: dict[str, set[str]] = {
    "viewer": _LOOK,
    "member": _DO,
    "manager": _DO | {"approve", "fix"},
    "owner": _DO | {"approve", "fix", "secrets", "people", "savings", "pick"},
    "engineer": _DO | {"fix", "secrets", "build", "savings", "interviews"},
}
_USER_RE = re.compile(r"[a-z][a-z0-9_.-]{0,62}")


@dataclass(frozen=True)
class User:
    tenant: str
    user_id: str
    role: str


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Users:
    def __init__(self, engine):
        engine._all_clients_only("managing people")
        self.engine = engine
        self.store = engine.store

    def add(self, tenant: str, user_id: str, role: str, valid_days: float = 30) -> str:
        """Add a person, or give an existing one a new role and token (their old token stops working).
        The id of someone who was removed is never given out again: the record and their requests keep that name."""
        check_tenant(tenant)
        if role not in ROLES:
            raise ValueError(f"role must be one of {', '.join(ROLES)}")
        if not isinstance(user_id, str) or not _USER_RE.fullmatch(user_id):
            raise ValueError("user id: lower-case letters, digits, dots, - and _, starting with a letter")
        token = "dfu_" + random_secrets.token_urlsafe(32)
        now = self.engine.clock.now()
        with self.store.tx():
            if self.store.one("SELECT 1 AS x FROM former_users WHERE tenant = ? AND user_id = ?", (tenant, user_id)):
                raise ValueError(f"'{user_id}' belonged to someone who was removed; choose another id")
            self.store.run("DELETE FROM users WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("INSERT INTO users (tenant, user_id, role, token_hash, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                           (tenant, user_id, role, _hash(token), now, now + valid_days * 86400))
        return token

    def remove(self, tenant: str, user_id: str) -> bool:
        with self.store.tx():
            self.store.run("DELETE FROM flow_openings WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("DELETE FROM away WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("UPDATE away SET stand_in = NULL WHERE tenant = ? AND stand_in = ?", (tenant, user_id))
            for state, column in (("not_me", "answerer"), ("withdrawn", "asker")):  # the asker picks someone else, instead of waiting
                self.store.run(f"UPDATE questions SET state = ?, ended_at = ? WHERE tenant = ? AND {column} = ? AND state = 'open'",
                               (state, self.engine.clock.now(), tenant, user_id))
            gone = self.store.run("DELETE FROM users WHERE tenant = ? AND user_id = ?", (tenant, user_id)) > 0
            if gone:
                self.store.run("INSERT INTO former_users (tenant, user_id, removed_at) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                               (tenant, user_id, self.engine.clock.now()))
            return gone

    def open_flow(self, tenant: str, flow_id: str, user_id: str, by: str) -> None:
        """Let a person see every case of one flow. Not possible for a private flow."""
        if self.engine.for_tenant(tenant).flow(flow_id).private:
            raise AccessDenied("this flow is private, so it cannot be opened to anyone")
        if not any(p["user_id"] == user_id for p in self.list(tenant)):
            raise ValueError(f"there is no person '{user_id}'")
        self.store.run("INSERT INTO flow_openings (tenant, flow_id, user_id, opened_by, opened_at) VALUES (?, ?, ?, ?, ?) "
                       "ON CONFLICT DO NOTHING", (tenant, flow_id, user_id, by, self.engine.clock.now()))

    def close_flow(self, tenant: str, flow_id: str, user_id: str) -> bool:
        return self.store.run("DELETE FROM flow_openings WHERE tenant = ? AND flow_id = ? AND user_id = ?", (tenant, flow_id, user_id)) > 0

    def openings(self, tenant: str) -> list[dict]:
        return self.store.all("SELECT flow_id, user_id, opened_by, opened_at FROM flow_openings WHERE tenant = ? ORDER BY flow_id, user_id", (tenant,))

    def list(self, tenant: str) -> list[dict]:
        return self.store.all("SELECT user_id, role, created_at, expires_at FROM users WHERE tenant = ? ORDER BY user_id", (tenant,))

    def login(self, token: str | None) -> "Session | None":
        """A session for a valid token, else None. The role is read fresh each time, so removals act at once."""
        if not token or not token.startswith("dfu_"):
            return None
        row = self.store.one("SELECT tenant, user_id, role, expires_at FROM users WHERE token_hash = ?", (_hash(token),))
        if row is None or row["expires_at"] < self.engine.clock.now():
            return None
        return Session(self.engine, User(row["tenant"], row["user_id"], row["role"]))


class Session:
    """Everything one logged-in person can do. Each method checks the role first."""

    def __init__(self, engine, user: User):
        self.user = user
        self._all = engine
        self._engine = engine.for_tenant(user.tenant)
        self._sight = Sight(self._engine, user)
        self._news = News(self._engine, user, self._sight)
        self._questions = Questions(self._engine, user, self._sight)

    def can(self, action: str) -> bool:
        return action in ROLES.get(self.user.role, set())

    def _need(self, action: str) -> None:
        if not self.can(action):
            raise AccessDenied(f"the role '{self.user.role}' may not do this ({action})")

    def engine_for(self, action: str):
        """The engine locked to this person's client, if their role allows the action."""
        self._need(action)
        return self._engine

    # look
    def cases(self, status=None, flow_id=None) -> list[dict]:
        self._need("look")
        return self._sight.cases(status, flow_id)

    @property
    def sight(self) -> Sight:
        """What this person may see (sight.py). For lists that need more than cases() gives."""
        self._need("look")
        return self._sight

    def _level(self, case_id: str) -> str:
        level = self._sight.level(case_id)
        if level is None:
            raise KeyError(f"no case {case_id}")  # the same words as for a case that does not exist
        return level

    def need_full(self, case_id: str) -> None:
        if self._level(case_id) != "full":
            raise AccessDenied("only the owner, or someone this flow was opened to, may do this")

    def card(self, case_id: str) -> dict:
        self._need("look")
        return self._sight.card(case_id)

    def case(self, case_id: str) -> dict:
        self._need("look")
        level = self._level(case_id)
        c = self._engine.case(case_id)
        if level != "full":
            reads = self._sight.may_read_request(case_id, level)
            return {"case": {k: c[k] for k in ("case_id", "flow_id", "status", "created_at", "updated_at")}
                    | {"trigger": plain(c["trigger"]) if reads else {}},
                    "tasks": [{k: t[k] for k in ("step_id", "status")} for t in self._engine.tasks(case_id)], "outputs": {}}
        if not self.can("build"):
            c.pop("config")  # settings: other people's phone numbers, approval limits, connector details
        return {"case": c, "tasks": self._engine.tasks(case_id), "outputs": self._engine.state(case_id).outputs}

    def journal(self, case_id: str) -> list[dict]:
        self._need("look")
        self.need_full(case_id)
        return self._engine.journal(case_id)

    def audit(self, case_id: str) -> str:
        from . import audit
        self._need("look")
        self.need_full(case_id)
        return audit.report(self._engine, case_id)

    def approvals(self, case_id=None, status=None) -> list[dict]:
        self._need("look")
        rows = self._sight.approvals(case_id, status)
        for r in rows:
            r["mine"] = r["approver"] == self.user.user_id and self.can("approve")
        return rows

    def news(self, unseen: bool = False) -> list[dict]:
        """How this person's own requests ended (answers.py)."""
        self._need("look")
        return self._news.list(unseen)

    def news_seen(self, ids: list[str]) -> int:
        self._need("look")
        return self._news.seen(ids)

    @property
    def questions(self) -> Questions:
        """Questions about work, asked and owed (questions.py). Viewers only look, so they have none."""
        self._need("finish_task")
        return self._questions

    # act
    def start_case(self, flow_id: str, trigger: dict, config: dict | None = None) -> tuple[str, bool]:
        self._need("start")
        if config:
            self._need("build")  # settings decide who approves, so ordinary users cannot supply them
        if trigger.get("path"):
            client_file(self.user.tenant, trigger["path"], required=True)
        return self._engine.start_case(flow_id, trigger, config=config, actor=self.user.user_id)

    def finish_task(self, case_id: str, step_id: str, output: dict) -> None:
        self._need("finish_task")
        level = self._level(case_id)
        if self._engine.assignee(case_id, step_id) != self.user.user_id and not (self.can("fix") and level == "full"):
            raise AccessDenied("this task was given to someone else")
        self._engine.complete_human(case_id, step_id, output, actor=self.user.user_id)

    def new_date(self, case_id: str, step_id: str, day: str, reason: str | None = None) -> None:
        """Say when this person's own task will be done."""
        self._need("finish_task")
        self._level(case_id)
        Duties(self._engine).new_date(case_id, step_id, self.user.user_id, day, reason)

    def cannot(self, case_id: str, step_id: str, reason: str) -> None:
        """Give this person's own task back, with the reason."""
        self._need("finish_task")
        self._level(case_id)
        Duties(self._engine).cannot(case_id, step_id, self.user.user_id, reason)

    def hand_on(self, case_id: str, step_id: str, to: str, note: str | None = None) -> None:
        """Give a task to a colleague. Whoever has it may, and whoever may fix the case; so may the asker once it came back."""
        self._need("finish_task")
        level, me, duties = self._level(case_id), self.user.user_id, Duties(self._engine)
        holder = self._engine.assignee(case_id, step_id)
        came_back = (duties.of(case_id).get((step_id, holder)) or {}).get("cannot")
        if not (holder == me or (self.can("fix") and level == "full") or (came_back and self._sight.parts(case_id) & set(ASKER))):
            raise AccessDenied("this task was given to someone else")
        self._can_take(to)
        duties.hand_on(case_id, step_id, me, to, note)

    def hand_over(self, to: str) -> dict:
        """Give all tasks waiting for this person to one colleague. Those about private requests stay."""
        self._need("finish_task")
        self._can_take(to)
        if to == self.user.user_id:
            raise ValueError("choose someone else")
        moved = kept = 0
        for case in self._sight.cases("waiting", limit=1000, parts=("does",), oldest_first=True):
            steps = [t["step_id"] for t in self._engine.tasks(case["case_id"]) if t["status"] == "waiting"
                     and self._engine.assignee(case["case_id"], t["step_id"]) == self.user.user_id]
            if self._sight.private(case["case_id"]):
                kept += len(steps)
                continue
            for step in steps:
                Duties(self._engine).hand_on(case["case_id"], step, self.user.user_id, to)
                moved += 1
        return {"moved": moved, "kept_private": kept}

    # being away
    def away(self) -> list[dict]:
        """Who is away now or soon, and who stands in."""
        self._need("look")
        return Away(self._engine).list()

    def _stand_in(self, user_id: str | None, stand_in: str | None, limit) -> str:
        """Check a wish to be away. People say it for themselves; the owner may for anyone, and only the owner gives a limit."""
        self._need("finish_task")
        who = user_id or self.user.user_id
        if self.user.role != "owner" and (who != self.user.user_id or limit is not None):
            raise AccessDenied("only the owner can say this for someone else, or give a stand-in a higher limit")
        roles = {p["user_id"]: p["role"] for p in Users(self._all).list(self.user.tenant)}
        if not isinstance(who, str) or who not in roles:
            raise ValueError(f"there is no person '{who}'")
        if stand_in is not None:
            self._can_take(stand_in)
            if "approve" in ROLES[roles[who]] and "approve" not in ROLES[roles[stand_in]]:
                raise ValueError(f"'{stand_in}' can't say yes or no here, so they can't stand in for '{who}'")
        return who

    def preview_away(self, stand_in: str | None, user_id: str | None = None, limit: float | None = None) -> dict:
        """How many of the requests waiting now the stand-in could answer, and how many would wait."""
        return Away(self._engine).preview(self._stand_in(user_id, stand_in, limit), stand_in, limit)

    def set_away(self, until: str, stand_in: str | None = None, start: str | None = None, user_id: str | None = None,
                 limit: float | None = None) -> dict:
        who = self._stand_in(user_id, stand_in, limit)
        return Away(self._engine).set(who, until, stand_in, self.user.user_id, start, limit)

    def end_away(self, user_id: str | None = None) -> bool:
        return Away(self._engine).end(self._stand_in(user_id, None, None))

    def _can_take(self, user_id: str) -> None:
        if not self._engine.may_take(user_id):
            raise ValueError(f"'{user_id}' can't take a task here")

    def decide(self, approval_id: str, decision: str, note: str | None = None) -> dict:
        self._need("approve")
        mine = [a for a in self._engine.approvals() if a["approval_id"] == approval_id and a["approver"] == self.user.user_id]
        if not mine:
            raise AccessDenied("this approval was not sent to you")
        # logging in proves who this is, so the session signs for them instead of a message link
        return self._engine.decide(approval_id, self.user.user_id, decision, sign(approval_id, decision), note)

    def resolve(self, case_id: str, step_id: str, action: str, output: dict | None = None, note: str | None = None) -> None:
        self._need("fix")
        self.need_full(case_id)
        self._engine.resolve(case_id, step_id, action, self.user.user_id, output, note)

    def cancel(self, case_id: str, reason: str) -> None:
        self._need("fix")
        self.need_full(case_id)
        self._engine.cancel(case_id, self.user.user_id, reason)

    # set up
    def publish(self, doc: dict) -> tuple[str, int]:
        """Refused if the flow gets a past correction of this client wrong."""
        from .learning import ReleaseBlocked, release
        try:
            return release(self.engine_for("build"), doc, by=self.user.user_id)
        except ReleaseBlocked as e:
            raise ReleaseBlocked(self.readable_report(e.report)) from None

    def readable_report(self, report: dict) -> dict:
        """A check of a new version replays every past correction, also those of private cases. About a case this
        person does not see in full they hear only whether it passed."""
        levels = self._sight.levels(t["case_id"] for t in report["tests"])
        hidden = {"correction_id": None, "case_id": None, "reason": "a correction from a case you can't see"}
        return {**report, "tests": [t if levels.get(t["case_id"]) == "full" else {**hidden, "ok": t["ok"]} for t in report["tests"]]}

    def dry_run(self, doc: dict, triggers: list[dict], config: dict | None = None) -> list[dict]:
        self._need("build")
        return self._engine.dry_run(doc, triggers, config=config)

    def add_door(self, name: str, doc: dict) -> str | None:
        """Let work in from outside (intake.py). Returns the key of a new web door, once."""
        from .intake import Doors
        self._need("build")
        return Doors(self._all).add(self.user.tenant, name, doc)

    def set_secret(self, name: str, value: str) -> None:
        self._need("secrets")
        self._engine.secrets.put(self.user.tenant, name, value)

    def secret_names(self) -> list[str]:
        """Names only. No session can read a stored value back."""
        self._need("secrets")
        return self._engine.secrets.names(self.user.tenant)

    def people(self) -> list[dict]:
        self._need("people")
        return Users(self._all).list(self.user.tenant)

    def add_person(self, user_id: str, role: str) -> str:
        self._need("people")
        if role == "engineer":
            raise AccessDenied("only Devil.ai can add an engineer")
        if user_id == self.user.user_id:
            raise AccessDenied("you cannot change your own role")
        if any(p["user_id"] == user_id and p["role"] == "engineer" for p in self.people()):
            raise AccessDenied("only Devil.ai can change an engineer")
        return Users(self._all).add(self.user.tenant, user_id, role)

    def remove_person(self, user_id: str) -> bool:
        self._need("people")
        if user_id == self.user.user_id:
            raise AccessDenied("you cannot remove yourself")
        return Users(self._all).remove(self.user.tenant, user_id)

    def openings(self) -> list[dict]:
        self._need("people")
        return Users(self._all).openings(self.user.tenant)

    def open_flow(self, flow_id: str, user_id: str) -> None:
        self._need("people")
        Users(self._all).open_flow(self.user.tenant, flow_id, user_id, self.user.user_id)

    def close_flow(self, flow_id: str, user_id: str) -> bool:
        self._need("people")
        return Users(self._all).close_flow(self.user.tenant, flow_id, user_id)
