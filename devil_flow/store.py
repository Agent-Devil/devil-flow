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
agent_proposals  what an agent asked for, and the case it became (proposals.py)
agent_places     where an agent's step had got to, sealed (agent_graph.py)
approvals  approval requests and decisions
outbox     messages waiting to be sent (WhatsApp, email, alerts)
deliveries how often each message was tried and when it is tried again (delivery.py)
breakers   circuit breaker state per connector
corrections  a person's fixes per client, used on the next similar case and as release tests
savings_baselines  how long work took by hand, per client and flow (append-only)
business_keys  keys like (vendor GSTIN, bill no.) claimed by a case, to catch duplicates across cases
users      people who can log in to one client, with their role (see access.py)
chat_*     servers, rooms, roles and messages; messages can be erased (see rooms.py)
lessons*   what people are given to learn, and who finished it (see lessons.py)
stories    headlines from outside, the same for every client, and the topics each person chose (see stories.py)
doors      ways for work to come in from a website or a form, each for one flow (see intake.py)

Keeping clients apart
---------------------
Every table that holds client data has a ``tenant`` column and is listed in ``CLIENT_TABLES``.

``store.scoped("kaveri")`` gives a store that works for one client only:

* Postgres enforces it. Each transaction switches to the ``devil_flow_tenant`` role and row-level security
  hides every other client's rows, so even a query with no WHERE clause returns one client's data. That role
  also cannot change or delete journal events.
* SQLite has no row-level security. There the engine's own ownership checks do the work, and the scoped store
  refuses a result row that names another client. A careless raw query (a COUNT, or one that does not select
  the tenant column) is NOT stopped on SQLite. Use Postgres when more than one real client shares a database.

People's personal side is in tables of its own (``PERSONAL_SCHEMA``) that no scoped store can reach.

