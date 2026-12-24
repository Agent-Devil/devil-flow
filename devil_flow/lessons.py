"""What people are given to learn: a video, a PDF, or something to practise, and "I finished it".

The owner and managers add lessons and give each one to a role (rooms.py) or to one person. A person sees what they
were given and what they added; the owner sees all. Whether someone finished a lesson is seen by them, by whoever added
it and by the owner, by nobody else. A video is a link, because the database has no room for one.

(What the engine learns from corrections is something else: learning.py.)
"""
from __future__ import annotations

import base64
from urllib.parse import urlsplit

from .errors import AccessDenied
from .originals import Originals, _what
from .rooms import my_roles, not_ours, people_of, staff, text
from .sight import person
from .signin import words as name_of

KINDS = ("video", "pdf", "practice")
ROOM = 50_000_000  # bytes of files for one client; for all of them together see storage.py
MANY = 500
_COLUMNS = "l.lesson_id, l.title, l.kind, l.link, l.words, l.file_name, l.size, l.made_by, l.made_at"


def _link(value) -> str:
    try:
        parts = urlsplit(value) if isinstance(value, str) and len(value) <= 1000 and value.isprintable() and " " not in value else None
        good = parts and parts.scheme == "https" and parts.hostname and "." in parts.hostname and "@" not in parts.netloc and "\\" not in value
    except ValueError:
        good = False
    if not good:
        raise ValueError("a link must start with https://")
    return value


def forget_person(store, tenant: str, user_id: str) -> None:
    for table in ("lessons_given", "lessons_done"):
        store.run(f"DELETE FROM {table} WHERE tenant = ? AND user_id = ?", (tenant, user_id))


