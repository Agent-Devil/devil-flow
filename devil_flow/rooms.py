"""Servers, rooms and roles, and what people write to each other in the rooms.

A company has servers, a server has rooms and roles, and a role says who reads and who writes in which room. These
roles are only about rooms: none of them gives a right to say yes, to see a request or to change anything else. The
owner sets them up. Every server has the role "Everyone", which is everybody at the company.

* A person reads a room only through a role. That holds for the owner too, who can put themselves into one, and then
  stands in the room's list like anybody else. Devil.ai's own engineer reads no rooms.
* Whoever comes into a room later reads from then on, not what was written before. In a room for "Everyone", new staff
  read it from the start.
* Words are not in the record (the journal), which can't forget, and nothing of them leaves the app. So a message can
  really be erased: by whoever wrote it, or by the owner in a room they are in. What stays is that one was there.
* A message may point to a request. It shows each reader only what they may see of that request anyway.
* No message counts as a yes.

Every change in a room, also an edit or an erased message, takes the room's next number (`v`). So a phone that says
which number it holds gets exactly what is new since.
"""
from __future__ import annotations

import re
import unicodedata

from .errors import AccessDenied
from .sight import person
from .signin import words as name_of

LONGEST = 2000
PAGE = 50
SERVERS, ROLES, ROOMS = 10, 50, 100  # the last two for one server
FAST = 30  # messages from one person in a minute
EVERYONE = "Everyone"
_TURNS = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")  # these could show a text backwards
_BLANK = set("\u115f\u1160\u2800\u3164\uffa0")  # letters by their kind, but nothing to see


def text(value, most: int = LONGEST) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("write something first")
    value = value.strip()
    if len(value) > most:
        raise ValueError(f"at most {most} characters")
    if any(c in _TURNS or (c not in "\n\t" and unicodedata.category(c) in ("Cc", "Cs")) for c in value):
        raise ValueError("this has characters that can't be shown")
    if all(c in _BLANK or unicodedata.category(c)[0] in "CZM" for c in value):
        raise ValueError("write something first")
    return value


def _whole(value, what: str) -> int:
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError(f"{what} must be a whole number")
    return value


def not_ours(user) -> None:
    if user.role == "engineer":
        raise AccessDenied("this is the company's own; Devil.ai doesn't look into it")


def my_roles(store, tenant: str, user_id: str) -> dict[str, float]:
    """The roles this person has, and since when. Everybody has "Everyone", from the start."""
    out = {r["role_id"]: 0.0 for r in store.all("SELECT role_id FROM chat_roles WHERE tenant = ? AND everyone = 1", (tenant,))}
    out.update({r["role_id"]: r["since"] for r in store.all("SELECT role_id, since FROM chat_role_people WHERE tenant = ? AND user_id = ?", (tenant, user_id))})
    return out


def staff(store, tenant: str) -> dict[str, str]:
    """Everybody at the company, with what they may do in it."""
    return {r["user_id"]: r["role"] for r in store.all("SELECT user_id, role FROM users WHERE tenant = ? AND role <> 'engineer' ORDER BY user_id", (tenant,))}


def people_of(store, tenant: str) -> dict[str, list[str]]:
    """Who is in each role."""
    here = staff(store, tenant)
    out = {r["role_id"]: list(here) if r["everyone"] else [] for r in store.all("SELECT role_id, everyone FROM chat_roles WHERE tenant = ?", (tenant,))}
    for r in store.all("SELECT role_id, user_id FROM chat_role_people WHERE tenant = ? ORDER BY user_id", (tenant,)):
        if r["user_id"] in here and r["role_id"] in out:
            out[r["role_id"]].append(r["user_id"])
    return out


def forget_person(store, tenant: str, user_id: str) -> None:
    """Someone left. What they wrote stays, under their name."""
    for table in ("chat_role_people", "chat_read"):
        store.run(f"DELETE FROM {table} WHERE tenant = ? AND user_id = ?", (tenant, user_id))