The plain, unscoped store sees everything. Only the worker's queue, the scheduler and Devil.ai's own
operator tools use it.
"""
from __future__ import annotations

import contextlib
import json
import re
import sqlite3
import threading
from typing import Any, Iterator

from .errors import TenantBreach

SHARED = "*"  # the tenant of flows that are in Devil.ai's shared library, readable by every client
PG_ROLE = "devil_flow_tenant"

# What a client-scoped connection may do to each table. A new table with client data must be added here.
CLIENT_TABLES = {
    "flows": "SELECT, INSERT",
    "cases": "SELECT, INSERT, UPDATE",
    "tasks": "SELECT, INSERT, UPDATE",
    "journal": "SELECT, INSERT",  # append-only
    "effects": "SELECT, INSERT, UPDATE, DELETE",
    "approvals": "SELECT, INSERT, UPDATE",
    "outbox": "SELECT, INSERT, UPDATE",
    "agent_proposals": "SELECT, INSERT, UPDATE",
    "agent_places": "SELECT, INSERT, UPDATE, DELETE",
    "deliveries": "SELECT",  # only the sender (delivery.py), which works for all clients, changes them
    "breakers": "SELECT, INSERT, UPDATE",
    "secrets": "SELECT, INSERT, UPDATE, DELETE",
    "business_keys": "SELECT, INSERT",
    "timers": "SELECT, INSERT, UPDATE, DELETE",
    "sandbox_payouts": "SELECT, INSERT",
    "corrections": "SELECT, INSERT, UPDATE",
    "savings_baselines": "SELECT, INSERT",  # append-only
    "architect_proposals": "SELECT, INSERT, UPDATE",
    "discovery_docs": "SELECT, INSERT",  # versions are kept
    "discovery_interviews": "SELECT, INSERT, UPDATE",
    "discovery_things": "SELECT, INSERT",
    "discovery_links": "SELECT, INSERT",
    "discovery_bookings": "SELECT, INSERT, UPDATE",
    "discovery_questions": "SELECT, INSERT, UPDATE",
    "case_people": "SELECT, INSERT",
    "private_cases": "SELECT, INSERT",
    "news": "SELECT, INSERT, UPDATE",
    "questions": "SELECT, INSERT, UPDATE, DELETE",
    "questions_read": "SELECT, INSERT",
    "originals": "SELECT, INSERT, UPDATE",
    "keeping": "SELECT",
    "away": "SELECT, INSERT, UPDATE, DELETE",
    "duties": "SELECT, INSERT, UPDATE, DELETE",
    "flow_openings": "SELECT",  # only Users (access.py) changes them, for the owner
    "former_users": "SELECT",
    "successors": "SELECT",
    "profiles": "SELECT",
    "people_log": "SELECT",
    "sheets": "SELECT",
    "vouched": "SELECT",
    "locks": "SELECT",  # only Locks (lock.py) changes these three
    "lock_asks": "SELECT",
    "money_lock": "SELECT",
    "chat_servers": "SELECT",  # only Servers (rooms.py) changes who reads what, for the owner
    "chat_roles": "SELECT",
    "chat_role_people": "SELECT",
    "chat_rooms": "SELECT",
    "chat_room_roles": "SELECT",
    "chat_counts": "SELECT, UPDATE",
    "chat_messages": "SELECT, INSERT, UPDATE",
    "chat_read": "SELECT, INSERT, UPDATE",
    "lessons": "SELECT, INSERT, DELETE",
    "lessons_given": "SELECT, INSERT, DELETE",
    "lessons_done": "SELECT, INSERT, DELETE",
    "stories": "SELECT",  # the same for every client, under SHARED, so a client's own role finds none (stories.py)
    "story_topics": "SELECT",
    "repeats": "SELECT, INSERT, UPDATE",
    "repeat_points": "SELECT, INSERT",
    "mornings": "SELECT, INSERT, UPDATE",
    "listener": "SELECT",  # the owner's switch for the AI and what it was used today (listening.py)
    "looks": "SELECT",  # only Looks (looks.py) changes these two: the company's is the owner's
    "logos": "SELECT",
    # signing in happens before we know the client, so only SignIn (signin.py) touches these three
    "devices": "SELECT",
    "codes": "SELECT",
    "joins": "SELECT",
    "places": "SELECT",  # and only Counter (counter.py) these five: phones that several people use
    "place_people": "SELECT",
    "pins": "SELECT",
    "pin_codes": "SELECT",
    "turns": "SELECT",
    "users": "SELECT",  # only Users (access.py) changes people, after checking the role
    "key_places": "SELECT, INSERT",  # a flow only asks; the owner's answer is written for all clients (key_places.py)
    "doors": "SELECT",  # only Doors (intake.py) changes them: a door's settings decide who approves
}

# The personal side (personal.py) belongs to no client, so these have no tenant column. On Postgres the role that works
# for a client has no right to them and no policy lets it in; the scoped store refuses them on both databases.
PERSONAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS personal_people (
    person_id     TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    recovery_hash TEXT NOT NULL,
    made_at       DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS personal_people_recovery ON personal_people (recovery_hash);
CREATE TABLE IF NOT EXISTS personal_devices (
    key_hash   TEXT PRIMARY KEY,
    person_id  TEXT NOT NULL,
    seen_at    DOUBLE PRECISION NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS personal_codes (
    code_hash  TEXT PRIMARY KEY,
    person_id  TEXT NOT NULL,
    what       TEXT NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS personal_list (
    item_id   TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    words     TEXT NOT NULL,
    day       TEXT,
    done      INTEGER NOT NULL,
    made_at   DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS personal_list_of ON personal_list (person_id);
CREATE TABLE IF NOT EXISTS personal_posts (
    post_id   TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    send_id   TEXT NOT NULL,
    words     TEXT NOT NULL,
    to_whom   TEXT NOT NULL,
    until     DOUBLE PRECISION,
    at        DOUBLE PRECISION NOT NULL,
    UNIQUE (person_id, send_id)
);
CREATE INDEX IF NOT EXISTS personal_posts_of ON personal_posts (person_id, at);
CREATE INDEX IF NOT EXISTS personal_posts_until ON personal_posts (until);
CREATE TABLE IF NOT EXISTS personal_friends (
    person_id   TEXT NOT NULL,
    friend_id   TEXT NOT NULL,
    state       TEXT NOT NULL,
    since       DOUBLE PRECISION NOT NULL,
    close_since DOUBLE PRECISION,
    PRIMARY KEY (person_id, friend_id)
);
CREATE INDEX IF NOT EXISTS personal_friends_other ON personal_friends (friend_id);
CREATE TABLE IF NOT EXISTS personal_starts (
    company_day TEXT PRIMARY KEY,
    day         INTEGER NOT NULL,
    n           INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS personal_looks (
    person_id TEXT PRIMARY KEY,
    look      TEXT NOT NULL
);
"""
# Devil.ai's own: who of us has a key, what we did with it, and wrong keys (our_people.py). Closed to clients like the personal side.
OUR_SCHEMA = """
CREATE TABLE IF NOT EXISTS our_people (
    name       TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    made_at    DOUBLE PRECISION NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS our_log (
    entry_id TEXT PRIMARY KEY,
    at       DOUBLE PRECISION NOT NULL,
    name     TEXT NOT NULL,
    what     TEXT NOT NULL,
    client   TEXT
);
CREATE INDEX IF NOT EXISTS our_log_newest ON our_log (at);
CREATE TABLE IF NOT EXISTS our_wrong_keys (
    hour    DOUBLE PRECISION NOT NULL,
    address TEXT NOT NULL,
    times   INTEGER NOT NULL,
    PRIMARY KEY (hour, address)
);
"""
OUR_TABLES = tuple(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", OUR_SCHEMA))
PERSONAL_TABLES = tuple(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", PERSONAL_SCHEMA))

_TENANT_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")


def check_tenant(tenant: Any) -> str:
    """Client names are plain lower-case ids, so they are safe in file names, keys and logs."""
    if not isinstance(tenant, str) or not _TENANT_RE.fullmatch(tenant):
        raise ValueError(f"bad tenant name {tenant!r}: use lower-case letters, digits, - and _ (at most 63)")
    return tenant


SCHEMA = """
CREATE TABLE IF NOT EXISTS flows (
    tenant       TEXT NOT NULL,
    flow_id      TEXT NOT NULL,
    version      INTEGER NOT NULL,
    doc          TEXT NOT NULL,
    doc_hash     TEXT NOT NULL,
    published_at DOUBLE PRECISION NOT NULL,
    published_by TEXT,
    PRIMARY KEY (tenant, flow_id, version)
);
CREATE TABLE IF NOT EXISTS cases (
    case_id     TEXT PRIMARY KEY,
    flow_tenant TEXT NOT NULL,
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
    tenant       TEXT NOT NULL,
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
CREATE TABLE IF NOT EXISTS case_people (
    tenant  TEXT NOT NULL,
    case_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    part    TEXT NOT NULL,
    step_id TEXT NOT NULL DEFAULT '',
    since   DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (case_id, user_id, part, step_id)
);
CREATE INDEX IF NOT EXISTS case_people_person ON case_people (tenant, user_id);
CREATE TABLE IF NOT EXISTS private_cases (
    case_id TEXT PRIMARY KEY,
    tenant  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS questions (
    tenant      TEXT NOT NULL,
    question_id TEXT PRIMARY KEY,
    case_id     TEXT NOT NULL,
    asker       TEXT NOT NULL,
    answerer    TEXT NOT NULL,
    words       TEXT NOT NULL,
    answer      TEXT,
    state       TEXT NOT NULL,
    asked_at    DOUBLE PRECISION NOT NULL,
    later       DOUBLE PRECISION,
    ended_at    DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS questions_case ON questions (case_id);
CREATE INDEX IF NOT EXISTS questions_answerer ON questions (tenant, answerer, state);
CREATE INDEX IF NOT EXISTS questions_asker ON questions (tenant, asker, state);
CREATE TABLE IF NOT EXISTS questions_read (
    tenant      TEXT NOT NULL,
    question_id TEXT NOT NULL,
    PRIMARY KEY (tenant, question_id)
);
CREATE TABLE IF NOT EXISTS originals (
    tenant      TEXT NOT NULL,
    original_id TEXT PRIMARY KEY,
    case_id     TEXT NOT NULL,
    added_by    TEXT NOT NULL,
    added_at    DOUBLE PRECISION NOT NULL,
    kind        TEXT NOT NULL,
    mime        TEXT,
    size        INTEGER NOT NULL,
    words       TEXT,
    content     TEXT,
    erased_at   DOUBLE PRECISION,
    erased_by   TEXT
);
CREATE INDEX IF NOT EXISTS originals_case ON originals (case_id);
CREATE INDEX IF NOT EXISTS originals_kept ON originals (tenant) WHERE erased_at IS NULL;
CREATE TABLE IF NOT EXISTS keeping (
    tenant TEXT NOT NULL PRIMARY KEY,
    days   INTEGER NOT NULL,
    set_by TEXT NOT NULL,
    set_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS away (
    tenant     TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    stand_in   TEXT,
    starts_at  DOUBLE PRECISION NOT NULL,
    ends_at    DOUBLE PRECISION NOT NULL,
    max_amount DOUBLE PRECISION,
    set_by     TEXT NOT NULL,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS duties (
    tenant   TEXT NOT NULL,
    case_id  TEXT NOT NULL,
    step_id  TEXT NOT NULL,
    holder   TEXT NOT NULL,
    due_at   DOUBLE PRECISION,
    chase_at DOUBLE PRECISION NOT NULL,
    next     TEXT,
    cannot   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (case_id, step_id, holder)
);
CREATE INDEX IF NOT EXISTS duties_chase ON duties (next, chase_at);
CREATE TABLE IF NOT EXISTS news (
    tenant     TEXT NOT NULL,
    news_id    TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    case_id    TEXT NOT NULL,
    what       TEXT NOT NULL,
    by_user    TEXT,
    event_n    INTEGER NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,
    seen_at    DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS news_person ON news (tenant, user_id, created_at);
CREATE INDEX IF NOT EXISTS news_case ON news (case_id, user_id);
CREATE TABLE IF NOT EXISTS flow_openings (
    tenant    TEXT NOT NULL,
    flow_id   TEXT NOT NULL,
    user_id   TEXT NOT NULL,
    opened_by TEXT NOT NULL,
    opened_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, flow_id, user_id)
);
CREATE TABLE IF NOT EXISTS journal (
    tenant       TEXT NOT NULL,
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
    tenant       TEXT NOT NULL,
    idem_key   TEXT PRIMARY KEY,
    case_id    TEXT NOT NULL,
    step_id    TEXT NOT NULL,
    name       TEXT NOT NULL,
    status     TEXT NOT NULL,
    result     TEXT,
    created_at DOUBLE PRECISION NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_proposals (
    tenant     TEXT NOT NULL,
    case_id    TEXT NOT NULL,
    step_id    TEXT NOT NULL,
    n          INTEGER NOT NULL,
    child      TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    what       TEXT NOT NULL,
    state      TEXT NOT NULL,
    result     TEXT,
    created_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (case_id, step_id, n)
);
CREATE INDEX IF NOT EXISTS agent_proposals_state ON agent_proposals (state);
CREATE TABLE IF NOT EXISTS agent_places (
    tenant   TEXT NOT NULL,
    case_id  TEXT NOT NULL,
    step_id  TEXT NOT NULL,
    sealed   TEXT NOT NULL,
    saved_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (case_id, step_id)
);
CREATE TABLE IF NOT EXISTS approvals (
    tenant       TEXT NOT NULL,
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
    tenant       TEXT NOT NULL,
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
CREATE TABLE IF NOT EXISTS deliveries (
    tenant     TEXT NOT NULL,
    msg_id     TEXT PRIMARY KEY,
    tries      INTEGER NOT NULL DEFAULT 0,
    next_at    DOUBLE PRECISION NOT NULL DEFAULT 0,
    heard      INTEGER NOT NULL DEFAULT 0,
    before     INTEGER NOT NULL DEFAULT 0,
    their_id   TEXT
);
CREATE INDEX IF NOT EXISTS deliveries_their_id ON deliveries (their_id);
CREATE INDEX IF NOT EXISTS outbox_pending ON outbox (created_at) WHERE status = 'pending';
CREATE TABLE IF NOT EXISTS breakers (
    tenant       TEXT NOT NULL,
    connector    TEXT NOT NULL,
    failures     INTEGER NOT NULL DEFAULT 0,
    window_start DOUBLE PRECISION NOT NULL DEFAULT 0,
    open_until   DOUBLE PRECISION NOT NULL DEFAULT 0,
    PRIMARY KEY (tenant, connector)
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
CREATE TABLE IF NOT EXISTS timers (
    tenant     TEXT NOT NULL,
    name       TEXT NOT NULL,
    flow_id    TEXT NOT NULL,
    every_s    DOUBLE PRECISION NOT NULL,
    wait_s     DOUBLE PRECISION NOT NULL,
    next_from  DOUBLE PRECISION NOT NULL,
    config     TEXT NOT NULL,
    active     INTEGER NOT NULL,
    last_error TEXT,
    created_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, name)
);
CREATE TABLE IF NOT EXISTS former_users (
    tenant     TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    removed_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS successors (
    tenant    TEXT NOT NULL,
    user_id   TEXT NOT NULL,
    role      TEXT NOT NULL,
    successor TEXT,
    set_by    TEXT NOT NULL,
    set_at    DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS profiles (
    tenant  TEXT NOT NULL,
    user_id TEXT NOT NULL,
    name    TEXT NOT NULL,
    title   TEXT,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS key_places (
    tenant   TEXT NOT NULL,
    name     TEXT NOT NULL,
    place    TEXT NOT NULL,
    state    TEXT NOT NULL,
    asked_at DOUBLE PRECISION NOT NULL,
    case_id  TEXT,
    answered_by TEXT, answered_at DOUBLE PRECISION,
    PRIMARY KEY (tenant, name, place)
);
CREATE TABLE IF NOT EXISTS people_log (
    entry_id TEXT PRIMARY KEY,
    tenant   TEXT NOT NULL,
    at       DOUBLE PRECISION NOT NULL,
    by_user  TEXT NOT NULL,
    what     TEXT NOT NULL,
    user_id  TEXT NOT NULL,
    detail   TEXT
);
CREATE INDEX IF NOT EXISTS people_log_newest ON people_log (tenant, at);
CREATE TABLE IF NOT EXISTS sheets (
    tenant    TEXT NOT NULL,
    user_id   TEXT NOT NULL,
    day       TEXT NOT NULL,
    opened_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, user_id, day)
);
CREATE TABLE IF NOT EXISTS vouched (
    tenant  TEXT NOT NULL,
    user_id TEXT NOT NULL,
    by_user TEXT NOT NULL,
    at      DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS locks (
    lock_id     TEXT PRIMARY KEY,
    tenant      TEXT NOT NULL,
    user_id     TEXT NOT NULL,
    key_id      TEXT NOT NULL UNIQUE,
    public_key  TEXT NOT NULL,
    name        TEXT NOT NULL,
    used        BIGINT NOT NULL DEFAULT 0,
    created_at  DOUBLE PRECISION NOT NULL,
    counts_from DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS locks_of ON locks (tenant, user_id);
CREATE TABLE IF NOT EXISTS lock_asks (
    challenge  TEXT PRIMARY KEY,
    tenant     TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    purpose    TEXT NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS money_lock (
    tenant      TEXT NOT NULL PRIMARY KEY,
    from_amount DOUBLE PRECISION,
    set_by      TEXT NOT NULL,
    set_at      DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS devices (
    device_id  TEXT PRIMARY KEY,
    tenant     TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    shared     INTEGER NOT NULL DEFAULT 0,
    let_in_by  TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,
    seen_at    DOUBLE PRECISION NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS devices_of ON devices (tenant, user_id);
CREATE TABLE IF NOT EXISTS codes (
    code_hash  TEXT PRIMARY KEY,
    tenant     TEXT NOT NULL,
    user_id    TEXT,
    made_by    TEXT NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS codes_of ON codes (tenant, user_id);
CREATE TABLE IF NOT EXISTS places (
    place_id   TEXT PRIMARY KEY,
    tenant     TEXT NOT NULL,
    name       TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,
    code_hash  TEXT UNIQUE,
    code_ends  DOUBLE PRECISION,
    token_hash TEXT UNIQUE,
    device     TEXT,
    seen_at    DOUBLE PRECISION,
    expires_at DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS places_of ON places (tenant);
CREATE TABLE IF NOT EXISTS place_people (
    tenant   TEXT NOT NULL,
    place_id TEXT NOT NULL,
    user_id  TEXT NOT NULL,
    PRIMARY KEY (place_id, user_id)
);
CREATE TABLE IF NOT EXISTS pins (
    tenant      TEXT NOT NULL,
    user_id     TEXT NOT NULL,
    pin_hash    TEXT NOT NULL,
    salt        TEXT NOT NULL,
    set_at      DOUBLE PRECISION NOT NULL,
    wrong       INTEGER NOT NULL DEFAULT 0,
    rests_until DOUBLE PRECISION NOT NULL DEFAULT 0,
    stopped     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS pin_codes (
    code_hash  TEXT PRIMARY KEY,
    tenant     TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    token_hash TEXT PRIMARY KEY,
    tenant     TEXT NOT NULL,
    place_id   TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    began_at   DOUBLE PRECISION NOT NULL,
    seen_at    DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS turns_at ON turns (place_id);
CREATE TABLE IF NOT EXISTS joins (
    join_id    TEXT PRIMARY KEY,
    tenant     TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    job        TEXT,
    device     TEXT NOT NULL,
    number     TEXT NOT NULL,
    wrong      INTEGER NOT NULL DEFAULT 0,
    state      TEXT NOT NULL,
    asked_at   DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS joins_open ON joins (tenant, state);
CREATE TABLE IF NOT EXISTS users (
    tenant       TEXT NOT NULL,
    user_id      TEXT NOT NULL,
    role         TEXT NOT NULL,
    token_hash   TEXT NOT NULL UNIQUE,
    created_at   DOUBLE PRECISION NOT NULL,
    expires_at   DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS doors (
    tenant       TEXT NOT NULL,
    door         TEXT NOT NULL,
    doc          TEXT NOT NULL,
    key_hash     TEXT UNIQUE,
    created_at   DOUBLE PRECISION NOT NULL,
    minute_no    BIGINT NOT NULL DEFAULT 0,
    minute_hits  INTEGER NOT NULL DEFAULT 0,
    day_no       BIGINT NOT NULL DEFAULT 0,
    day_hits     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (tenant, door)
);
CREATE TABLE IF NOT EXISTS sandbox_payouts (
    tenant       TEXT NOT NULL,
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
CREATE TABLE IF NOT EXISTS chat_servers (
    tenant    TEXT NOT NULL,
    server_id TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    made_at   DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_roles (
    tenant    TEXT NOT NULL,
    role_id   TEXT PRIMARY KEY,
    server_id TEXT NOT NULL,
    name      TEXT NOT NULL,
    everyone  INTEGER NOT NULL,
    made_at   DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_role_people (
    tenant  TEXT NOT NULL,
    role_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    since   DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, role_id, user_id)
);
CREATE TABLE IF NOT EXISTS chat_rooms (
    tenant    TEXT NOT NULL,
    room_id   TEXT PRIMARY KEY,
    server_id TEXT NOT NULL,
    name      TEXT NOT NULL,
    made_at   DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_room_roles (
    tenant    TEXT NOT NULL,
    room_id   TEXT NOT NULL,
    role_id   TEXT NOT NULL,
    may_write INTEGER NOT NULL,
    since     DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, room_id, role_id)
);
CREATE TABLE IF NOT EXISTS chat_counts (
    tenant  TEXT NOT NULL,
    room_id TEXT PRIMARY KEY,
    last    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages (
    tenant     TEXT NOT NULL,
    room_id    TEXT NOT NULL,
    by_user    TEXT NOT NULL,
    message_id TEXT PRIMARY KEY,
    send_id    TEXT NOT NULL,
    n          INTEGER NOT NULL,
    v          INTEGER NOT NULL,
    words      TEXT,
    case_id    TEXT,
    at         DOUBLE PRECISION NOT NULL,
    edited     INTEGER NOT NULL DEFAULT 0,
    erased     INTEGER NOT NULL DEFAULT 0,
    UNIQUE (tenant, room_id, by_user, send_id)
);
CREATE INDEX IF NOT EXISTS chat_messages_n ON chat_messages (tenant, room_id, n);
CREATE INDEX IF NOT EXISTS chat_messages_v ON chat_messages (tenant, room_id, v);
CREATE INDEX IF NOT EXISTS chat_messages_by ON chat_messages (tenant, by_user, at);
CREATE TABLE IF NOT EXISTS chat_read (
    tenant  TEXT NOT NULL,
    room_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    n       INTEGER NOT NULL,
    PRIMARY KEY (tenant, room_id, user_id)
);
CREATE TABLE IF NOT EXISTS lessons (
    tenant    TEXT NOT NULL,
    lesson_id TEXT PRIMARY KEY,
    title     TEXT NOT NULL,
    kind      TEXT NOT NULL,
    link      TEXT,
    words     TEXT,
    file_name TEXT,
    content   TEXT,
    size      INTEGER NOT NULL,
    made_by   TEXT NOT NULL,
    made_at   DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS lessons_newest ON lessons (tenant, made_at);
CREATE TABLE IF NOT EXISTS lessons_given (
    tenant    TEXT NOT NULL,
    lesson_id TEXT NOT NULL,
    role_id   TEXT NOT NULL,
    user_id   TEXT NOT NULL,
    PRIMARY KEY (tenant, lesson_id, role_id, user_id)
);
CREATE TABLE IF NOT EXISTS lessons_done (
    tenant    TEXT NOT NULL,
    lesson_id TEXT NOT NULL,
    user_id   TEXT NOT NULL,
    at        DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, lesson_id, user_id)
);
CREATE TABLE IF NOT EXISTS stories (
    tenant   TEXT NOT NULL,
    story_id TEXT PRIMARY KEY,
    title    TEXT NOT NULL,
    source   TEXT NOT NULL,
    link     TEXT NOT NULL,
    at       DOUBLE PRECISION NOT NULL,
    topic    TEXT,
    found_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS stories_newest ON stories (tenant, at);
CREATE TABLE IF NOT EXISTS story_topics (
    tenant  TEXT NOT NULL,
    user_id TEXT NOT NULL,
    topics  TEXT NOT NULL,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS looks (
    tenant  TEXT NOT NULL,
    user_id TEXT NOT NULL,
    look    TEXT NOT NULL,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS repeats (
    tenant    TEXT NOT NULL,
    repeat_id TEXT NOT NULL,
    by_user   TEXT NOT NULL,
    send_id   TEXT NOT NULL,
    who       TEXT NOT NULL,
    what      TEXT NOT NULL,
    often     TEXT NOT NULL,
    minute    INTEGER,
    next_day  TEXT NOT NULL,
    next_at   DOUBLE PRECISION NOT NULL,
    last_case TEXT,
    stopped   TEXT,
    made_at   DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, repeat_id),
    UNIQUE (tenant, by_user, send_id)
);
CREATE TABLE IF NOT EXISTS repeat_points (
    tenant    TEXT NOT NULL,
    repeat_id TEXT NOT NULL,
    points    TEXT NOT NULL,
    photo     INTEGER NOT NULL,
    PRIMARY KEY (tenant, repeat_id)
);
CREATE TABLE IF NOT EXISTS mornings (
    tenant  TEXT NOT NULL,
    user_id TEXT NOT NULL,
    minute  INTEGER NOT NULL,
    is_on   INTEGER NOT NULL,
    week    TEXT NOT NULL,
    next_at DOUBLE PRECISION NOT NULL,
    last_day TEXT,
    PRIMARY KEY (tenant, user_id)
);
CREATE TABLE IF NOT EXISTS listener (
    tenant TEXT NOT NULL PRIMARY KEY,
    is_on  INTEGER NOT NULL,
    set_by TEXT NOT NULL,
    set_at DOUBLE PRECISION NOT NULL,
    day    TEXT NOT NULL DEFAULT '',
    used   INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS logos (
    tenant  TEXT NOT NULL,
    logo_id TEXT NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY (tenant)
);
CREATE TABLE IF NOT EXISTS architect_proposals (
    proposal_id TEXT PRIMARY KEY,
    tenant      TEXT NOT NULL,
    status      TEXT NOT NULL,
    body        TEXT NOT NULL,
    created_at  DOUBLE PRECISION NOT NULL,
    updated_at  DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_docs (
    tenant TEXT NOT NULL, kind TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL,
    doc TEXT NOT NULL, created_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, kind, doc_id, version)
);
CREATE TABLE IF NOT EXISTS discovery_interviews (
    tenant TEXT NOT NULL, session_id TEXT NOT NULL, person_id TEXT NOT NULL, status TEXT NOT NULL,
    state TEXT NOT NULL, setup TEXT NOT NULL, record TEXT, turn INTEGER NOT NULL,
    started_at DOUBLE PRECISION NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (tenant, session_id)
);
CREATE TABLE IF NOT EXISTS discovery_things (
    tenant TEXT NOT NULL, map_version INTEGER NOT NULL, thing_id TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL,
    PRIMARY KEY (tenant, map_version, thing_id)
);
CREATE TABLE IF NOT EXISTS discovery_links (
    tenant TEXT NOT NULL, map_version INTEGER NOT NULL, from_id TEXT NOT NULL, to_id TEXT NOT NULL, kind TEXT NOT NULL,
    PRIMARY KEY (tenant, map_version, from_id, to_id, kind)
);
CREATE TABLE IF NOT EXISTS discovery_bookings (
    tenant TEXT NOT NULL, booking_id TEXT PRIMARY KEY, person_id TEXT NOT NULL,
    phone TEXT NOT NULL, line TEXT NOT NULL, status TEXT NOT NULL,
    starts_at DOUBLE PRECISION, next_at DOUBLE PRECISION,
    state TEXT NOT NULL, updated_at DOUBLE PRECISION NOT NULL,
    UNIQUE (tenant, person_id)
);
CREATE TABLE IF NOT EXISTS discovery_questions (
    tenant TEXT NOT NULL, question_id TEXT PRIMARY KEY, source TEXT NOT NULL, operation TEXT NOT NULL,
    person_id TEXT, question TEXT NOT NULL, sent_text TEXT NOT NULL, status TEXT NOT NULL,
    why TEXT, answer TEXT, created_at DOUBLE PRECISION NOT NULL, updated_at DOUBLE PRECISION NOT NULL,
    UNIQUE (tenant, source, question)
);
CREATE INDEX IF NOT EXISTS discovery_bookings_due ON discovery_bookings (next_at);
CREATE INDEX IF NOT EXISTS discovery_bookings_phone ON discovery_bookings (phone);
"""
ALL_TABLES = tuple(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA + PERSONAL_SCHEMA + OUR_SCHEMA))


# What no database takes: a zero, and half an emoji (somebody's program cut a text in the middle of one).
_HALF = re.compile("[\ud800-\udfff]")
_ODD = re.compile("[\x00\ud800-\udfff]")


def whole_letters(text: str) -> str:
    """JSON text without half an emoji in it; a mark (\ufffd) stands in its place."""
    if text.isascii() or not _HALF.search(text):
        return text
    return json.dumps(json.loads(_HALF.sub("\ufffd", text)), sort_keys=True, ensure_ascii=False)


def _fit(params) -> tuple:
    return tuple(_ODD.sub("\ufffd", v) if type(v) is str and not (v.isascii() and "\x00" not in v) else v for v in params)


def dumps(obj: Any) -> str:
    return whole_letters(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str))


