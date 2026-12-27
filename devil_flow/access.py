"""Who may do what: people, their roles, and sessions limited to one client.

    token = Users(engine).add("kaveri", "asha", "owner")      # shown once; only its hash is stored
    session = Users(engine).login(token)                      # what a login screen will hold
    session.decide(approval_id, "approve")

| role     | who                          | may                                                              |
| viewer   | client staff, auditors       | look at cases, approvals and the record                          |
| member   | client staff                 | also start cases and finish the tasks given to them              |
| manager  | client team leads            | also approve what was sent to them, finish anyone's task, fix    |
|          |                              | stuck steps, cancel, correct wrong answers, let new staff in     |
| owner    | the client's owner           | also set passwords and keys, add or remove people, see savings,  |
|          |                              | pick which problem to fix                                        |
| engineer | Devil.ai's engineer          | build flows and settings, start and fix cases, follow the        |
|          |                              | interviews. Never approves or picks, and cannot add people       |

Looking is limited to the cases a person is involved in, plus the flows the owner opened to them; the owner sees all
(sight.py). Fixing, cancelling and finishing someone else's task need the whole view of that case, not only the role.

A session belongs to one client and uses an engine locked to that client. The name written in the record is
always the logged-in person, never one they typed. For someone to approve, their user id must be the approver
id used in the flow (config.people).

Staff don't get a token by hand: they sign a phone in with a code (signin.py), and each device has a token of its own.
The token from add() is for our own tools and for the first owner.
"""
from __future__ import annotations

import re
import secrets as random_secrets
from dataclasses import dataclass

from .answers import News
from .away import Away
from .day_sheet import DaySheet
from .days import Days
from .duties import Duties
from .contacts import not_a_person
from .find import Find
from .flow import advice, parse_flow
from .errors import AccessDenied
from .key_places import KeyPlaces
from .leaving import Leaving
from .lessons import Lessons
from .looks import Looks
from .looks import forget_person as forget_look
from .listening import Listener
from .lessons import forget_person as forget_lessons
from .lock import Locks, money_lock
from .morning import Morning
from .morning import forget_person as forget_morning
from .originals import Originals, keep, kept_days, would_erase
from .questions import Questions
from .rooms import Rooms, Servers
from .rooms import forget_person as forget_rooms
from .security import client_file, sign
from . import points, together
from .sight import ASKER, Sight, person, plain
from .signin import STAFF, SignIn, hashed, words
from .store import check_tenant
from .stories import Stories
from .stories import forget_person as forget_topics

_LOOK = {"look"}
_DO = _LOOK | {"start", "finish_task"}
ROLES: dict[str, set[str]] = {
    "viewer": _LOOK,
    "member": _DO,
    "manager": _DO | {"approve", "fix", "welcome"},
    "owner": _DO | {"approve", "fix", "secrets", "people", "welcome", "savings", "pick"},
    "engineer": _DO | {"fix", "secrets", "build", "savings", "interviews"},
}
_USER_RE = re.compile(r"[a-z][a-z0-9_.-]{0,62}")


@dataclass(frozen=True)
class User:
    tenant: str
    user_id: str
    role: str


