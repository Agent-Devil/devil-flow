"""Storage for Devil Flow: one database is both the queue and the record.

Two backends share the same SQL:

* SQLite (default, one file, good for a laptop, tests and a single worker process).
  Writers are serialised with ``BEGIN IMMEDIATE``.
* Postgres (production, many workers). Workers claim steps with
  ``SELECT ... FOR UPDATE SKIP LOCKED`` so two workers never take the same step.

Tables
------
flows      published flow versions (never updated, only inserted)
cases      one row per business case; holds the tip of its journal hash chain
tasks      the queue: one row per (case, step) with its status and lease
journal    append-only events per case, each carrying the hash of the one before
effects    side effects with idempotency keys (intent -> committed)
approvals  approval requests and decisions
outbox     messages waiting to be sent (WhatsApp, email, alerts)
breakers   circuit breaker state per connector
corrections  a person's fixes per client, used on the next similar case and as release tests
savings_baselines  how long work took by hand, per client and flow (append-only)
business_keys  keys like (vendor GSTIN, bill no.) claimed by a case, to catch duplicates across cases
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS flows (
    flow_id      TEXT NOT NULL,
    version      INTEGER NOT NULL,
    doc          TEXT NOT NULL,
    doc_hash     TEXT NOT NULL,
    published_at DOUBLE PRECISION NOT NULL,
    published_by TEXT,
    PRIMARY KEY (flow_id, version)
);
CREATE TABLE IF NOT EXISTS cases (
    case_id     TEXT PRIMARY KEY,
    flow_id     TEXT NOT NULL,
    version     INTEGER NOT NULL,
    tenant      TEXT NOT NULL,
    case_key    TEXT NOT NULL,
    status      TEXT NOT NULL,
    trigger     TEXT NOT NULL,
    config      TEXT NOT NULL,
    dry_run     INTEGER NOT NULL DEFAULT 0,
    created_at  DOUBLE PRECISION NOT NULL,
    updated_at  DOUBLE PRECISION NOT NULL,
    last_n      INTEGER NOT NULL DEFAULT 0,
    last_hash   TEXT NOT NULL,
    UNIQUE (tenant, flow_id, case_key)
);
CREATE TABLE IF NOT EXISTS tasks (
    case_id      TEXT NOT NULL,
    step_id      TEXT NOT NULL,
    status       TEXT NOT NULL,
    attempt      INTEGER NOT NULL DEFAULT 0,
    available_at DOUBLE PRECISION NOT NULL,
    lease_owner  TEXT,
    lease_until  DOUBLE PRECISION,
    connector    TEXT,
    PRIMARY KEY (case_id, step_id)
);
CREATE INDEX IF NOT EXISTS tasks_ready ON tasks (status, available_at);
CREATE TABLE IF NOT EXISTS journal (
    case_id   TEXT NOT NULL,
    n         INTEGER NOT NULL,
    ts        DOUBLE PRECISION NOT NULL,
    kind      TEXT NOT NULL,
    step_id   TEXT,
    actor     TEXT,
    data      TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash      TEXT NOT NULL,
    PRIMARY KEY (case_id, n)
);
CREATE TABLE IF NOT EXISTS effects (
    idem_key   TEXT PRIMARY KEY,
    case_id    TEXT NOT NULL,
    step_id    TEXT NOT NULL,
    name       TEXT NOT NULL,
    status     TEXT NOT NULL,
    result     TEXT,
    created_at DOUBLE PRECISION NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    approval_id TEXT PRIMARY KEY,
    case_id     TEXT NOT NULL,
    step_id     TEXT NOT NULL,
    approver    TEXT NOT NULL,
    round       INTEGER NOT NULL DEFAULT 1,
    status      TEXT NOT NULL,
    request     TEXT NOT NULL,
    deadline    DOUBLE PRECISION NOT NULL,
    decided_at  DOUBLE PRECISION,
    decision    TEXT,
    note        TEXT
);
CREATE TABLE IF NOT EXISTS outbox (
    msg_id     TEXT PRIMARY KEY,
    case_id    TEXT,
    channel    TEXT NOT NULL,
    recipient  TEXT NOT NULL,
    body       TEXT NOT NULL,
    status     TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,
    sent_at    DOUBLE PRECISION,
    error      TEXT
);
CREATE TABLE IF NOT EXISTS breakers (
    connector    TEXT PRIMARY KEY,
    failures     INTEGER NOT NULL DEFAULT 0,
    window_start DOUBLE PRECISION NOT NULL DEFAULT 0,
    open_until   DOUBLE PRECISION NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS secrets (
    tenant     TEXT NOT NULL,
    name       TEXT NOT NULL,
    ciphertext TEXT NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, name)
);
CREATE TABLE IF NOT EXISTS business_keys (
    tenant     TEXT NOT NULL,
    namespace  TEXT NOT NULL,
    bkey       TEXT NOT NULL,
    case_id    TEXT NOT NULL,
    step_id    TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, namespace, bkey)
);
CREATE TABLE IF NOT EXISTS sandbox_payouts (
    idem_key   TEXT PRIMARY KEY,
    payout_id  TEXT NOT NULL,
    payee      TEXT NOT NULL,
    amount     DOUBLE PRECISION NOT NULL,
    created_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS corrections (
    correction_id TEXT PRIMARY KEY,
    tenant        TEXT NOT NULL,
    skill         TEXT NOT NULL,
    about_key     TEXT NOT NULL,
    about         TEXT NOT NULL,
    answer        TEXT NOT NULL,
    was           TEXT,
    why           TEXT NOT NULL,
    actor         TEXT NOT NULL,
    source        TEXT NOT NULL,
    case_id       TEXT NOT NULL,
    step_id       TEXT NOT NULL,
    flow_id       TEXT NOT NULL,
    version       INTEGER NOT NULL,
    event_n       INTEGER NOT NULL,
    status        TEXT NOT NULL,
    created_at    DOUBLE PRECISION NOT NULL,
    closed_at     DOUBLE PRECISION,
    closed_by     TEXT,
    closed_reason TEXT,
    UNIQUE (tenant, case_id, event_n)
);
CREATE INDEX IF NOT EXISTS corrections_lookup ON corrections (tenant, skill, about_key, status);
CREATE TABLE IF NOT EXISTS savings_baselines (
    baseline_id    TEXT PRIMARY KEY,
    tenant         TEXT NOT NULL,
    flow_id        TEXT NOT NULL,
    doc            TEXT NOT NULL,
    effective_from DOUBLE PRECISION NOT NULL,
    created_at     DOUBLE PRECISION NOT NULL,
    created_by     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS savings_baselines_lookup ON savings_baselines (tenant, flow_id, effective_from);
CREATE INDEX IF NOT EXISTS journal_kind ON journal (kind, ts);
"""


def dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)


def loads(s: str | None) -> Any:
    return None if s is None else json.loads(s)


class Store:
    """Thin wrapper: ``tx()`` gives a transaction; ``one``/``all``/``run`` run SQL written with ``?``."""

    kind = "base"

    @contextlib.contextmanager
    def tx(self) -> Iterator["Store"]:
        raise NotImplementedError

    def run(self, sql: str, params: tuple = ()) -> int:
        raise NotImplementedError

    def one(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self.all(sql, params)
        return rows[0] if rows else None

    def all(self, sql: str, params: tuple = ()) -> list[dict]:
        raise NotImplementedError

    def claim_sql(self) -> str:
        """SQL to pick one ready task id. Postgres adds row locks that skip rows other workers hold."""
        return (
            "SELECT case_id, step_id FROM tasks WHERE "
            "((status = 'ready' AND available_at <= ?) OR (status = 'running' AND lease_until < ?)) "
            "ORDER BY available_at LIMIT 1"
        )

    def lock_case_sql(self) -> str:
        return "SELECT last_n, last_hash FROM cases WHERE case_id = ?"

    def close(self) -> None:
        pass


class SQLiteStore(Store):
    kind = "sqlite"

    def __init__(self, path: str = ":memory:"):
        self.path = path
        self._local = threading.local()
        self._shared = None
        if path == ":memory:":
            # one shared connection so every thread sees the same in-memory database
            self._shared = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
            self._shared.row_factory = sqlite3.Row
            self._lock = threading.RLock()
        self._depth = threading.local()
        with self.tx():
            for stmt in SCHEMA.split(";"):
                if stmt.strip():
                    self.run(stmt.replace("DOUBLE PRECISION", "REAL"))

    @property
    def conn(self) -> sqlite3.Connection:
        if self._shared is not None:
            return self._shared
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, isolation_level=None, timeout=30)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA busy_timeout=30000")
            self._local.conn = c
        return c

    @contextlib.contextmanager
    def tx(self):
        depth = getattr(self._depth, "n", 0)
        if depth:
            self._depth.n = depth + 1
            try:
                yield self
            finally:
                self._depth.n -= 1
            return
        lock = getattr(self, "_lock", None)
        if lock:
            lock.acquire()
        try:
            self.conn.execute("BEGIN IMMEDIATE")
            self._depth.n = 1
            try:
                yield self
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            else:
                self.conn.execute("COMMIT")
            finally:
                self._depth.n = 0
        finally:
            if lock:
                lock.release()

    def run(self, sql, params=()):
        return self.conn.execute(sql, params).rowcount

    def all(self, sql, params=()):
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def close(self):
        c = getattr(self._local, "conn", None)
        if c:
            c.close()