class Servers:
    """Setting it up, for the owner. `store` is the one for all clients: the client's own role can't change who reads what."""

    def __init__(self, engine, user):
        if user.role != "owner":
            raise AccessDenied("only the owner can change servers, rooms and roles")
        self.store, self.clock, self.tenant = engine.store, engine.clock, user.tenant

    def _is(self, table: str, column: str, value) -> dict:
        row = isinstance(value, str) and self.store.one(f"SELECT * FROM {table} WHERE tenant = ? AND {column} = ?", (self.tenant, value))
        if not row:
            raise KeyError("this is not there any more")
        return row

    def _server(self, server_id) -> dict:
        return self._is("chat_servers", "server_id", server_id)

    def _role(self, role_id, named: bool = True) -> dict:
        row = self._is("chat_roles", "role_id", role_id)
        if named and row["everyone"]:
            raise ValueError(f"'{EVERYONE}' always is everybody")
        return row

    def _room(self, room_id) -> dict:
        return self._is("chat_rooms", "room_id", room_id)

    def _space(self, table: str, most: int, server_id: str | None = None) -> None:
        where, params = ("tenant = ?", (self.tenant,)) if server_id is None else ("tenant = ? AND server_id = ?", (self.tenant, server_id))
        if self.store.one(f"SELECT COUNT(*) AS n FROM {table} WHERE {where}", params)["n"] >= most:
            raise ValueError(f"there can be {most} at most")

    def show(self) -> list[dict]:
        inside = people_of(self.store, self.tenant)
        servers = self.store.all("SELECT server_id, name FROM chat_servers WHERE tenant = ? ORDER BY made_at, server_id", (self.tenant,))
        roles = self.store.all("SELECT * FROM chat_roles WHERE tenant = ? ORDER BY everyone DESC, made_at, role_id", (self.tenant,))
        rooms = self.store.all("SELECT * FROM chat_rooms WHERE tenant = ? ORDER BY made_at, room_id", (self.tenant,))
        may = self.store.all("SELECT * FROM chat_room_roles WHERE tenant = ? ORDER BY since, role_id", (self.tenant,))
        return [{"id": s["server_id"], "name": s["name"],
                 "roles": [{"id": r["role_id"], "name": r["name"], "everyone": bool(r["everyone"]),
                            "people": [] if r["everyone"] else [person(p) for p in inside[r["role_id"]]]} for r in roles if r["server_id"] == s["server_id"]],
                 "rooms": [{"id": r["room_id"], "name": r["name"],
                            "roles": [{"id": m["role_id"], "may_write": bool(m["may_write"])} for m in may if m["room_id"] == r["room_id"]]}
                           for r in rooms if r["server_id"] == s["server_id"]]} for s in servers]

    def add_server(self, name) -> dict:
        from .engine import new_id
        name, sid, rid, now = name_of(name, "the name", 60), new_id("srv"), new_id("role"), self.clock.now()
        with self.store.tx():
            self._space("chat_servers", SERVERS)
            self.store.run("INSERT INTO chat_servers (tenant, server_id, name, made_at) VALUES (?, ?, ?, ?)", (self.tenant, sid, name, now))
            self.store.run("INSERT INTO chat_roles (tenant, role_id, server_id, name, everyone, made_at) VALUES (?, ?, ?, ?, 1, ?)", (self.tenant, rid, sid, EVERYONE, now))
        return {"id": sid, "everyone": rid}

    def add_role(self, server_id, name) -> dict:
        from .engine import new_id
        name, rid = name_of(name, "the name", 60), new_id("role")
        with self.store.tx():
            self._server(server_id)
            self._space("chat_roles", ROLES, server_id)
            self.store.run("INSERT INTO chat_roles (tenant, role_id, server_id, name, everyone, made_at) VALUES (?, ?, ?, ?, 0, ?)",
                           (self.tenant, rid, server_id, name, self.clock.now()))
        return {"id": rid}

    def add_room(self, server_id, name, roles) -> dict:
        from .engine import new_id
        name, rid = name_of(name, "the name", 60), new_id("room")
        with self.store.tx():
            self._server(server_id)
            self._space("chat_rooms", ROOMS, server_id)
            self.store.run("INSERT INTO chat_rooms (tenant, room_id, server_id, name, made_at) VALUES (?, ?, ?, ?, ?)", (self.tenant, rid, server_id, name, self.clock.now()))
            self.store.run("INSERT INTO chat_counts (tenant, room_id, last) VALUES (?, ?, 0)", (self.tenant, rid))
            self.set_roles(rid, roles)
        return {"id": rid}

    def set_roles(self, room_id, roles) -> None:
        """Which roles read this room, and which of them write. A role that stays keeps what it could read."""
        if not isinstance(roles, list) or not all(isinstance(r, dict) and isinstance(r.get("may_write"), bool) for r in roles):
            raise ValueError("roles must be a list of {id, may_write}")
        with self.store.tx():
            room, now = self._room(room_id), self.clock.now()
            for r in roles:
                if self._role(r.get("id"), named=False)["server_id"] != room["server_id"]:
                    raise ValueError("this role belongs to another server")
            wanted = {r["id"]: int(r["may_write"]) for r in roles}
            for old in self.store.all("SELECT role_id FROM chat_room_roles WHERE tenant = ? AND room_id = ?", (self.tenant, room_id)):
                if old["role_id"] not in wanted:
                    self.store.run("DELETE FROM chat_room_roles WHERE tenant = ? AND room_id = ? AND role_id = ?", (self.tenant, room_id, old["role_id"]))
            for rid, may in wanted.items():
                self.store.run("INSERT INTO chat_room_roles (tenant, room_id, role_id, may_write, since) VALUES (?, ?, ?, ?, ?) "
                               "ON CONFLICT (tenant, room_id, role_id) DO UPDATE SET may_write = excluded.may_write", (self.tenant, room_id, rid, may, now))

    def set_person(self, role_id, user_id, inside) -> None:
        if not isinstance(inside, bool):
            raise ValueError("say whether they are in it")
        with self.store.tx():
            self._role(role_id)
            if not inside:
                self.store.run("DELETE FROM chat_role_people WHERE tenant = ? AND role_id = ? AND user_id = ?", (self.tenant, role_id, str(user_id)))
                return
            if not isinstance(user_id, str) or user_id not in staff(self.store, self.tenant):
                raise ValueError(f"there is no person '{user_id}'")
            self.store.run("INSERT INTO chat_role_people (tenant, role_id, user_id, since) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                           (self.tenant, role_id, user_id, self.clock.now()))

    def rename(self, what: str, id_, name) -> None:
        name = name_of(name, "the name", 60)
        {"server": self._server, "role": self._role, "room": self._room}[what](id_)
        self.store.run(f"UPDATE chat_{what}s SET name = ? WHERE tenant = ? AND {what}_id = ?", (name, self.tenant, id_))

    def remove(self, what: str, id_) -> None:
        """A room goes with everything written in it, a server with all its rooms and roles."""
        with self.store.tx():
            if what == "server":
                self._server(id_)
                for r in self.store.all("SELECT room_id FROM chat_rooms WHERE tenant = ? AND server_id = ?", (self.tenant, id_)):
                    self._drop("room", r["room_id"])
                for r in self.store.all("SELECT role_id FROM chat_roles WHERE tenant = ? AND server_id = ?", (self.tenant, id_)):
                    self._drop("role", r["role_id"])
                self.store.run("DELETE FROM chat_servers WHERE tenant = ? AND server_id = ?", (self.tenant, id_))
            else:
                {"role": self._role, "room": self._room}[what](id_)
                self._drop(what, id_)

    def _drop(self, what: str, id_: str) -> None:
        # chat_counts first: whoever is sending holds its row, so nothing is written after the messages are gone
        tables = {"room": ("chat_counts", "chat_messages", "chat_read", "chat_room_roles", "chat_rooms"),
                  "role": ("chat_room_roles", "chat_role_people", "lessons_given", "chat_roles")}[what]
        for table in tables:
            self.store.run(f"DELETE FROM {table} WHERE tenant = ? AND {what}_id = ?", (self.tenant, id_))


class Rooms:
    """One person's rooms. `engine` is locked to their client and `sight` is theirs."""

    def __init__(self, engine, user, sight):
        not_ours(user)
        self.engine, self.store, self.user, self.sight = engine, engine.store, user, sight

    # ------------------------------------------------------------------ who reads what

    def _mine(self) -> dict[str, dict]:
        """The rooms this person reads: from when on, and whether they write there."""
        roles, out = my_roles(self.store, self.user.tenant, self.user.user_id), {}
        for r in self.store.all("SELECT m.room_id, m.role_id, m.may_write, m.since, r.name, r.server_id FROM chat_room_roles m JOIN chat_rooms r "
                                "ON r.tenant = m.tenant AND r.room_id = m.room_id WHERE m.tenant = ? ORDER BY r.made_at, r.room_id", (self.user.tenant,)):
            if r["role_id"] not in roles:
                continue
            start = max(roles[r["role_id"]], r["since"])
            room = out.setdefault(r["room_id"], {"id": r["room_id"], "name": r["name"], "server_id": r["server_id"], "start": start, "may_write": False})
            room["start"] = min(room["start"], start)
            room["may_write"] |= bool(r["may_write"]) and self.user.role != "viewer"
        return out

    def readable(self) -> dict[str, dict]:
        """For find.py: {id: {id, name, start}}. Nothing from before `start` may be shown."""
        return self._mine()

    def _room(self, room_id: str) -> dict:
        room = self._mine().get(room_id)
        if room is None:
            raise KeyError("there is no such room")  # the same words whether it exists or not
        return room

    def list(self) -> list[dict]:
        mine = self._mine()
        read = {r["room_id"]: r["n"] for r in self.store.all("SELECT room_id, n FROM chat_read WHERE tenant = ? AND user_id = ?", (self.user.tenant, self.user.user_id))}
        last, unread = {}, {}
        if mine:
            seen = " OR ".join(["(room_id = ? AND at >= ?)"] * len(mine))
            params = [x for r in mine.values() for x in (r["id"], r["start"])]
            for m in self.store.all("SELECT m.* FROM chat_messages m JOIN (SELECT room_id, MAX(n) AS n FROM chat_messages WHERE tenant = ? AND erased = 0 "
                                    f"AND ({seen}) GROUP BY room_id) x ON x.room_id = m.room_id AND x.n = m.n WHERE m.tenant = ?",
                                    (self.user.tenant, *params, self.user.tenant)):
                last[m["room_id"]] = m
            new = " OR ".join(["(room_id = ? AND at >= ? AND n > ?)"] * len(mine))
            params = [x for r in mine.values() for x in (r["id"], r["start"], read.get(r["id"], 0))]
            unread = {r["room_id"]: r["n"] for r in self.store.all(
                f"SELECT room_id, COUNT(*) AS n FROM chat_messages WHERE tenant = ? AND erased = 0 AND by_user <> ? AND ({new}) GROUP BY room_id",
                (self.user.tenant, self.user.user_id, *params))}
        about = self._about(last.values())
        servers = self.store.all("SELECT server_id, name FROM chat_servers WHERE tenant = ? ORDER BY made_at, server_id", (self.user.tenant,)) if mine else []
        rooms = {s["server_id"]: [] for s in servers}
        for r in mine.values():
            m = last.get(r["id"])
            rooms[r["server_id"]].append({"id": r["id"], "name": r["name"], "may_write": r["may_write"], "unread": unread.get(r["id"], 0),
                                          "last": m and {"by": person(m["by_user"]), "words": m["words"], "at": m["at"], "about": about.get(m["case_id"])}})
        return [{"id": s["server_id"], "name": s["name"], "rooms": rooms[s["server_id"]]} for s in servers if rooms[s["server_id"]]]

    def people(self, room_id: str) -> list[dict]:
        """Everybody who reads this room, for everybody in it."""
        self._room(room_id)
        inside, here, out = people_of(self.store, self.user.tenant), staff(self.store, self.user.tenant), {}
        for r in self.store.all("SELECT role_id, may_write FROM chat_room_roles WHERE tenant = ? AND room_id = ?", (self.user.tenant, room_id)):
            for who in inside.get(r["role_id"], ()):
                out[who] = out.get(who, False) or (bool(r["may_write"]) and here[who] != "viewer")
        return [{"person": person(who), "may_write": out[who]} for who in sorted(out)]

    # ------------------------------------------------------------------ reading

    def _about(self, messages) -> dict[str, dict]:
        """The requests these messages point to, as far as this person sees them."""
        out = {}
        for case_id in {m["case_id"] for m in messages if m["case_id"]}:
            c = self.sight.card(case_id)
            out[case_id] = {k: c[k] for k in ("case_id", "sees", "state", "title") if k in c}
        return out

    def messages(self, room_id: str, after: int | None = None, before: int | None = None) -> dict:
        """The newest; or older ones, `before` a message's n; or all that changed `after` the number this phone holds."""
        room = self._room(room_id)
        last = self.store.one("SELECT last FROM chat_counts WHERE tenant = ? AND room_id = ?", (self.user.tenant, room_id))
        if last is None:
            raise KeyError("there is no such room")
        last, sql = last["last"], "SELECT * FROM chat_messages WHERE tenant = ? AND room_id = ? AND at >= ? AND "
        first = (self.user.tenant, room_id, room["start"])
        if after is not None:
            rows = self.store.all(sql + "v > ? AND v <= ? ORDER BY v LIMIT ?", (*first, _whole(after, "after"), last, PAGE + 1))
            more, rows = len(rows) > PAGE, rows[:PAGE]
            if more:
                last = rows[-1]["v"]
        else:
            top = last if before is None else min(_whole(before, "before") - 1, last)
            rows = self.store.all(sql + "n <= ? ORDER BY n DESC LIMIT ?", (*first, top, PAGE + 1))
            more, rows = len(rows) > PAGE, rows[:PAGE]
        about = self._about(rows)
        read = self.store.one("SELECT n FROM chat_read WHERE tenant = ? AND room_id = ? AND user_id = ?", (self.user.tenant, room_id, self.user.user_id))
        return {"messages": [{"id": m["message_id"], "n": m["n"], "by": person(m["by_user"]), "mine": m["by_user"] == self.user.user_id,
                              "words": None if m["erased"] else m["words"], "about": about.get(m["case_id"]), "at": m["at"],
                              "edited": bool(m["edited"]), "deleted": bool(m["erased"])} for m in sorted(rows, key=lambda m: m["n"])],
                "last": last, "read": read["n"] if read else 0, "may_write": room["may_write"], "more": more}

    def read(self, room_id: str, n) -> None:
        self._room(room_id)
        n = min(_whole(n, "n"), (self.store.one("SELECT last FROM chat_counts WHERE tenant = ? AND room_id = ?", (self.user.tenant, room_id)) or {"last": 0})["last"])
        self.store.run("INSERT INTO chat_read (tenant, room_id, user_id, n) VALUES (?, ?, ?, ?) ON CONFLICT (tenant, room_id, user_id) "
                       "DO UPDATE SET n = excluded.n WHERE chat_read.n < excluded.n", (self.user.tenant, room_id, self.user.user_id, n))

    # ------------------------------------------------------------------ writing

    def _next(self, room_id: str) -> int:
        """The room's next number. Until the transaction ends nobody else gets one, so no phone can miss a number."""
        if not self.store.run("UPDATE chat_counts SET last = last + 1 WHERE tenant = ? AND room_id = ?", (self.user.tenant, room_id)):
            raise KeyError("there is no such room")
        return self.store.one("SELECT last FROM chat_counts WHERE tenant = ? AND room_id = ?", (self.user.tenant, room_id))["last"]

    def _write_in(self, room_id: str) -> None:
        if not self._room(room_id)["may_write"]:
            raise AccessDenied("you can read this room, but not write in it")

    def send(self, room_id: str, words, send_id, case_id=None) -> dict:
        """`send_id` is the phone's own number for this message. Sent again with the same one, it arrives once."""
        from .engine import new_id
        words = text(words)
        if not isinstance(send_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", send_id):
            raise ValueError("send_id must be 8 to 64 letters or digits")
        if case_id is not None and (not isinstance(case_id, str) or self.sight.level(case_id) is None):
            raise KeyError(f"no case {case_id}")
        me = (self.user.tenant, room_id, self.user.user_id)
        with self.engine.storage.need(len(words.encode())), self.store.tx():
            self._write_in(room_id)
            n, now, mid = self._next(room_id), self.engine.clock.now(), new_id("msg")
            was = self.store.one("SELECT message_id, n FROM chat_messages WHERE tenant = ? AND room_id = ? AND by_user = ? AND send_id = ?", (*me, send_id))
            if was:
                return {"id": was["message_id"], "n": was["n"]}
            if self.store.one("SELECT COUNT(*) AS n FROM chat_messages WHERE tenant = ? AND by_user = ? AND at > ?", (self.user.tenant, self.user.user_id, now - 60))["n"] >= FAST:
                raise ValueError("that is a lot at once; wait a minute")
            self.store.run("INSERT INTO chat_messages (tenant, room_id, by_user, message_id, send_id, n, v, words, case_id, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (*me, mid, send_id, n, n, words, case_id, now))
        return {"id": mid, "n": n}

    def _message(self, message_id: str) -> dict:
        """A message this person can read."""
        m = self.store.one("SELECT * FROM chat_messages WHERE tenant = ? AND message_id = ?", (self.user.tenant, message_id))
        room = m and self._mine().get(m["room_id"])
        if not room or m["at"] < room["start"]:
            raise KeyError("there is no such message")
        return m

    def edit(self, message_id: str, words) -> None:
        words = text(words)
        with self.store.tx():
            m = self._message(message_id)
            if m["by_user"] != self.user.user_id:
                raise AccessDenied("only whoever wrote this can change it")
            self._write_in(m["room_id"])
            v = self._next(m["room_id"])
            if not self.store.run("UPDATE chat_messages SET words = ?, edited = 1, v = ? WHERE tenant = ? AND message_id = ? AND erased = 0",
                                  (words, v, self.user.tenant, message_id)):
                raise ValueError("this message was deleted")

    def delete(self, message_id: str) -> None:
        """Gone for everybody, and from the database too."""
        with self.store.tx():
            m = self._message(message_id)
            if m["by_user"] != self.user.user_id and self.user.role != "owner":
                raise AccessDenied("only whoever wrote this can delete it, or the owner")
            v = self._next(m["room_id"])
            self.store.run("UPDATE chat_messages SET words = NULL, case_id = NULL, erased = 1, v = ? WHERE tenant = ? AND message_id = ? AND erased = 0",
                           (v, self.user.tenant, message_id))
