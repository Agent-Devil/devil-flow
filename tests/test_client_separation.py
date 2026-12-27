"""Attempts to reach one client's data while working for another.

Tests that need Postgres row-level security are marked ``postgres_only``: SQLite cannot stop a careless raw
query, and ``test_sqlite_limit_is_known`` keeps that limit written down.
"""
import re
import sqlite3

import pytest

from devil_flow import Engine, FunctionStep, SQLiteStore, TenantBreach, default_registry
from devil_flow.api import bridge_jobs, bridge_report
from devil_flow.channels import Dispatcher
from devil_flow.security import sign
from devil_flow.store import CLIENT_TABLES, OUR_TABLES, PERSONAL_TABLES, SCHEMA, dumps

A, B = "kaveri", "lotus"
PEOPLE = {"owner": {"address": "+91 90000 00001", "channel": "console"}}


def one_step(type_, params=None, fid="t"):
    return {"flow": fid, "case_key": "=trigger.id", "steps": {"s": {"type": type_, "params": params or {}}}}


GATE = one_step("approval.gate", {"amount": 5, "message": "ok?", "policy": {"bands": [{"up_to": None, "approvers": ["owner"]}]}}, "gate")


@pytest.fixture
def postgres_only(store):
    if store.kind != "postgres":
        pytest.skip("row-level security needs Postgres")


@pytest.fixture
def two(engine):
    """Two clients running the same shared flow with the same case key, each with a secret."""
    engine.publish(GATE)
    ids = {}
    for t in (A, B):
        ids[t], created = engine.start_case("gate", {"id": "1", "note": f"private to {t}"}, tenant=t, config={"people": PEOPLE})
        assert created
        engine.secrets.put(t, "crm", f"key-of-{t}")
    engine.run_until_idle()
    return engine, ids


# ------------------------------------------------------------------ through the engine

def test_other_clients_cases_do_not_exist(two):
    eng, ids = two
    a = eng.for_tenant(A)
    for call in (a.case, a.tasks, a.journal, a.state, a.verify_chain,
                 lambda c: a.cancel(c, "x", "y"), lambda c: a.resolve(c, "s", "skip", "x", note="n"),
                 lambda c: a.complete_human(c, "s", {}, "x"),
                 lambda c: a.enqueue_message(c, "console", "x", {})):
        with pytest.raises(KeyError, match="no case"):
            call(ids[B])
        with pytest.raises(KeyError, match="no case"):  # same answer as for an id that was never used
            call("case_00000000000000000000")
    assert eng.case(ids[B])["status"] == "waiting"
    assert [c["case_id"] for c in a.cases()] == [ids[A]]
    assert {r["case_id"] for r in a.approvals()} == {ids[A]}
    assert a.approvals(case_id=ids[B]) == []
    assert {m["case_id"] for m in a.outbox()} == {ids[A]}


def test_cannot_decide_another_clients_approval_even_with_its_signature(two):
    eng, ids = two
    from devil_flow import ApprovalError
    apr = eng.approvals(ids[B])[0]["approval_id"]
    with pytest.raises(ApprovalError, match="no such approval"):
        eng.for_tenant(A).decide(apr, "owner", "approve", sign(apr, "approve"))
    assert eng.approvals(ids[B])[0]["status"] == "pending"


def test_an_engine_for_one_client_cannot_switch(two):
    eng, _ = two
    a = eng.for_tenant(A)
    for attempt in (lambda: a.for_tenant(B), lambda: a.store.scoped(B), lambda: a.secrets.get(B, "crm"),
                    lambda: a.secrets.names(B), lambda: a.secrets.put(B, "crm", "x"),
                    lambda: a.start_case("gate", {"id": "9"}, tenant=B), a.claim, a.tick):
        with pytest.raises(TenantBreach):
            attempt()
    assert a.secrets.get(A, "crm") == "key-of-kaveri"


