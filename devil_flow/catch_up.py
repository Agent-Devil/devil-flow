"""Catch me up: what matters in a room's messages that one person hasn't read yet.

    POST /rooms/{id}/catch-up   -> {new, more, points: [{kind, words, quote, id, n, by, at, about}], read_by}

Every point names the message it comes from, `n`, so that a tap opens it, and carries a quote that code has checked
against that message. The messages come through rooms.py like on every other page, so nobody hears of anything they
could not read there. Nothing is kept, and the room still counts as unread: a summary is not the same as reading.

What the reader has to do, and what was decided, never depends on an AI. The kinds, the first that fits:

    you         it names the reader
    request     it points to a request that waits for the reader
    decided     it points to a request that has its yes or no
    question    it ends with a question, and nobody else has written since
    day         it names a day or a time
    point       only with the AI (listening.py): something good to know, in its words. Then question and day are left out

It says nothing about who wrote much, who was slow or how anybody feels.
"""
from __future__ import annotations

from . import listening
from .jobs import due_in, people_here

MOST = 200  # the newest unread messages that are looked at
LONGEST = 280
KINDS = ("you", "request", "decided", "point", "question", "day")
FROM_THE_ENGINE = KINDS[:3]


class CatchUp:
    def __init__(self, session, model=None):
        self.s, self.user, self.model = session, session.user, model

    def _unread(self, room: str) -> tuple[list[dict], bool]:
        """What others have written since this person last read here, oldest first, and whether there is more."""
        page = self.s.rooms.messages(room)
        read, rows, more = page["read"], page["messages"], page["more"]
        while more and rows[0]["n"] > read + 1 and len(rows) < MOST:
            page = self.s.rooms.messages(room, before=rows[0]["n"])
            rows, more = page["messages"] + rows, page["more"] and bool(page["messages"])
        cut = more and rows[0]["n"] > read + 1
        return [m for m in rows if m["n"] > read and not m["mine"] and not m["deleted"]][-MOST:], cut

    def show(self, room: str) -> dict:
        everything, more = self._unread(room)
        out = {"new": len(everything), "more": more, "points": [], "read_by": "rules"}
        if not everything:
            return out
        by_n = {m["n"]: m for m in everything}
        people = people_here(self.s)
        names = {p["user_id"]: p["name"] or p["user_id"] for p in people}
        found = listening.points(self.model, [{"n": m["n"], "by": names.get(m["by"]["id"], m["by"]["id"]), "words": m["words"]} for m in everything],
                                 sorted(set(names.values())), names.get(self.user.user_id, self.user.user_id))
        points = self._by_rules(room, everything, people)
        if found is not None:
            out["read_by"] = "ai"
            points = [p for p in points if p["kind"] in FROM_THE_ENGINE]
            have = {p["n"] for p in points}
            points += [self._point("point", by_n[p["message"]], p["words"][:LONGEST], p["quote"]) for p in found if p["message"] not in have]
        first = sorted(points, key=lambda p: (KINDS.index(p["kind"]), -p["n"]))[:listening.MOST_POINTS]
        out["points"] = sorted(first, key=lambda p: (KINDS.index(p["kind"]), p["n"]))
        return out

    def _point(self, kind: str, m: dict, words: str | None, quote: str) -> dict:
        return {"kind": kind, "words": words, "quote": quote if len(quote) <= LONGEST else quote[:LONGEST].rstrip() + "…",
                "id": m["id"], "n": m["n"], "by": m["by"], "at": m["at"], "about": m["about"]}

    def _by_rules(self, room: str, messages: list[dict], people: list[dict]) -> list[dict]:
        ways, me = listening.called(people), self.user.user_id
        newest = self.s.rooms.messages(room)["messages"]
        cards = {c: self.s.card(c) for c in {m["about"]["case_id"] for m in messages if m["about"]}}
        found = []
        for m in messages:
            named = {u for _, _, who in listening.names_in(m["words"], ways) for u in who}
            later = [x for x in [*messages, *newest] if x["n"] > m["n"] and not x["deleted"] and x["by"]["id"] != m["by"]["id"]]
            card = m["about"] and cards[m["about"]["case_id"]]
            if me in named:
                kind = "you"
            elif card and any(p["id"] == me for p in card.get("with") or []):
                kind = "request"
            elif card and card.get("answer"):
                kind = "decided"
            elif m["words"].rstrip().endswith("?") and not later:
                kind = "question"
            elif due_in(m["words"], m["at"])[0]:
                kind = "day"
            else:
                continue
            found.append(self._point(kind, m, None, m["words"]))
        return found
