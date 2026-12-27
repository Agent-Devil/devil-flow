"""One file with everything in the database, and back again, also from SQLite to Postgres or the other way.

    python -m devil_flow backup  FILE            the server can go on; what is read is from one moment
    python -m devil_flow restore FILE            into an empty database, all of it or nothing
    python -m devil_flow restore FILE --check    only says whether the file is whole

The file is encrypted with the master key, which is not in it. Without that key it is worth nothing, also to us, so the
key has to be kept in another place. Each piece carries its number and the last one the count of every table: a file
that was cut off, mixed up or changed is refused.

A backup knows only its own moment. What was sent, paid or answered after it is not in it, and a server that starts on
it would do those things once more. So restore holds back every message that was still waiting, and says how many steps are
in the middle of their work: look at those before a worker starts. With --moved nothing is held back. That is for moving to
another database: stop the old server, back up, restore, start the new one. Never let two servers run on two copies.

It also still holds what people had erased since then (originals.py, the personal side). Delete old backups, and erase
again what was erased after the one you had to use.
"""
from __future__ import annotations

import json
import os
import secrets
import zlib

from .errors import PermanentError
from .security import seal, unseal
from .store import ALL_TABLES

FORMAT = "devil-flow-backup/1"
PIECE = 1_000_000  # letters of JSON in one piece, before it is packed
HELD = "held back: the database was restored from a backup, so this may have been sent already"


class BadBackup(PermanentError):
    pass


def _info(backup_id: str) -> str:
    return f"devil-flow:backup:{backup_id}"


def write(store, path: str) -> dict[str, int]:
    """Returns how many rows of each table are in it. The file is there only once it is complete."""
    if os.path.exists(path):
        raise PermanentError(f"{path} is there already; choose another name")
    backup_id, part, counts, n = secrets.token_hex(16), f"{path}.part", {}, 0

    def put(out, what: dict) -> None:
        nonlocal n
        out.write(seal(_info(backup_id), zlib.compress(json.dumps({"n": n, **what}, ensure_ascii=False).encode())) + "\n")
        n += 1

    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as out, store.snapshot():
            out.write(json.dumps({"format": FORMAT, "id": backup_id}) + "\n")
            for table in ALL_TABLES:
                counts[table], rows, size, columns = 0, [], 0, None
                for r in store.each(f"SELECT * FROM {table}"):
                    columns = columns or list(r)
                    rows.append(list(r.values()))
                    size += sum(len(v) for v in r.values() if isinstance(v, str)) + 20 * len(r)
                    counts[table] += 1
                    if size >= PIECE:
                        put(out, {"table": table, "columns": columns, "rows": rows})
                        rows, size = [], 0
                if rows:
                    put(out, {"table": table, "columns": columns, "rows": rows})
            put(out, {"end": counts})
            out.flush()
            os.fsync(out.fileno())
        for _ in _pieces(part):
            pass
        os.rename(part, path)
    except BaseException:
        os.unlink(part)
        raise
    return counts


def _pieces(path: str):
    """The parts of a whole file, in order, the last one being {"end": counts}. BadBackup if it isn't whole."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        try:
            head = json.loads(fh.readline(500))
            known = head["format"] == FORMAT and isinstance(head["id"], str)
        except (ValueError, KeyError, TypeError):
            known = False
        if not known:
            raise BadBackup("this is not a backup of ours, or of another version")
        seen: dict[str, int] = {}
        end = None
        for n, line in enumerate(fh):
            data = unseal(_info(head["id"]), line.strip()) if end is None else None
            if data is None:
                raise BadBackup("it was made with another master key" if n == 0 else "the file is damaged")
            piece = json.loads(zlib.decompress(data))
            if piece["n"] != n:
                raise BadBackup("the file is damaged: a part of it is missing")
            end = piece.get("end")
            if end is None:
                seen[piece["table"]] = seen.get(piece["table"], 0) + len(piece["rows"])
            elif {t: c for t, c in end.items() if c} != seen:
                raise BadBackup("the file is damaged: it has not as many rows as it should")
            yield piece
        if end is None:
            raise BadBackup("the file is not complete")


def read(store, path: str, moved: bool = False) -> dict:
    """Put a backup into an empty database. {rows, held, unfinished, broken}, see the top of this file."""
    from .engine import Engine
    from .steps import default_registry
    with store.tx():
        for table in ALL_TABLES:
            if store.one(f"SELECT 1 AS x FROM {table} LIMIT 1"):
                raise PermanentError(f"this database is not empty ({table}); nothing was changed")
        rows = 0
        for piece in _pieces(path):
            if "end" in piece:
                continue
            table, columns = piece["table"], piece["columns"]
            if table not in ALL_TABLES or not set(columns) <= store.columns(table):  # and no name from the file gets into SQL unseen
                raise BadBackup(f"it was made by a newer version of Devil Flow ({table}); update this one first")
            sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})"
            for r in piece["rows"]:
                store.run(sql, tuple(r))
            rows += len(piece["rows"])
        engine = Engine(store, default_registry())
        broken = [c["case_id"] for c in store.all("SELECT case_id FROM cases ORDER BY created_at") if not engine.verify_chain(c["case_id"])[0]]
        held = 0 if moved else store.run("UPDATE outbox SET status = 'failed', error = ? WHERE status = 'pending'", (HELD,))
        unfinished = store.one("SELECT COUNT(*) AS n FROM tasks WHERE status IN ('ready', 'running')")["n"]
    return {"rows": rows, "held": held, "unfinished": unfinished, "broken": broken}


def add_commands(add, make_engine) -> None:
    def cmd_backup(a):
        counts = write(make_engine(a).store, a.file)
        print(f"{sum(counts.values())} rows are in {a.file} ({os.path.getsize(a.file) / 1_000_000:.1f} MB), and it was read again to check it.\n"
              "It opens only with this server's master key. Keep that key in another place than the file.")

    def cmd_restore(a):
        if a.check:
            for piece in _pieces(a.file):
                end = piece.get("end")
            print(f"the file is whole: {sum(end.values())} rows, {end['cases']} cases")
            return
        r = read(make_engine(a).store, a.file, a.moved)
        print(f"{r['rows']} rows are back")
        if r["broken"]:
            print(f"the record of these cases does not add up, so it was changed before the backup was made: {', '.join(r['broken'])}")
        if r["held"]:
            print(f"{r['held']} waiting message(s) are held back, because they may have been sent after the backup was made")
        if r["unfinished"] and not a.moved:
            print(f"{r['unfinished']} step(s) were in the middle of their work. A worker does them once more: look at them before you start one")

    sp = add("backup", cmd_backup, "everything in the database in one encrypted file (backup.py)")
    sp.add_argument("file")
    sp = add("restore", cmd_restore, "put a backup into an empty database, or --check whether it is whole")
    sp.add_argument("file")
    sp.add_argument("--check", action="store_true", help="only read the file")
    sp.add_argument("--moved", action="store_true", help="the old server was stopped before the backup: hold nothing back")