def test_private_flows_are_invisible_to_others(engine):
    a, b = engine.for_tenant(A), engine.for_tenant(B)
    a.publish(one_step("core.set", {"v": "kaveri recipe"}, "mix"))
    with pytest.raises(KeyError):
        b.flow("mix")
    with pytest.raises(KeyError):
        engine.start_case("mix", {"id": "1"}, tenant=B)
    assert b.publish(one_step("core.set", {"v": "lotus recipe"}, "mix")) == ("mix", 1)  # same name, no clash
    for t, eng in ((A, a), (B, b)):
        cid, _ = engine.start_case("mix", {"id": "1"}, tenant=t)
        engine.run_until_idle()
        assert eng.state(cid).outputs["s"]["v"].startswith(t)


@pytest.mark.parametrize("name", ["", "*", "../lotus", "a|b", "Kaveri", "a b", "a\n", None, 5])
def test_bad_client_names_are_refused(engine, name):
    with pytest.raises(ValueError):
        engine.for_tenant(name)


# ------------------------------------------------------------------ from inside a step

def run_step(engine, fn, side_effect="pure", tenant=A, trigger=None):
    engine.registry.add(FunctionStep("x.probe", fn, side_effect=side_effect))
    engine.publish(one_step("x.probe", fid="probe"))
    cid, _ = engine.start_case("probe", trigger or {"id": "p"}, tenant=tenant)
    engine.run_until_idle()
    return cid


@pytest.mark.parametrize("side_effect", ["pure", "read", "write"])
def test_a_step_that_reaches_for_another_client_is_blocked_not_retried(two, side_effect):
    eng, _ = two
    cid = run_step(eng, lambda ctx, p: {"stolen": ctx.engine.secrets.get(B, "crm")}, side_effect)
    assert eng.case(cid)["status"] == "blocked"
    assert "key-of-lotus" not in dumps(eng.journal(cid))


def test_a_step_sees_only_its_clients_rows(two):
    eng, ids = two
    seen = {}

    def snoop(ctx, p):
        seen["cases"] = {c["case_id"] for c in ctx.engine.cases()}
        try:
            seen["raw"] = {c["tenant"] for c in ctx.engine.store.all("SELECT * FROM cases")}
        except TenantBreach:  # SQLite: refused after the fact
            seen["raw"] = {A}
        return {}

    cid = run_step(eng, snoop)
    assert seen == {"cases": {ids[A], cid}, "raw": {A}}


def test_step_memory_is_per_client_and_apart_from_dry_runs(engine):
    def remember(ctx, p):
        ctx.memory.setdefault("seen", []).append(ctx.tenant)
        return {"seen": list(ctx.memory["seen"])}

    first = run_step(engine, remember, tenant=A)
    for t in (B, A):
        cid, _ = engine.start_case("probe", {"id": "p2"}, tenant=t)
        engine.run_until_idle()
        assert set(engine.state(cid).outputs["s"]["seen"]) == {t}
    assert engine.state(first).outputs["s"]["seen"] == [A]
    dry = engine.for_tenant(A).dry_run(one_step("x.probe"), [{"id": "1"}])
    assert dry[0]["outputs"]["s"]["seen"] == ["dry"]
    dry = engine.for_tenant(B).dry_run(one_step("x.probe"), [{"id": "1"}])
    assert dry[0]["outputs"]["s"]["seen"] == ["dry"]  # nothing left over from the other client's dry run


def test_built_in_steps_hold_no_state():
    """Step types are shared by every client. Anything they remember belongs in ctx.memory."""
    for st in default_registry()._types.values():
        assert vars(st) == {}, f"{st.name} keeps state on itself; use ctx.memory"


# ------------------------------------------------------------------ connectors and messages

def test_one_clients_failing_system_does_not_pause_another(engine):
    from devil_flow import TransientError

    def flaky(ctx, p):
        if ctx.tenant == A:
            raise TransientError("down")
        return {"ok": True}

    engine.registry.add(FunctionStep("x.crm", flaky, side_effect="read", connector="crm"))
    engine.publish(one_step("x.crm", fid="crm"))
    for i in range(6):
        engine.start_case("crm", {"id": str(i)}, tenant=A)
    engine.run_until_idle()
    assert any(b["open_until"] > engine.clock.now() for b in engine.for_tenant(A).breakers())
    cid, _ = engine.start_case("crm", {"id": "b"}, tenant=B)
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"
    assert engine.for_tenant(B).breakers() == []