class Lessons:
    """One person's lessons. `engine` is locked to their client."""

    def __init__(self, engine, user):
        not_ours(user)
        self.engine, self.store, self.user = engine, engine.store, user
        self.may_add = user.role in ("owner", "manager")

    def _given(self) -> set[str]:
        """The lessons this person was given, by name or through a role."""
        roles = my_roles(self.store, self.user.tenant, self.user.user_id)
        return {r["lesson_id"] for r in self.store.all("SELECT lesson_id, role_id, user_id FROM lessons_given WHERE tenant = ?", (self.user.tenant,))
                if r["user_id"] == self.user.user_id or r["role_id"] in roles}

    def _sees(self, row: dict, given: set[str]) -> bool:
        return row["lesson_id"] in given or row["made_by"] == self.user.user_id or self.user.role == "owner"

    def list(self) -> dict:
        given = self._given()
        done = {r["lesson_id"]: r["at"] for r in self.store.all("SELECT lesson_id, at FROM lessons_done WHERE tenant = ? AND user_id = ?", (self.user.tenant, self.user.user_id))}
        rows = self.store.all(f"SELECT {_COLUMNS} FROM lessons l WHERE l.tenant = ? ORDER BY l.made_at DESC, l.lesson_id", (self.user.tenant,))
        return {"items": [{"id": r["lesson_id"], "title": r["title"], "kind": r["kind"], "link": r["link"], "words": r["words"],
                           "file": {"name": r["file_name"], "type": "application/pdf", "size": r["size"]} if r["file_name"] else None,
                           "by": person(r["made_by"]), "at": r["made_at"], "done_at": done.get(r["lesson_id"]), "given_to_me": r["lesson_id"] in given,
                           "mine": r["made_by"] == self.user.user_id} for r in rows if self._sees(r, given)],
                "may_add": self.may_add, "teams": self._teams() if self.may_add else []}

    def _teams(self) -> list[dict]:
        """The roles to choose from when giving a lesson. Names only, not who is in them."""
        return self.store.all("SELECT r.role_id AS id, r.name, s.name AS server FROM chat_roles r JOIN chat_servers s ON s.tenant = r.tenant AND s.server_id = r.server_id "
                              "WHERE r.tenant = ? ORDER BY s.made_at, s.server_id, r.everyone DESC, r.made_at, r.role_id", (self.user.tenant,))

    def _one(self, lesson_id: str) -> dict:
        row = self.store.one(f"SELECT {_COLUMNS} FROM lessons l WHERE l.tenant = ? AND l.lesson_id = ?", (self.user.tenant, lesson_id))
        if not row or not self._sees(row, self._given()):
            raise KeyError("there is no such lesson")
        return row

    def _own(self, lesson_id: str) -> dict:
        row = self._one(lesson_id)
        if self.user.role != "owner" and not (self.may_add and row["made_by"] == self.user.user_id):
            raise AccessDenied("only whoever added this can do that, or the owner")
        return row

    def add(self, title, kind, link=None, words=None, file=None) -> dict:
        """A video has a link, a PDF a link or a file ({name, content in base64}), something to practise has words."""
        from .engine import new_id
        if not self.may_add:
            raise AccessDenied("only the owner and managers can add something to learn")
        title = name_of(title, "the title", 120)
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        if [x is not None for x in (link, words, file)].count(True) != 1 or (words is not None) != (kind == "practice") or (file is not None and kind != "pdf"):
            raise ValueError("a video needs a link, a PDF a link or a file, and something to practise needs words")
        link, words = None if link is None else _link(link), None if words is None else text(words, 4000)
        name, data = None, b""
        if file is not None:
            if not isinstance(file, dict):
                raise ValueError("file must have a name and its content")
            name, data = name_of(file.get("name"), "the file's name", 120), Originals._file(file.get("content"))
            if (_what(data) or ("",))[0] != "pdf":
                raise ValueError("the file must be a PDF")
        lid = new_id("learn")
        self.engine.storage.need(len(data) + len(words or ""), files=bool(data))
        with self.store.tx():
            have = self.store.one("SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS size FROM lessons WHERE tenant = ?", (self.user.tenant,))
            if have["n"] >= MANY or have["size"] + len(data) > ROOM:
                raise ValueError("there is no room left; remove something old first")
            self.store.run("INSERT INTO lessons (tenant, lesson_id, title, kind, link, words, file_name, content, size, made_by, made_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (self.user.tenant, lid, title, kind, link, words, name,
                                                                        base64.b64encode(data).decode() if data else None, len(data), self.user.user_id, self.engine.clock.now()))
        return {"id": lid}

    def file(self, lesson_id: str) -> tuple[bytes, str]:
        self._one(lesson_id)
        row = self.store.one("SELECT content FROM lessons WHERE tenant = ? AND lesson_id = ?", (self.user.tenant, lesson_id))
        if not row or row["content"] is None:
            raise KeyError("this one has no file")
        return base64.b64decode(row["content"]), "application/pdf"

    def give(self, lesson_id: str, role=None, user_id=None, given=True) -> None:
        """Give it to a role or to one person, or take it back."""
        if (role is None) == (user_id is None) or not isinstance(given, bool) or not isinstance(role or user_id, str):
            raise ValueError("choose a role or a person")
        with self.store.tx():
            self._own(lesson_id)
            if given and role is not None and role not in people_of(self.store, self.user.tenant):
                raise ValueError("there is no such role")
            if given and user_id is not None and user_id not in staff(self.store, self.user.tenant):
                raise ValueError(f"there is no person '{user_id}'")
            key = (self.user.tenant, lesson_id, role or "", user_id or "")
            if given:
                self.store.run("INSERT INTO lessons_given (tenant, lesson_id, role_id, user_id) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING", key)
            else:
                self.store.run("DELETE FROM lessons_given WHERE tenant = ? AND lesson_id = ? AND role_id = ? AND user_id = ?", key)

    def done(self, lesson_id: str, done) -> None:
        if not isinstance(done, bool):
            raise ValueError("say whether you finished it")
        self._one(lesson_id)
        if lesson_id not in self._given():
            raise ValueError("this was not given to you")
        if done:
            self.store.run("INSERT INTO lessons_done (tenant, lesson_id, user_id, at) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                           (self.user.tenant, lesson_id, self.user.user_id, self.engine.clock.now()))
        else:
            self.store.run("DELETE FROM lessons_done WHERE tenant = ? AND lesson_id = ? AND user_id = ?", (self.user.tenant, lesson_id, self.user.user_id))

    def people(self, lesson_id: str) -> dict:
        """To whom it was given, and who finished it."""
        self._own(lesson_id)
        rows = self.store.all("SELECT role_id, user_id FROM lessons_given WHERE tenant = ? AND lesson_id = ?", (self.user.tenant, lesson_id))
        inside, here = people_of(self.store, self.user.tenant), staff(self.store, self.user.tenant)
        done = {r["user_id"]: r["at"] for r in self.store.all("SELECT user_id, at FROM lessons_done WHERE tenant = ? AND lesson_id = ?", (self.user.tenant, lesson_id))}
        who = {r["user_id"] for r in rows if r["user_id"]} | {p for r in rows for p in inside.get(r["role_id"], ())}
        return {"roles": [r["role_id"] for r in rows if r["role_id"]], "given": [person(r["user_id"]) for r in rows if r["user_id"] in here],
                "people": [{"person": person(p), "done_at": done.get(p)} for p in sorted(who & here.keys())]}

    def remove(self, lesson_id: str) -> None:
        with self.store.tx():
            self._own(lesson_id)
            for table in ("lessons_given", "lessons_done", "lessons"):
                self.store.run(f"DELETE FROM {table} WHERE tenant = ? AND lesson_id = ?", (self.user.tenant, lesson_id))
