"""Find where something was said: "what is the code of the back door?"

    POST /find    {words}    -> {found: [...], cut}    the best places first, at most ten

It looks in the rooms this person reads, the lessons they see and the titles of requests as they see them. It shows
places and writes no answer. The words come with POST, so that they stay out of the server's log, and are not kept.

* Nobody finds what they could not open: a room is searched from the day they came in, an erased message is gone, and a
  request is found only by the title that the start page would show them.
* When a found message is a question, the two messages after it come along (`next`), because that is where answers are.
* Plain rules, no AI and no index: rare words count more than common ones, more of the words more than fewer, and between
  equals the newer one. It knows no synonyms and doesn't translate: "van" doesn't find "gaadi".
* `cut` is true when there were more places than it looked through; then the oldest were left out.
"""
from __future__ import annotations

import math
import re
import unicodedata

from .rooms import text
from .sight import person
from .store import dumps

LONGEST = 200
TERMS = 8
BEST = 10
LOOKED = 2000  # messages; for requests a tenth
SHOWN = 300
YEAR = 365 * 86400
_EMPTY = set("a an and any are as at be been by can could did do does for from get had has have he her his how i if in is it its me my of on or our "
             "please she so some that the their them there they this to was we were what when where which who whom whose why will with would you your "
             "ka ke ki ko kya hai hain ho se me mein main ne kaun kab kahan kaise aur ya wo woh ye yeh tha thi the".split())
_ENDS = re.compile(r"(?:ing|ed|es|s)$")


def split(words: str) -> list[str]:
    """Words of any script. In Indian scripts the vowel signs belong to the word, which \\w would cut off."""
    kept = "".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in unicodedata.normalize("NFC", words))
    return kept.casefold().split()


def terms(words: str) -> list[str]:
    """What is looked for: the start of each word that says something. All of them, when none does."""
    said = list(dict.fromkeys(split(words)))
    useful = [w for w in said if w not in _EMPTY] or said
    return list(dict.fromkeys(_ENDS.sub("", w) if len(w) > 5 else w for w in useful))[:TERMS]


