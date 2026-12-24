"""One phone that several people use: at a shop counter, in a kitchen, at a gate.

    code = person_route(owner, "POST", "/places", {"name": "Counter 1", "people": ["raju", "meena"]})   # shown once, ten minutes
    Counter(engine).open(code, "the phone at the till")  -> {"token": ...}     # the phone belongs to the place now
    Counter(engine).enter(token, "raju", "480913")       -> {"token": ...}     # Raju's turn, until Done or three quiet minutes

The phone itself can do one thing: show the names the owner or a manager chose. What a person sees needs their PIN.

A PIN is typed where colleagues can watch, so it opens less than a phone of one's own, whatever the person's role is:

* Nobody is more than staff here. No approvals, not even small ones, and nothing about people or settings.
* Only what this person asked for or was given, and never a private request (`_OwnPart`).
* Only the pages named in OPEN. A page that is added later stays closed here until somebody puts it on that list.

It does not prove who stands there. Somebody who has seen a PIN can ask, or say a task is done, in that person's name.

A PIN is set by the person: on their own phone, or at the counter with a one-time code that only the owner can make. The
person is told about such a code, like about a new phone. A manager can't make one: they could ask in a colleague's name
and then say yes to it themselves.

Wrong PINs are counted before they are checked, so many tries at once are still counted one by one. After RESTS_AFTER the
name rests for a while, after STOPS_AFTER the PIN is gone for good. The stored hash is slow and needs the server's key, so a copy
of the database is not enough to try all PINs.
"""
from __future__ import annotations

import hashlib
import re
import secrets

from .access import Session, User, Users
from .errors import AccessDenied
from .security import same, signatures
from .sight import Sight, person
from .signin import CODE_LASTS, DEVICE_LASTS, SignIn, _new_code, _read_code, hashed, words

TURN = 180  # quiet seconds
LONGEST_TURN = 3600
RESTS_AFTER, REST = 5, 900
STOPS_AFTER = 10
MANY_PLACES, MANY_PEOPLE = 50, 100
NOT_HERE = "this needs your own phone"

_CASE = r"/cases/case_[0-9a-f]+"
OPEN = {
    "GET": re.compile(rf"/me|/app/data|/colleagues|/news|/questions|/look|/look/logo|{_CASE}/(card|people|questions|originals)|/originals/org_[0-9a-f]+"),
    "POST": re.compile(rf"/sign-out|/app/submit|/news/seen|/questions/seen|/questions/que_[0-9a-f]+/(answer|later|not-me|withdraw|again)"
                       rf"|{_CASE}/(questions|originals)|{_CASE}/steps/[a-z][a-z0-9_]*/(finish|new-date|cannot|hand-on)"),
}


class _OwnPart(Sight):
    """Only cases this person has a part in, also where more is open to them elsewhere, and no private ones."""

    def _full(self) -> tuple[str, list]:
        return "1 = 0", []

    def _seen(self) -> tuple[str, list]:
        seen, params = super()._seen()
        return f"({seen} AND NOT EXISTS (SELECT 1 FROM private_cases p WHERE p.case_id = c.case_id))", params


class Turn(Session):
    """Somebody at a shared phone."""

    sight_class = _OwnPart

    def __init__(self, engine, tenant: str, user_id: str, role: str, turn: dict):
        super().__init__(engine, User(tenant, user_id, "viewer" if role == "viewer" else "member"))
        self._turn = turn

    def allow(self, method: str, path: str) -> None:
        if not (method in OPEN and OPEN[method].fullmatch(path)):
            raise AccessDenied(NOT_HERE)

    def me(self) -> dict:
        return {**super().me(), "place": self._turn["name"], "quiet_seconds": TURN}

    def news(self, unseen: bool = False) -> list[dict]:
        rows = super().news(unseen)
        seen = self.sight.levels(r["case_id"] for r in rows)
        return [r for r in rows if r["case_id"] in seen]  # elsewhere a private one shows who answered

    def new_devices(self) -> list[dict]:
        return []

    def lock_news(self) -> list[dict]:
        return []

    def sign_in_code(self, user_id=None) -> dict:
        raise AccessDenied(NOT_HERE)

    def sign_out(self, device_id=None) -> bool:
        return Counter(self._all).done(self._turn["token_hash"])


