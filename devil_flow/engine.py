"""The Devil Flow engine.

How a case runs
---------------
1. ``start_case`` checks the case key (the same bill never starts two cases), writes ``case_started``
   and queues every root step.
2. A worker ``claim``s the next ready step (a row lock in Postgres, a write lock in SQLite) and holds a
   lease on it. While the step runs, the worker keeps renewing the lease, so a slow step is not run twice. If the
   worker dies, the lease runs out and another worker takes the step again. After ``longest_s`` a step counts as
   stuck: the lease is no longer renewed. A step that brought its worker down ``MAX_LAPSES`` times goes to a person.
3. The step runs outside any transaction. Side effects go through ``ctx.effect`` so they happen once.
4. The result is written to the journal in one transaction with the queue update. Outgoing edges are
   evaluated, and each target is scheduled or skipped by its join rule (all / any / n_of).
5. A failure is classed: transient -> retry later with backoff; data -> wait for a person;
   permanent -> block the case and alert. Money steps never retry on their own.
6. Gates (approval, human task) suspend the step. ``decide`` / ``complete_human`` resume it.

The journal is the record: every event carries the SHA-256 of the event before it in the same case,
so any edit to history breaks the chain (``verify_chain``). The step outputs that later steps read are
rebuilt from the journal, not from a separate cache.
"""
from __future__ import annotations

import contextlib
import copy
import datetime as dt
import hashlib
import json
import random
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from . import expr, proposals, renewed
from .contacts import ops
from .errors import (AccessDenied, ApprovalError, DataError, FlowInvalid, PermanentError, StepError, Suspend,
                     TenantBreach, TransientError)
from .flow import Flow, canonical, parse_flow, validate
from .key_places import KeyPlaces
from .lock import needs_lock
from .limits import may_decide
from .security import SecretStore, mask, scrub, sign, verify
from .steps.base import NOT_DONE
from .storage import Storage
from .store import SHARED, Store, check_tenant, dumps, loads

GENESIS = "0" * 64
HOUR, DAY = 3600, 86400
ACTIVE = ("ready", "running")
PAUSED = ("waiting", "needs_human", "blocked")
DONE = ("done", "skipped", "cancelled")
MAX_LAPSES = 3
AWAY_FOR = 4 * 3600  # how long a step waits for a system that does not answer at all, before a person is asked
LONGEST_PAUSE = 1800  # between two tries that each may need a person afterwards
TELL_AFTER = 600  # our ops contact hears of such a system after this long, once
OURS = "case_id = ? AND step_id = ? AND lease_owner = ? AND attempt = ? AND status = 'running'"  # with Engine._ours()


class Clock:
    def now(self) -> float:
        return time.time()


class FakeClock(Clock):
    def __init__(self, t: float = 1_767_225_600.0):  # 2026-01-01T00:00:00Z
        self.t = t

    def now(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class LeaseLost(Exception):
    """Another worker took this step after our lease ran out. Our result is thrown away."""


@dataclass
class CaseState:
    outputs: dict[str, Any] = field(default_factory=dict)
    status: dict[str, str] = field(default_factory=dict)
    edges: dict[tuple[str, str], bool] = field(default_factory=dict)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:20]}"


def event_hash(prev: str, case_id: str, n: int, ts: float, kind: str, step_id: str | None,
               actor: str | None, data_json: str) -> str:
    body = canonical({"case": case_id, "n": n, "ts": round(ts, 6), "kind": kind, "step": step_id,
                      "actor": actor, "data": json.loads(data_json)})
    return hashlib.sha256((prev + body).encode()).hexdigest()


class Ctx:
    """What a step sees while it runs."""

    def __init__(self, engine: "Engine", case: dict, flow: Flow, step_id: str, attempt: int, env: dict):
        self.engine = engine
        self.case = case
        self.case_id = case["case_id"]
        self.case_key = case["case_key"]
        self.tenant = case["tenant"]
        self.flow = flow
        self.step_id = step_id
        self.step = flow.steps[step_id]
        self.attempt = attempt
        self.env = env
        self.config = env.get("config") or {}
        self.trigger = env.get("trigger") or {}
        self.dry_run = bool(case.get("dry_run"))
        self.now = dt.datetime.fromtimestamp(engine.clock.now(), dt.timezone.utc)
        self._secrets_used: set[str] = set()

    @property
    def memory(self) -> dict:
        """Anything a step type wants to remember between runs, private to this client.
        Step types are shared by all clients, so they must never keep client data on themselves."""
        return self.engine._memory.setdefault((self.tenant, self.dry_run), {})

    def output(self, step_id: str):
        return self.env.get(step_id)

    def effect(self, name: str, fn: Callable[[str], dict], resend_safe: bool = False) -> dict:
        """Do an outside change once. resend_safe=True means the outside system ignores a repeat that carries
        the same idempotency key, so after an unclear failure the call may simply be sent again."""
        return self.engine._effect(self, name, fn, resend_safe)

    def secret(self, name: str, place: str) -> str:
        """The key to send to `place`, an address. One that runs out is fetched anew first (renewed.py). The client's owner has
        to have said yes to the address (key_places.py)."""
        found = renewed.current(self.engine.secrets, self.tenant, name)
        if found is None:
            raise PermanentError(f"secret '{name}' is not set for tenant '{self.tenant}'")
        self.hide(*found[1])
        KeyPlaces(self.engine, self.tenant).check(name, found[0], place, self.case_id)
        return found[0]

    def hide(self, *values: str) -> None:
        """Blank these out in everything this step saves."""
        self._secrets_used.update(v for v in values if len(v) >= 6)  # blanking out something shorter would damage ordinary text

    def scrub(self, obj):
        """Blank out the secrets this step used, in case an outside system echoed one back."""
        return scrub(obj, self._secrets_used)

    def ask_model(self, call: Callable[[Any], Any], payload: Any) -> Any:
        """Send something to an AI model with sensitive details masked, and restore them in the reply.
        The journal records how many details of each kind were masked, never the details."""
        from .privacy import Masker, ask_masked

        masker = Masker.for_client(self.config, self.engine.secrets.values(self.tenant))
        reply = ask_masked(call, payload, masker)
        self.note("sent to an AI model", masked=dict(masker.counts))
        return reply

    def send(self, channel: str, recipient: str, body: dict) -> str:
        return self.engine.enqueue_message(self.case_id, channel, recipient, self.scrub(body))

    def note(self, message: str, **data) -> None:
        with self.engine.store.tx():
            self.engine._append(self.case_id, "note", self.step_id, self.scrub({"message": message, **data}))

    def open_approval(self, **kw) -> None:
        self.engine._open_approval(self, **proposals.on_the_card(self, kw))


