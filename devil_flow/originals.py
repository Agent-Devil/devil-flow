"""What a request came from: a customer's message, a photo, a voice note, a PDF. Unlike the record, it can be erased.

The journal can't forget, by design. So nothing of an original goes in there: only who added or erased one, and when.
Not even a fingerprint of it, because a short message can be guessed from that. The case itself keeps what somebody
confirmed in the form.

* Whoever may read the request may read its originals. For a private request that leaves out who only does a step.
* Whoever added one may erase it until the request is decided. After that only the owner may, so that nobody gets a yes
  for one photo and then takes it away. The page sends the ids it showed with a yes, and the yes is refused when
  something was added or taken away since. The record of an answer names what was there. The owner may erase everything people wrote or sent about a request at once.
* An original, and the words of questions (questions.py), are kept while the work is open and then for 90 days. The
  owner can make that shorter, not longer.

Everything is encrypted with a key of its own. A copy of the whole database (a backup) still holds what was erased
until that copy is deleted.
"""
from __future__ import annotations

import base64
import binascii

from .errors import AccessDenied, PermanentError
from .points import wants_photo
from .questions import CLOSES, decided
from .security import seal, unseal
from .sight import OPEN, person

DAY = 86400
KEPT = 90  # days after the work is over; to be checked with the lawyer
LONGEST = 4000
BIGGEST = 3_000_000
MANY = 10  # for one request
ROOM = 100_000_000  # for one client. For all of them together see storage.py
EVERY = 3600  # how often the clock looks for what is past its time
_OPEN = ", ".join(f"'{s}'" for s in OPEN)


def _info(row: dict, part: str) -> str:
    return f"devil-flow:original:{row['tenant']}:{row['original_id']}:{part}"


def _what(data: bytes) -> tuple[str, str] | None:
    """The kind of file, from its first bytes. What the sender calls it doesn't count, so no web page gets in here."""
    if data.startswith(b"\xff\xd8\xff"):
        return "picture", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "picture", "image/png"
    if data[:4] == b"RIFF" and data[8:12] in (b"WEBP", b"WAVE"):
        return ("picture", "image/webp") if data[8:12] == b"WEBP" else ("sound", "audio/wav")
    if data.startswith(b"OggS"):
        return "sound", "audio/ogg"
    if data.startswith(b"\x1aE\xdf\xa3"):
        return "sound", "audio/webm"
    if data[4:8] == b"ftyp" and data[8:11] in (b"M4A", b"mp4", b"iso"):
        return "sound", "audio/mp4"
    if data.startswith(b"ID3") or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "sound", "audio/mpeg"
    if data[:2] in (b"\xff\xf1", b"\xff\xf9"):
        return "sound", "audio/aac"
    if data.startswith(b"%PDF-"):
        return "pdf", "application/pdf"
    return None


