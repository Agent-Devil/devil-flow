"""The personal side: a person's own list, and posts for friends. It is not the company's.

A personal account is its own thing, with a key of its own on the phone. It stays when someone leaves the job.

* The company can't see it. No table here names a company or a company's login, none of the company's tables names a
  personal account, and the database role that works for a company has no right to these tables (store.py). Nothing
  here takes a company's key, except to ask whether there is a personal side and to start an account; that is
  checked and not written down. For the limit of a day only a number is kept until the next one (`_count`).
* What this does not promise: whoever runs the server could look. Names and words are stored encrypted, which protects
  a copy of the database without the key, and both keys come from the same phone.
* Friends are made face to face: one shows a code, the other types it in, and the first says yes to the name.
  A friend sees what was posted since then. Close friends are a list only its owner sees; nobody is told about it.
* What is posted for a day is erased when the day is over. Leaving erases everything.
* Someone who loses the phone gets back in with another device or with the recovery code shown at the start. With
  neither the account is lost: an exception would be the way in for a thief.

It is on in the made-up company only. For real people a lawyer has to answer first (age, reporting a post, who is
responsible), and then the setting DEVIL_FLOW_PERSONAL=on turns it on.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import os
import re
import secrets

from .access import Users
from .errors import AccessDenied, PermanentError
from .looks import check, still_fits
from .rooms import text
from .security import seal, sign, unseal
from .signin import ALPHABET, _new_code, _read_code, hashed, words
from .store import dumps, loads

VARIABLE = "DEVIL_FLOW_PERSONAL"
KEY = "dfp_"
DAY = 86400
CODE_LASTS = 600
DEVICE_LASTS = 180 * DAY
ITEMS, FRIENDS, POSTS, FAST = 500, 500, 2000, 30  # the last: posts in a minute
NEW_A_DAY = 50  # accounts started from one company, or two for each of its people if that is more
SHOWN = 100
_TABLES = ("personal_devices", "personal_codes", "personal_list", "personal_posts", "personal_friends", "personal_looks", "personal_people")
TABS, MIDDLE = ("talk", "status", "share", "friends"), "mine"  # the buttons of this side, for its look


class SignedOut(AccessDenied):
    """This phone was signed out, or the account erased, while the request was on its way."""


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(10)}"


def _seal(kind: str, id_: str, value: str) -> str:
    return seal(f"devil-flow:personal:{kind}:{id_}", value.encode())


def _open(kind: str, id_: str, sealed: str) -> str:
    data = unseal(f"devil-flow:personal:{kind}:{id_}", sealed)
    if data is None:
        raise PermanentError("this doesn't open: the master key is wrong or the stored value was changed")
    return data.decode()


def _yes_or_no(value, what: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{what} must be true or false")
    return value


class Personal:
    """The accounts of one server. `engine` is the one for all clients: an account belongs to none of them."""

    def __init__(self, engine):
        self.engine, self.store = engine, engine.store

    def _now(self) -> float:
        return self.engine.clock.now()

    def _hold(self, *pids: str) -> set[str]:
        """Inside a transaction: whatever else changes these accounts waits until it is over. Answers who still exists.
        Always in the same order, so that two friends who act on each other at once don't wait for each other."""
        lock = self.store.lock_row_sql("SELECT person_id FROM personal_people WHERE person_id = ?")
        return {pid for pid in sorted(set(pids)) if self.store.one(lock, (pid,))}

    def _count(self, company: str, people: int) -> None:
        """Inside a transaction. One company's people can't use up the places of another's. What is kept is a number
        for today under a name that says nothing without the server's key, and no account. Gone the day after."""
        day = int(self._now() // DAY)
        row = sign("personal-start", company, str(day))
        self.store.run("INSERT INTO personal_starts (company_day, day, n) VALUES (?, ?, 1) ON CONFLICT (company_day) DO UPDATE SET n = personal_starts.n + 1", (row, day))
        if self.store.one("SELECT n FROM personal_starts WHERE company_day = ?", (row,))["n"] > max(NEW_A_DAY, 2 * people):
            raise ValueError("too many new accounts today; try again tomorrow")

    def start(self, name, adult, company: str, people: int = 0) -> dict:
        """`company` is where the person signed in, `people` how many work there: only for the limit of a day."""
        name = words(name, "your name", 60)
        if adult is not True:
            raise ValueError("the personal side is for people of 18 and over")
        pid, now = _id("per"), self._now()
        with self.store.tx():
            self._count(company, people)
            self.store.run("INSERT INTO personal_people (person_id, name, recovery_hash, made_at) VALUES (?, ?, '', ?)", (pid, _seal("name", pid, name), now))
            return {"key": self._device(pid), "recovery": self._recovery(pid)}

    def _device(self, pid: str) -> str:
        key, now = KEY + secrets.token_urlsafe(32), self._now()
        self.store.run("INSERT INTO personal_devices (key_hash, person_id, seen_at, expires_at) VALUES (?, ?, ?, ?)", (hashed(key), pid, now, now + DEVICE_LASTS))
        return key

    def _recovery(self, pid: str) -> str:
        code = "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(6))
        self.store.run("UPDATE personal_people SET recovery_hash = ? WHERE person_id = ?", (_read_code(code), pid))
        return code

    def _code(self, code, what: str) -> dict | None:
        return self.store.one("SELECT * FROM personal_codes WHERE code_hash = ? AND what = ? AND expires_at > ?", (_read_code(code), what, self._now()))

    def _recovers(self, code) -> dict | None:
        code = _read_code(code)
        return self.store.one("SELECT person_id FROM personal_people WHERE recovery_hash = ?", (code,)) if code else None

    def knows(self, code=None, key=None) -> bool:
        return bool(self._code(code, "enter") or self._recovers(code)) if code is not None else self.login(key) is not None

    def enter(self, code) -> dict:
        """With a code from another device, or with the recovery code. That one signs every other device out and is
        replaced, because whoever needs it has lost a phone."""
        with self.store.tx():
            made = self._code(code, "enter")
            mine = made or self._recovers(code)
            if mine is None or not self._hold(mine["person_id"]):
                raise AccessDenied("this code doesn't work")
            if made:
                if self.store.run("DELETE FROM personal_codes WHERE code_hash = ?", (made["code_hash"],)) == 1:
                    return {"key": self._device(made["person_id"]), "recovery": None}
            else:
                # used up first, so that two who type it at the same moment don't both get in
                if self.store.run("UPDATE personal_people SET recovery_hash = '' WHERE person_id = ? AND recovery_hash = ?", (mine["person_id"], _read_code(code))) == 1:
                    for table in ("personal_devices", "personal_codes"):
                        self.store.run(f"DELETE FROM {table} WHERE person_id = ?", (mine["person_id"],))
                    return {"key": self._device(mine["person_id"]), "recovery": self._recovery(mine["person_id"])}
        raise AccessDenied("this code doesn't work")

    def login(self, key) -> "Me | None":
        if not isinstance(key, str) or not key.startswith(KEY):
            return None
        d, now = self.store.one("SELECT * FROM personal_devices WHERE key_hash = ?", (hashed(key),)), self._now()
        if d is None or d["expires_at"] <= now:
            return None
        if now - d["seen_at"] >= DAY:
            self.store.run("UPDATE personal_devices SET seen_at = ?, expires_at = ? WHERE key_hash = ?", (now, now + DEVICE_LASTS, d["key_hash"]))
        return Me(self, d["person_id"], d["key_hash"])


class Me:
    """Everything one person can do on their personal side, and all of it only for themselves."""

    def __init__(self, all_: Personal, pid: str, key_hash: str):
        self.all, self.store, self.pid, self._key = all_, all_.store, pid, key_hash

    def _now(self) -> float:
        return self.all._now()

    @contextlib.contextmanager
    def _change(self, *others: str):
        """Every change goes through here. The key was looked at when the request came in; since then the account may
        have been erased or this phone signed out by the recovery code, so it is looked at again with the account held.
        Gives who of the others still exists."""
        with self.store.tx():
            there = self.all._hold(self.pid, *others)
            if self.pid not in there or self.store.one("SELECT 1 AS x FROM personal_devices WHERE key_hash = ? AND person_id = ?", (self._key, self.pid)) is None:
                raise SignedOut("sign in on the personal side first")
            yield there

    def _name(self, pid: str) -> str | None:
        """None for someone who has left, which can happen between two looks at the database."""
        row = self.store.one("SELECT name FROM personal_people WHERE person_id = ?", (pid,))
        return _open("name", pid, row["name"]) if row else None

    def _room(self, table: str, most: int) -> None:
        if self.store.one(f"SELECT COUNT(*) AS n FROM {table} WHERE person_id = ?", (self.pid,))["n"] >= most:
            raise ValueError(f"there can be {most} at most; remove something first")

    # ------------------------------------------------------------------ the account

    def me(self) -> dict:
        name = self._name(self.pid)
        if name is None:
            raise SignedOut("sign in on the personal side first")
        return {"id": self.pid, "name": name}

    def code(self, what: str) -> dict:
        """'enter' signs one more device in, 'friend' lets one person ask to be a friend. The one before stops working."""
        code, ends = _new_code(), self._now() + CODE_LASTS
        with self._change():
            self.store.run("DELETE FROM personal_codes WHERE person_id = ? AND what = ?", (self.pid, what))
            self.store.run("INSERT INTO personal_codes (code_hash, person_id, what, expires_at) VALUES (?, ?, ?, ?)", (_read_code(code), self.pid, what, ends))
        return {"code": code, "expires_at": ends}

    def sign_out(self) -> None:
        with self._change():
            self.store.run("DELETE FROM personal_devices WHERE key_hash = ?", (self._key,))

    def leave(self) -> None:
        """The account and everything in it, erased."""
        with self._change():
            self.store.run("DELETE FROM personal_friends WHERE friend_id = ?", (self.pid,))
            for table in _TABLES:
                self.store.run(f"DELETE FROM {table} WHERE person_id = ?", (self.pid,))

    def look(self) -> dict:
        row = self.store.one("SELECT look FROM personal_looks WHERE person_id = ?", (self.pid,))
        return {"look": still_fits(loads(row["look"]), TABS, MIDDLE) if row else {}}

    def save_look(self, look) -> dict:
        """How this side looks to its owner, the whole of it. {} goes back to the usual. Friends don't see it."""
        look = check(look, TABS, MIDDLE)
        with self._change():
            if look:
                self.store.run("INSERT INTO personal_looks (person_id, look) VALUES (?, ?) ON CONFLICT (person_id) DO UPDATE SET look = excluded.look", (self.pid, dumps(look)))
            else:
                self.store.run("DELETE FROM personal_looks WHERE person_id = ?", (self.pid,))
        return {"look": look}

    # ------------------------------------------------------------------ the list

    def items(self) -> list[dict]:
        rows = self.store.all("SELECT * FROM personal_list WHERE person_id = ? ORDER BY done, COALESCE(day, '9999'), made_at, item_id", (self.pid,))
        return [{"id": r["item_id"], "words": _open("list", r["item_id"], r["words"]), "day": r["day"], "done": bool(r["done"])} for r in rows]

    def add_item(self, what, day=None) -> dict:
        what, iid = text(what, 500), _id("item")
        if day is not None:
            try:
                if not isinstance(day, str) or dt.date.fromisoformat(day).isoformat() != day:
                    raise ValueError
            except ValueError:
                raise ValueError("the day must be written like 2026-12-30") from None
        self.all.engine.storage.need(len(what.encode()))
        with self._change():
            self._room("personal_list", ITEMS)
            self.store.run("INSERT INTO personal_list (item_id, person_id, words, day, done, made_at) VALUES (?, ?, ?, ?, 0, ?)",
                           (iid, self.pid, _seal("list", iid, what), day, self._now()))
        return {"id": iid}

    def item_done(self, item_id: str, done) -> None:
        done = int(_yes_or_no(done, "done"))
        with self._change():
            if self.store.run("UPDATE personal_list SET done = ? WHERE item_id = ? AND person_id = ?", (done, item_id, self.pid)) != 1:
                raise KeyError("this is not there")

    def remove_item(self, item_id: str) -> None:
        with self._change():
            self.store.run("DELETE FROM personal_list WHERE item_id = ? AND person_id = ?", (item_id, self.pid))

    # ------------------------------------------------------------------ friends

    def friends(self) -> dict:
        rows = self.store.all("SELECT friend_id, state, close_since FROM personal_friends WHERE person_id = ?", (self.pid,))
        people = sorted(((n, r) for r in rows if (n := self._name(r["friend_id"])) is not None), key=lambda x: (x[0].casefold(), x[1]["friend_id"]))
        return {"friends": [{"id": r["friend_id"], "name": n, "close": r["close_since"] is not None} for n, r in people if r["state"] == "yes"],
                "asking": [{"id": r["friend_id"], "name": n} for n, r in people if r["state"] == "asking"]}

    def ask(self, code) -> dict:
        """Type in a friend's code. They then see this person's name and say yes or no."""
        made = self.all._code(code, "friend")
        to = made["person_id"] if made else self.pid
        with self._change(to) as there:
            if made is None or to not in there:
                raise AccessDenied("this code doesn't work any more; ask for a new one")
            if to == self.pid:
                raise ValueError("this is your own code")
            if self.store.one("SELECT 1 AS x FROM personal_friends WHERE person_id = ? AND friend_id = ? AND state = 'yes'", (self.pid, to)):
                raise ValueError("you are friends already")
            if self.store.run("DELETE FROM personal_codes WHERE code_hash = ?", (made["code_hash"],)) != 1:
                raise AccessDenied("this code doesn't work any more; ask for a new one")
            for who in (self.pid, to):
                if self.store.one("SELECT COUNT(*) AS n FROM personal_friends WHERE person_id = ?", (who,))["n"] >= FRIENDS:
                    raise ValueError(f"there can be {FRIENDS} friends at most")
            self.store.run("INSERT INTO personal_friends (person_id, friend_id, state, since) VALUES (?, ?, 'asking', ?) ON CONFLICT DO NOTHING", (to, self.pid, self._now()))
            return {"name": self._name(to)}

    def answer(self, friend_id: str, yes: bool) -> None:
        with self._change(friend_id):
            if not yes:
                self.store.run("DELETE FROM personal_friends WHERE person_id = ? AND friend_id = ? AND state = 'asking'", (self.pid, friend_id))
                return
            now = self._now()
            if self.store.run("UPDATE personal_friends SET state = 'yes', since = ? WHERE person_id = ? AND friend_id = ? AND state = 'asking'", (now, self.pid, friend_id)) != 1:
                raise KeyError("nobody like this is asking")
            self.store.run("INSERT INTO personal_friends (person_id, friend_id, state, since) VALUES (?, ?, 'yes', ?) "
                           "ON CONFLICT (person_id, friend_id) DO UPDATE SET state = 'yes', since = excluded.since", (friend_id, self.pid, now))

    def close(self, friend_id: str, close: bool) -> None:
        """They see what is posted to close friends from now on. They are not told."""
        value, only = (self._now(), " AND close_since IS NULL") if close else (None, "")
        with self._change(friend_id):
            if self.store.one("SELECT 1 AS x FROM personal_friends WHERE person_id = ? AND friend_id = ? AND state = 'yes'", (self.pid, friend_id)) is None:
                raise KeyError("this is not a friend of yours")
            self.store.run(f"UPDATE personal_friends SET close_since = ? WHERE person_id = ? AND friend_id = ?{only}", (value, self.pid, friend_id))

    def unfriend(self, friend_id: str) -> None:
        """For both, at once."""
        with self._change(friend_id):
            for a, b in ((self.pid, friend_id), (friend_id, self.pid)):
                self.store.run("DELETE FROM personal_friends WHERE person_id = ? AND friend_id = ?", (a, b))

    # ------------------------------------------------------------------ posts

    def posts(self) -> list[dict]:
        """My own and those my friends let me see, the newest first. Whether a friend's post was for close friends only
        is not said, because that would tell someone they are on that list."""
        now = self._now()
        rows = self.store.all(
            "SELECT p.* FROM personal_posts p LEFT JOIN personal_friends f ON f.person_id = p.person_id AND f.friend_id = ? AND f.state = 'yes' "
            "WHERE (p.person_id = ? OR (p.to_whom = 'all' AND p.at >= f.since) OR (p.to_whom = 'close' AND p.at >= f.close_since)) "
            "AND (p.until IS NULL OR p.until > ?) ORDER BY p.at DESC, p.post_id LIMIT ?", (self.pid, self.pid, now, SHOWN))
        names = {pid: self._name(pid) for pid in {r["person_id"] for r in rows}}
        return [{"id": r["post_id"], "by": {"id": r["person_id"], "name": names[r["person_id"]]}, "mine": r["person_id"] == self.pid,
                 "words": _open("post", r["post_id"], r["words"]), "at": r["at"], "until": r["until"],
                 **({"to": r["to_whom"]} if r["person_id"] == self.pid else {})} for r in rows if names[r["person_id"]] is not None]

    def post(self, what, to, for_a_day, send_id) -> dict:
        what, now, post_id = text(what), self._now(), _id("post")
        if to not in ("all", "close"):
            raise ValueError("to must be 'all' or 'close'")
        if not isinstance(send_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", send_id):
            raise ValueError("send_id must be 8 to 64 letters or digits")
        until = now + DAY if _yes_or_no(for_a_day, "for_a_day") else None
        self.all.engine.storage.need(len(what.encode()))
        with self._change():
            sent = self.store.one("SELECT post_id FROM personal_posts WHERE person_id = ? AND send_id = ?", (self.pid, send_id))
            if sent:  # the phone didn't hear the first answer and sends it again
                return {"id": sent["post_id"]}
            self._room("personal_posts", POSTS)
            if self.store.one("SELECT COUNT(*) AS n FROM personal_posts WHERE person_id = ? AND at > ?", (self.pid, now - 60))["n"] >= FAST:
                raise ValueError("that is a lot at once; wait a minute")
            self.store.run("INSERT INTO personal_posts (post_id, person_id, send_id, words, to_whom, until, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (post_id, self.pid, send_id, _seal("post", post_id, what), to, until, now))
        return {"id": post_id}

    def remove_post(self, post_id: str) -> None:
        with self._change():
            self.store.run("DELETE FROM personal_posts WHERE post_id = ? AND person_id = ?", (post_id, self.pid))


def forget_old(store, now: float) -> None:
    """What was posted for a day, codes nobody used, and how many accounts were started before today. Part of the clock (Engine.tick)."""
    store.run("DELETE FROM personal_posts WHERE until <= ?", (now,))
    store.run("DELETE FROM personal_codes WHERE expires_at <= ?", (now,))
    store.run("DELETE FROM personal_starts WHERE day < ?", (int(now // DAY),))


def seal_again(store) -> int:
    """After a change of the master key (security.py)."""
    n = 0
    for table, kind, column, field in (("personal_people", "name", "person_id", "name"), ("personal_list", "list", "item_id", "words"), ("personal_posts", "post", "post_id", "words")):
        for r in store.all(f"SELECT {column} AS id, {field} AS value FROM {table}"):
            store.run(f"UPDATE {table} SET {field} = ? WHERE {column} = ?", (_seal(kind, r["id"], _open(kind, r["id"], r["value"])), r["id"]))
            n += 1
    return n


# ------------------------------------------------------------------ the routes

def _is_on() -> bool:
    return os.environ.get(VARIABLE, "").strip().lower() == "on"


def handle(engine, demo, method: str, path: str, key: str, body, code_page) -> tuple[int, dict]:
    """Everything under /personal. `engine` holds the real accounts, if they are turned on, and `demo` the made-up company."""
    if not isinstance(body, dict):
        raise ValueError("the body must be a JSON object")
    route = (method, path)
    real = [engine] if _is_on() else []
    places = [Personal(e) for e in [*([demo.running] if demo and demo.running else []), *real]]
    if route in (("GET", "/personal"), ("POST", "/personal/start")):
        session = Users(engine).login(key)
        made_up = session is None and demo is not None
        session = session or (demo.login(key) if demo else None)
        if session is None:
            return 401, {"error": "sign in first"}
        there = (made_up or bool(real)) and session.user.role != "engineer"
        if method == "GET":
            return 200, {"open": there, "made_up": made_up}
        if not there:
            raise AccessDenied("the personal side is not open yet")
        return 201, Personal(session._all).start(body.get("name"), body.get("adult"), session.user.tenant, len(Users(session._all).list(session.user.tenant)))
    if route == ("POST", "/personal/enter"):
        place = next((p for p in places if p.knows(code=body.get("code"))), None)
        if place is None:
            raise AccessDenied("this code doesn't work")
        return 200, place.enter(body.get("code"))
    me = next(filter(None, (p.login(key) for p in places)), None)
    if me is None:
        return 401, {"error": "sign in on the personal side first"}
    try:
        return _mine(me, route, body, code_page) or (404, {"error": "not found"})
    except SignedOut as e:
        return 401, {"error": str(e)}


def _mine(me: Me, route: tuple, body: dict, code_page) -> tuple[int, dict] | None:
    asks = {("GET", "/personal/me"): me.me, ("GET", "/personal/list"): lambda: {"items": me.items()}, ("GET", "/personal/posts"): lambda: {"posts": me.posts()},
            ("GET", "/personal/friends"): me.friends, ("GET", "/personal/look"): me.look, ("POST", "/personal/look"): lambda: me.save_look(body.get("look")),
            ("POST", "/personal/friends/add"): lambda: me.ask(body.get("code"))}
    if route in asks:
        return 200, asks[route]()
    makes = {("POST", "/personal/list"): lambda: me.add_item(body.get("words"), body.get("day")),
             ("POST", "/personal/posts"): lambda: me.post(body.get("words"), body.get("to"), body.get("for_a_day", False), body.get("send_id")),
             ("POST", "/personal/devices/code"): lambda: code_page(me.code("enter"), body.get("page"), "personal-"),
             ("POST", "/personal/friends/code"): lambda: code_page(me.code("friend"), body.get("page"), "friend-")}
    if route in makes:
        return 201, makes[route]()
    m = re.fullmatch(r"/personal/(list|posts|friends)/((?:item|post|per)_[0-9a-f]+)/([a-z-]+)", route[1])
    does = {("POST", "/personal/sign-out"): me.sign_out, ("POST", "/personal/leave"): me.leave}.get(route)
    if m and route[0] == "POST":
        what, id_, act = m.groups()
        does = {("list", "done"): lambda: me.item_done(id_, body.get("done")), ("list", "remove"): lambda: me.remove_item(id_), ("posts", "remove"): lambda: me.remove_post(id_),
                ("friends", "yes"): lambda: me.answer(id_, True), ("friends", "no"): lambda: me.answer(id_, False), ("friends", "close"): lambda: me.close(id_, True),
                ("friends", "not-close"): lambda: me.close(id_, False), ("friends", "remove"): lambda: me.unfriend(id_)}.get((what, act))
    if does is None:
        return None
    does()
    return 200, {"ok": True}
