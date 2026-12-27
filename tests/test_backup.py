"""Everything in one encrypted file and back, between both kinds of database (backup.py)."""
import base64
import json
import os
import sqlite3
import stat

import pytest

from devil_flow import Engine, FakeClock, SQLiteStore, Users, default_registry
from devil_flow import backup, security
from devil_flow.access import Session, User
from devil_flow.backup import HELD, BadBackup
from devil_flow.cli import main
from devil_flow.errors import PermanentError
from devil_flow.personal import Personal
from devil_flow.store import ALL_TABLES, CLIENT_TABLES, PERSONAL_TABLES

PHOTO = base64.b64encode(b"\xff\xd8\xff" + os.urandom(1_200_000)).decode()


def fill(engine):
    """A company in the middle of its work, with names in several scripts."""
    engine.publish({"flow": "job", "steps": {"t": {"type": "human.task", "params": {"assignee": "boss", "title": "देखो | నిజం \U0001f642"}},
                                             "s": {"type": "core.set", "params": {"values": {"a": 0.1}}}}, "edges": [{"from": "t", "to": "s"}]})
    token = Users(engine).add("kaveri", "boss", "owner")
    s = Session(engine, User("kaveri", "boss", "owner"))
    cid = s.start_case("job", {"price": 0.1 + 0.2, "n": 2**60})[0]
    done = s.start_case("job", {"n": 1})[0]
    engine.run_until_idle()
    s.finish_task(done, "t", {"ok": True})  # its next step has not run yet
    for _ in range(3):
        s.add_original(cid, "a photo", PHOTO)
    engine.secrets.put("kaveri", "crm", "geheim")
    me = Personal(engine)
    me.login(me.start("Asha", True, "kaveri")["key"]).add_item("milk")
    return token, cid


def contents(store):
    return {t: sorted((json.dumps(r, sort_keys=True) for r in store.all(f"SELECT * FROM {t}"))) for t in ALL_TABLES}


@pytest.fixture
def other(tmp_path, clock):
    """A second database, always a SQLite file: with the first on Postgres this is a move between the two kinds."""
    return Engine(SQLiteStore(str(tmp_path / "other.db")), default_registry(), clock, worker_id="w2")


def test_all_of_it_comes_back(engine, other, tmp_path):
    token, cid = fill(engine)
    file = str(tmp_path / "a.backup")
    counts = backup.write(engine.store, file)
    assert counts["originals"] == 3 and sum(counts.values()) == sum(len(v) for v in contents(engine.store).values())
    assert stat.S_IMODE(os.stat(file).st_mode) == 0o600 and os.listdir(tmp_path).count("a.backup.part") == 0
    r = backup.read(other.store, file, moved=True)
    assert contents(other.store) == contents(engine.store) and r == {"rows": sum(counts.values()), "held": 0, "unfinished": 1, "broken": []}
    s = Users(other).login(token)
    s.finish_task(cid, "t", {"ok": True})
    other.run_until_idle()
    assert other.case(cid)["status"] == "completed" and other.verify_chain(cid)[0]
    assert other.secrets.get("kaveri", "crm") == "geheim" and len(s.originals.about(cid)) == 3


def test_from_a_file_into_this_kind_of_database(engine, other, tmp_path):
    fill(other)
    file = str(tmp_path / "a.backup")
    backup.write(other.store, file)
    backup.read(engine.store, file, moved=True)
    assert contents(engine.store) == contents(other.store)
    with pytest.raises(PermanentError, match="not empty"):
        backup.read(engine.store, file)


def test_an_old_backup_does_not_send_again(engine, other, tmp_path):
    fill(engine)
    file = str(tmp_path / "a.backup")
    backup.write(engine.store, file)
    waiting = len(engine.outbox())
    r = backup.read(other.store, file)
    assert waiting and r["held"] == waiting and r["unfinished"] == 1 and other.outbox() == []
    assert {m["error"] for m in other.outbox("failed")} == {HELD} and len(engine.outbox()) == waiting