def _like(term: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", term) + "%"


def _hit(term: str, words: list[str]) -> float:
    """1 for the word itself, less for a longer word that begins with it."""
    if term in words:
        return 1.0
    return 0.7 if len(term) > 2 and any(w.startswith(term) for w in words) else 0.0


def ranked(looked_for: list[str], places: list[dict], everything: int, now: float) -> list[dict]:
    """`places` have `text` and `at`. Those with at least half of the words, the best first."""
    hits = [[_hit(t, split(p["text"])) for t in looked_for] for p in places]
    worth = [math.log(1 + max(everything, len(places)) / (1 + sum(h[i] > 0 for h in hits))) for i in range(len(looked_for))]
    out = []
    for p, h in zip(places, hits):
        if 2 * sum(x > 0 for x in h) >= len(looked_for):
            score = sum(x * w for x, w in zip(h, worth)) * (0.5 + 0.5 * sum(x > 0 for x in h) / len(looked_for))
            out.append((score * (0.8 + 0.2 * 0.5 ** (max(0, now - p["at"]) / YEAR)), p["at"], p))
    return [p for *_, p in sorted(out, key=lambda x: x[:2], reverse=True)]


def _around(words: str, looked_for: list[str]) -> str:
    """The part of a long message where it was found."""
    if len(words) <= SHOWN:
        return words
    low = words.casefold()
    first = min((low.find(t) for t in looked_for if t in low), default=0)
    start = max(0, min(first - SHOWN // 3, len(words) - SHOWN))
    return ("… " if start else "") + words[start:start + SHOWN].strip() + (" …" if start + SHOWN < len(words) else "")


class Find:
    """One person's search. `session` is theirs."""

    def __init__(self, session):
        self.s, self.user, self.sight, self.store = session, session.user, session.sight, session.sight.store

    def look(self, words) -> dict:
        looked_for = terms(text(words, LONGEST))
        if not looked_for:
            raise ValueError("write a word to look for")
        places, everything, cut = self._messages(looked_for)
        requests, more = self._requests(looked_for)
        lessons = [{"kind": "lesson", "id": x["id"], "title": x["title"], "words": x["words"], "at": x["at"], "by": x["by"],
                    "text": f"{x['title']} {x['words'] or ''}"} for x in self.s.lessons.list()["items"]]
        places += requests + lessons
        best = ranked(looked_for, places, everything + len(requests) + len(lessons), self.s.now())[:BEST]
        self._what_came_next(best)
        found = []
        for p in best:
            p = {k: v for k, v in p.items() if k not in ("text", "start")}
            if p.get("words"):
                p["words"] = _around(p["words"], looked_for)
            found.append(p)
        return {"found": found, "cut": cut or more}

    def _messages(self, looked_for: list[str]) -> tuple[list[dict], int, bool]:
        mine = self.s.rooms.readable()
        if not mine:
            return [], 0, False
        where = "tenant = ? AND erased = 0 AND (" + " OR ".join(["(room_id = ? AND at >= ?)"] * len(mine)) + ")"
        params = [self.user.tenant, *(x for r in mine.values() for x in (r["id"], r["start"]))]
        some = " OR ".join(["LOWER(words) LIKE ? ESCAPE '\\'"] * len(looked_for))
        rows = self.store.all(f"SELECT message_id, room_id, n, by_user, words, at FROM chat_messages WHERE {where} AND ({some}) ORDER BY at DESC, n DESC LIMIT ?",
                              (*params, *map(_like, looked_for), LOOKED + 1))
        everything = self.store.one(f"SELECT COUNT(*) AS n FROM chat_messages WHERE {where}", tuple(params))["n"]
        return [{"kind": "message", "id": r["message_id"], "room": {"id": r["room_id"], "name": mine[r["room_id"]]["name"]}, "n": r["n"], "by": person(r["by_user"]),
                 "at": r["at"], "words": r["words"], "text": r["words"], "start": mine[r["room_id"]]["start"]} for r in rows[:LOOKED]], everything, len(rows) > LOOKED

    def _what_came_next(self, places: list[dict]) -> None:
        for p in places:
            if p["kind"] == "message" and p["words"].rstrip().endswith(("?", "？")):
                rows = self.store.all("SELECT n, by_user, words, at FROM chat_messages WHERE tenant = ? AND room_id = ? AND n > ? AND at >= ? AND erased = 0 "
                                      "ORDER BY n LIMIT 2", (self.user.tenant, p["room"]["id"], p["n"], p["start"]))
                p["next"] = [{"n": r["n"], "by": person(r["by_user"]), "at": r["at"], "words": _around(r["words"], [])} for r in rows]

    def _requests(self, looked_for: list[str]) -> tuple[list[dict], bool]:
        """Looked up by what was written in them, then judged only by the title that this person sees."""
        seen, params = self.sight.which()
        like = [_like(dumps(t)[1:-1]) for t in looked_for]  # as it stands in the stored JSON
        some = " OR ".join(["LOWER({0}) LIKE ? ESCAPE '\\'"] * len(like))
        most = LOOKED // 10
        rows = self.store.all(f"SELECT c.case_id, c.created_at {seen} AND c.dry_run = 0 AND (EXISTS (SELECT 1 FROM approvals a WHERE a.case_id = c.case_id AND ({some.format('a.request')})) "
                              f"OR EXISTS (SELECT 1 FROM journal j WHERE j.case_id = c.case_id AND j.kind = 'step_waiting' AND ({some.format('j.data')}))) "
                              "ORDER BY c.created_at DESC, c.case_id LIMIT ?", (*params, *like, *like, most + 1))
        out = []
        for r in rows[:most]:
            card = self.sight.card(r["case_id"])
            if card["sees"] != "none":
                out.append({"kind": "request", "case_id": r["case_id"], "title": card["title"], "state": card["state"], "at": r["created_at"], "text": card["title"]})
        return out, len(rows) > most