class Counter:
    """For every client at once, like SignIn: a phone at a counter shows a token before we know whose it is."""

    def __init__(self, engine):
        engine._all_clients_only("signing in")
        self.engine, self.store, self.signin = engine, engine.store, SignIn(engine)

    def _now(self) -> float:
        return self.engine.clock.now()

    # ------------------------------------------------------------------ places, for the owner and managers

    def add(self, tenant: str, name, people, by: str) -> dict:
        name, people = words(name, "the place's name", 60), self._people(tenant, people)
        place_id = "place_" + secrets.token_hex(8)
        with self.store.tx():
            if self.store.one("SELECT COUNT(*) AS n FROM places WHERE tenant = ?", (tenant,))["n"] >= MANY_PLACES:
                raise ValueError(f"at most {MANY_PLACES} places")
            self.store.run("INSERT INTO places (place_id, tenant, name, created_at) VALUES (?, ?, ?, ?)", (place_id, tenant, name, self._now()))
            self._put(tenant, place_id, people)
            self.signin.log(tenant, by, "place_made", "", name)
            return {"id": place_id, **self.code(tenant, place_id)}

    def _people(self, tenant: str, people) -> list[str]:
        if not isinstance(people, list) or not all(isinstance(p, str) for p in people) or len(people) > MANY_PEOPLE:
            raise ValueError(f"people: a list of at most {MANY_PEOPLE} people")
        known = {p["user_id"] for p in Users(self.engine).list(tenant) if p["role"] != "engineer"}
        for p in people:
            if p not in known:
                raise ValueError(f"there is no person '{p}'")
        return list(dict.fromkeys(people))

    def _put(self, tenant: str, place_id: str, people: list[str]) -> None:
        self.store.run("DELETE FROM place_people WHERE place_id = ?", (place_id,))
        for p in people:
            self.store.run("INSERT INTO place_people (tenant, place_id, user_id) VALUES (?, ?, ?)", (tenant, place_id, p))

    def _own(self, tenant: str, place_id) -> dict:
        row = self.store.one("SELECT * FROM places WHERE tenant = ? AND place_id = ?", (tenant, place_id)) if isinstance(place_id, str) else None
        if row is None:
            raise ValueError("there is no such place")
        return row

    def code(self, tenant: str, place_id) -> dict:
        """For the phone at this place. The phone that is there now works until the new one is signed in."""
        self._own(tenant, place_id)
        code, ends = _new_code(), self._now() + CODE_LASTS
        self.store.run("UPDATE places SET code_hash = ?, code_ends = ? WHERE place_id = ?", (_read_code(code), ends, place_id))
        return {"code": code, "expires_at": ends}

    def change_people(self, tenant: str, place_id, people, by: str) -> None:
        people = self._people(tenant, people)
        with self.store.tx():
            place = self._own(tenant, place_id)
            self._put(tenant, place_id, people)
            self.store.run("DELETE FROM turns WHERE place_id = ? AND user_id NOT IN (SELECT user_id FROM place_people WHERE place_id = ?)", (place_id, place_id))
            self.signin.log(tenant, by, "place_people", "", place["name"])

    def remove(self, tenant: str, place_id, by: str) -> None:
        with self.store.tx():
            place = self._own(tenant, place_id)
            for table in ("turns", "place_people", "places"):
                self.store.run(f"DELETE FROM {table} WHERE place_id = ?", (place_id,))
            self.signin.log(tenant, by, "place_removed", "", place["name"])

    def list(self, tenant: str) -> list[dict]:
        rows = self.store.all("SELECT place_id AS id, name, device, seen_at, expires_at FROM places WHERE tenant = ? ORDER BY name, place_id", (tenant,))
        return [{"id": r["id"], "name": r["name"], "device": r["device"], "seen_at": r["seen_at"], "signed_in": (r["expires_at"] or 0) > self._now(),
                 "people": [person(p["user_id"]) for p in self._names(tenant, r["id"])]} for r in rows]

    def _names(self, tenant: str, place_id: str) -> list[dict]:
        return self.store.all("SELECT u.user_id, u.role, p.pin_hash, p.stopped, p.rests_until FROM place_people n "
                              "JOIN users u ON u.tenant = n.tenant AND u.user_id = n.user_id LEFT JOIN pins p ON p.tenant = n.tenant AND p.user_id = n.user_id "
                              "WHERE n.tenant = ? AND n.place_id = ? AND u.role <> 'engineer' ORDER BY u.user_id", (tenant, place_id))

    # ------------------------------------------------------------------ PINs

    def set_pin(self, tenant: str, user_id: str, pin) -> None:
        """The caller has made sure that it is this person."""
        salt, now = secrets.token_hex(16), self._now()
        made = _slow(signatures("pin", tenant, user_id, _good(pin))[0], salt)
        with self.store.tx():
            self._forget_pin(tenant, user_id)
            self.store.run("INSERT INTO pins (tenant, user_id, pin_hash, salt, set_at) VALUES (?, ?, ?, ?, ?)", (tenant, user_id, made, salt, now))
            self.signin.log(tenant, user_id, "pin_set", user_id)

    def _forget_pin(self, tenant: str, user_id: str) -> None:
        for table in ("turns", "pin_codes", "pins"):
            self.store.run(f"DELETE FROM {table} WHERE tenant = ? AND user_id = ?", (tenant, user_id))

    def pin_code(self, tenant: str, user_id: str, by: str) -> dict:
        """With it the person sets a PIN at a counter. The PIN they have now works until then."""
        code, ends = _new_code(), self._now() + CODE_LASTS
        with self.store.tx():
            self.store.run("DELETE FROM pin_codes WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            self.store.run("INSERT INTO pin_codes (code_hash, tenant, user_id, expires_at) VALUES (?, ?, ?, ?)", (_read_code(code), tenant, user_id, ends))
            self.signin.log(tenant, by, "pin_code", user_id)
            if by != user_id:
                self.signin.tell(tenant, user_id, f"{self.signin.name(tenant, by) or by} made a code to set your PIN for the shared phones. "
                                                  "If you didn't ask for it, tell them.")
        return {"code": code, "expires_at": ends}

    def _check(self, tenant: str, user_id: str, pin) -> None:
        now = self._now()
        with self.store.tx():
            counted = self.store.run("UPDATE pins SET wrong = wrong + 1 WHERE tenant = ? AND user_id = ? AND stopped = 0 AND rests_until <= ?", (tenant, user_id, now))
            row = self.store.one("SELECT * FROM pins WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            if counted and row["wrong"] >= STOPS_AFTER:
                self.store.run("UPDATE pins SET stopped = 1 WHERE tenant = ? AND user_id = ?", (tenant, user_id))
            elif counted and row["wrong"] % RESTS_AFTER == 0:
                self.store.run("UPDATE pins SET rests_until = ? WHERE tenant = ? AND user_id = ?", (now + REST, tenant, user_id))
        if row is None:
            raise AccessDenied("you have no PIN yet; set one on your own phone, or ask the owner for a code")
        if not counted:
            raise AccessDenied("this PIN doesn't work any more; ask the owner for a code" if row["stopped"] else "too many wrong PINs; wait a quarter of an hour")
        given = pin if isinstance(pin, str) and len(pin) <= 20 else ""
        if not any([same(_slow(s, row["salt"]), row["pin_hash"]) for s in signatures("pin", tenant, user_id, given)]):
            raise AccessDenied("that is not the PIN")
        self.store.run("UPDATE pins SET wrong = 0, stopped = 0, rests_until = 0 WHERE tenant = ? AND user_id = ? AND salt = ?", (tenant, user_id, row["salt"]))

    # ------------------------------------------------------------------ the phone at the counter

    def knows(self, code=None, token=None) -> bool:
        """Does this phone, or this code for one, belong here?"""
        return (isinstance(code, str) and self.store.one("SELECT 1 AS x FROM places WHERE code_hash = ?", (_read_code(code),)) is not None) \
            or (isinstance(token, str) and self.store.one("SELECT 1 AS x FROM places WHERE token_hash = ?", (hashed(token),)) is not None)

    def open(self, code, device=None) -> dict:
        device, token, now = words(device, "the device's name", 60, needed=False) or "a phone", "dfp_" + secrets.token_urlsafe(32), self._now()
        with self.store.tx():
            place = self.store.one("SELECT * FROM places WHERE code_hash = ? AND code_ends > ?", (_read_code(code), now))
            if place is None or self.store.run("UPDATE places SET code_hash = NULL, token_hash = ?, device = ?, seen_at = ?, expires_at = ? WHERE code_hash = ?",
                                               (hashed(token), device, now, now + DEVICE_LASTS, place["code_hash"])) != 1:
                raise AccessDenied("this code doesn't work any more; ask for a new one")
            self.store.run("DELETE FROM turns WHERE place_id = ?", (place["place_id"],))
            self.signin.log(place["tenant"], "", "place_opened", "", f"{place['name']}: {device}")
        return {"token": token}

    def _place(self, token) -> dict:
        now = self._now()
        row = self.store.one("SELECT * FROM places WHERE token_hash = ? AND expires_at > ?", (hashed(token), now)) if isinstance(token, str) else None
        if row is None:
            raise AccessDenied("this phone is not signed in any more; ask for a new code")
        self.store.run("UPDATE places SET seen_at = ?, expires_at = ? WHERE place_id = ? AND seen_at < ?", (now, now + DEVICE_LASTS, row["place_id"], now - 3600))
        return row

    def look(self, token) -> dict:
        """The names to choose from. `pin`: set, missing (or used up: only a code helps), or resting."""
        place, now = self._place(token), self._now()
        def pin(r):
            return "missing" if r["pin_hash"] is None or r["stopped"] else "resting" if r["rests_until"] > now else "set"
        return {"place": place["name"], "company": place["tenant"], "quiet_seconds": TURN,
                "people": [{**person(r["user_id"]), **self.signin.profile(place["tenant"], r["user_id"]), "pin": pin(r)} for r in self._names(place["tenant"], place["place_id"])]}

    def _listed(self, place: dict, user_id) -> None:
        if not isinstance(user_id, str) or user_id not in {r["user_id"] for r in self._names(place["tenant"], place["place_id"])}:
            raise AccessDenied("this name is not on this phone")

    def enter(self, token, user_id, pin) -> dict:
        place = self._place(token)
        self._listed(place, user_id)
        self._check(place["tenant"], user_id, pin)
        return self._begin(place, user_id)

    def choose_pin(self, token, user_id, code, pin) -> dict:
        """Set a PIN here with the owner's code, and start this person's turn."""
        place = self._place(token)
        self._listed(place, user_id)
        _good(pin)  # before the code is used up
        if self.store.run("DELETE FROM pin_codes WHERE code_hash = ? AND tenant = ? AND user_id = ? AND expires_at > ?",
                          (_read_code(code), place["tenant"], user_id, self._now())) != 1:
            raise AccessDenied("this code doesn't work any more; ask for a new one")
        self.set_pin(place["tenant"], user_id, pin)
        return self._begin(place, user_id)

    def _begin(self, place: dict, user_id: str) -> dict:
        token, now = "dft_" + secrets.token_urlsafe(32), self._now()
        with self.store.tx():
            self.store.run("DELETE FROM turns WHERE place_id = ? OR seen_at < ?", (place["place_id"], now - TURN))
            self.store.run("INSERT INTO turns (token_hash, tenant, place_id, user_id, began_at, seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                           (hashed(token), place["tenant"], place["place_id"], user_id, now, now))
        return {"token": token, "quiet_seconds": TURN}

    def turn(self, token) -> Turn | None:
        """Whose turn it is. Every request counts as a touch."""
        if not isinstance(token, str) or not token.startswith("dft_"):
            return None
        now = self._now()
        t = self.store.one("SELECT t.token_hash, t.tenant, t.user_id, t.seen_at, p.name, u.role FROM turns t JOIN places p ON p.place_id = t.place_id "
                           "JOIN users u ON u.tenant = t.tenant AND u.user_id = t.user_id "
                           "WHERE t.token_hash = ? AND t.seen_at > ? AND t.began_at > ? AND u.role <> 'engineer'", (hashed(token), now - TURN, now - LONGEST_TURN))
        if t is None:
            return None
        if now - t["seen_at"] > 10:
            self.store.run("UPDATE turns SET seen_at = ? WHERE token_hash = ?", (now, t["token_hash"]))
        return Turn(self.engine, t["tenant"], t["user_id"], t["role"], t)

    def done(self, token_hash: str) -> bool:
        return self.store.run("DELETE FROM turns WHERE token_hash = ?", (token_hash,)) > 0


def _good(pin) -> str:
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{6}", pin):
        raise ValueError("a PIN has six digits")
    if len(set(pin)) < 3 or pin[:3] == pin[3:] or pin in "0123456789" * 2 or pin in "9876543210" * 2:
        raise ValueError("this PIN is too easy to guess; choose another one")
    return pin


def _slow(signature: str, salt: str) -> str:
    return hashlib.scrypt(signature.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1).hex()


# ---------------------------------------------------------------------- routes

def door_route(engine, path: str, body: dict) -> dict | None:
    """What the phone at the counter asks for. Its token, or the code, is the check."""
    if path not in ("/place/open", "/place/look", "/place/enter", "/place/pin"):
        return None
    here, token = Counter(engine), body.get("token")
    if path == "/place/open":
        return here.open(body.get("code"), body.get("device"))
    if path == "/place/look":
        return here.look(token)
    if path == "/place/enter":
        return here.enter(token, body.get("user_id"), body.get("pin"))
    return here.choose_pin(token, body.get("user_id"), body.get("code"), body.get("pin"))


def person_route(s: Session, method: str, path: str, body: dict, code_page) -> tuple | None:
    """What somebody on their own phone asks for about places and PINs."""
    here, me = Counter(s._all), s.user
    if method == "POST" and path == "/pin":
        if s._device and s._device["shared"]:
            raise AccessDenied(NOT_HERE)
        if me.role == "engineer":
            raise AccessDenied("the shared phones are for the company's own people")
        here.set_pin(me.tenant, me.user_id, body.get("pin"))
        return 200, {"ok": True}
    m = re.fullmatch(r"/people/([a-z][a-z0-9_.-]*)/pin-code", path)
    if m and method == "POST":
        s._not_an_engineer(m[1])  # and only for the owner
        return 201, here.pin_code(me.tenant, m[1], me.user_id)
    m = re.fullmatch(r"/places(?:/(place_[0-9a-f]+)/(code|people|remove))?", path)
    if not m:
        return None
    s._need("welcome")
    if m[1] is None:
        return (200, {"places": here.list(me.tenant)}) if method == "GET" else (201, code_page(here.add(me.tenant, body.get("name"), body.get("people"), me.user_id), body.get("page"), "place="))
    if method != "POST":
        return None
    if m[2] == "code":
        return 201, code_page(here.code(me.tenant, m[1]), body.get("page"), "place=")
    if m[2] == "people":
        here.change_people(me.tenant, m[1], body.get("people"), me.user_id)
    else:
        here.remove(me.tenant, m[1], me.user_id)
    return 200, {"ok": True}