def test_cannot_queue_work_for_another_clients_bridge(engine):
    """A flow of client A addresses a message to B's Tally bridge."""
    cid = run_step(engine, lambda ctx, p: {"m": ctx.send("tally_bridge", B, {"remote_id": "x", "xml": "<EVIL/>", "step": "s"})})
    msg = engine.state(cid).outputs["s"]["m"]
    assert bridge_jobs(engine, B) == []
    with pytest.raises(KeyError):
        bridge_report(engine, B, msg, {"ok": True})


def test_whatsapp_uses_the_message_owners_token(engine, monkeypatch):
    used = []
    monkeypatch.setattr("devil_flow.channels.WhatsAppCloud.send", lambda self, to, body, ref=None: used.append(self.token))
    engine.publish(one_step("core.set", {}, "n"))
    for t in (A, B):
        engine.secrets.put(t, "whatsapp_token", f"wa-{t}")
        cid, _ = engine.start_case("n", {"id": "1"}, tenant=t, config={"whatsapp": {"phone_number_id": "1"}})
        engine.enqueue_message(cid, "whatsapp", "+91", {"text": "hi"})
    engine.enqueue_message(None, "whatsapp", "+91", {"text": "hi"}, tenant=B)
    assert Dispatcher(engine).deliver() == {"sent": 2, "failed": 1}  # the third has no phone number set up
    assert used == ["wa-kaveri", "wa-lotus"]
    with pytest.raises(ValueError):
        engine.enqueue_message(None, "whatsapp", "+91", {"text": "whose?"})


# ------------------------------------------------------------------ straight at the database