def loads(s: str | None) -> Any:
    return None if s is None else json.loads(s)


class Store:
    """Thin wrapper: ``tx()`` gives a transaction; ``one``/``all``/``run`` run SQL written with ``?``."""

    kind = "base"
    tenant: str | None = None

    def scoped(self, tenant: str) -> "ScopedStore":
        """A store that can only work with one client's data."""
        return ScopedStore(self, check_tenant(tenant))

    # The client the current thread is working for. ScopedStore sets it around every call.
    @property
    def _scope(self) -> str | None:
        return getattr(self._scopes, "tenant", None)

    @contextlib.contextmanager
    def _as_tenant(self, tenant: str) -> Iterator[None]:
        current = self._scope
        if current == tenant:
            yield
            return
        if current is not None:
            raise TenantBreach(f"work for client '{current}' tried to use the data of client '{tenant}'")
        self._scopes.tenant = tenant
        try:
            self._scope_changed()
            yield
        finally:
            self._scopes.tenant = None
            self._scope_changed()

    def _scope_changed(self) -> None:
        """Hook: tell an open transaction that the client changed."""

    def _create_tables(self, real: str) -> None:
        self._migrate()
        old = self.columns("cases") and not self.columns("case_people")
        for stmt in (SCHEMA + PERSONAL_SCHEMA + OUR_SCHEMA).split(";"):
            if stmt.strip() and not self._put_off(stmt):
                self.run(stmt.replace("DOUBLE PRECISION", real))
        if old:
            from .sight import note_people_of_old_cases
            note_people_of_old_cases(self)
        for r in self.all("SELECT msg_id, body FROM outbox WHERE body LIKE ?", ('%"sig"%',)):  # approval codes that earlier versions kept
            body = loads(r["body"])
            for k in ("approve", "reject"):
                if isinstance(body.get(k), dict):
                    body[k].pop("sig", None)
            self.run("UPDATE outbox SET body = ? WHERE msg_id = ?", (dumps({k: v for k, v in body.items() if k != "facts"}), r["msg_id"]))

    def _put_off(self, stmt: str) -> bool:
        """Hook: say that a statement of the schema is not needed, or keep it for later."""
        return False

    def columns(self, table: str) -> set[str]:
        raise NotImplementedError

    def _migrate(self) -> None:
        """Bring a database made before tables had a tenant column up to date, keeping its data."""
        old = self.columns("tasks")
        if not old or "tenant" in old:
            return
        add = "ALTER TABLE {} ADD COLUMN {} TEXT NOT NULL DEFAULT ''"
        self.run(add.format("cases", "flow_tenant"))
        self.run("UPDATE cases SET flow_tenant = ?", (SHARED,))
        for t in ("tasks", "journal", "effects", "approvals", "outbox"):
            self.run(add.format(t, "tenant"))
            self.run(f"UPDATE {t} SET tenant = COALESCE((SELECT c.tenant FROM cases c WHERE c.case_id = {t}.case_id), 'default')")
        self.run(add.format("sandbox_payouts", "tenant"))
        self.run("UPDATE sandbox_payouts SET tenant = COALESCE((SELECT e.tenant FROM effects e "
                 "WHERE e.idem_key = sandbox_payouts.idem_key), 'default')")
        self.run("DROP TABLE breakers")  # only holds the last few minutes of failure counts
        self.run("CREATE TABLE flows_new (tenant TEXT NOT NULL, flow_id TEXT NOT NULL, version INTEGER NOT NULL, "
                 "doc TEXT NOT NULL, doc_hash TEXT NOT NULL, published_at DOUBLE PRECISION NOT NULL, published_by TEXT, "
                 "PRIMARY KEY (tenant, flow_id, version))")
        self.run("INSERT INTO flows_new SELECT ?, flow_id, version, doc, doc_hash, published_at, published_by FROM flows", (SHARED,))
        self.run("DROP TABLE flows")
        self.run("ALTER TABLE flows_new RENAME TO flows")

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

    @contextlib.contextmanager
    def snapshot(self) -> Iterator["Store"]:
        """Everything read inside is from one moment, while others go on writing. Only for reading."""
        raise NotImplementedError

    def each(self, sql: str) -> Iterator[dict]:
        """The rows one after another, for a table that may not fit into memory. Inside tx() or snapshot()."""
        raise NotImplementedError

    def claim_sql(self) -> str:
        """SQL to pick one ready task id. Postgres adds row locks that skip rows other workers hold."""
        return (
            "SELECT case_id, step_id FROM tasks WHERE "
            "((status = 'ready' AND available_at <= ?) OR (status = 'running' AND lease_until < ?)) "
            "ORDER BY available_at LIMIT 1"
        )

    def lock_row_sql(self, sql: str) -> str:
        """The same SELECT, but the row stays held until the transaction ends. SQLite has one writer at a time anyway."""
        return sql

    def passing_over(self) -> str:
        """The end of a SELECT that leaves out rows another worker holds, instead of waiting for them."""
        return ""

    def lock_case_sql(self) -> str:
        return "SELECT tenant, last_n, last_hash FROM cases WHERE case_id = ?"

    def close(self) -> None:
        pass


