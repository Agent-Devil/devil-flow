"""How full the database is, for all clients together, so that one busy client can't fill it for everybody.

Each client has a limit of its own for photos and files (originals.py, lessons.py, designs.py). Many clients below theirs can still
be too much for one database, and a full database stops everything, also a yes that somebody is waiting for. So:

* photos and files of all clients together may take FILES of the space. Then no new ones are taken, until some are erased
* when the whole database is FULL, no new chat messages and personal posts are taken either
* requests, answers and the record always go on: the rest of the space is for them
* from WARN on, our own team gets a message once a day, long before anybody at a client notices

The files are counted from what each table says about their size. The size of the whole database can't be used for them:
Postgres keeps the space of what was erased for itself and uses it again, so it wouldn't go down.

For the same reason erasing doesn't help once a Postgres is FULL. Then it needs a bigger plan (and a higher limit here), or
VACUUM FULL, which itself needs free space and stops the tables while it runs. So act on the warning, not on the end.

    DEVIL_FLOW_DB_LIMIT_MB    how big the database may get. Without it 1000 on Postgres (Render's free one holds 1 GB),
                              and no limit for a SQLite file
    DEVIL_FLOW_OPS            where the message goes: "console ops" or "whatsapp +9198..... 1234567", the last being the
                              id of the number it is sent from. That message belongs to the client OURS, which needs a
                              whatsapp_token of its own. Without it the message is only in the server's log
"""
from __future__ import annotations

import contextlib
import os
import threading

LIMIT, OPS = "DEVIL_FLOW_DB_LIMIT_MB", "DEVIL_FLOW_OPS"
OURS = "devil-ai"  # no client: our own messages
MB = 1_000_000
IN_THE_DATABASE = 4 / 3  # files are kept as base64
FILES, FULL, WARN = 0.6, 0.95, 0.75
FRESH = 60  # seconds a measurement counts
DAY = 86400


class NoRoom(ValueError):
    pass


def tell_us(engine, text: str) -> None:
    """A message to our own team. `engine` is one for all clients."""
    to = (os.environ.get(OPS) or "").split()
    print(text, flush=True)
    channel, address = to[:2] if len(to) >= 2 else ("console", "devil.ai")
    engine.enqueue_message(None, channel, address, {"kind": "alert", "text": text, **({"via": {"phone_number_id": to[2]}} if len(to) > 2 else {})}, tenant=OURS)


def limit_of(kind: str) -> float | None:
    """In bytes. A setting that is no number must not switch the limit off."""
    try:
        mb = float(os.environ.get(LIMIT) or 0)
    except ValueError:
        mb = 0
    return mb * MB if 0 < mb < float("inf") else 1000.0 * MB if kind == "postgres" else None


class Storage:
    """One for each server process, shared by the engines of all its clients (Engine.for_tenant)."""

    def __init__(self, store, clock, limit: float | None = None):
        self.store, self.clock = store, clock
        self.limit = limit if limit is not None else limit_of(store.kind)
        self._lock, self._last, self._at = threading.Lock(), None, float("-inf")

    def measure(self) -> dict:
        """In bytes: all of the database, and what photos and files take of it."""
        one = self.store.one
        if self.store.kind == "postgres":
            total = one("SELECT pg_database_size(current_database()) AS n")["n"]
        else:
            pages, free, size = (next(iter(one(f"PRAGMA {p}").values())) for p in ("page_count", "freelist_count", "page_size"))
            total = (pages - free) * size
        files = sum(one(sql)["n"] for sql in ("SELECT COALESCE(SUM(size), 0) AS n FROM originals WHERE erased_at IS NULL",
                                              "SELECT COALESCE(SUM(size), 0) AS n FROM lessons",
                                              "SELECT COALESCE(SUM(size), 0) AS n FROM design_versions"))
        return {"total": int(total), "files": int(int(files) * IN_THE_DATABASE)}

    def _now(self) -> dict:
        """Not measured again for every message. What was taken in since then is added to it (`need`)."""
        with self._lock:
            now = self.clock.now()
            if self.store._scope is not None:  # in the middle of one client's work the others can't be seen
                return self._last or {"total": 0, "files": 0}
            if self._last is None or not 0 <= now - self._at < FRESH:
                self._last, self._at = self.measure(), now
            return self._last

    @contextlib.contextmanager
    def need(self, size: int, files: bool = False):
        """Around a transaction for one client, not inside it: this looks at all clients. Raises NoRoom. What was refused
        in the end gives its room back, or somebody could use it all up with files that are never taken."""
        if self.limit is None:
            yield
            return
        size = int(size * IN_THE_DATABASE) if files else size
        used = self._now()
        if files and (used["files"] + size > FILES * self.limit or used["total"] + size > FULL * self.limit):
            raise NoRoom("there is no room for new photos and files just now. Requests, answers and messages still work")
        if used["total"] + size > FULL * self.limit:
            raise NoRoom("there is no room for new messages just now. Requests and answers still work")
        self._count(used, size, files)
        try:
            yield
        except BaseException:
            self._count(used, -size, files)
            raise

    def _count(self, used: dict, size: int, files: bool) -> None:
        with self._lock:
            used["total"] += size
            used["files"] += size if files else 0

    def report(self) -> dict:
        used = self.measure()
        return {**used, "limit": self.limit, "files_limit": self.limit and FILES * self.limit,
                "nearly_full": bool(self.limit) and (used["total"] >= WARN * self.limit or used["files"] >= WARN * FILES * self.limit)}

    def warn(self, engine) -> bool:
        """Part of the clock (Engine.tick). Tells us once a day while it is nearly full."""
        if self.limit is None:
            return False
        used = self._now()
        if used["total"] < WARN * self.limit and used["files"] < WARN * FILES * self.limit:
            return False
        now = self.clock.now()
        if self.store.one("SELECT 1 AS x FROM outbox WHERE tenant = ? AND created_at > ? AND body LIKE ?", (OURS, now - DAY, "%The database is%")):
            return False
        text = (f"The database is {used['total'] / self.limit:.0%} full ({used['total'] / MB:.0f} of {self.limit / MB:.0f} MB). Photos and files take "
                f"{used['files'] / (FILES * self.limit):.0%} of their part. At 100% of it no new ones are taken; at {FULL:.0%} of the whole no new chat messages either. "
                + ("Erasing doesn't make a Postgres smaller, so plan a bigger one now." if self.store.kind == "postgres" else ""))
        tell_us(engine, text)
        return True