def test_nothing_in_it_can_be_read_or_changed(engine, other, tmp_path, monkeypatch):
    fill(engine)
    file = tmp_path / "a.backup"
    backup.write(engine.store, str(file))
    text = file.read_text()
    lines = text.splitlines()
    assert "kaveri" not in text and len(lines) > 5
    with pytest.raises(PermanentError, match="there already"):
        backup.write(engine.store, str(file))
    assert file.read_text() == text
    bad = {"not complete": lines[:-1], "part of it is missing": lines[:2] + lines[3:], "damaged": [*lines, lines[-1]], "damaged ": [*lines[:3], lines[3][:-9] + "AAAAAAAA=", *lines[4:]],
           "is missing": [lines[0], lines[2], lines[1], *lines[3:]], "not a backup": lines[1:], "not a backup ": [], "not a backup  ": ["[1]"], "not complete ": lines[:1]}
    for why, wrong in bad.items():
        file.write_text("\n".join(wrong) + "\n")
        with pytest.raises(BadBackup, match=why.strip()):
            backup.read(other.store, str(file))
    assert not any(contents(other.store).values())  # all or nothing
    file.write_text(text)
    monkeypatch.setattr(security, "_master_key", lambda: b"x" * 32)
    with pytest.raises(BadBackup, match="another master key"):
        backup.read(other.store, str(file))


def test_an_older_or_newer_version(engine, other, tmp_path, monkeypatch):
    fill(engine)
    file = str(tmp_path / "a.backup")
    monkeypatch.setattr(backup, "ALL_TABLES", tuple(t for t in ALL_TABLES if t != "places"))
    backup.write(engine.store, file)
    monkeypatch.undo()
    backup.read(other.store, file)  # made before that table existed
    if engine.store.kind == "sqlite":
        engine.store.run("ALTER TABLE cases ADD COLUMN mood TEXT")
        backup.write(engine.store, file + "2")
        with pytest.raises(BadBackup, match="newer version"):
            backup.read(Engine(SQLiteStore(":memory:"), default_registry(), FakeClock()).store, file + "2")


def test_a_failed_backup_leaves_nothing_behind(engine, tmp_path, monkeypatch):
    fill(engine)
    monkeypatch.setattr(backup, "seal", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        backup.write(engine.store, str(tmp_path / "a.backup"))
    assert os.listdir(tmp_path) == []
    assert engine.start_case("job", {}, tenant="kaveri")[1]  # and the database goes on


def test_the_server_goes_on_while_it_is_made(tmp_path, clock, monkeypatch):
    """Others write in the middle of it, and the backup still shows one moment."""
    path = str(tmp_path / "live.db")
    engine = Engine(SQLiteStore(path), default_registry(), clock)
    fill(engine)
    before, real, late = contents(engine.store), backup.seal, []

    def seal(*a):
        if not late:
            with sqlite3.connect(path, timeout=1) as c:
                late.append(c.execute("UPDATE users SET role = 'viewer'").rowcount)
        return real(*a)
    monkeypatch.setattr(backup, "seal", seal)
    backup.write(engine.store, str(tmp_path / "a.backup"))
    new = SQLiteStore(str(tmp_path / "new.db"))
    backup.read(new, str(tmp_path / "a.backup"), moved=True)
    assert late == [1] and contents(new) == before != contents(engine.store)


def test_every_table_is_in_it(store):
    assert set(ALL_TABLES) >= set(CLIENT_TABLES) | set(PERSONAL_TABLES)
    sql = "SELECT tablename AS t FROM pg_tables WHERE schemaname = 'public'" if store.kind == "postgres" else "SELECT name AS t FROM sqlite_master WHERE type = 'table'"
    assert {r["t"] for r in store.all(sql)} == set(ALL_TABLES)


def test_the_commands(tmp_path, capsys):
    a, b, file = (str(tmp_path / n) for n in ("a.db", "b.db", "x.backup"))
    fill(Engine(SQLiteStore(a), default_registry()))
    main(["--db", a, "backup", file])
    main(["--db", b, "restore", file, "--check"])
    assert not os.path.exists(b)
    main(["--db", b, "restore", file])
    said = capsys.readouterr().out
    assert "read again" in said and "2 cases" in said and "held back" in said and "1 step(s)" in said