class ScopedStore(Store):
    """The same database, limited to one client. See "Keeping clients apart" at the top of this file."""

    def __init__(self, base: Store, tenant: str):
        self._base = base
        self.tenant = tenant
        self.kind = base.kind

    def scoped(self, tenant):
        if tenant != self.tenant:
            raise TenantBreach(f"a store for client '{self.tenant}' cannot be used for client '{tenant}'")
        return self

    @contextlib.contextmanager
    def tx(self):
        with self._base._as_tenant(self.tenant), self._base.tx():
            yield self

    @staticmethod
    def _not_personal(sql: str) -> None:
        if "personal_" in sql:
            raise TenantBreach("nothing that works for a client may touch the personal side")
        if re.search(r"\bour_(people|log|wrong_keys)\b", sql):
            raise TenantBreach("nothing that works for a client may touch Devil.ai's own tables")

    def run(self, sql, params=()):
        self._not_personal(sql)
        with self._base._as_tenant(self.tenant):
            return self._base.run(sql, params)

    def all(self, sql, params=()):
        self._not_personal(sql)
        with self._base._as_tenant(self.tenant):
            rows = self._base.all(sql, params)
        for r in rows:
            if r.get("tenant", self.tenant) not in (self.tenant, SHARED):
                raise TenantBreach(f"a query for client '{self.tenant}' returned another client's row")
        return rows

    def columns(self, table):
        return self._base.columns(table)

    def claim_sql(self):
        raise TenantBreach("the work queue is shared by all clients; claim steps with the unscoped store")

    def lock_case_sql(self):
        return self._base.lock_case_sql()

    def lock_row_sql(self, sql):
        return self._base.lock_row_sql(sql)

    def passing_over(self):
        return self._base.passing_over()