class Users:
    def __init__(self, engine):
        engine._all_clients_only("managing people")
        self.engine = engine
        self.store = engine.store

    def add(self, tenant: str, user_id: str, role: str, valid_days: float = 30) -> str:
        """Add a person, or give an existing one a new role and token (their old token and their devices stop working).
        The id of someone who was removed is never given out again: the record and their requests keep that name."""
        check_tenant(tenant)
        if role not in ROLES:
            raise ValueError(f"role must be one of {', '.join(ROLES)}")
        if not isinstance(user_id, str) or not _USER_RE.fullmatch(user_id):
            raise ValueError("user id: lower-case letters, digits, dots, - and _, starting with a letter")
        if not_a_person(user_id):
            raise ValueError(f"'{user_id}' sounds like a machine; use the person's own name")
        token = "dfu_" + random_secrets.token_urlsafe(32)
        now = self.engine.clock.now()
        with self.store.tx():
            if self.store.one("SELECT 1 AS x FROM former_users WHERE tenant = ? AND user_id = ?", (tenant, user_id)):
                raise ValueError(f"'{user_id}' belonged to someone who was removed; choose another id")
            SignIn(self.engine).sign_out(tenant, user_id)
            self.store.run("DELETE FROM users WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("INSERT INTO users (tenant, user_id, role, token_hash, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                           (tenant, user_id, role, hashed(token), now, now + valid_days * 86400))
        return token

    def change_role(self, tenant: str, user_id: str, role: str) -> bool:
        """Their devices stay signed in, with the new role from the next tap."""
        if role not in ROLES:
            raise ValueError(f"role must be one of {', '.join(ROLES)}")
        return self.store.run("UPDATE users SET role = ? WHERE tenant = ? AND user_id = ?", (role, tenant, user_id)) > 0

    def remove(self, tenant: str, user_id: str) -> bool:
        with self.store.tx():
            SignIn(self.engine).sign_out(tenant, user_id)
            self.store.run("INSERT INTO successors (tenant, user_id, role, set_by, set_at) SELECT tenant, user_id, role, 'devil.ai', ? FROM users "
                           "WHERE tenant = ? AND user_id = ? ON CONFLICT DO NOTHING", (self.engine.clock.now(), tenant, user_id))
            self.store.run("DELETE FROM flow_openings WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("DELETE FROM vouched WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("DELETE FROM place_people WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("DELETE FROM away WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("UPDATE away SET stand_in = NULL WHERE tenant = ? AND stand_in = ?", (tenant, user_id))
            forget_rooms(self.store, tenant, user_id)
            forget_lessons(self.store, tenant, user_id)
            forget_topics(self.store, tenant, user_id)
            forget_look(self.store, tenant, user_id)
            forget_morning(self.store, tenant, user_id)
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
        row = self.store.one("SELECT tenant, user_id, role, expires_at FROM users WHERE token_hash = ?", (hashed(token),))
        if row is not None and row["expires_at"] >= self.engine.clock.now():
            return Session(self.engine, User(row["tenant"], row["user_id"], row["role"]))
        device = SignIn(self.engine).device(token)
        return device and Session(self.engine, User(device["tenant"], device["user_id"], device["role"]), device)


class Session:
    """Everything one logged-in person can do. Each method checks the role first."""

    sight_class = Sight

    def __init__(self, engine, user: User, device: dict | None = None):
        self.user = user
        self._device = device  # what they signed in with, or None for an access key
        self._all = engine
        self._engine = engine.for_tenant(user.tenant)
        self._sight = self.sight_class(self._engine, user)
        self._news = News(self._engine, user, self._sight)
        self._questions = Questions(self._engine, user, self._sight)
        self._originals = Originals(self._engine, user, self._sight)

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
        card = self._sight.card(case_id)
        if card["sees"] == "full" or card["sees"] == "own" and self._sight.parts(case_id) & set(ASKER):
            card["proof"] = points.under_way(self._engine, case_id)  # what is ticked so far, for whoever asked
        return card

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
    def originals(self) -> Originals:
        """What a request came from: messages, photos, recordings (originals.py)."""
        self._need("look")
        return self._originals

    def add_original(self, case_id: str, words=None, content=None) -> str:
        self._need("start")
        return self._originals.add(case_id, words, content)

    def kept_days(self) -> int:
        """For how long after the work is over messages, photos and recordings are kept. Everyone may know."""
        return kept_days(self._engine.store, self.user.tenant)

    def keep_preview(self, days) -> int:
        if self.user.role != "owner":
            raise AccessDenied("only the owner can change this")
        return would_erase(self._engine.store, self.user.tenant, days, self._engine.clock.now())

    def keep(self, days) -> None:
        if self.user.role != "owner":
            raise AccessDenied("only the owner can change this")
        keep(self._all.store, self.user.tenant, days, self.user.user_id, self._engine.clock.now())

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

    def _own_task(self, case_id: str, step_id: str) -> None:
        self._need("finish_task")
        level = self._level(case_id)
        if self._engine.assignee(case_id, step_id) != self.user.user_id and not (self.can("fix") and level == "full"):
            raise AccessDenied("this task was given to someone else")

    def tick(self, case_id: str, step_id: str, n: int, done: bool, reason: str | None = None) -> None:
        """Tick a point of a task, take the tick away, or say why it doesn't apply (points.py)."""
        self._own_task(case_id, step_id)
        points.tick(self._engine, case_id, step_id, n, done, self.user.user_id, reason)

    def no_photo(self, case_id: str, step_id: str) -> None:
        """Let a task be finished without the photo it asks for (points.py)."""
        self._need("finish_task")
        level, me = self._level(case_id), self.user.user_id
        asked, holds = bool(self._sight.parts(case_id) & set(ASKER)), self._engine.assignee(case_id, step_id) == me
        if not (asked or (self.can("fix") and level == "full")):
            raise AccessDenied("only whoever asked for this can let it go without a photo")
        if holds and self.user.role != "owner":
            raise AccessDenied("someone else has to say that no photo is needed")
        points.no_photo(self._engine, case_id, step_id, me)

    def finish_task(self, case_id: str, step_id: str, output: dict) -> None:
        self._own_task(case_id, step_id)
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
        return Leaving(self._engine).hand_over(self.user.user_id, to, self.user.user_id)

    # being away
    def away(self) -> list[dict]:
        """Who is away now or soon, and who stands in."""
        self._need("look")
        return [{**a, **{k: person(a[k]) for k in ("user_id", "stand_in", "set_by")}} for a in Away(self._engine).list()]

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

    # ------------------------------------------------------------------ the phone's lock (lock.py)

    def _my_locks(self) -> Locks:
        self._need("approve")
        return self._lock_book()

    def _lock_book(self) -> Locks:
        return Locks(self._all, self._signin)

    def locks(self) -> dict:
        book = self._my_locks()
        return {"locks": book.list(self.user.tenant, self.user.user_id), "from_amount": money_lock(self._engine.store, self.user.tenant), "waits": book.waits}

    def lock_news(self) -> list[dict]:
        return self._lock_book().news(self.user.tenant, self.user.user_id)

    def lock_to_add(self) -> dict:
        locks = self._my_locks()
        if self._device and self._device["shared"]:
            raise AccessDenied("others use this phone too, so its lock can't say yes for you")
        return locks.to_add(self.user.tenant, self.user.user_id)

    def add_lock(self, made: dict, proof=None) -> dict:
        locks = self._my_locks()
        if self._device and self._device["shared"]:
            raise AccessDenied("others use this phone too, so its lock can't say yes for you")
        return locks.add(self.user.tenant, self.user.user_id, made, (self._device or {}).get("name") or "a phone or computer", proof)

    def remove_lock(self, lock_id: str) -> bool:
        return self._my_locks().remove(self.user.tenant, self.user.user_id, lock_id)

    def lock_question(self, approval_id: str | None = None, for_: str | None = None) -> dict:
        """For one approval, or for 'older' (to vouch for a new lock) or 'money' (the company's rule)."""
        locks = self._my_locks()
        if approval_id is not None:
            self._asked_me(approval_id)
        elif for_ not in ("older", "money"):
            raise ValueError("say what it is for")
        return locks.to_prove(self.user.tenant, self.user.user_id, f"yes:{approval_id}" if approval_id is not None else for_)

    def set_money_lock(self, from_amount, answer) -> None:
        if self.user.role != "owner":
            raise AccessDenied("only the owner can change this")
        self._my_locks().set_money_lock(self.user.tenant, self.user.user_id, from_amount, answer)

    def _asked_me(self, approval_id: str) -> None:
        if not any(a["approval_id"] == approval_id and a["approver"] == self.user.user_id for a in self._engine.approvals()):
            raise AccessDenied("this approval was not sent to you")

    def decide(self, approval_id: str, decision: str, note: str | None = None, lock=None, seen: list | None = None) -> dict:
        """`lock` is the phone's answer to lock_question(approval_id), where a yes needs it. `seen`: the originals on the page."""
        self._need("approve")
        self._asked_me(approval_id)
        name = self._my_locks().prove(self.user.tenant, self.user.user_id, f"yes:{approval_id}", lock) if lock is not None else None
        # logging in proves who this is, so the session signs for them instead of a message link
        return self._engine.decide(approval_id, self.user.user_id, decision, sign(approval_id, decision), note, via=self._with(), lock=name, seen=seen)

    def _with(self) -> str | None:
        """What this person is signed in with, for the record of a yes. They named it themselves, hence the quotes."""
        if not self._device or not self._device.get("name"):
            return None
        by = self._device["let_in_by"]
        name = self._device["name"].replace('"', "'")
        return f'on "{name}"' + (f", let in by {by}" if by != self.user.user_id else "")

    def resolve(self, case_id: str, step_id: str, action: str, output: dict | None = None, note: str | None = None) -> None:
        self._need("fix")
        self.need_full(case_id)
        self._engine.resolve(case_id, step_id, action, self.user.user_id, output, note)

    def stopped(self) -> list[dict]:
        """Steps that stopped for the same reason, as groups. Only cases this person sees in full."""
        return [{**{k: v for k, v in g.items() if k != "steps"}, "cases": [c for c, _ in g["steps"][:5]]} for g in self.stopped_steps()]

    def stopped_steps(self) -> list[dict]:
        """The same with every step of each group, for the screen (screen.py)."""
        self._need("fix")
        return together.groups(self._engine, self._full_ones)

    def retry_stopped(self, group: str, note: str) -> dict:
        self._need("fix")
        return together.retry(self._engine, group, self.user.user_id, note, self._full_ones)

    def _full_ones(self, case_ids) -> set[str]:
        return {c for c, level in self._sight.levels(case_ids).items() if level == "full"}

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

    def advice(self, doc: dict) -> list[str]:
        """What is allowed in this flow, but probably not meant."""
        return advice(parse_flow(doc), self.engine_for("build").registry)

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

    def key_places(self) -> list[dict]:
        """Addresses that flows wanted to send a stored key to, and what the owner said."""
        self._need("secrets")
        return KeyPlaces(self._engine, self.user.tenant).list()

    def answer_key_place(self, name, place, allow) -> None:
        self._need("people")  # only the owner: whoever builds the flows must not say yes to them
        KeyPlaces(self._all, self.user.tenant).answer(name, place, allow, self.user.user_id)

    @property
    def morning(self) -> Morning:
        """The line about their own work that arrives by itself (morning.py)."""
        self._need("finish_task")
        return Morning(self._engine, self.user)

    @property
    def day_sheet(self) -> DaySheet:
        """What needs the owner or a lead today (day_sheet.py)."""
        return DaySheet(self._all, self.user, self._sight)

    # the social app: rooms, learning, days
    @property
    def rooms(self) -> Rooms:
        """The rooms this person reads and writes in (rooms.py)."""
        self._need("look")
        return Rooms(self._engine, self.user, self._sight)

    @property
    def servers(self) -> Servers:
        """Setting up servers, rooms and roles, for the owner (rooms.py)."""
        self._need("people")
        return Servers(self._all, self.user)

    def now(self) -> float:
        return self._engine.clock.now()

    def find(self, words) -> dict:
        """Where something was said, among what this person reads anyway (find.py)."""
        self._need("look")
        return Find(self).look(words)

    @property
    def lessons(self) -> Lessons:
        self._need("look")
        return Lessons(self._engine, self.user)

    @property
    def days(self) -> Days:
        self._need("look")
        return Days(self._engine, self.user)

    @property
    def stories(self) -> Stories:
        """News from outside (stories.py)."""
        self._need("look")
        return Stories(self._all, self.user)

    @property
    def looks(self) -> Looks:
        """How the app looks for this person and their company (looks.py)."""
        self._need("look")
        return Looks(self._all, self.user)

    @property
    def listener(self) -> Listener:
        """The AI that reads what people wrote, and the owner's switch for it (listening.py)."""
        self._need("look")
        return Listener(self._all, self.user)

    # signing in
    def me(self) -> dict:
        p = self._signin.profile(self.user.tenant, self.user.user_id)
        return {"tenant": self.user.tenant, "user_id": self.user.user_id, "role": self.user.role, **p}

    def new_devices(self) -> list[dict]:
        """Devices someone else let in as this person in the last week, for the other devices to show."""
        since = self._engine.clock.now() - 7 * 86400
        return [d for d in self.devices() if d["let_in_by"]["id"] != self.user.user_id and not d["this"] and d["created_at"] > since]

    @property
    def _signin(self) -> SignIn:
        return SignIn(self._all)

    def sign_in_code(self, user_id: str | None = None) -> dict:
        """A code for one more device: this person's own, or anyone's if the owner asks."""
        who = user_id or self.user.user_id
        if self._device and self._device["shared"]:
            raise AccessDenied("a shared phone can't sign in other devices")
        if who != self.user.user_id:
            self._not_an_engineer(who)
        return self._signin.code(self.user.tenant, who, self.user.user_id)

    def devices(self) -> list[dict]:
        """Where this person is signed in, and who let each device in."""
        return [{**d, "let_in_by": person(d["let_in_by"]), "this": bool(self._device) and d["id"] == self._device["device_id"]}
                for d in self._signin.devices(self.user.tenant, self.user.user_id)]

    def sign_out(self, device_id: str | None = None) -> bool:
        """This device, or another one of this person's."""
        device_id = device_id or (self._device or {}).get("device_id")
        if not isinstance(device_id, str):
            raise ValueError("this is an access key, not a device")
        return self._signin.sign_out(self.user.tenant, self.user.user_id, device_id) > 0

    # joining
    def join_code(self) -> dict:
        """A new code for the wall. The old one stops, and so do the requests that came in with it."""
        self._need("people")
        return self._signin.code(self.user.tenant, None, self.user.user_id)

    def stop_joining(self) -> bool:
        self._need("people")
        return self._signin.stop_codes(self.user.tenant, None)

    def joining(self) -> list[dict]:
        self._need("welcome")
        return self._signin.joining(self.user.tenant)

    def let_in(self, join_id: str, number, role: str = "member", title: str | None = None) -> dict:
        """Someone who may approve can be made only by the owner: otherwise one person could be both who asks and who says yes."""
        self._need("welcome")
        if role not in STAFF:
            self._need("people")
            if role not in ROLES or role == "engineer":
                raise AccessDenied("only Devil.ai can add an engineer" if role == "engineer" else "there is no such role")
        return self._signin.let_in(self.user.tenant, join_id, number, role, title, self.user.user_id,
                                   lambda user_id, r: Users(self._all).add(self.user.tenant, user_id, r, valid_days=0),
                                   known=self.user.role == "owner")

    def refuse_join(self, join_id: str) -> None:
        self._need("welcome")
        self._signin.refuse(self.user.tenant, join_id, self.user.user_id)

    # people
    def people(self) -> list[dict]:
        self._need("people")
        vouched = {v["user_id"]: v["by_user"] for v in self._signin.vouched(self.user.tenant)}
        return [{**p, "person": person(p["user_id"]), "let_in_by": person(vouched.get(p["user_id"]))} for p in Users(self._all).list(self.user.tenant)]

    def colleagues(self) -> list[dict]:
        """Everyone who can be given a task, for a list to choose from."""
        self._need("finish_task")
        away = Away(self._engine).now()
        return [person(p["user_id"], away) for p in Users(self._all).list(self.user.tenant) if self._engine.may_take(p["user_id"])]

    def people_log(self) -> list[dict]:
        """Who let whom in, new devices, changed roles, who left. The newest first."""
        self._need("people")
        return [{**r, "by": person(r["by"]), "who": person(r["who"])} for r in self._signin.logged(self.user.tenant)]

    def _not_an_engineer(self, user_id) -> dict:
        """The person with this id, for something the owner does to someone."""
        self._need("people")
        found = next((p for p in self.people() if p["user_id"] == user_id), None)
        if found is None:
            raise ValueError(f"there is no person '{user_id}'")
        if found["role"] == "engineer":
            raise AccessDenied("only Devil.ai can change an engineer")
        return found

    def add_person(self, user_id: str, role: str) -> str:
        self._need("people")
        if role == "engineer":
            raise AccessDenied("only Devil.ai can add an engineer")
        if user_id == self.user.user_id:
            raise AccessDenied("you cannot change your own role")
        if any(p["user_id"] == user_id for p in self.people()):
            self._not_an_engineer(user_id)
        token = Users(self._all).add(self.user.tenant, user_id, role)
        self._signin.log(self.user.tenant, self.user.user_id, "added", user_id, role)
        return token

    def add_named(self, name: str, role: str, title: str | None = None) -> dict:
        """Add someone by name. They get in with a sign-in code."""
        self._need("people")
        name, title = words(name, "the name", 60), words(title, "the job title", 80, needed=False)
        same = self._signin.same_name(self.user.tenant, name)
        with self._all.store.tx():
            user_id = self._signin.free_id(self.user.tenant, name)
            self.add_person(user_id, role)
            self._signin.sign_out(self.user.tenant, user_id)
            self._signin.call(self.user.tenant, user_id, name, title)
        return {"user_id": user_id, "same_name": same}

    def name_person(self, user_id: str, name: str, title: str | None = None) -> None:
        """Only the owner gives names, so nobody can call themselves the boss."""
        if user_id != self.user.user_id:
            self._not_an_engineer(user_id)
        self._need("people")
        self._signin.call(self.user.tenant, user_id, name, title)

    def change_role(self, user_id: str, role: str) -> None:
        if role == "engineer":
            raise AccessDenied("only Devil.ai can add an engineer")
        if user_id == self.user.user_id:
            raise AccessDenied("you cannot change your own role")
        self._not_an_engineer(user_id)
        with self._all.store.tx():
            Users(self._all).change_role(self.user.tenant, user_id, role)
            self._signin.know(self.user.tenant, user_id, self.user.user_id)
            self._signin.log(self.user.tenant, self.user.user_id, "role", user_id, role)

    def know(self, user_id: str) -> bool:
        """The owner says that this person, whom a manager let in, is real."""
        self._not_an_engineer(user_id)
        return self._signin.know(self.user.tenant, user_id, self.user.user_id)

    def sign_out_person(self, user_id: str) -> int:
        """A lost phone: every device of this person is signed out."""
        self._not_an_engineer(user_id)
        with self._all.store.tx():
            n = self._signin.sign_out(self.user.tenant, user_id)
            self._signin.log(self.user.tenant, self.user.user_id, "signed_out", user_id)
        return n

    # leaving
    def _successor(self, role: str, to: str) -> None:
        self._can_take(to)
        roles = {p["user_id"]: p["role"] for p in self.people()}
        if "approve" in ROLES[role] and "approve" not in ROLES[roles[to]]:
            raise ValueError(f"'{to}' can't say yes or no here, so they can't take over this work")

    def remove_person(self, user_id: str, to: str | None = None) -> bool:
        """Out at once, on every device. `to` gets what waited for them and what the flows would still send to them."""
        self._need("people")
        if user_id == self.user.user_id:
            raise AccessDenied("you cannot remove yourself")
        role = next((p["role"] for p in self.people() if p["user_id"] == user_id), None)
        if role is None:
            return False
        if to is not None:
            if to == user_id:
                raise ValueError("choose someone else to take over")
            self._successor(role, to)
        with self._all.store.tx():
            Users(self._all).remove(self.user.tenant, user_id)
            self._signin.log(self.user.tenant, self.user.user_id, "left", user_id, to)
            names = self._signin.left(self.user.tenant, user_id, role, to, self.user.user_id)
        for name in names if to is not None else ():
            Leaving(self._engine).pass_on(name, to, self.user.user_id)
        return True

    def take_over(self, user_id: str, to: str) -> dict:
        """Say later who takes over from someone who has left."""
        self._need("people")
        role = self._signin.role_before(self.user.tenant, user_id)
        if role is None:
            raise ValueError(f"'{user_id}' has not left")
        self._successor(role, to)
        self._signin.left(self.user.tenant, user_id, role, to, self.user.user_id)
        return Leaving(self._engine).pass_on(user_id, to, self.user.user_id)

    def left_behind(self) -> list[dict]:
        """What still waits for someone who has left."""
        self._need("people")
        return [{**w, "who": person(w["who"]), "title": self._sight.title(w["case_id"])} for w in Leaving(self._engine).left_behind()]

    def openings(self) -> list[dict]:
        self._need("people")
        return Users(self._all).openings(self.user.tenant)

    def open_flow(self, flow_id: str, user_id: str) -> None:
        self._need("people")
        Users(self._all).open_flow(self.user.tenant, flow_id, user_id, self.user.user_id)

    def close_flow(self, flow_id: str, user_id: str) -> bool:
        self._need("people")
        return Users(self._all).close_flow(self.user.tenant, flow_id, user_id)