class Engine:
    def __init__(self, store: Store, registry=None, clock: Clock | None = None, worker_id: str | None = None,
                 lease_s: float = 300, longest_s: float = 3600, breaker_threshold: int = 5, breaker_window_s: float = 600,
                 breaker_open_s: float = 120, seed: int | None = None):
        from .steps import default_registry

        self.store = store
        self.registry = registry or default_registry()
        self.clock = clock or Clock()
        self.worker_id = worker_id or f"{socket.gethostname()}:{uuid.uuid4().hex[:6]}"
        self.lease_s = lease_s
        self.longest_s = longest_s
        self.seen_at = time.monotonic()  # when this worker last looked for work: does it still go round?
        self.step_limit = longest_s  # and how long the step it has now may run
        self.keys_looked_at = 0.0  # when the clock last looked for keys to renew (renewed.keep_alive)
        self.leaving = threading.Event()  # set when this process has to end: finish what you have, take nothing new
        self._everyones = store  # for the lease, which is the worker's and not a client's
        self.breaker_threshold = breaker_threshold
        self.breaker_window_s = breaker_window_s
        self.breaker_open_s = breaker_open_s
        self.secrets = SecretStore(store, self.clock)
        self.storage = Storage(store, self.clock)
        self._flows: dict[tuple[str, str, int], Flow] = {}
        self._memory: dict[tuple[str, bool], dict] = {}
        self._seed = seed
        self.tenant: str | None = None  # set on engines made by for_tenant()

    # ------------------------------------------------------------------ one client at a time

    def for_tenant(self, tenant: str) -> "Engine":
        """This engine, locked to one client: other clients' cases, approvals, flows and secrets do not exist
        for it. Steps run on such an engine, and so should any code that serves one client."""
        check_tenant(tenant)
        if self.tenant is not None:
            if tenant != self.tenant:
                raise TenantBreach(f"an engine for client '{self.tenant}' cannot be used for client '{tenant}'")
            return self
        view = copy.copy(self)
        view.tenant = tenant
        view.store = self.store.scoped(tenant)
        view.secrets = self.secrets.scoped(tenant)
        return view

    def _own_case(self, case_id: str) -> None:
        """Another client's case looks exactly like one that does not exist."""
        if self.tenant is not None and not self.store.one(
                "SELECT 1 AS x FROM cases WHERE case_id = ? AND tenant = ?", (case_id, self.tenant)):
            raise KeyError(f"no case {case_id}")

    def _all_clients_only(self, what: str) -> None:
        if self.tenant is not None:
            raise TenantBreach(f"{what} works across all clients; it cannot run on an engine for one client")

    # ------------------------------------------------------------------ flows

    def publish(self, doc: dict, by: str | None = None) -> tuple[str, int]:
        """Validate and store a new immutable version. Publishing an unchanged flow returns the latest version.

        On an engine from for_tenant() the flow is private to that client. Otherwise it goes in the shared
        library that every client can run, so a shared flow must not contain any client's details."""
        owner = self.tenant or SHARED
        body = {k: v for k, v in doc.items() if k != "version"}
        validate({**body, "version": 1}, self.registry)
        h = hashlib.sha256(canonical(body).encode()).hexdigest()
        with self.store.tx():
            latest = self.store.one(
                "SELECT version, doc_hash FROM flows WHERE tenant = ? AND flow_id = ? ORDER BY version DESC LIMIT 1",
                (owner, doc["flow"]))
            if latest and latest["doc_hash"] == h:
                return doc["flow"], latest["version"]
            version = (latest["version"] if latest else 0) + 1
            stored = {**body, "version": version}
            self.store.run(
                "INSERT INTO flows (tenant, flow_id, version, doc, doc_hash, published_at, published_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (owner, doc["flow"], version, dumps(stored), h, self.clock.now(), by))
        return doc["flow"], version

    def flow(self, flow_id: str, version: int | None = None, tenant: str | None = None) -> Flow:
        """The flow a client would run: its own private one if it has one with this id, else the shared one."""
        return self._stored_flow(*self._find_flow(flow_id, version, tenant))

    def _find_flow(self, flow_id: str, version: int | None, tenant: str | None) -> tuple[str, str, int]:
        for owner in filter(None, (tenant or self.tenant, SHARED)):
            row = self.store.one("SELECT MAX(version) AS v FROM flows WHERE tenant = ? AND flow_id = ?", (owner, flow_id))
            if row and row["v"] is not None:
                return owner, flow_id, int(version if version is not None else row["v"])
        raise KeyError(f"no published flow '{flow_id}'")

    def _stored_flow(self, owner: str, flow_id: str, version: int) -> Flow:
        if self.tenant is not None and owner not in (self.tenant, SHARED):
            raise TenantBreach(f"flow '{flow_id}' belongs to another client")
        key = (owner, flow_id, int(version))
        if key not in self._flows:
            row = self.store.one("SELECT doc FROM flows WHERE tenant = ? AND flow_id = ? AND version = ?", key)
            if row is None:
                raise KeyError(f"no flow '{flow_id}' version {version}")
            self._flows[key] = parse_flow(loads(row["doc"]))
        return self._flows[key]

    # ------------------------------------------------------------------ journal

    def _append(self, case_id: str, kind: str, step_id: str | None = None, data: Any = None,
                actor: str | None = None) -> int:
        """Append one event. Must be called inside a transaction."""
        tip = self.store.one(self.store.lock_case_sql(), (case_id,))
        if tip is None:
            raise KeyError(f"no case {case_id}")
        n = tip["last_n"] + 1
        ts = self.clock.now()
        data_json = dumps(mask(data if data is not None else {}))
        h = event_hash(tip["last_hash"], case_id, n, ts, kind, step_id, actor, data_json)
        self.store.run(
            "INSERT INTO journal (tenant, case_id, n, ts, kind, step_id, actor, data, prev_hash, hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (tip["tenant"], case_id, n, ts, kind, step_id, actor, data_json, tip["last_hash"], h))
        self.store.run("UPDATE cases SET last_n = ?, last_hash = ?, updated_at = ? WHERE case_id = ?",
                       (n, h, ts, case_id))
        return n

    def journal(self, case_id: str) -> list[dict]:
        self._own_case(case_id)
        rows = self.store.all("SELECT * FROM journal WHERE case_id = ? ORDER BY n", (case_id,))
        for r in rows:
            r["data"] = loads(r["data"])
        return rows

    def verify_chain(self, case_id: str) -> tuple[bool, list[str]]:
        """Recompute every hash. Any edited, inserted or deleted event shows up as a problem."""
        self._own_case(case_id)
        problems = []
        case = self.store.one("SELECT last_n, last_hash FROM cases WHERE case_id = ?", (case_id,))
        if case is None:
            return False, [f"no case {case_id}"]
        prev = GENESIS
        rows = self.store.all("SELECT * FROM journal WHERE case_id = ? ORDER BY n", (case_id,))
        for i, r in enumerate(rows, start=1):
            if r["n"] != i:
                problems.append(f"event {i} is missing (next is {r['n']})")
            if r["prev_hash"] != prev:
                problems.append(f"event {r['n']}: link to the event before is broken")
            h = event_hash(r["prev_hash"], case_id, r["n"], r["ts"], r["kind"], r["step_id"], r["actor"], r["data"])
            if h != r["hash"]:
                problems.append(f"event {r['n']} ({r['kind']}): content does not match its hash")
            prev = r["hash"]
        if rows and (case["last_n"] != rows[-1]["n"] or case["last_hash"] != rows[-1]["hash"]):
            problems.append("the case's recorded tip does not match the last event (events were removed)")
        return not problems, problems

    # ------------------------------------------------------------------ cases

    def start_case(self, flow_id: str, trigger: dict, tenant: str | None = None, config: dict | None = None,
                   version: int | None = None, dry_run: bool = False, actor: str | None = None) -> tuple[str, bool]:
        """Start a case. Returns (case_id, created). A trigger with a known case key returns the existing case."""
        tenant = check_tenant(tenant or self.tenant or "default")
        if self.tenant not in (None, tenant):
            raise TenantBreach(f"an engine for client '{self.tenant}' cannot start a case for client '{tenant}'")
        flow_ref = self._find_flow(flow_id, version, tenant)
        flow = self._stored_flow(*flow_ref)
        cfg = {**flow.config, **(config or {})}
        now_dt = dt.datetime.fromtimestamp(self.clock.now(), dt.timezone.utc)
        env = {"trigger": trigger, "config": cfg, "case": {"tenant": tenant, "flow": flow_id}}
        if flow.case_key:
            key = expr.render(flow.case_key, env, now_dt)
            if key in (None, ""):
                raise ValueError("case_key evaluated to nothing for this trigger")
            key = str(key)
        else:
            key = new_id("k")
        if dry_run:
            key = f"dry:{key}:{uuid.uuid4().hex[:8]}"
        with self.store.tx():
            existing = self.store.one(
                "SELECT case_id FROM cases WHERE tenant = ? AND flow_id = ? AND case_key = ?", (tenant, flow_id, key))
            if existing:
                self._append(existing["case_id"], "trigger_deduped", None, {"trigger": trigger}, actor)
                return existing["case_id"], False
            case_id = new_id("case")
            now = self.clock.now()
            self.store.run(
                "INSERT INTO cases (case_id, flow_tenant, flow_id, version, tenant, case_key, status, trigger, config, dry_run, "
                "created_at, updated_at, last_n, last_hash) VALUES (?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, ?, ?, 0, ?)",
                (case_id, flow_ref[0], flow_id, flow.version, tenant, key, dumps(trigger), dumps(cfg), int(dry_run), now, now, GENESIS))
            self._append(case_id, "case_started", None,
                         {"flow": flow_id, "version": flow.version, "case_key": key, "trigger": trigger,
                          "dry_run": dry_run, "flow_hash": flow.doc_hash(),
                          **({"flow_settings": sorted(set(flow.config) - set(config or {}))}  # not the client's own
                             if any(s.type == proposals.AGENT_STEP for s in flow.steps.values()) else {})}, actor)
            if flow.private:
                self.store.run("INSERT INTO private_cases (case_id, tenant) VALUES (?, ?)", (case_id, tenant))
            self._involve(case_id, actor, "started")
            for sid in flow.roots():
                self._schedule(case_id, flow, sid, now)
        return case_id, True

    def _involve(self, case_id: str, user_id: Any, part: str, step_id: str = "") -> None:
        """Note that a person has a part in this case, so that they may see it (sight.py)."""
        if user_id and isinstance(user_id, str):
            self.store.run("INSERT INTO case_people (tenant, case_id, user_id, part, step_id, since) "
                           "VALUES ((SELECT tenant FROM cases WHERE case_id = ?), ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                           (case_id, case_id, user_id, part, step_id, self.clock.now()))

    def case(self, case_id: str) -> dict:
        self._own_case(case_id)
        row = self.store.one("SELECT * FROM cases WHERE case_id = ?", (case_id,))
        if row is None:
            raise KeyError(f"no case {case_id}")
        row["trigger"] = loads(row["trigger"])
        row["config"] = loads(row["config"])
        return row

    def cases(self, status: str | None = None, flow_id: str | None = None, limit: int = 100) -> list[dict]:
        sql = "SELECT case_id, flow_id, version, tenant, case_key, status, created_at, updated_at FROM cases WHERE 1=1"
        params: list = []
        if self.tenant:
            sql += " AND tenant = ?"
            params.append(self.tenant)
        if status:
            sql += " AND status = ?"
            params.append(status)
        if flow_id:
            sql += " AND flow_id = ?"
            params.append(flow_id)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return self.store.all(sql, tuple(params))

    def tasks(self, case_id: str) -> list[dict]:
        self._own_case(case_id)
        return self.store.all("SELECT * FROM tasks WHERE case_id = ? ORDER BY available_at, step_id", (case_id,))

    def state(self, case_id: str) -> CaseState:
        """Rebuild step outputs, statuses and edge results from the journal."""
        st = CaseState()
        for ev in self.journal(case_id):
            s, d = ev["step_id"], ev["data"]
            k = ev["kind"]
            if k == "step_succeeded":
                st.outputs[s] = d.get("output")
                st.status[s] = "done"
                for dst, taken in (d.get("edges") or {}).items():
                    st.edges[(s, dst)] = bool(taken)
            elif k == "step_skipped":
                st.outputs[s] = None
                st.status[s] = "skipped"
                for dst in d.get("edges") or {}:
                    st.edges[(s, dst)] = False
        return st

    def cancel(self, case_id: str, actor: str, reason: str) -> None:
        self._own_case(case_id)
        with self.store.tx():
            event = self._append(case_id, "case_cancelled", None, {"reason": reason}, actor)
            self.store.run("UPDATE tasks SET status = 'cancelled', lease_owner = NULL WHERE case_id = ? "
                           "AND status NOT IN ('done', 'skipped')", (case_id,))
            self.store.run("UPDATE approvals SET status = 'closed' WHERE case_id = ? AND status = 'pending'", (case_id,))
            self.store.run("UPDATE cases SET status = 'cancelled' WHERE case_id = ?", (case_id,))
            self._tell(case_id, "cancelled", by=actor, event=event)
            proposals.mark(self, case_id)
            proposals.forget(self, case_id)
            proposals.drop(self, case_id, None, actor)

    # ------------------------------------------------------------------ scheduling

    def _schedule(self, case_id: str, flow: Flow, step_id: str, when: float) -> bool:
        if self.store.one("SELECT 1 AS x FROM tasks WHERE case_id = ? AND step_id = ?", (case_id, step_id)):
            return False
        st = self.registry.get(flow.steps[step_id].type)
        self.store.run(
            "INSERT INTO tasks (tenant, case_id, step_id, status, attempt, available_at, connector) "
            "VALUES ((SELECT tenant FROM cases WHERE case_id = ?), ?, ?, 'ready', 0, ?, ?)",
            (case_id, case_id, step_id, when, st.connector if st else None))
        self._append(case_id, "step_scheduled", step_id, {"type": flow.steps[step_id].type})
        return True

    def _join_decision(self, flow: Flow, state: CaseState, step_id: str) -> str:
        """'run', 'skip' or 'wait' for a step, from the results of its incoming edges."""
        incoming = flow.incoming(step_id)
        results = [state.edges.get((e.src, e.dst)) for e in incoming]
        taken = sum(1 for r in results if r is True)
        dead = sum(1 for r in results if r is False)
        pending = len(results) - taken - dead
        join = flow.steps[step_id].join
        if join == "all":
            if dead:
                return "skip"
            return "run" if pending == 0 else "wait"
        need = 1 if join == "any" else int(join["n_of"])
        if taken >= need:
            return "run"
        if taken + pending < need:
            return "skip"
        return "wait"

    def _advance(self, case_id: str, flow: Flow, src: str) -> None:
        """After src finished or was skipped, schedule or skip what comes next. Inside a transaction."""
        state = self.state(case_id)
        for e in flow.outgoing(src):
            dst = e.dst
            if self.store.one("SELECT 1 AS x FROM tasks WHERE case_id = ? AND step_id = ?", (case_id, dst)):
                continue
            decision = self._join_decision(flow, state, dst)
            if decision == "run":
                self._schedule(case_id, flow, dst, self.clock.now())
            elif decision == "skip":
                self.store.run(
                    "INSERT INTO tasks (tenant, case_id, step_id, status, attempt, available_at) "
                    "VALUES ((SELECT tenant FROM cases WHERE case_id = ?), ?, ?, 'skipped', 0, ?)",
                    (case_id, case_id, dst, self.clock.now()))
                self._append(case_id, "step_skipped", dst,
                             {"reason": "no input path was taken", "edges": {o.dst: False for o in flow.outgoing(dst)}})
                self._advance(case_id, flow, dst)
                state = self.state(case_id)

    def _refresh_case(self, case_id: str) -> str:
        case = self.store.one("SELECT status FROM cases WHERE case_id = ?", (case_id,))
        if case["status"] == "cancelled":
            return "cancelled"
        statuses = {r["status"] for r in self.store.all("SELECT status FROM tasks WHERE case_id = ?", (case_id,))}
        if statuses & set(ACTIVE):
            new = "running"
        elif "blocked" in statuses:
            new = "blocked"
        elif "needs_human" in statuses:
            new = "needs_human"
        elif "waiting" in statuses:
            new = "waiting"
        else:
            new = "completed"
        if new != case["status"]:
            self.store.run("UPDATE cases SET status = ? WHERE case_id = ?", (new, case_id))
            self._append(case_id, "case_completed" if new == "completed" else "case_status", None, {"status": new})
            if new == "completed":
                from .answers import finished
                finished(self, case_id)
        if new not in ("running", "waiting"):
            proposals.mark(self, case_id)
        return new

    # ------------------------------------------------------------------ workers

    def claim(self) -> dict | None:
        """Take the next ready step and hold a lease on it. Steps for a system whose breaker is open wait."""
        self._all_clients_only("the worker queue")
        if self.leaving.is_set():
            return None
        self.seen_at, self.step_limit = time.monotonic(), self.longest_s
        for _ in range(50):
            with self.store.tx():
                now = self.clock.now()
                row = self.store.one(self.store.claim_sql(), (now, now))
                if row is None:
                    return None
                task = self.store.one("SELECT * FROM tasks WHERE case_id = ? AND step_id = ?",
                                      (row["case_id"], row["step_id"]))
                if task["connector"] and task["connector"] not in self.registry.found_later() and self._must_wait(task, task["connector"], now):
                    continue
                flow = self._case_flow(task["case_id"])
                lease = flow.steps[task["step_id"]].lease_s or self.lease_s
                if task["status"] == "running":
                    self._append(task["case_id"], "lease_expired", task["step_id"],
                                 {"previous_worker": task["lease_owner"], "attempt": task["attempt"]})
                self.store.run(
                    "UPDATE tasks SET status = 'running', attempt = attempt + 1, lease_owner = ?, lease_until = ? "
                    "WHERE case_id = ? AND step_id = ?",
                    (self.worker_id, now + lease, task["case_id"], task["step_id"]))
                task["attempt"] += 1
                task["lease_owner"] = self.worker_id
                self.step_limit = max(self.longest_s, lease)
                return task
        return None

    def run_once(self) -> bool:
        task = self.claim()
        if task is None and not self.leaving.is_set() and proposals.wake(self):
            task = self.claim()
        if task is None:
            return False
        # from here on the step can only reach its own client's data
        own = self.for_tenant(task["tenant"])
        if own._lapses(task) >= MAX_LAPSES:
            own._finish(task, "needs_human", "step_failed", {"kind": "data", "attempt": task["attempt"], "error":
                        f"the worker stopped {MAX_LAPSES} times in the middle of this step. Running it again could bring it down again"})
        else:
            own._execute(task)
        return True

    def _lapses(self, task: dict) -> int:
        """How many workers have stopped in the middle of this step since a person last looked at it."""
        n = 0
        for e in self.store.all("SELECT kind FROM journal WHERE case_id = ? AND step_id = ? ORDER BY n DESC", (task["case_id"], task["step_id"])):
            if e["kind"] == "lease_expired":
                n += 1
            elif e["kind"] not in ("step_started", "note") and not e["kind"].startswith("effect_"):
                break
        return n

    @contextlib.contextmanager
    def _keep_lease(self, task: dict, lease: float):
        """Renew the lease three times per lease while the step runs, from a thread of its own."""
        over, end = threading.Event(), time.monotonic() + max(self.longest_s, lease)

        def beat():
            store = self._everyones
            try:
                while not over.wait(lease / 3):
                    if time.monotonic() >= end:
                        print(f"step {task['step_id']} of {task['case_id']} has run for {max(self.longest_s, lease):.0f} s and counts as stuck", flush=True)
                        return
                    try:
                        with store.tx():
                            if not store.run(f"UPDATE tasks SET lease_until = ? WHERE {OURS}", (self.clock.now() + lease, *self._ours(task))):
                                return
                    except Exception as e:  # noqa: BLE001 - the database may be back at the next beat
                        print(f"could not renew a lease: {type(e).__name__}", flush=True)
            finally:
                store.close()  # this thread's own connection

        t = threading.Thread(target=beat, daemon=True, name="lease")
        t.start()
        try:
            yield
        finally:
            over.set()
            t.join(5)

    def run_until_idle(self, max_steps: int = 100_000) -> int:
        n = 0
        while n < max_steps and self.run_once():
            n += 1
        return n

    def work_forever(self, poll_s: float = 1.0, tick_every_s: float = 30.0) -> None:  # pragma: no cover
        last_tick = 0.0
        while not self.leaving.is_set():
            if not self.run_once():
                self.leaving.wait(poll_s)
            if time.time() - last_tick > tick_every_s:
                self.tick()
                last_tick = time.time()

    def _case_flow(self, case_id: str) -> Flow:
        c = self._flow_of(case_id)
        return self._stored_flow(c["flow_tenant"], c["flow_id"], c["version"])

    def _flow_of(self, case_id: str) -> dict:
        return self.store.one("SELECT flow_tenant, flow_id, version FROM cases WHERE case_id = ?", (case_id,))

    def _env(self, case: dict, state: CaseState) -> dict:
        first = self.store.one("SELECT actor FROM journal WHERE case_id = ? AND n = 1", (case["case_id"],))
        env = {
            "trigger": case["trigger"],
            "config": case["config"],
            "case": {"id": case["case_id"], "key": case["case_key"], "tenant": case["tenant"],
                     "flow": case["flow_id"], "version": case["version"], "dry_run": bool(case["dry_run"]),
                     "started_by": first["actor"] if first else None},
        }
        env.update(state.outputs)
        return env

    def _execute(self, task: dict) -> None:
        case = self.case(task["case_id"])
        flow = self._stored_flow(case["flow_tenant"], case["flow_id"], case["version"])
        step = flow.steps[task["step_id"]]
        st = self.registry.get(step.type)
        state = self.state(case["case_id"])
        env = self._env(case, state)
        ctx = Ctx(self, case, flow, step.id, task["attempt"], env)
        if not self._find_line(task, st, step, env, ctx):
            return
        with self.store.tx():
            self._append(case["case_id"], "step_started", step.id,
                         {"attempt": task["attempt"], "worker": self.worker_id, "type": step.type,
                          "type_version": st.version if st else None})
        try:
            if st is None:
                raise PermanentError(f"step type '{step.type}' is not installed on this worker")
            if st.side_effect == "money" or (st.side_effect != "pure" or step.type == "human.task") and proposals.of(self, case["case_id"]):
                self._check_money_guard(flow, state, step.id)
            params = expr.render(step.params, env, ctx.now)
            with self._keep_lease(task, step.lease_s or self.lease_s):
                out = st.simulate(ctx, params) if ctx.dry_run and st.side_effect in ("write", "money") else st.run(ctx, params)
            if out is None:
                out = {}
            if not isinstance(out, dict):
                out = {"value": out}
            out = ctx.scrub(out)
            edges = self._edge_results(flow, env, step.id, out, ctx.now)
        except Suspend as s:
            if task["connector"] and not ctx.dry_run:
                self._breaker_success(task["connector"])
            self._finish(task, "waiting", "step_waiting", ctx.scrub({"reason": s.reason, **s.details}))
            return
        except expr.ExprError as e:
            self._fail(task, st, DataError(f"expression error: {e}"))
            return
        except StepError as e:
            e.message, e.details = ctx.scrub(e.message), ctx.scrub(e.details)
            self._fail(task, st, e)
            return
        except LeaseLost:
            return
        except (TenantBreach, AccessDenied) as e:
            self._fail(task, st, PermanentError(str(e)))
            return
        except Exception as e:  # noqa: BLE001
            kind = PermanentError if (st is None or st.side_effect == "pure") else TransientError
            self._fail(task, st, kind(ctx.scrub(f"{type(e).__name__}: {e}")))
            return
        if task["connector"] and not ctx.dry_run:
            self._breaker_success(task["connector"])
        self._succeed(task, flow, out, edges)

    def _edge_results(self, flow: Flow, env: dict, step_id: str, out: dict, now) -> dict[str, bool]:
        env2 = {**env, step_id: out}
        return {e.dst: (True if e.when is None else bool(expr.render(e.when, env2, now))) for e in flow.outgoing(step_id)}

    def _check_money_guard(self, flow: Flow, state: CaseState, step_id: str) -> None:
        """Runtime check, on top of the validator: a money step needs an approved gate before it."""
        gates = [a for a in flow.ancestors(step_id) if flow.steps[a].type == "approval.gate"]
        if not any(state.status.get(g) == "done" and (state.outputs.get(g) or {}).get("approved") is True for g in gates):
            raise PermanentError("a step that moves money, or that an agent proposed, was reached without an approved gate before it; refusing to run")

    def _ours(self, task: dict) -> tuple:
        # the attempt too: after a deploy the new worker can have the same name as the old one
        return task["case_id"], task["step_id"], self.worker_id, task["attempt"]

    def _owned(self, task: dict) -> None:
        if not self.store.run(f"UPDATE tasks SET lease_owner = lease_owner WHERE {OURS}", self._ours(task)):
            raise LeaseLost()

    def _succeed(self, task: dict, flow: Flow, out: dict, edges: dict, actor: str | None = None,
                 kind: str = "step_succeeded", check_lease: bool = True) -> None:
        try:
            with self.store.tx():
                if check_lease:
                    self._owned(task)
                self.store.run("UPDATE tasks SET status = 'done', lease_owner = NULL, lease_until = NULL "
                               "WHERE case_id = ? AND step_id = ?", (task["case_id"], task["step_id"]))
                if flow.steps[task["step_id"]].type == proposals.AGENT_STEP:
                    proposals.forget(self, task["case_id"], task["step_id"])
                self._append(task["case_id"], kind, task["step_id"],
                             {"output": out, "edges": edges, "attempt": task.get("attempt")}, actor)
                self._advance(task["case_id"], flow, task["step_id"])
                self._refresh_case(task["case_id"])
        except LeaseLost:
            pass

    def _finish(self, task: dict, status: str, kind: str, data: dict, available_at: float | None = None) -> None:
        try:
            with self.store.tx():
                self._owned(task)
                self.store.run(
                    "UPDATE tasks SET status = ?, lease_owner = NULL, lease_until = NULL, available_at = ? "
                    "WHERE case_id = ? AND step_id = ?",
                    (status, available_at if available_at is not None else self.clock.now(), task["case_id"], task["step_id"]))
                self._append(task["case_id"], kind, task["step_id"], data)
                if kind == "step_waiting":
                    self._involve(task["case_id"], data.get("assignee"), "does", task["step_id"])
                    if data.get("assignee"):
                        self._duties().given(task["case_id"], task["step_id"], data["assignee"], data.get("due"))
                        self._duties().to_stand_in(task["case_id"], task["step_id"], data["assignee"])
                self._refresh_case(task["case_id"])
                if status in ("needs_human", "blocked"):
                    self._alert(task["case_id"], task["step_id"], status, data)
                    self._tell(task["case_id"], "held_up")
        except LeaseLost:
            pass

    def _retry_policy(self, task: dict, st) -> tuple[int, float, float]:
        step = self._case_flow(task["case_id"]).steps[task["step_id"]]
        side = st.side_effect if st else "pure"
        default_attempts = {"pure": 1, "read": 4, "write": 4, "money": 1}[side]
        r = step.retry or {}
        attempts = int(r.get("max_attempts", default_attempts))
        if side == "money":
            attempts = 1
        return attempts, float(r.get("backoff_s", 5)), float(r.get("max_backoff_s", 600))

    def _fail(self, task: dict, st, err: StepError) -> None:
        data = {"error": err.message, "kind": err.kind, "attempt": task["attempt"], **mask(err.details)}
        if err.details.get("answered") and task["connector"]:
            self._breaker_success(task["connector"])  # not what we hoped for, but it is there
        if err.kind == "transient":
            if task["connector"] and not err.details.get("answered"):
                self._breaker_failure(task["connector"], {**task, "unsure": err.unsure})
            if err.unsure:  # trying again can't tell us more, so nobody has to wait for that
                self._finish(task, "needs_human", "step_failed", {**data, "kind": "data", "error": f"{err.message}. It may have been done "
                             f"all the same, and we cannot tell: check {task['connector'] or 'the other system'} and resolve this step by hand"})
                return
            attempts, base, cap = self._retry_policy(task, st)
            tries, rounds, away_since = self._tries(task)
            again = tries + 1 < attempts
            if err.details.get("away") and attempts > 1:  # the flow may allow for more, not for less
                again = rounds + 1 < attempts or self.clock.now() - (away_since or self.clock.now()) < AWAY_FOR
            if again:
                rnd = random.Random(self._seed if self._seed is not None else None)
                if self._seed is not None:
                    rnd.seed(f"{self._seed}:{task['case_id']}:{task['step_id']}:{task['attempt']}")
                delay = min(cap, base * (2 ** min(rounds, 30)))
                delay = delay / 2 + rnd.random() * delay / 2  # "equal jitter": spread retries out
                if task.get("trial"):
                    delay = min(delay, self.breaker_open_s)  # it can be the next one that tries, too
                if err.details.get("retry_after_s"):  # not before the other side wants us back, and not all at that very moment
                    delay = max(delay, float(err.details["retry_after_s"]) + rnd.random() * base)
                self._finish(task, "ready", "step_retry_scheduled", {**data, "delay_s": round(delay, 3)},
                             available_at=self.clock.now() + delay)
                return
            data["reason"] = f"gave up after {rounds + 1} attempt(s)"
            self._finish(task, "needs_human", "step_failed", data)
        elif err.kind == "data":
            self._finish(task, "needs_human", "step_failed", data)
        else:
            self._finish(task, "blocked", "step_failed", data)

    # ------------------------------------------------------------------ circuit breaker

    # `open_until` is 0 while all is well. After too many failures in a row it is the time until which everybody waits.
    # Then one step may try. If that works all go on, otherwise everybody waits again.

    def _must_wait(self, task: dict, system: str, now: float) -> bool:
        """Is this system away? Then its steps wait together. Called inside the transaction that takes the step."""
        br = self.store.one("SELECT open_until FROM breakers WHERE tenant = ? AND connector = ?", (task["tenant"], system))
        until = br["open_until"] if br else 0
        if not until:
            return False
        if until <= now:
            first = None if self._settles({**task, **self._flow_of(task["case_id"])}) else self._who_tries_first(task, system, now)
            if first:
                self.store.run("UPDATE tasks SET status = 'ready', available_at = ?, lease_owner = NULL, connector = ? WHERE case_id = ? AND step_id = ?",
                               (first, system, task["case_id"], task["step_id"]))
                return True
            if self.store.run("UPDATE breakers SET open_until = ? WHERE tenant = ? AND connector = ? AND open_until = ?",
                              (now + self.breaker_open_s, task["tenant"], system, until)):
                task["trial"] = system  # this step is the one that tries
                return False
            until = now + self.breaker_open_s  # another worker was faster
        self._put_off(task["tenant"], system, until, "available_at < ?", until)
        self.store.run("UPDATE tasks SET status = 'ready', available_at = ?, lease_owner = NULL, connector = ? WHERE case_id = ? AND step_id = ?",
                       (until, system, task["case_id"], task["step_id"]))
        return True

    def _settles(self, task: dict) -> bool:
        """`task` also names the flow and its version."""
        step = self._stored_flow(task["flow_tenant"], task["flow_id"], task["version"]).steps[task["step_id"]]
        st = self.registry.get(step.type)
        return st is None or st.settles(step.params)

    def _who_tries_first(self, task: dict, system: str, now: float) -> float | None:
        """This step makes a change that can't be sent twice. If it tries and gets no clear answer, a person has to look.
        So a step that can settle that by itself goes first, when one waits for the same system. Returns when this one can
        come back, or None if there is no such step."""
        kinds = self.store.all("SELECT c.flow_tenant, c.flow_id, c.version, t.step_id, MIN(t.available_at) AS at FROM tasks t "
                               "JOIN cases c ON c.case_id = t.case_id WHERE t.tenant = ? AND t.connector = ? AND t.status = 'ready' "
                               "GROUP BY c.flow_tenant, c.flow_id, c.version, t.step_id ORDER BY at", (task["tenant"], system))
        k = next((k for k in kinds if self._settles(k)), None)
        if k is None:
            return None
        if k["at"] > now + 5:
            return k["at"] + 1  # the system asked it to wait until then
        self.store.run("UPDATE tasks SET available_at = 0 WHERE (case_id, step_id) IN (SELECT t.case_id, t.step_id FROM tasks t "
                       "JOIN cases c ON c.case_id = t.case_id WHERE t.tenant = ? AND t.connector = ? AND t.status = 'ready' AND t.step_id = ? "
                       "AND c.flow_tenant = ? AND c.flow_id = ? AND c.version = ? ORDER BY t.available_at LIMIT 1"
                       f"{self.store.passing_over().replace('UPDATE', 'UPDATE OF t')})",
                       (task["tenant"], system, k["step_id"], k["flow_tenant"], k["flow_id"], k["version"]))
        return now + 1  # another worker may have it already; then that is the one that tries

    def _put_off(self, tenant: str, system: str, until: float, which: str, value: float) -> None:
        """Another time for the steps that wait for this system. Those that another worker has in its hands are passed
        over, never waited for: two workers would otherwise wait for each other."""
        self.store.run("UPDATE tasks SET available_at = ? WHERE (case_id, step_id) IN (SELECT case_id, step_id FROM tasks "
                       f"WHERE tenant = ? AND connector = ? AND status = 'ready' AND {which}{self.store.passing_over()})", (until, tenant, system, value))

    def _find_line(self, task: dict, st, step, env: dict, ctx: Ctx) -> bool:
        """Which system will this step call? For a web call only its address tells. False if the step must wait for it."""
        if st is None or ctx.dry_run:
            return True
        try:
            system = st.line(expr.render(step.params, env, ctx.now))
        except Exception:  # noqa: BLE001 - running the step says what is wrong with it
            return True
        if system == task["connector"]:
            return True  # claim() has looked already
        try:
            with self.store.tx():
                self._owned(task)
                now = self.clock.now()
                if task.pop("trial", None):  # it won't tell whether that one is back, so let the next one try
                    self.store.run("UPDATE breakers SET open_until = ? WHERE tenant = ? AND connector = ? AND open_until > ?",
                                   (now, task["tenant"], task["connector"], now))
                if system and self._must_wait(task, system, now):
                    return False
                self.store.run("UPDATE tasks SET connector = ? WHERE case_id = ? AND step_id = ?", (system, task["case_id"], task["step_id"]))
        except LeaseLost:
            return False
        task["connector"] = system
        return True

    def _tries(self, task: dict) -> tuple[int, int, float | None]:
        """Since a person last sent this step off again: (tries that count, all tries, since when nobody answers)."""
        tries, rounds, since = 0, 0, None
        for e in self.store.all("SELECT kind, ts, data FROM journal WHERE case_id = ? AND step_id = ? "
                                "AND kind IN ('step_retry_scheduled', 'step_resolved') ORDER BY n DESC", (task["case_id"], task["step_id"])):
            if e["kind"] == "step_resolved":
                break
            rounds += 1
            if loads(e["data"]).get("away"):
                since = e["ts"]
            else:
                tries += 1
        return tries, rounds, since

    def _breaker_failure(self, system: str, task: dict) -> None:
        with self.store.tx():
            now = self.clock.now()
            # two workers can be the first to notice at the same moment, and each failure has to count
            self.store.run("INSERT INTO breakers (tenant, connector, failures, window_start, open_until) VALUES (?, ?, 0, ?, 0) "
                           "ON CONFLICT (tenant, connector) DO NOTHING", (self.tenant, system, now))
            row = self.store.one(self.store.lock_row_sql("SELECT * FROM breakers WHERE tenant = ? AND connector = ?"), (self.tenant, system))
            failures, start, open_until = row["failures"] + 1, row["window_start"], row["open_until"]
            costly = task.get("trial") and task.get("unsure")  # it cost a person's time
            if open_until and not costly:
                failures -= 1  # so above the threshold this counts the costly tries
            if failures == 1 or now - (open_until or start) > self.breaker_window_s:
                failures, start, open_until = 1, now, 0  # the earlier ones were another time
            if open_until or failures >= self.breaker_threshold:
                pause = min(self.breaker_open_s * 2 ** min(max(failures - self.breaker_threshold, 0), 20), LONGEST_PAUSE) if costly else 0
                open_until = max(open_until, now + max(pause, self.breaker_open_s))  # one that began earlier doesn't make it shorter
            self.store.run("UPDATE breakers SET failures = ?, window_start = ?, open_until = ? WHERE tenant = ? AND connector = ?",
                           (failures, start, open_until, self.tenant, system))
            if open_until and now - start >= TELL_AFTER:
                self._tell_away(system, start, now, task)

    def _tell_away(self, system: str, since: float, now: float, task: dict) -> None:
        if any(loads(e["data"])["system"] == system for e in self.store.all(
                "SELECT data FROM journal WHERE tenant = ? AND kind = 'system_away' AND ts >= ?", (self.tenant, since))):
            return
        n = self.store.one("SELECT COUNT(*) AS n FROM tasks WHERE tenant = ? AND connector = ? AND status IN ('ready', 'running')",
                           (self.tenant, system))["n"]
        self._append(task["case_id"], "system_away", task["step_id"], {"system": system, "since": since, "waiting": n})
        self._alert(task["case_id"], task["step_id"], "is waiting", {"error": f"{system} has not worked for {(now - since) / 60:.0f} minutes. "
                    f"Steps waiting for it: {n}. They go on by themselves when it is back"})

    def _breaker_success(self, system: str) -> None:
        with self.store.tx():
            row = self.store.one("SELECT failures, open_until FROM breakers WHERE tenant = ? AND connector = ?", (self.tenant, system))
            if not row or not (row["failures"] or row["open_until"]):
                return
            self.store.run("UPDATE breakers SET failures = 0, open_until = 0 WHERE tenant = ? AND connector = ?", (self.tenant, system))
            if row["open_until"]:  # it is back: those who waited for it go on now
                self._put_off(self.tenant, system, self.clock.now(), "available_at = ?", row["open_until"])

    def breakers(self) -> list[dict]:
        if self.tenant:
            return self.store.all("SELECT * FROM breakers WHERE tenant = ? ORDER BY connector", (self.tenant,))
        return self.store.all("SELECT * FROM breakers ORDER BY tenant, connector")

    # ------------------------------------------------------------------ side effects, exactly once

    def _effect(self, ctx: Ctx, name: str, fn: Callable[[str], dict], resend_safe: bool = False) -> dict:
        key = hashlib.sha256(
            f"{ctx.tenant}|{ctx.case['flow_id']}|{ctx.case_key}|{ctx.step_id}|{name}".encode()).hexdigest()[:40]
        row = self.store.one("SELECT * FROM effects WHERE idem_key = ?", (key,))
        st = self.registry.get(ctx.step.type)
        if row and row["status"] == "committed":
            with self.store.tx():
                self._append(ctx.case_id, "effect_reused", ctx.step_id, {"effect": name, "idem_key": key})
            return loads(row["result"])
        if row and row["status"] == "intent" and resend_safe:
            with self.store.tx():
                self._append(ctx.case_id, "effect_resent", ctx.step_id, {"effect": name, "idem_key": key})
            result = fn(key)
            self._commit_effect(ctx, key, name, result or {}, reconciled=False)
            return result or {}
        if row and row["status"] == "intent":
            result = st.reconcile(ctx, key, name) if st else None
            if result is NOT_DONE:
                self._abandon_effect(ctx, key, name, "the outside system says it was not done")
                return self._effect(ctx, name, fn, resend_safe)
            if result is None:
                raise DataError(
                    f"an earlier attempt may already have done '{name}' and we cannot tell; "
                    f"check {st.connector if st else 'the outside system'} and resolve this step by hand",
                    idem_key=key)
            self._commit_effect(ctx, key, name, result, reconciled=True)
            return result
        with self.store.tx():
            self._owned({"case_id": ctx.case_id, "step_id": ctx.step_id, "attempt": ctx.attempt})  # not if another worker took over
            now = self.clock.now()
            self.store.run("INSERT INTO effects (tenant, idem_key, case_id, step_id, name, status, created_at, updated_at) "
                           "VALUES (?, ?, ?, ?, ?, 'intent', ?, ?)", (ctx.tenant, key, ctx.case_id, ctx.step_id, name, now, now))
            self._append(ctx.case_id, "effect_intent", ctx.step_id, {"effect": name, "idem_key": key})
        try:
            result = ctx.scrub(fn(key))
        except StepError as e:
            if e.details.get("not_applied"):
                self._abandon_effect(ctx, key, name, ctx.scrub(e.message))
            elif not resend_safe and st and not st.settles(ctx.step.params):
                e.unsure = True
            raise
        self._commit_effect(ctx, key, name, result or {}, reconciled=False)
        return result or {}

    def _abandon_effect(self, ctx: Ctx, key: str, name: str, why: str) -> None:
        """The change certainly did not happen, so the next attempt may do it as if for the first time."""
        with self.store.tx():
            self.store.run("DELETE FROM effects WHERE idem_key = ? AND status = 'intent'", (key,))
            self._append(ctx.case_id, "effect_abandoned", ctx.step_id, {"effect": name, "idem_key": key, "error": why})

    def _commit_effect(self, ctx: Ctx, key: str, name: str, result: dict, reconciled: bool) -> None:
        with self.store.tx():
            self.store.run("UPDATE effects SET status = 'committed', result = ?, updated_at = ? WHERE idem_key = ?",
                           (dumps(result), self.clock.now(), key))
            self._append(ctx.case_id, "effect_committed", ctx.step_id,
                         {"effect": name, "idem_key": key, "result": result, "reconciled": reconciled})

    # ------------------------------------------------------------------ messages

    def enqueue_message(self, case_id: str | None, channel: str, recipient: str, body: dict,
                        tenant: str | None = None) -> str:
        """Queue a message. It belongs to the case's client; without a case, say which client it is for.
        About a private request it says only that there is something to read (answers.quiet)."""
        if case_id:
            tenant = self.case(case_id)["tenant"]
            if body.get("kind") != "human_task" and self.store.one("SELECT 1 AS x FROM private_cases WHERE case_id = ?", (case_id,)):
                from .answers import quiet  # a task keeps its words for the app; the Dispatcher takes them out
                body = quiet(body)
        else:
            tenant = check_tenant(tenant or self.tenant)
        msg_id = new_id("msg")
        with self.store.tx():
            self.store.run("INSERT INTO outbox (tenant, msg_id, case_id, channel, recipient, body, status, created_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)",
                           (tenant, msg_id, case_id, channel, recipient, dumps(body), self.clock.now()))
            if case_id:
                self._append(case_id, "message_queued", None,
                             {"msg_id": msg_id, "channel": channel, "to": recipient, "kind": body.get("kind")})
        return msg_id

    def outbox(self, status: str = "pending") -> list[dict]:
        sql, params = "SELECT * FROM outbox WHERE status = ?", [status]
        if self.tenant:
            sql += " AND tenant = ?"
            params.append(self.tenant)
        rows = self.store.all(sql + " ORDER BY created_at", tuple(params))
        for r in rows:
            r["body"] = loads(r["body"])
        return rows

    def may_take(self, user_id: str) -> bool:
        """Can this person be given a task at this client?"""
        from .access import ROLES
        if not isinstance(user_id, str):
            return False
        row = self.store.one("SELECT role FROM users WHERE tenant = ? AND user_id = ?", (self.tenant, user_id))
        return row is not None and row["role"] != "engineer" and "finish_task" in ROLES[row["role"]]

    def not_by(self, tenant: str, askers: list[str]) -> list[str]:
        """Who may not answer: whoever asks, and who let them in, as long as the owner hasn't said they know them (signin.py)."""
        rows = {r["user_id"]: r["by_user"] for r in self.store.all("SELECT user_id, by_user FROM vouched WHERE tenant = ?", (tenant,))} if askers else {}
        return list(dict.fromkeys([*askers, *(rows[a] for a in askers if a in rows)]))

    def lost_the_right(self, tenant: str, user_id: str) -> bool:
        """Has this person left, or a role that may not approve? Approvers who only answer messages need no login, so an
        unknown name is fine."""
        from .access import ROLES
        row = self.store.one("SELECT role FROM users WHERE tenant = ? AND user_id = ?", (tenant, user_id))
        if row:
            return "approve" not in ROLES[row["role"]]
        return self.store.one("SELECT 1 AS x FROM former_users WHERE tenant = ? AND user_id = ?", (tenant, user_id)) is not None

    def _duties(self):
        from .duties import Duties
        return Duties(self)

    def _tell(self, case_id: str, what: str, **more) -> None:
        """Tell whoever asked for this (answers.py)."""
        from .answers import tell
        tell(self, case_id, what, **more)

    def _alert(self, case_id: str, step_id: str, status: str, data: dict) -> None:
        cfg = loads(self.store.one("SELECT config FROM cases WHERE case_id = ?", (case_id,))["config"]) or {}
        to = ops(cfg)
        if to:
            self.enqueue_message(case_id, *to,
                                 {"kind": "alert", "status": status, "case_id": case_id, "step": step_id,
                                  "text": f"Case {case_id}: step '{step_id}' {status.replace('_', ' ')}: {data.get('error', '')}"})

    # ------------------------------------------------------------------ approvals

    def _open_approval(self, ctx: Ctx, approvers: list[dict], quorum: int, timeout_s: float, message: str,
                       facts: dict, maker: str | None = None, not_by: list[str] | None = None, escalate_to: list[dict] | None = None,
                       channel: str = "console", round_: int = 1, own_limits: dict | None = None,
                       agreed: list[str] | None = None, prefix: str = "", seats: list[str] | None = None,
                       line: str | None = None, failed: list[str] | None = None, lock: bool = False, picture: str | list | None = None) -> None:
        """Ask people for a yes. `quorum` is how many of them are still needed, `agreed` who said yes before, and
        `seats` for whom they said it: a stand-in's yes and that of the person they stood in for are one."""
        from .away import Away
        own = self.not_by(ctx.tenant, not_by or [])
        eligible = [a for a in approvers if a["id"] not in own]
        if len(eligible) < len(approvers):
            ctx.note("maker removed from approvers (maker-checker)", maker=maker,
                     removed=[a["id"] for a in approvers if a["id"] in own])
        if len(eligible) < quorum:  # don't wait for the time to run out: ask who would be asked next, within their own limit
            known = {a["id"] for a in eligible}
            eligible += [a for a in escalate_to or [] if a["id"] not in own and a["id"] not in known
                         and may_decide(a["id"], facts.get("amount") or 0, own_limits or {})]
        if len(eligible) < quorum:
            raise DataError(f"only {len(eligible)} eligible approver(s) for a quorum of {quorum}", maker=maker)
        deadline = self.clock.now() + timeout_s
        request = {"quorum": quorum, "timeout_s": timeout_s, "message": message, "facts": facts, "maker": maker, "not_by": own,
                   "escalate_to": escalate_to or [], "channel": channel, "own_limits": own_limits or {},
                   "agreed": agreed or [], "seats": seats or [], "line": line, "failed": failed or [], "lock": lock, "picture": picture}
        with self.store.tx():
            private = self.store.one("SELECT 1 AS x FROM private_cases WHERE case_id = ?", (ctx.case_id,)) is not None
            if not private:
                self._involve(ctx.case_id, maker, "asked")  # can be a typed name, so it opens nothing private
            away, asked = Away(self), {a["id"] for a in eligible} | set(agreed or []) | set(seats or [])
            for a in eligible:
                other = None if private else away.stands_in(a["id"], facts.get("amount") or 0, request["own_limits"], own, asked)
                if other:
                    asked.add(other)
                    self._open_request(ctx.case_id, ctx.step_id, away.contact(ctx.case_id, other), {**request, "for": a["id"]}, round_, deadline, prefix)
                else:
                    self._open_request(ctx.case_id, ctx.step_id, a, request, round_, deadline, prefix)
            self._append(ctx.case_id, "approval_requested", ctx.step_id,
                         {"approvers": sorted(r["approver"] for r in self.store.all(
                             "SELECT approver FROM approvals WHERE case_id = ? AND step_id = ? AND round = ? AND status = 'pending'",
                             (ctx.case_id, ctx.step_id, round_))),
                          "quorum": quorum, "round": round_, "deadline": deadline, "facts": facts,
                          **({"failed": failed} if failed else {})})

    def _open_request(self, case_id: str, step_id: str, a: dict, request: dict, round_: int, deadline: float, prefix: str = "") -> None:
        """Ask one person. `request["for"]` names the person they stand in for."""
        from .duties import SHORTEST
        self._involve(case_id, a["id"], "decides", step_id)
        aid = new_id("apr")
        self.store.run("INSERT INTO approvals (tenant, approval_id, case_id, step_id, approver, round, status, request, deadline) "
                       "VALUES ((SELECT tenant FROM cases WHERE case_id = ?), ?, ?, ?, ?, ?, 'pending', ?, ?)",
                       (case_id, aid, case_id, step_id, a["id"], round_, dumps({**request, "approver": a}), deadline))
        self._ask_approver(case_id, aid, a, {**request, "message": prefix + request["message"]})
        if self.lost_the_right(self.case(case_id)["tenant"], a["id"]):  # the flow names them, but their yes won't count
            self._alert(case_id, step_id, "waiting", {"error": f"{a['id']} was asked, but can't approve here any more"})
        if request["timeout_s"] >= SHORTEST:
            self._duties().given(case_id, step_id, a["id"], None, chase_at=max(deadline - request["timeout_s"] / 2, self.clock.now()))

    def _ask_approver(self, case_id: str, aid: str, a: dict, request: dict) -> None:
        to = a.get("channel", request["channel"])
        # The facts stay inside, and so do the codes that make an answer count: this text is stored and can end up in a log.
        # The sender makes the codes when a message with buttons goes out (channels.py).
        other = request.get("for")
        gone = other and self.store.one("SELECT 1 AS x FROM former_users WHERE tenant = (SELECT tenant FROM cases WHERE case_id = ?) AND user_id = ?",
                                        (case_id, other))
        text = request["message"] + (f" (for {other}, who {'has left' if gone else 'is away'})" if other else "")
        body = {"kind": "approval_request", "approval_id": aid, "text": text,
                **({"picture": request["picture"]} if request.get("picture") else {}),
                "approve": {"decision": "approve"},
                "reject": {"decision": "reject"}}
        locked = needs_lock(self.store, self.case(case_id)["tenant"], request)
        by_ai = proposals.of(self, case_id) is not None  # a message doesn't show what it wrote
        if request.get("failed") or locked or by_ai:  # not a thing to say yes to from a message
            body = {k: v for k, v in body.items() if k not in ("approve", "reject")} | {
                "text": text + (" A check failed. Open the app to read it." if request.get("failed") else
                                " Open the app to read what it wrote." if by_ai else " Open the app to answer.")}
        self.enqueue_message(case_id, to, a.get("address", a["id"]), body)

    def _remind_approver(self, approval_id: str) -> None:
        row = self.store.one("SELECT case_id, step_id, approver, request FROM approvals WHERE approval_id = ?", (approval_id,))
        req = loads(row["request"])
        self._append(row["case_id"], "reminded", row["step_id"], {"who": row["approver"]})
        self._ask_approver(row["case_id"], approval_id, req["approver"], {**req, "message": "[Reminder] " + req["message"]})

    def approvals(self, case_id: str | None = None, status: str | None = None) -> list[dict]:
        sql, params = "SELECT * FROM approvals WHERE 1=1", []
        if self.tenant:
            sql += " AND tenant = ?"
            params.append(self.tenant)
        if case_id:
            sql += " AND case_id = ?"
            params.append(case_id)
        if status:
            sql += " AND status = ?"
            params.append(status)
        rows = self.store.all(sql + " ORDER BY deadline", tuple(params))
        for r in rows:
            r["request"] = loads(r["request"])
        return rows

    def decide(self, approval_id: str, approver: str, decision: str, signature: str, note: str | None = None, via: str | None = None,
               lock: str | None = None, seen: list | None = None) -> dict:
        """Record a signed decision. `note` is what the person wrote, `via` is how the answer reached us, `lock` names the
        phone's lock that was checked for this yes (lock.py), `seen` the ids of the originals the page showed (originals.py).
        Returns the gate's result once the gate is settled, else {'pending': True}."""
        from .originals import there
        if decision not in ("approve", "reject"):
            raise ApprovalError("decision must be approve or reject")
        if not verify(signature, approval_id, decision):
            raise ApprovalError("signature does not match this approval and decision")
        with self.store.tx():
            sql, params = "SELECT * FROM approvals WHERE approval_id = ?", [approval_id]
            if self.tenant:
                sql += " AND tenant = ?"
                params.append(self.tenant)
            row = self.store.one(sql, tuple(params))
            if row is None:
                raise ApprovalError("no such approval")
            if row["approver"] != approver:
                raise ApprovalError("this approval was sent to someone else")
            req = loads(row["request"])
            if approver in (req.get("not_by") or [req.get("maker")]):
                raise ApprovalError("the person who made this request cannot approve it")
            if self.lost_the_right(row["tenant"], approver):  # they may still have the buttons in an old message
                raise ApprovalError("this person can't approve here any more")
            if row["status"] != "pending":
                raise ApprovalError(f"this approval is already {row['status']}")
            if self.clock.now() > row["deadline"]:
                raise ApprovalError("this approval has expired")
            if decision == "approve" and req.get("failed") and not (isinstance(note, str) and note.strip()):
                raise ApprovalError(f"a check failed ({'; '.join(req['failed'])}), so a yes needs a reason")
            if decision == "approve" and not lock and needs_lock(self.store, row["tenant"], req):
                raise ApprovalError("a yes to this needs your phone's lock. Open the app to give it")
            self.store.one(self.store.lock_case_sql(), (row["case_id"],))  # from here nobody adds or takes away an original
            shown = there(self.store, row["case_id"])
            if decision == "approve" and seen is not None and (not isinstance(seen, list) or sorted(map(str, seen)) != sorted(shown)):
                raise ApprovalError("a message or photo was added or taken away since you opened this. Look again before you say yes")
            self.store.run("UPDATE approvals SET status = ?, decision = ?, decided_at = ?, note = ? WHERE approval_id = ?",
                           ("approved" if decision == "approve" else "rejected", decision, self.clock.now(), note, approval_id))
            event = self._append(row["case_id"], "approval_given", row["step_id"],
                                 {"approval_id": approval_id, "decision": decision, "note": note, "round": row["round"],
                                  **({"via": via} if via else {}), **({"lock": lock} if lock else {}), **({"originals": shown} if shown else {}),
                                  **({"for": req["for"]} if req.get("for") else {})}, actor=approver)
            approved = self._agreed(row["case_id"], row["step_id"], row, req)
            needed = req["quorum"] + len(req.get("agreed") or [])
            result = None
            if decision == "reject":
                result = {"approved": False, "rejected_by": approver, "note": note, "approvers": approved}
            elif len(approved) >= needed:
                result = {"approved": True, "approvers": approved, "facts": req.get("facts")}
            if result is None:
                return {"pending": True, "approved_so_far": approved, "quorum": needed}
            self.store.run("UPDATE approvals SET status = 'closed' WHERE case_id = ? AND step_id = ? AND status = 'pending'",
                           (row["case_id"], row["step_id"]))
            result["decided_at"] = dt.datetime.fromtimestamp(self.clock.now(), dt.timezone.utc).isoformat()
            self._settled(row["case_id"], row["step_id"], result, approver, event)
            self._resume(row["case_id"], row["step_id"], result, actor=approver)
            return result

    def _settled(self, case_id: str, step_id: str, result: dict, by: str, event: int) -> None:
        """Tell whoever asked. Someone the flow tells in its own words gets no second message from us."""
        from .answers import askers, told_by_the_flow
        flow, now = self._case_flow(case_id), dt.datetime.fromtimestamp(self.clock.now(), dt.timezone.utc)
        edges = self._edge_results(flow, self._env(self.case(case_id), self.state(case_id)), step_id, result, now)
        self._tell(case_id, "yes" if result["approved"] else "no", by=by, event=event,
                   skip=told_by_the_flow(flow, step_id, edges, askers(self.store, case_id)))

    def _resume(self, case_id: str, step_id: str, output: dict, actor: str | None) -> None:
        task = self.store.one("SELECT * FROM tasks WHERE case_id = ? AND step_id = ?", (case_id, step_id))
        if task is None or task["status"] not in ("waiting", "needs_human", "blocked"):
            raise ApprovalError(f"step '{step_id}' is not waiting (it is {task['status'] if task else 'missing'})")
        flow = self._case_flow(case_id)
        case = self.case(case_id)
        env = self._env(case, self.state(case_id))
        now_dt = dt.datetime.fromtimestamp(self.clock.now(), dt.timezone.utc)
        edges = self._edge_results(flow, env, step_id, output, now_dt)
        self._succeed(task, flow, output, edges, actor=actor, check_lease=False)

    def tick(self) -> list[dict]:
        """Start the cases that timers owe (schedule.py) and the jobs that come back (repeats.py), remind people (duties.py), tell
        them what waits this morning (morning.py), pass on what waits for someone who is away (away.py), erase what is past its
        time (originals.py, personal.py), renew keys before they end (renewed.py), then handle approvals past their deadline: ask once more
        if the gate says so, else hand to a person. Returns what happened to the approvals."""
        from .away import Away
        from .originals import forget_old
        from .personal import forget_old as forget_personal
        from .morning import send_due as send_mornings
        from .renewed import keep_alive
        from .repeats import start_due as start_repeats
        from .schedule import Timers

        self._all_clients_only("the approval clock")
        Timers(self).start_due()
        start_repeats(self)
        Away(self).cover_all()
        self._duties().chase()
        forget_old(self)
        forget_personal(self.store, self.clock.now())
        self.storage.warn(self)
        keep_alive(self)
        proposals.wake(self, tell=True)  # also done when a worker has nothing to do
        happened = []
        now = self.clock.now()
        overdue = self.store.all("SELECT * FROM approvals WHERE status = 'pending' AND deadline < ?", (now,))
        groups: dict[tuple, list] = {}
        for r in overdue:
            groups.setdefault((r["tenant"], r["case_id"], r["step_id"], r["round"]), []).append(r)
        for (tenant, case_id, step_id, round_), rows in groups.items():
            one = self.for_tenant(tenant)
            try:
                with one.store.tx():
                    happened.append(one._approval_overdue(case_id, step_id, round_, rows))
            except Exception as e:  # noqa: BLE001 - whatever is wrong with this case, the others must still be handled
                print(f"overdue approval in {case_id}, step {step_id}: {type(e).__name__}: {e}", flush=True)
                one._keeps_failing(case_id, step_id, "asking again for a yes that nobody has given", e)
        send_mornings(self)  # last, so that it counts what is left after all this
        return happened

    def _keeps_failing(self, case_id: str, step_id: str, what: str, error: Exception) -> None:
        """The clock tries again at every turn, so once is nothing: a system was away for a moment. Still wrong an hour
        later, our ops contact hears it, and then once a day. The journal remembers when, so a restart changes nothing."""
        now = self.clock.now()
        try:
            with self.store.tx():
                self.store.one(self.store.lock_case_sql(), (case_id,))
                last = self.store.one("SELECT ts, data FROM journal WHERE case_id = ? AND step_id = ? AND kind = 'clock_failed' ORDER BY n DESC LIMIT 1", (case_id, step_id))
                if last and now - last["ts"] > 2 * DAY:
                    last = None  # that was another time
                told = bool(last) and loads(last["data"])["told"]
                if last and now - last["ts"] < (DAY if told else HOUR):
                    return
                error = f"{what} keeps failing: {type(error).__name__}"
                self._append(case_id, "clock_failed", step_id, {"error": error, "told": bool(last)})
                if last:
                    self._alert(case_id, step_id, "stuck", {"error": error})
        except Exception as e:  # noqa: BLE001 - the others must still be handled
            print(f"telling ops about {case_id}, step {step_id}: {type(e).__name__}: {e}", flush=True)

    def _approval_overdue(self, case_id: str, step_id: str, round_: int, rows: list[dict]) -> dict:
        req = loads(rows[0]["request"])
        with self.store.tx():
            self.store.run("UPDATE approvals SET status = 'expired' WHERE case_id = ? AND step_id = ? AND round = ? "
                           "AND status = 'pending'", (case_id, step_id, round_))
            self._append(case_id, "approval_timed_out", step_id, {"round": round_})
        if req.get("escalate_to") and round_ == 1:
            return self._ask_once_more(case_id, step_id, req, rows)
        with self.store.tx():
            self.store.run("UPDATE tasks SET status = 'needs_human' WHERE case_id = ? AND step_id = ?", (case_id, step_id))
            self._append(case_id, "step_failed", step_id,
                         {"kind": "data", "error": "approval timed out with no decision"})
            self._refresh_case(case_id)
            self._alert(case_id, step_id, "needs_human", {"error": "approval timed out"})
            self._tell(case_id, "no_answer")
        return {"case_id": case_id, "step": step_id, "action": "needs_human"}

    def _ask_once_more(self, case_id: str, step_id: str, req: dict, silent: list[dict]) -> dict:
        """The time ran out once. Waiting must not make a yes easier: as many people as before have to agree, a yes that
        was given stands, and someone new is asked only within their own limit. With too few new people, whoever
        was silent is reminded."""
        from .away import Away
        agreed = self._agreed(case_id, step_id, silent[0], req)
        owed = [loads(r["request"]) for r in silent]  # who a stand-in answered for is asked again, and may still be away
        owed = [Away(self).contact(case_id, r["for"]) if r.get("for") else r["approver"] for r in owed]
        seats = self._seats(case_id, step_id, silent[0], req)
        missing, asked = req["quorum"] - len(agreed), {r["approver"] for r in silent} | {a["id"] for a in owed} | set(agreed) | set(seats)
        amount = (req.get("facts") or {}).get("amount") or 0
        new = [a for a in req["escalate_to"] if a["id"] not in asked and a["id"] not in (req.get("not_by") or [])
               and may_decide(a["id"], amount, req.get("own_limits") or {})]
        enough = len(new) >= missing
        people = new if enough else [*new, *owed]
        ctx = Ctx(self, self.case(case_id), self._case_flow(case_id), step_id, 0, {})
        with self.store.tx():
            self._open_approval(ctx, people, missing, req["timeout_s"], req["message"], req["facts"], maker=req.get("maker"),
                                not_by=req.get("not_by"), channel=req.get("channel", "console"), round_=2, own_limits=req.get("own_limits"),
                                agreed=agreed, seats=seats, line=req.get("line"), failed=req.get("failed"), lock=bool(req.get("lock")), picture=req.get("picture"),
                                prefix="[Escalated] " if enough else "[Reminder] ")
            if enough:
                self._tell(case_id, "passed_on")
            else:
                self._alert(case_id, step_id, "waiting", {"error": f"no answer yet from {', '.join(r['approver'] for r in silent)}"})
        return {"case_id": case_id, "step": step_id, "action": "escalated" if enough else "reminded"}

    def _seats(self, case_id: str, step_id: str, row: dict, req: dict) -> list[str]:
        """The people someone else has said yes for."""
        rows = self.store.all("SELECT request FROM approvals WHERE case_id = ? AND step_id = ? AND round = ? AND deadline = ? AND status = 'approved'",
                              (case_id, step_id, row["round"], row["deadline"]))
        return sorted({*(req.get("seats") or []), *(loads(r["request"]).get("for") for r in rows)} - {None})

    def _agreed(self, case_id: str, step_id: str, row: dict, req: dict) -> list[str]:
        """Who has said yes, each person once. People asked together share a deadline, so a yes from before the step
        was run again does not count."""
        rows = self.store.all("SELECT approver FROM approvals WHERE case_id = ? AND step_id = ? AND round = ? AND deadline = ? "
                              "AND status = 'approved' ORDER BY decided_at, approver", (case_id, step_id, row["round"], row["deadline"]))
        return list(dict.fromkeys([*(req.get("agreed") or []), *(r["approver"] for r in rows)]))

    # ------------------------------------------------------------------ people resolving stuck steps

    def assignee(self, case_id: str, step_id: str) -> str | None:
        """Who a human.task step was given to, or None when it has not been given to a person."""
        return next((e["data"].get("assignee") for e in reversed(self.journal(case_id))
                     if e["step_id"] == step_id and e["kind"] == "step_waiting"), None)

    def complete_human(self, case_id: str, step_id: str, output: dict, actor: str, practice: bool = False) -> None:
        """Finish a waiting human.task step with the data the person entered. Not while points or a photo are missing
        (points.py), except in a practice run, where nobody is there to tick or to take one."""
        from .points import need
        self._own_case(case_id)
        if self._case_flow(case_id).steps[step_id].type != "human.task":
            raise ValueError(f"step '{step_id}' is not a task for a person")
        with self.store.tx():
            self.store.one(self.store.lock_case_sql(), (case_id,))  # a point that is unticked at this moment is before or after
            task = self.store.one("SELECT status FROM tasks WHERE case_id = ? AND step_id = ?", (case_id, step_id))
            if not practice and task and task["status"] == "waiting":
                need(self, case_id, step_id, actor)
            self._resume(case_id, step_id, output, actor)

    def resolve(self, case_id: str, step_id: str, action: str, actor: str, output: dict | None = None,
                note: str | None = None) -> None:
        """A person unsticks a step that needs a human or is blocked.

        retry           run the step again now (e.g. after fixing the vendor master or a credential)
        skip            treat the step as not taken; its outgoing edges are dead
        output          give the step's result by hand (e.g. corrected bill fields); later steps use it
        confirm_effect  a person checked the outside system and the side effect DID happen; output = its result
        clear_effect    a person checked and the side effect did NOT happen; the step runs again
        """
        if not note:
            raise ValueError("a note explaining the decision is required for the audit trail")
        self._own_case(case_id)
        with self.store.tx():
            task = self.store.one("SELECT * FROM tasks WHERE case_id = ? AND step_id = ?", (case_id, step_id))
            if task is None or task["status"] not in ("needs_human", "blocked", "waiting"):
                raise ValueError(f"step '{step_id}' is not waiting for a person")
            flow = self._case_flow(case_id)
            st = self.registry.get(flow.steps[step_id].type)
            if flow.steps[step_id].type == "approval.gate" and action in ("output", "confirm_effect"):
                raise ValueError("an approval cannot be typed in by hand; use retry to ask the approvers again")
            self._append(case_id, "step_resolved", step_id, {"action": action, "note": note}, actor)
            if action == "retry":
                self.store.run("UPDATE tasks SET status = 'ready', available_at = ? WHERE case_id = ? AND step_id = ?",
                               (self.clock.now(), case_id, step_id))
                self._refresh_case(case_id)
            elif action == "skip":
                self.store.run("UPDATE tasks SET status = 'skipped' WHERE case_id = ? AND step_id = ?", (case_id, step_id))
                self._append(case_id, "step_skipped", step_id,
                             {"reason": f"skipped by {actor}", "edges": {e.dst: False for e in flow.outgoing(step_id)}}, actor)
                self._advance(case_id, flow, step_id)
                self._refresh_case(case_id)
                proposals.forget(self, case_id, step_id)
            elif action == "confirm_effect":
                if not self.store.run("UPDATE effects SET status = 'committed', result = ?, updated_at = ? "
                                      "WHERE case_id = ? AND step_id = ? AND status = 'intent'",
                                      (dumps({**(output or {}), "confirmed_by": actor}), self.clock.now(), case_id, step_id)):
                    raise ValueError("this step never tried to change anything outside, so there is nothing to confirm")
                self._resume(case_id, step_id, output or {}, actor)
            elif action == "clear_effect":
                self.store.run("DELETE FROM effects WHERE case_id = ? AND step_id = ? AND status = 'intent'",
                               (case_id, step_id))
                self.store.run("UPDATE tasks SET status = 'ready', available_at = ? WHERE case_id = ? AND step_id = ?",
                               (self.clock.now(), case_id, step_id))
                self._refresh_case(case_id)
            elif action == "output":
                if st and st.side_effect == "money":
                    raise ValueError("a money step's result cannot be typed in by hand")
                self._resume(case_id, step_id, output or {}, actor)
            else:
                raise ValueError("action must be retry, skip, output, confirm_effect or clear_effect")
            if action in ("skip", "output"):
                proposals.drop(self, case_id, step_id, actor)

    # ------------------------------------------------------------------ dry run

    def dry_run(self, doc: dict, triggers: list[dict], tenant: str = "dry", config: dict | None = None,
                auto_approve: bool = True) -> list[dict]:
        """Validate a flow and run it on sample triggers in a throwaway database. Write and money steps are
        simulated; approval gates are approved automatically (marked as simulated) unless auto_approve is False."""
        from .store import SQLiteStore

        sandbox = Engine(SQLiteStore(":memory:"), self.registry, self.clock, worker_id="dry-run", seed=0)
        flow_id, _ = sandbox.publish(doc, by="dry-run")
        results = []
        for trig in triggers:
            case_id, _ = sandbox.start_case(flow_id, trig, tenant=tenant, config=config, dry_run=True)
            for _ in range(100):
                sandbox.run_until_idle()
                pending = sandbox.approvals(case_id, "pending") if auto_approve else []
                if not pending:
                    break
                for a in pending:
                    sandbox.decide(a["approval_id"], a["approver"], "approve", sign(a["approval_id"], "approve"),
                                   note="simulated approval (dry run)", lock="simulated")
            st = sandbox.state(case_id)
            results.append({"trigger": trig, "case_id": case_id, "status": sandbox.case(case_id)["status"],
                            "steps": {s: t["status"] for s, t in ((t["step_id"], t) for t in sandbox.tasks(case_id))},
                            "outputs": st.outputs,
                            "problems": [e["data"] for e in sandbox.journal(case_id) if e["kind"] == "step_failed"]})
        return results