class SQLiteStore(Store):
    kind = "sqlite"

    def __init__(self, path: str = ":memory:"):
        self.path = path
        self._scopes = threading.local()
        self._local = threading.local()
        self._shared, self._lock = None, contextlib.nullcontext()
        if path == ":memory:":
            # one shared connection so every thread sees the same in-memory database
            self._shared = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
            self._shared.row_factory = sqlite3.Row
            self._lock = threading.RLock()
        self._depth = threading.local()
        with self.tx():
            self._create_tables("REAL")

    def columns(self, table):
        return {r["name"] for r in self.all(f"PRAGMA table_info({table})")}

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
        with self._lock:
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

    # in memory all threads share one connection, so nobody may read or write in the middle of another's transaction
    def run(self, sql, params=()):
        with self._lock:
            return self.conn.execute(sql, _fit(params)).rowcount

    def all(self, sql, params=()):
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, _fit(params)).fetchall()]

    @contextlib.contextmanager
    def snapshot(self):
        with self._lock:
            self.conn.execute("BEGIN")  # a plain one: with a file (WAL) nobody has to wait for it
            try:
                yield self
            finally:
                self.conn.execute("ROLLBACK")

    def each(self, sql):
        for r in self.conn.execute(sql):
            yield dict(r)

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
        self._scopes = threading.local()
        with self.tx():
            self._setup_lock()
            self._have_tables = self._names("tablename", "pg_tables")
            self._have_indexes = self._names("indexname", "pg_indexes")
            self._later: list[str] = []
            self._create_tables("DOUBLE PRECISION")
            self._enforce_row_security()
        for stmt in self._later:  # each on its own, so that it never holds one table while waiting for another
            with self.tx():
                self._setup_lock()
                self.run(stmt)

    def _setup_lock(self) -> None:
        self.all("SELECT pg_advisory_xact_lock(727274)")  # one process at a time sets the tables up

    def _names(self, column: str, view: str) -> set[str]:
        return {r["name"] for r in self.all(f"SELECT {column} AS name FROM {view} WHERE schemaname = current_schema()")}

    def _put_off(self, stmt):
        """Leave indexes on live tables alone. CREATE INDEX blocks every write to its table, even when IF NOT EXISTS
        finds the index there. Doing that to several tables in one transaction deadlocks with a version that is still
        running, and then either a live request or this start fails."""
        index = re.search(r"CREATE INDEX IF NOT EXISTS (\w+) ON (\w+)", stmt)
        if not index:
            return False
        name, table = index.groups()
        if name in self._have_indexes:
            return True
        if table in self._have_tables:
            self._later.append(stmt)
            return True
        return False

    def columns(self, table):
        return {r["column_name"] for r in self.all(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = ?", (table,))}

    def _enforce_row_security(self) -> None:
        """Create the restricted role and one policy per client table. Does nothing once they exist."""
        if not self.one("SELECT 1 AS x FROM pg_roles WHERE rolname = ?", (PG_ROLE,)):
            try:
                self.run(f"CREATE ROLE {PG_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS")
            except self._psycopg.errors.InsufficientPrivilege as e:
                raise RuntimeError(
                    f"this database user may not create the role that keeps clients apart. Ask the database admin to run: "
                    f"CREATE ROLE {PG_ROLE} NOLOGIN; GRANT {PG_ROLE} TO <this user>;") from e
        role = self.one("SELECT rolsuper OR rolbypassrls AS unsafe FROM pg_roles WHERE rolname = ?", (PG_ROLE,))
        if role["unsafe"]:
            raise RuntimeError(f"the database role {PG_ROLE} can bypass row-level security; client data would not be kept apart")
        may_switch = "SET" if self.conn.info.server_version >= 160000 else "MEMBER"
        if not self.one("SELECT rolsuper OR pg_has_role(current_user, ?, ?) AS ok FROM pg_roles WHERE rolname = current_user",
                        (PG_ROLE, may_switch))["ok"]:
            self.run(f"GRANT {PG_ROLE} TO CURRENT_USER")
        schema = self.one("SELECT quote_ident(current_schema()) AS s")["s"]
        if not self.one("SELECT has_schema_privilege(?, current_schema(), 'USAGE') AS ok", (PG_ROLE,))["ok"]:
            self.run(f"GRANT USAGE ON SCHEMA {schema} TO {PG_ROLE}")
        have = {r["tablename"] for r in self.all(
            "SELECT tablename FROM pg_policies WHERE schemaname = current_schema() AND policyname = 'one_client'")}
        for table, rights in CLIENT_TABLES.items():
            if table in have:
                continue
            mine = "tenant = current_setting('devil.tenant', true)"
            readable = f"{mine} OR tenant = '{SHARED}'" if table == "flows" else mine
            self.run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            self.run(f"CREATE POLICY one_client ON {table} TO {PG_ROLE} USING ({readable}) WITH CHECK ({mine})")
            self.run(f"REVOKE ALL ON {table} FROM {PG_ROLE}")
            self.run(f"GRANT {rights} ON {table} TO {PG_ROLE}")
        safe = {r["name"] for r in self.all("SELECT c.relname AS name FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                                            "WHERE n.nspname = current_schema() AND c.relkind = 'r' AND c.relrowsecurity")}
        for table in PERSONAL_TABLES + OUR_TABLES:
            if table not in safe:
                self.run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")  # and no policy: no row for anyone but us
                self.run(f"REVOKE ALL ON {table} FROM {PG_ROLE}")

    def _scope_changed(self):
        if getattr(self._local, "depth", 0):
            self._apply_scope()

    def _apply_scope(self) -> None:
        """Set the role and client for the open transaction only; both vanish at commit or rollback."""
        if self.conn.info.transaction_status == self._psycopg.pq.TransactionStatus.INERROR:
            return  # nothing more can run in this transaction; the rollback clears it
        scope = self._scope
        with self.conn.cursor() as cur:
            cur.execute("SELECT set_config('role', %s, true), set_config('devil.tenant', %s, true)",
                        (PG_ROLE if scope else "none", scope or ""))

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
            if self._scope is not None:
                self._apply_scope()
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

    # Outside tx() each statement is its own transaction, so it always runs with the right client set.
    def run(self, sql, params=()):
        with self.tx(), self.conn.cursor() as cur:
            cur.execute(self._q(sql), _fit(params))
            return cur.rowcount

    def all(self, sql, params=()):
        with self.tx(), self.conn.cursor() as cur:
            cur.execute(self._q(sql), _fit(params))
            return list(cur.fetchall()) if cur.description else []

    @contextlib.contextmanager
    def snapshot(self):
        with self.tx():
            self.run("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            yield self

    def each(self, sql):
        with self.conn.cursor(name="each") as cur:
            cur.itersize = 20
            cur.execute(sql)
            yield from cur

    def claim_sql(self):
        return super().claim_sql() + " FOR UPDATE SKIP LOCKED"

    def lock_row_sql(self, sql):
        return sql + " FOR UPDATE"

    def passing_over(self):
        return " FOR UPDATE SKIP LOCKED"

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
