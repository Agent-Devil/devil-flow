"""Devil.ai's own people, and wrong keys. Nothing here belongs to a client.

    python -m devil_flow ours add asha --days 30      a key with a name, shown once
    python -m devil_flow ours list | remove asha

Such a key opens what the one master key opens, except that it can't answer an approval, and everything done with either is
written down (`our_log`), kept for 400 days. When each of us has one, DEVIL_FLOW_MASTER_LOGIN=off shuts the master key out.

Wrong keys are counted by the hour and by the address they came from. They are never a reason to refuse a right key, so nobody
can lock somebody else out. Keys are too long to be guessed; a count tells us that somebody tries, or that an old key is still in use.
"""
from __future__ import annotations

import os
import re
import secrets
import threading
import time

from .signin import hashed

MASTER = "master"
MOST_DAYS = 90
KEPT = 400 * 86400
WARN_AT, SLOW_FROM, HOUR = 50, 20, 3600
MOST_ADDRESSES = 200  # of one hour; the rest are counted together
PAUSE, AT_ONCE = 0.5, 20


class OurPeople:
    def __init__(self, engine):
        engine._all_clients_only("our own people")
        self.store, self.clock = engine.store, engine.clock

    def add(self, name: str, days: float = 30) -> str:
        """A new key; an earlier one of the same person stops working."""
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9.-]{0,40}", name) or name == MASTER:
            raise ValueError("name: small letters, digits, dots and -, starting with a letter")
        if not 0 < days <= MOST_DAYS:
            raise ValueError(f"a key is valid for at most {MOST_DAYS} days")
        key, now = "dfo_" + secrets.token_urlsafe(32), self.clock.now()
        with self.store.tx():
            self.store.run("DELETE FROM our_people WHERE name = ?", (name,))
            self.store.run("INSERT INTO our_people (name, token_hash, made_at, expires_at) VALUES (?, ?, ?, ?)", (name, hashed(key), now, now + days * 86400))
            self._write(MASTER, f"made a key for {name}", None)
        return key

    def remove(self, name: str) -> bool:
        with self.store.tx():
            gone = self.store.run("DELETE FROM our_people WHERE name = ?", (name,)) > 0
            if gone:
                self._write(MASTER, f"took the key of {name} away", None)
            return gone

    def list(self) -> list[dict]:
        return self.store.all("SELECT name, made_at, expires_at FROM our_people ORDER BY name")

    def who(self, key: str | None) -> str | None:
        if not key or not key.startswith("dfo_"):
            return None
        row = self.store.one("SELECT name, expires_at FROM our_people WHERE token_hash = ?", (hashed(key),))
        return row["name"] if row and row["expires_at"] > self.clock.now() else None

    def note(self, name: str, method: str, path: str, client) -> None:
        self._write(name, f"{method} {path[:200]}", client if isinstance(client, str) else None)

    def _write(self, name: str, what: str, client: str | None) -> None:
        now = self.clock.now()
        with self.store.tx():
            self.store.run("INSERT INTO our_log (entry_id, at, name, what, client) VALUES (?, ?, ?, ?, ?)", ("our_" + secrets.token_hex(10), now, name, what, client))
            self.store.run("DELETE FROM our_log WHERE at < ?", (now - KEPT,))

    def log(self, most: int = 500) -> list[dict]:
        return self.store.all("SELECT at, name, what, client FROM our_log ORDER BY at DESC, entry_id LIMIT ?", (most,))


class WrongKeys:
    def __init__(self, engine):
        self.engine, self.store, self.clock = engine, engine.store, engine.clock
        self._lock, self._hour, self._seen, self._told = threading.Lock(), None, {}, False
        self._slow = threading.BoundedSemaphore(AT_ONCE)

    def one_more(self, address: str, sent_on_for: str | None) -> None:
        """Count one. After too many from this address in this hour, the answer comes later."""
        # The last address is the one our host's own proxy wrote; what stands before it, the caller can make up.
        address = ((sent_on_for or "").split(",")[-1].strip() or address)[:60]
        hour = self.clock.now() // HOUR * HOUR
        with self._lock:
            if hour != self._hour:
                self._hour, self._seen, self._told = hour, {}, False
            if address not in self._seen and len(self._seen) >= MOST_ADDRESSES:
                address = "others"
            times = self._seen[address] = self._seen.get(address, 0) + 1
            total = sum(self._seen.values())
            tell = total >= WARN_AT and not self._told
            self._told = self._told or tell
        if times in (1, 5, 20) or times % 50 == 0:  # not a write for each, which would do the attacker's work
            self._save(hour, address, times)
        if tell:
            self._tell(total)
        if times > SLOW_FROM and self._slow.acquire(blocking=False):  # never so many waiting that the others get no turn
            try:
                time.sleep(PAUSE)
            finally:
                self._slow.release()

    def _save(self, hour: float, address: str, times: int) -> None:
        try:
            self.store.run("INSERT INTO our_wrong_keys (hour, address, times) VALUES (?, ?, ?) ON CONFLICT (hour, address) DO UPDATE SET times = "
                           "CASE WHEN excluded.times > our_wrong_keys.times THEN excluded.times ELSE our_wrong_keys.times END", (hour, address, times))
            self.store.run("DELETE FROM our_wrong_keys WHERE hour < ?", (hour - KEPT,))
        except Exception as e:  # noqa: BLE001  the caller still gets their no
            print(f"wrong keys could not be counted: {type(e).__name__}", flush=True)

    def _tell(self, total: int) -> None:
        """Once an hour: to the log, and to DEVIL_FLOW_ALERT ("client,channel,recipient" and for WhatsApp ",phone_number_id")."""
        text = f"{total} wrong keys in this hour. See GET /wrong-keys"
        print(f"WARNING: {text}", flush=True)
        to = [x.strip() for x in os.environ.get("DEVIL_FLOW_ALERT", "").split(",")]
        if len(to) in (3, 4):
            try:
                self.engine.enqueue_message(None, to[1], to[2], {"kind": "alert", "text": text, **({"via": {"phone_number_id": to[3]}} if to[3:] else {})}, tenant=to[0])
            except Exception as e:  # noqa: BLE001
                print(f"the warning could not be sent: {type(e).__name__}", flush=True)

    def report(self) -> list[dict]:
        return self.store.all("SELECT hour, address, times FROM our_wrong_keys ORDER BY hour DESC, times DESC, address LIMIT 500")
