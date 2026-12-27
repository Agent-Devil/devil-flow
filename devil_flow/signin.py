"""Who gets in: codes, devices, joining and leaving.

    code = session.sign_in_code("raju")["code"]         # the owner shows it as a QR code; one use, ten minutes
    SignIn(engine).enter(code, "Raju's phone")          # -> {"token": ...}, for that phone only

Every phone or computer has its own token, so one can be signed out and the others stay. Only hashes are stored.

Joining, for someone who is not on the list yet:

1. The owner puts the company's join code on the wall. It opens only "ask to join", because a photo of it travels.
2. The new phone sends a name and shows a two-digit number.
3. The owner or a manager types that number on their own phone, which they can only do standing next to the other one.
   Three wrong numbers end the request. A manager can let in staff; only the owner gives anyone the right to approve.
4. Until the owner has said once that they know this person, whoever let them in can't answer their requests (`vouched`).
   Otherwise a manager could ask in the name of a colleague who doesn't exist, and say yes.

An id made here has a random end. Flows name people by id, so a stranger who joins as "Accountant" must not become the
"accountant" that some flow asks, today or later.

Leaving is one tap and is never held up: every device is signed out at once. What waited for that person can go to a
colleague in the same tap, who then also gets what the flows would still send to them.

Whatever happens to people here is written down (`people_log`), for the owner.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import secrets
import unicodedata

from .contacts import contact
from .errors import AccessDenied
from .savings import IST
from .store import loads

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # without 0, O, 1 and I, which people mix up
CODE_LASTS = 600
DEVICE_LASTS = 30 * 86400  # since it was last used
DEVICE_ENDS = 90 * 86400  # since it was signed in, however much it is used
SHARED_LASTS = 8 * 3600  # one shift, however much it is used
SEEN_EVERY = 3600
JOIN_LASTS = 1800
MANY_JOINS = 20
WRONG_NUMBERS = 3
WALL = 3650 * 86400.0
STAFF = ("member", "viewer")


def hashed(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_code() -> str:
    c = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return f"{c[:4]}-{c[4:8]}-{c[8:]}"


def _read_code(code) -> str:
    """The hash of a code as someone typed or scanned it."""
    return hashed(re.sub(r"[^0-9A-Z]", "", code.upper())) if isinstance(code, str) and len(code) < 100 else ""


def words(value, what: str, most: int, needed: bool = True) -> str | None:
    """A name or title in any script, on one line. Invisible characters could make one person look like another."""
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{what} must be text")
    text = " ".join(unicodedata.normalize("NFC", value or "").split())
    if any(unicodedata.category(c) in ("Cc", "Cs", "Co", "Cn") or (unicodedata.category(c) == "Cf" and c not in "\u200c\u200d") for c in text):
        raise ValueError(f"{what} has characters that can't be shown")  # the two joiners are part of Indian scripts
    if len(text) > most:
        raise ValueError(f"{what} can have at most {most} characters")
    if needed and not any(c.isalnum() for c in text):
        raise ValueError(f"{what} is missing")
    return text or None


class SignIn:
    """For every client at once: until a code is read, nobody knows which client it belongs to. The callers in access.py
    check who may do what."""

    def __init__(self, engine):
        engine._all_clients_only("signing in")
        self.engine, self.store = engine, engine.store

    def _now(self) -> float:
        return self.engine.clock.now()

    def log(self, tenant: str, by: str, what: str, user_id: str, detail: str | None = None) -> None:
        self.store.run("INSERT INTO people_log (entry_id, tenant, at, by_user, what, user_id, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       ("ppl_" + secrets.token_hex(12), tenant, self._now(), by, what, user_id, detail))

    def logged(self, tenant: str) -> list[dict]:
        return self.store.all("SELECT at, by_user AS by, what, user_id AS who, detail FROM people_log WHERE tenant = ? "
                              "ORDER BY at DESC, entry_id LIMIT 200", (tenant,))

    def _today(self) -> str:
        return dt.datetime.fromtimestamp(self._now(), IST).date().isoformat()

    def sheet_opened(self, tenant: str, user_id: str) -> None:
        """The first look of the day at the day sheet (day_sheet.py)."""
        self.store.run("INSERT INTO sheets (tenant, user_id, day, opened_at) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                       (tenant, user_id, self._today(), self._now()))

    def sheet_before(self, tenant: str, user_id: str) -> float | None:
        """When they looked on the last day before today."""
        return self.store.one("SELECT MAX(opened_at) AS at FROM sheets WHERE tenant = ? AND user_id = ? AND day < ?", (tenant, user_id, self._today()))["at"]

    # ------------------------------------------------------------------ codes

    def code(self, tenant: str, user_id: str | None, by: str) -> dict:
        """A code that signs one device in as this person, or with None the company's join code. The one before stops working."""
        if user_id is not None and not self._role(tenant, user_id):
            raise ValueError(f"there is no person '{user_id}'")
        code, ends = _new_code(), self._now() + (CODE_LASTS if user_id else WALL)
        with self.store.tx():
            self.stop_codes(tenant, user_id)
            self.store.run("INSERT INTO codes (code_hash, tenant, user_id, made_by, expires_at) VALUES (?, ?, ?, ?, ?)",
                           (_read_code(code), tenant, user_id, by, ends))
        return {"code": code, "expires_at": ends if user_id else None}

    def stop_codes(self, tenant: str, user_id: str | None) -> bool:
        if user_id is not None:
            return self.store.run("DELETE FROM codes WHERE tenant = ? AND user_id = ?", (tenant, user_id)) > 0
        with self.store.tx():
            self.store.run("UPDATE joins SET state = 'over' WHERE tenant = ? AND state = 'waiting'", (tenant,))
            return self.store.run("DELETE FROM codes WHERE tenant = ? AND user_id IS NULL", (tenant,)) > 0

    def _find(self, code) -> dict:
        row = self.store.one("SELECT * FROM codes WHERE code_hash = ?", (_read_code(code),))
        if row is None or row["expires_at"] <= self._now():
            raise AccessDenied("this code doesn't work any more; ask for a new one")
        return row

    def knows(self, code=None, token=None) -> bool:
        """Was this code made here, or did a phone with this token ask to join here?"""
        return (isinstance(code, str) and self.store.one("SELECT 1 AS x FROM codes WHERE code_hash = ?", (_read_code(code),)) is not None) \
            or (isinstance(token, str) and self.store.one("SELECT 1 AS x FROM joins WHERE token_hash = ?", (hashed(token),)) is not None)

    def look(self, code) -> dict:
        """What a code is for, so that the phone can say whose name it will use before anyone taps."""
        c = self._find(code)
        if c["user_id"] is None:
            return {"for": "join", "company": c["tenant"], "name": None}
        return {"for": "sign_in", "company": c["tenant"], "name": self.name(c["tenant"], c["user_id"]) or c["user_id"]}

    def enter(self, code, device=None, shared: bool = False) -> dict:
        """Use up a sign-in code. The token is for this device only."""
        device, token = words(device, "the device's name", 60, needed=False) or "a device", _new_token()
        with self.store.tx():
            c = self._find(code)
            if c["user_id"] is None:
                raise AccessDenied("this code is for asking to join")
            if self.store.run("DELETE FROM codes WHERE code_hash = ?", (c["code_hash"],)) != 1:  # someone else was a moment faster
                raise AccessDenied("this code doesn't work any more; ask for a new one")
            self._add_device(c["tenant"], c["user_id"], hashed(token), device, shared, c["made_by"])
        return {"token": token}

    # ------------------------------------------------------------------ devices

    def _add_device(self, tenant, user_id, token_hash, name, shared, by) -> None:
        now = self._now()
        self.store.run("INSERT INTO devices (device_id, tenant, user_id, token_hash, name, shared, let_in_by, created_at, seen_at, expires_at) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", ("dev_" + secrets.token_hex(8), tenant, user_id, token_hash, name, int(shared),
                                                                by, now, now, now + (SHARED_LASTS if shared else DEVICE_LASTS)))
        self.log(tenant, by, "signed_in", user_id, name)
        if by != user_id:
            self.tell(tenant, user_id, f"A new phone or computer was signed in as you: {name}, let in by {self.name(tenant, by) or by}. "
                                        "If that wasn't you, open the app and sign it out.")

    def tell(self, tenant: str, user_id: str, text: str) -> None:
        """A message to someone about themselves, if a flow or form of this client knows how to reach them.
        Not from a flow that all clients share: its "ravi" may be someone else's."""
        rows = self.store.all("SELECT doc FROM doors WHERE tenant = ?", (tenant,)) + self.store.all(
            "SELECT doc FROM flows f WHERE tenant = ? AND version = (SELECT MAX(version) FROM flows g WHERE g.tenant = f.tenant AND g.flow_id = f.flow_id)", (tenant,))
        for r in rows:
            config = loads(r["doc"]).get("config")
            to = contact(config, user_id)
            if to and to.get("address"):
                self.engine.enqueue_message(None, to.get("channel", "console"), to["address"],
                                            {"kind": "notice", "text": text, "via": config.get("whatsapp")}, tenant=tenant)
                return

    def device(self, token: str) -> dict | None:
        """The device with this token, and its person's role now. Using it keeps it signed in, unless it is shared."""
        now = self._now()
        d = self.store.one("SELECT d.device_id, d.tenant, d.user_id, d.name, d.let_in_by, d.shared, d.created_at, d.seen_at, d.expires_at, u.role FROM devices d "
                           "JOIN users u ON u.tenant = d.tenant AND u.user_id = d.user_id WHERE d.token_hash = ?", (hashed(token),))
        if d is None or d["expires_at"] <= now or d["created_at"] + DEVICE_ENDS <= now:
            return None
        if now - d["seen_at"] >= SEEN_EVERY:
            self.store.run("UPDATE devices SET seen_at = ?, expires_at = ? WHERE device_id = ?",
                           (now, d["expires_at"] if d["shared"] else now + DEVICE_LASTS, d["device_id"]))
        return d

    def devices(self, tenant: str, user_id: str) -> list[dict]:
        rows = self.store.all("SELECT device_id AS id, name, shared, let_in_by, created_at, seen_at FROM devices "
                              "WHERE tenant = ? AND user_id = ? AND expires_at > ? AND created_at > ? ORDER BY seen_at DESC, device_id",
                              (tenant, user_id, self._now(), self._now() - DEVICE_ENDS))
        return [{**r, "shared": bool(r["shared"])} for r in rows]

    def sign_out(self, tenant: str, user_id: str, device_id: str | None = None) -> int:
        """One device, or with None all of them, together with their phone's locks, their PIN for shared phones (counter.py), and a code or an
        access key that could bring one back."""
        if device_id is not None:
            return self.store.run("DELETE FROM devices WHERE tenant = ? AND user_id = ? AND device_id = ?", (tenant, user_id, device_id))
        with self.store.tx():
            self.stop_codes(tenant, user_id)
            for table in ("locks", "turns", "pin_codes", "pins"):
                self.store.run(f"DELETE FROM {table} WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("UPDATE users SET expires_at = 0 WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            return self.store.run("DELETE FROM devices WHERE tenant = ? AND user_id = ?", (tenant, user_id))

    # ------------------------------------------------------------------ joining

    def ask(self, code, name, job=None, device=None) -> dict:
        """A new phone asks to join. Its token starts to work when someone lets it in."""
        name, job = words(name, "your name", 60), words(job, "your job", 200, needed=False)
        device, token, number = words(device, "the device's name", 60, needed=False) or "a phone", _new_token(), f"{secrets.randbelow(90) + 10}"
        with self.store.tx():
            c = self._find(code)
            if c["user_id"] is not None:
                raise AccessDenied("this code is for signing in")
            if len(self.joining(c["tenant"])) >= MANY_JOINS:
                raise AccessDenied("too many people are asking right now; try again in half an hour")
            self.store.run("INSERT INTO joins (join_id, tenant, token_hash, name, job, device, number, state, asked_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, 'waiting', ?)",
                           ("join_" + secrets.token_hex(8), c["tenant"], hashed(token), name, job, device, number, self._now()))
        return {"token": token, "number": number, "expires_at": self._now() + JOIN_LASTS}

    def asked(self, token) -> dict:
        """What became of it, for the phone that asked: waiting, in, refused or over."""
        j = self.store.one("SELECT state, asked_at FROM joins WHERE token_hash = ?", (hashed(token),)) if isinstance(token, str) else None
        if j is None:
            raise AccessDenied("ask again with the code on the wall")
        return {"state": "over" if j["state"] == "waiting" and self._now() - j["asked_at"] >= JOIN_LASTS else j["state"]}

    def joining(self, tenant: str) -> list[dict]:
        """Who asks to join now. The number is left out: it has to be read from the other phone."""
        rows = self.store.all("SELECT join_id AS id, name, job, asked_at FROM joins WHERE tenant = ? AND state = 'waiting' AND asked_at > ? "
                              "ORDER BY asked_at, join_id", (tenant, self._now() - JOIN_LASTS))
        return [{**r, "same_name": self.same_name(tenant, r["name"])} for r in rows]

    def refuse(self, tenant: str, join_id, by: str) -> None:
        with self.store.tx():
            j = self._claim(tenant, join_id)
            self.store.run("UPDATE joins SET state = 'refused' WHERE join_id = ?", (join_id,))
            self.log(tenant, by, "refused", "", j["name"])

    def _claim(self, tenant: str, join_id) -> dict:
        """Count one try and hold the request until the transaction ends. Counting comes first, so that many tries at
        the same moment are still only three."""
        if not isinstance(join_id, str) or self.store.run(
                "UPDATE joins SET wrong = wrong + 1 WHERE tenant = ? AND join_id = ? AND state = 'waiting' AND wrong < ? AND asked_at > ?",
                (tenant, join_id, WRONG_NUMBERS, self._now() - JOIN_LASTS)) != 1:
            raise ValueError("this request to join is over; ask them to scan the code again")
        return self.store.one("SELECT * FROM joins WHERE join_id = ?", (join_id,))

    def let_in(self, tenant: str, join_id, number, role: str, title, by: str, add, known: bool) -> dict:
        """`add(user_id, role)` puts the person on the list. `known`: it is the owner who lets them in."""
        title = words(title, "the job title", 80, needed=False)
        with self.store.tx():
            j = self._claim(tenant, join_id)
            if secrets.compare_digest(str(number).strip().encode(), j["number"].encode()):
                user_id = self.free_id(tenant, j["name"])
                add(user_id, role)
                self.call(tenant, user_id, j["name"], title)
                self.log(tenant, by, "joined", user_id, role)
                if not known:
                    self.store.run("INSERT INTO vouched (tenant, user_id, by_user, at) VALUES (?, ?, ?, ?)", (tenant, user_id, by, self._now()))
                self._add_device(tenant, user_id, j["token_hash"], j["device"], False, by)
                self.store.run("UPDATE joins SET state = 'in' WHERE join_id = ?", (join_id,))
                return {"user_id": user_id}
            over = j["wrong"] >= WRONG_NUMBERS
            if over:
                self.store.run("UPDATE joins SET state = 'over' WHERE join_id = ?", (join_id,))
        raise ValueError("that is not the number; ask them to scan the code again" if over else "that is not the number on their phone")

    def free_id(self, tenant: str, name: str) -> str:
        """An id nobody has or had, and that nobody could have meant. Names in other scripts have no letters for one."""
        first = unicodedata.normalize("NFKD", name.split()[0]).encode("ascii", "ignore").decode().lower()
        base = re.sub(r"[^a-z0-9]", "", first).lstrip("0123456789")[:40] or "person"
        taken = {r["user_id"] for t in ("users", "former_users") for r in self.store.all(f"SELECT user_id FROM {t} WHERE tenant = ?", (tenant,))}
        while True:
            new = f"{base}-{''.join(secrets.choice(ALPHABET.lower()) for _ in range(4))}"
            if new not in taken:
                return new

    def same_name(self, tenant: str, name: str) -> bool:
        """Is someone here called this already? On the screens the two would look the same."""
        rows = self.store.all("SELECT p.name FROM profiles p JOIN users u ON u.tenant = p.tenant AND u.user_id = p.user_id WHERE p.tenant = ?", (tenant,))
        return name.casefold() in {r["name"].casefold() for r in rows}

    def vouched(self, tenant: str) -> list[dict]:
        """People a manager let in, whom the owner has not said yet that they know."""
        return self.store.all("SELECT user_id, by_user, at FROM vouched WHERE tenant = ? ORDER BY at, user_id", (tenant,))

    def know(self, tenant: str, user_id: str, by: str) -> bool:
        with self.store.tx():
            new = self.store.run("DELETE FROM vouched WHERE tenant = ? AND user_id = ?", (tenant, user_id)) > 0
            if new:
                self.log(tenant, by, "known", user_id)
        return new

    # ------------------------------------------------------------------ leaving

    def left(self, tenant: str, user_id: str, role: str, to: str | None, by: str) -> list[str]:
        """Remember who takes over, also for whoever this person had taken over from. Returns everyone it is about."""
        now = self._now()
        with self.store.tx():
            self.store.run("INSERT INTO successors (tenant, user_id, role, successor, set_by, set_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT "
                           "(tenant, user_id) DO UPDATE SET successor = excluded.successor, set_by = excluded.set_by, set_at = excluded.set_at",
                           (tenant, user_id, role, to, by, now))
            before = [r["user_id"] for r in self.store.all("SELECT user_id FROM successors WHERE tenant = ? AND successor = ? ORDER BY user_id", (tenant, user_id))]
            self.store.run("UPDATE successors SET successor = ?, set_by = ?, set_at = ? WHERE tenant = ? AND successor = ?", (to, by, now, tenant, user_id))
        return [user_id, *before]

    def role_before(self, tenant: str, user_id) -> str | None:
        """What someone who left was allowed to do."""
        row = self.store.one("SELECT role FROM successors WHERE tenant = ? AND user_id = ?", (tenant, user_id)) if isinstance(user_id, str) else None
        return row and row["role"]

    # ------------------------------------------------------------------ names

    def call(self, tenant: str, user_id: str, name, title=None) -> None:
        """Set someone's name and job title. They stay when the person leaves: old requests still say who it was."""
        self.store.run("INSERT INTO profiles (tenant, user_id, name, title) VALUES (?, ?, ?, ?) "
                       "ON CONFLICT (tenant, user_id) DO UPDATE SET name = excluded.name, title = excluded.title",
                       (tenant, user_id, words(name, "the name", 60), words(title, "the job title", 80, needed=False)))

    def profile(self, tenant: str, user_id: str) -> dict:
        return self.store.one("SELECT name, title FROM profiles WHERE tenant = ? AND user_id = ?", (tenant, user_id)) or {"name": None, "title": None}

    def name(self, tenant: str, user_id: str) -> str | None:
        return self.profile(tenant, user_id)["name"]

    def _role(self, tenant: str, user_id) -> str | None:
        row = self.store.one("SELECT role FROM users WHERE tenant = ? AND user_id = ?", (tenant, user_id)) if isinstance(user_id, str) else None
        return row and row["role"]


def _new_token() -> str:
    return "dfu_" + secrets.token_urlsafe(32)