class Originals:
    """One person's way to them. `engine` is locked to their client and `sight` is theirs."""

    def __init__(self, engine, user, sight):
        self.engine, self.store, self.user, self.sight = engine, engine.store, user, sight

    def add(self, case_id: str, words=None, content=None) -> str:
        """A message (`words`), or a file (`content`, in base64) with a line about it in `words` if they like."""
        from .engine import new_id
        if words is not None and not isinstance(words, str):
            raise ValueError("words must be text")
        words = (words or "").strip()
        if len(words) > LONGEST:
            raise ValueError(f"at most {LONGEST} characters")
        kind, mime, data = "words", None, None
        if content is not None:
            data = self._file(content)
            kind, mime = _what(data) or (None, None)
            if kind is None:
                raise ValueError("send a photo (JPEG, PNG, WebP), a sound recording or a PDF")
        elif not words:
            raise ValueError("write something first")
        if not self.sight.may_read_request(case_id) and not (kind == "picture" and self.sight.level(case_id) and wants_photo(self.engine, case_id, self.user.user_id)):
            raise KeyError(f"no case {case_id}")
        row = {"tenant": self.user.tenant, "original_id": new_id("org")}
        size = len(words.encode()) + len(data or b"")
        with self.engine.storage.need(size, files=data is not None), self.store.tx():
            self.store.one(self.store.lock_case_sql(), (case_id,))
            if self.store.one("SELECT COUNT(*) AS n FROM originals WHERE case_id = ? AND erased_at IS NULL", (case_id,))["n"] >= MANY:
                raise ValueError(f"a request can have {MANY} of these at most")
            used = self.store.one("SELECT COALESCE(SUM(size), 0) AS n FROM originals WHERE tenant = ? AND erased_at IS NULL", (self.user.tenant,))["n"]
            if used + size > ROOM:
                raise ValueError("there is no room left for photos and recordings; Devil.ai has to make some")
            self.store.run("INSERT INTO originals (tenant, original_id, case_id, added_by, added_at, kind, mime, size, words, content) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (*row.values(), case_id, self.user.user_id, self.engine.clock.now(), kind, mime, size,
                            seal(_info(row, "words"), words.encode()) if words else None, seal(_info(row, "content"), data) if data else None))
            self.engine._append(case_id, "original_added", None, {"original": row["original_id"], "what": kind}, self.user.user_id)
        return row["original_id"]

    @staticmethod
    def _file(content) -> bytes:
        if not isinstance(content, str):
            raise ValueError("content must be a file in base64")
        if len(content) > BIGGEST * 4 // 3 + 4:
            raise ValueError(f"a file can have at most {BIGGEST // 1_000_000} MB")
        try:
            return base64.b64decode(content, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("content must be a file in base64") from None

    # ------------------------------------------------------------------ reading

    def _readable(self, case_id: str) -> list[dict]:
        level = self.sight.level(case_id)
        if not self.sight.may_read_request(case_id, level):
            return []
        until = self.sight._only_did_a_step(case_id, level)
        rows = self.store.all("SELECT tenant, original_id, case_id, added_by, added_at, kind, mime, size, words, erased_at, erased_by FROM originals "
                              "WHERE tenant = ? AND case_id = ? ORDER BY added_at, original_id", (self.user.tenant, case_id))
        return [r for r in rows if until is None or r["added_at"] <= until or r["added_by"] == self.user.user_id or self._has_a_step(case_id)]

    def _has_a_step(self, case_id: str) -> bool:
        """Is it with this person now?"""
        return any(t["status"] == "waiting" and self.engine.assignee(case_id, t["step_id"]) == self.user.user_id for t in self.engine.tasks(case_id))

    def _may_erase(self, row: dict, over: bool) -> bool:
        return row["erased_at"] is None and (self.user.role == "owner" or (row["added_by"] == self.user.user_id and not over))

    def about(self, case_id: str) -> list[dict]:
        """The originals of one request, the oldest first. Of an erased one only that it was there, and who erased it (nobody: its time was over)."""
        if self.sight.level(case_id) is None:
            raise KeyError(f"no case {case_id}")
        over = decided(self.engine, case_id)
        return [{"id": r["original_id"], "kind": r["kind"], "mime": r["mime"], "size": r["size"], "words": self._open(r, "words", r["words"]),
                 "by": person(r["added_by"]), "at": r["added_at"], "erased_at": r["erased_at"], "erased_by": person(r["erased_by"]),
                 "may_erase": self._may_erase(r, over)} for r in self._readable(case_id)]

    @staticmethod
    def _open(row: dict, part: str, sealed: str | None):
        if sealed is None:
            return None
        data = unseal(_info(row, part), sealed)
        if data is None:
            raise PermanentError("this doesn't open: the master key is wrong or the stored value was changed")
        return data.decode() if part == "words" else data

    def _one(self, original_id: str) -> dict:
        row = self.store.one("SELECT case_id FROM originals WHERE tenant = ? AND original_id = ?", (self.user.tenant, original_id))
        found = row and next((r for r in self._readable(row["case_id"]) if r["original_id"] == original_id), None)
        if not found:
            raise KeyError("there is no such original")
        return found

    def file(self, original_id: str) -> tuple[bytes, str]:
        r = self._one(original_id)
        content = self.store.one("SELECT content FROM originals WHERE tenant = ? AND original_id = ?", (self.user.tenant, original_id))["content"]
        if content is None:
            raise KeyError("this was erased" if r["erased_at"] else "this one has only words")
        return self._open(r, "content", content), r["mime"]

    # ------------------------------------------------------------------ erasing

    def erase(self, original_id: str) -> None:
        case_id = self._one(original_id)["case_id"]
        with self.store.tx():
            self.store.one(self.store.lock_case_sql(), (case_id,))  # a yes that comes at this moment is before or after
            row = self._one(original_id)
            if row["erased_at"] is not None:
                return
            if not self._may_erase(row, decided(self.engine, case_id)):
                raise AccessDenied("only the owner can erase this now" if row["added_by"] == self.user.user_id else "whoever added this can erase it, or the owner")
            _blank(self.engine, "original_id = ?", original_id, self.user.user_id)
            self.engine._append(case_id, "original_erased", None, {"original": original_id}, self.user.user_id)

    def erase_all(self, case_id: str) -> int:
        """For the owner, for example when a customer asks for it: every original and every question of this request."""
        if self.user.role != "owner":
            raise AccessDenied("only the owner can erase everything")
        if self.sight.level(case_id) is None:
            raise KeyError(f"no case {case_id}")
        return forget(self.engine, case_id, self.user.user_id)


def _blank(engine, where: str, value: str, by: str | None) -> int:
    return engine.store.run(f"UPDATE originals SET words = NULL, content = NULL, erased_at = ?, erased_by = ? WHERE {where} AND erased_at IS NULL",
                            (engine.clock.now(), by, value))


def forget(engine, case_id: str, by: str | None = None) -> int:
    """Erase what people wrote or sent about this case. `engine` is locked to the client. Returns how many things."""
    now = engine.clock.now()
    with engine.store.tx():
        engine.store.one(engine.store.lock_case_sql(), (case_id,))
        n = _blank(engine, "case_id = ?", case_id, by)
        n += engine.store.run("UPDATE questions SET words = '', answer = NULL, ended_at = COALESCE(ended_at, ?), "
                              "state = CASE WHEN state = 'open' THEN 'withdrawn' ELSE state END WHERE case_id = ? AND (words <> '' OR answer IS NOT NULL)",
                              (now, case_id))
        if n:
            engine._append(case_id, "words_erased", None, {"count": n}, by)
    return n


_PAST = (f"c.status NOT IN ({_OPEN}) "
         "AND (EXISTS (SELECT 1 FROM originals o WHERE o.case_id = c.case_id AND o.erased_at IS NULL) "
         "OR EXISTS (SELECT 1 FROM questions q WHERE q.case_id = c.case_id AND (q.words <> '' OR q.answer IS NOT NULL))) "
         f"AND (? - c.updated_at) / {DAY}.0 >= ")  # and then the number of days
_NO_OPEN = "NOT EXISTS (SELECT 1 FROM questions q WHERE q.case_id = c.case_id AND q.state = 'open' AND q.asked_at > ?)"


def would_erase(store, tenant: str, days: int, now: float) -> int:
    """At how many finished requests something is erased within the hour, if the owner chooses this number of days."""
    _check_days(days)
    return store.one(f"SELECT COUNT(*) AS n FROM cases c WHERE {_PAST} ? AND c.tenant = ? AND {_NO_OPEN}", (now, days, tenant, now - CLOSES))["n"]


def _check_days(days) -> None:
    if type(days) is not int or not 1 <= days <= KEPT:
        raise ValueError(f"choose 1 to {KEPT} days")


def forget_old(engine) -> int:
    """For every client: erase what is past its time. Part of the clock (Engine.tick). Returns in how many cases."""
    engine._all_clients_only("erasing what is past its time")
    now = engine.clock.now()
    if now - getattr(engine, "forgot_at", 0) < EVERY:
        return 0
    rows = engine.store.all(f"SELECT c.tenant, c.case_id FROM cases c LEFT JOIN keeping k ON k.tenant = c.tenant WHERE {_PAST} COALESCE(k.days, {KEPT}) "
                            f"AND {_NO_OPEN} LIMIT 200", (now, now - CLOSES))
    for r in rows:
        try:
            forget(engine.for_tenant(r["tenant"]), r["case_id"])
        except Exception as e:  # noqa: BLE001 - whatever is wrong with this case, the others must still be erased
            print(f"erasing in {r['case_id']}: {type(e).__name__}: {e}", flush=True)
    if len(rows) < 200:  # else there is more, for the next tick
        engine.forgot_at = now
    return len(rows)


def there(store, case_id: str) -> list[str]:
    return [r["original_id"] for r in store.all("SELECT original_id FROM originals WHERE case_id = ? AND erased_at IS NULL ORDER BY added_at, original_id", (case_id,))]


def kept_days(store, tenant: str) -> int:
    row = store.one("SELECT days FROM keeping WHERE tenant = ?", (tenant,))
    return row["days"] if row else KEPT


def keep(store, tenant: str, days, by: str, now: float) -> None:
    """How long after the work is over. `store` is the one for all clients: the client's own role can't change this."""
    _check_days(days)
    store.run("INSERT INTO keeping (tenant, days, set_by, set_at) VALUES (?, ?, ?, ?) "
              "ON CONFLICT (tenant) DO UPDATE SET days = excluded.days, set_by = excluded.set_by, set_at = excluded.set_at", (tenant, days, by, now))


def seal_again(store) -> int:
    """After a change of the master key. One at a time, because they can be large."""
    n = 0
    for key in store.all("SELECT tenant, original_id FROM originals WHERE erased_at IS NULL"):
        row = store.one(store.lock_row_sql("SELECT words, content FROM originals WHERE original_id = ? AND erased_at IS NULL"), (key["original_id"],))
        if row is None:
            continue  # erased since the list was made: it must not come back
        new = {part: None if row[part] is None else seal(_info(key, part), _bytes(key, part, row[part])) for part in ("words", "content")}
        store.run("UPDATE originals SET words = ?, content = ? WHERE original_id = ?", (new["words"], new["content"], key["original_id"]))
        n += 1
    return n


def _bytes(row: dict, part: str, sealed: str) -> bytes:
    data = Originals._open(row, part, sealed)
    return data.encode() if isinstance(data, str) else data