class PostgresStore(Store):
    kind = "postgres"

    def __init__(self, dsn: str):
        import psycopg
        from psycopg.rows import dict_row

        self.dsn = dsn
        self._psycopg = psycopg
        self._dict_row = dict_row
        self._local = threading.local()
        with self.tx():
            for stmt in SCHEMA.split(";"):
                if stmt.strip():
                    self.run(stmt)

    @property
    def conn(self):
        c = getattr(self._local, "conn", None)
        if c is None or c.closed:
            c = self._psycopg.connect(self.dsn, row_factory=self._dict_row, autocommit=False)
            self._local.conn = c
            self._local.depth = 0
        return c

    @contextlib.contextmanager
    def tx(self):
        conn = self.conn
        if self._local.depth:
            self._local.depth += 1
            try:
                yield self
            finally:
                self._local.depth -= 1
            return
        self._local.depth = 1
        try:
            yield self
        except BaseException:
            conn.rollback()
            raise
        else:
            conn.commit()
        finally:
            self._local.depth = 0

    @staticmethod
    def _q(sql: str) -> str:
        return sql.replace("?", "%s")

    def run(self, sql, params=()):
        with self.conn.cursor() as cur:
            cur.execute(self._q(sql), params)
            return cur.rowcount

    def all(self, sql, params=()):
        with self.conn.cursor() as cur:
            cur.execute(self._q(sql), params)
            return list(cur.fetchall()) if cur.description else []

    def claim_sql(self):
        return super().claim_sql() + " FOR UPDATE SKIP LOCKED"

    def lock_case_sql(self):
        return super().lock_case_sql() + " FOR UPDATE"

    def close(self):
        c = getattr(self._local, "conn", None)
        if c:
            c.close()


def open_store(url: str) -> Store:
    """``sqlite:///path.db``, ``sqlite://:memory:``, or a ``postgresql://`` DSN."""
    if url.startswith("postgres://") or url.startswith("postgresql://"):
        return PostgresStore(url)
    if url.startswith("sqlite://"):
        path = url[len("sqlite://"):]
        if path.startswith("/") and path != "/:memory:":
            path = path[1:] if path.startswith("//") else path
        return SQLiteStore(path.lstrip("/") if path in ("/:memory:", ":memory:") else path)
    return SQLiteStore(url)