def test_every_table_with_client_data_is_protected():
    """Adding a table? Give it a tenant column and list it in CLIENT_TABLES."""
    tables = dict(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", SCHEMA, re.S))
    assert set(tables) == set(CLIENT_TABLES)
    for name, body in tables.items():
        assert re.search(r"\btenant\s+TEXT NOT NULL", body), name


def test_postgres_policies_cover_every_table(store, postgres_only):
    rows = store.all("SELECT c.relname, c.relrowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                     "WHERE n.nspname = 'public' AND c.relkind = 'r'")
    assert {r["relname"] for r in rows if r["relrowsecurity"]} == {r["relname"] for r in rows} == set(CLIENT_TABLES) | set(PERSONAL_TABLES) | set(OUR_TABLES)


def test_queries_without_a_where_clause_stay_inside_one_client(two, postgres_only):
    eng, _ = two
    s = eng.store.scoped(A)
    for table in CLIENT_TABLES:
        everyone = eng.store.one(f"SELECT COUNT(*) AS n FROM {table} WHERE tenant = ?", (B,))["n"]
        assert s.one(f"SELECT COUNT(*) AS n FROM {table} WHERE tenant = ?", (B,))["n"] == 0
        assert everyone or table not in ("cases", "tasks", "journal", "approvals", "outbox", "secrets")
    assert s.one("SELECT COUNT(*) AS n FROM cases")["n"] == 1
    # an injected "OR 1=1" gets no further
    assert {r["name"] for r in s.all("SELECT name, ciphertext FROM secrets WHERE tenant = 'kaveri' OR 1=1")} == {"crm"}
    assert len(s.all("SELECT * FROM secrets WHERE tenant = 'kaveri' OR 1=1")) == 1


def test_writes_cannot_cross_or_change_owner(two, postgres_only):
    import psycopg
    eng, ids = two
    s = eng.store.scoped(A)
    assert s.run("UPDATE cases SET status = 'cancelled' WHERE case_id = ?", (ids[B],)) == 0
    assert s.run("UPDATE cases SET status = 'running'") == 1
    assert s.run("DELETE FROM secrets") == 1
    assert eng.secrets.get(B, "crm") == "key-of-lotus"
    for sql in ("UPDATE cases SET tenant = 'lotus'",
                "INSERT INTO secrets (tenant, name, ciphertext, updated_at) VALUES ('lotus', 'x', 'y', 0)",
                "INSERT INTO flows (tenant, flow_id, version, doc, doc_hash, published_at) VALUES ('*', 'x', 1, '{}', '', 0)",
                "UPDATE journal SET data = '{}'", "DELETE FROM journal", "TRUNCATE journal",
                "DROP POLICY one_client ON cases", "ALTER TABLE cases DISABLE ROW LEVEL SECURITY"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            s.run(sql)


def test_the_limit_does_not_leak_into_the_next_transaction(two, postgres_only):
    eng, _ = two
    s = eng.store.scoped(A)
    count = "SELECT COUNT(*) AS n FROM cases"
    assert s.one(count)["n"] == 1 and eng.store.one(count)["n"] == 2
    with pytest.raises(ZeroDivisionError):
        with s.tx():
            1 / 0
    assert eng.store.one(count)["n"] == 2
    with pytest.raises(Exception, match="syntax"):
        s.all("SELEC")
    assert eng.store.one(count)["n"] == 2
    with eng.store.tx():  # a client's store used inside an all-clients transaction, and back
        assert [eng.store.one(count)["n"], s.one(count)["n"], eng.store.one(count)["n"]] == [2, 1, 2]


def test_nested_clients_are_refused(two):
    eng, _ = two
    with eng.store.scoped(A).tx():
        with pytest.raises(TenantBreach):
            eng.store.scoped(B).all("SELECT 1 AS x")


def test_sqlite_limit_is_known():
    """Not a protection: records what SQLite does NOT stop, so nobody relies on it."""
    eng = Engine(SQLiteStore(":memory:"))
    eng.publish(GATE)
    for t in (A, B):
        eng.start_case("gate", {"id": "1"}, tenant=t, config={"people": PEOPLE})
    s = eng.store.scoped(A)
    with pytest.raises(TenantBreach):
        s.all("SELECT * FROM cases")
    assert s.one("SELECT COUNT(*) AS n FROM cases")["n"] == 2


# ------------------------------------------------------------------ databases made before this change

OLD = """
CREATE TABLE flows (flow_id TEXT NOT NULL, version INTEGER NOT NULL, doc TEXT NOT NULL, doc_hash TEXT NOT NULL,
  published_at DOUBLE PRECISION NOT NULL, published_by TEXT, PRIMARY KEY (flow_id, version));
CREATE TABLE cases (case_id TEXT PRIMARY KEY, flow_id TEXT NOT NULL, version INTEGER NOT NULL, tenant TEXT NOT NULL,
  case_key TEXT NOT NULL, status TEXT NOT NULL, trigger TEXT NOT NULL, config TEXT NOT NULL, dry_run INTEGER NOT NULL DEFAULT 0,
  created_at DOUBLE PRECISION NOT NULL, updated_at DOUBLE PRECISION NOT NULL, last_n INTEGER NOT NULL DEFAULT 0,
  last_hash TEXT NOT NULL, UNIQUE (tenant, flow_id, case_key));
CREATE TABLE tasks (case_id TEXT NOT NULL, step_id TEXT NOT NULL, status TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 0,
  available_at DOUBLE PRECISION NOT NULL, lease_owner TEXT, lease_until DOUBLE PRECISION, connector TEXT, PRIMARY KEY (case_id, step_id));
CREATE TABLE journal (case_id TEXT NOT NULL, n INTEGER NOT NULL, ts DOUBLE PRECISION NOT NULL, kind TEXT NOT NULL, step_id TEXT,
  actor TEXT, data TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL, PRIMARY KEY (case_id, n));
CREATE TABLE effects (idem_key TEXT PRIMARY KEY, case_id TEXT NOT NULL, step_id TEXT NOT NULL, name TEXT NOT NULL, status TEXT NOT NULL,
  result TEXT, created_at DOUBLE PRECISION NOT NULL, updated_at DOUBLE PRECISION NOT NULL);
CREATE TABLE approvals (approval_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, step_id TEXT NOT NULL, approver TEXT NOT NULL,
  round INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL, request TEXT NOT NULL, deadline DOUBLE PRECISION NOT NULL,
  decided_at DOUBLE PRECISION, decision TEXT, note TEXT);
CREATE TABLE outbox (msg_id TEXT PRIMARY KEY, case_id TEXT, channel TEXT NOT NULL, recipient TEXT NOT NULL, body TEXT NOT NULL,
  status TEXT NOT NULL, created_at DOUBLE PRECISION NOT NULL, sent_at DOUBLE PRECISION, error TEXT);
CREATE TABLE breakers (connector TEXT PRIMARY KEY, failures INTEGER NOT NULL DEFAULT 0,
  window_start DOUBLE PRECISION NOT NULL DEFAULT 0, open_until DOUBLE PRECISION NOT NULL DEFAULT 0);
CREATE TABLE sandbox_payouts (idem_key TEXT PRIMARY KEY, payout_id TEXT NOT NULL, payee TEXT NOT NULL,
  amount DOUBLE PRECISION NOT NULL, created_at DOUBLE PRECISION NOT NULL)
"""


def test_old_database_is_upgraded_with_its_data(store, registry, clock, tmp_path):
    # run a case on a new database, copy its rows into an old-shape one, then open that
    src = Engine(SQLiteStore(":memory:"), registry, clock, worker_id="w1", seed=7)
    src.publish(GATE)
    cid, _ = src.start_case("gate", {"id": "1"}, tenant=B, config={"people": PEOPLE})
    src.run_until_idle()
    path = str(tmp_path / "old.db")
    if store.kind == "postgres":
        import psycopg
        db = psycopg.connect(store.dsn, autocommit=True)
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        mark = "%s"
    else:
        db, mark = sqlite3.connect(path, isolation_level=None), "?"
    for stmt in OLD.split(";"):
        db.execute(stmt)
    for t in ("flows", "cases", "tasks", "journal", "approvals", "outbox"):
        for r in src.store.all(f"SELECT * FROM {t}"):
            r.pop("flow_tenant", None)
            if t != "cases":
                r.pop("tenant")
            db.execute(f"INSERT INTO {t} ({', '.join(r)}) VALUES ({', '.join([mark] * len(r))})", tuple(r.values()))
    db.close()
    new = type(store)(store.dsn if store.kind == "postgres" else path)
    eng = Engine(new, registry, clock, worker_id="w1", seed=7)
    assert eng.verify_chain(cid)[0]
    b = eng.for_tenant(B)
    a = b.approvals(cid)[0]
    assert b.decide(a["approval_id"], "owner", "approve", sign(a["approval_id"], "approve"))["approved"]
    assert b.case(cid)["status"] == "completed"
    assert eng.for_tenant(A).cases() == []
    type(store)(store.dsn if store.kind == "postgres" else path).close()  # opening again changes nothing
    new.close()


def test_ordinary_database_user_is_enough(postgres_only, monkeypatch):
    """Row security must hold for a login that is not a superuser too (as on most hosted Postgres)."""
    import os
    import psycopg
    from devil_flow import PostgresStore
    admin = os.environ["DEVIL_FLOW_TEST_PG"]
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute("DROP DATABASE IF EXISTS devil_plain")
        c.execute("DROP ROLE IF EXISTS devil_plain")
        c.execute("CREATE ROLE devil_plain LOGIN PASSWORD 'plain' CREATEROLE")
        c.execute("GRANT devil_flow_tenant TO devil_plain WITH ADMIN OPTION")
        c.execute("CREATE DATABASE devil_plain OWNER devil_plain")
    dsn = psycopg.conninfo.make_conninfo(admin, user="devil_plain", password="plain", dbname="devil_plain")
    try:
        eng = Engine(PostgresStore(dsn))
        eng.publish(GATE)
        for t in (A, B):
            eng.start_case("gate", {"id": "1"}, tenant=t, config={"people": PEOPLE})
        eng.run_until_idle()
        assert eng.store.one("SELECT COUNT(*) AS n FROM cases")["n"] == 2
        assert eng.store.scoped(A).one("SELECT COUNT(*) AS n FROM cases")["n"] == 1
        eng.store.close()
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute("DROP DATABASE devil_plain WITH (FORCE)")
            c.execute("DROP ROLE devil_plain")
