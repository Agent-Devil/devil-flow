"""Points to tick and a photo, before a task can be finished.

    POST /cases/{id}/steps/{step}/tick       {n, done}   whoever has the task; `n` counts from 1
    POST /cases/{id}/steps/{step}/no-photo               whoever asked, or may fix it: it can be finished without one

A `human.task` can carry `points` (a list of short sentences) and `photo: true`. Then "Done" is refused until every point
is ticked and there is a photo that was added after the task was handed out. Whoever looks at the work afterwards sees who
ticked what and when, and which photos came with it. The points are the company's own words; none are written here.

* Ticks are kept in the request's record as they are made, so a long list can be done over a day, on more than one phone,
  and a task that is handed on keeps what was already ticked.
* The photo is an ordinary original (originals.py): the same limits, and it can be erased. An erased one doesn't count.
* A photo shows that somebody took a photo. Nobody and nothing here judges it but the person who has the last look.
* Sometimes no photo can be added: the storage is full, or the camera is broken. Then whoever asked lets it go without
  one. Whoever has the task can't do that for themselves, unless they are the owner. It stays on record.
* What is there is looked at once, when the task is finished. A photo that is erased later reopens nothing.
* Whoever may fix a stuck request can still settle the step without them, with a note that stays on record.
"""
from __future__ import annotations

import re

from .rooms import text
from .sight import person

MANY = 20
LONGEST = 200
_BULLET = re.compile(r"^\s*(?:[-*•–]|\[ ?\]|\d{1,2}[.)])\s+(?=\S)")


def checked(points) -> list[str]:
    """The points as they are kept. An empty list means there are none."""
    if points is None:
        return []
    if not isinstance(points, list) or len(points) > MANY:
        raise ValueError(f"points must be a list of at most {MANY}")
    out = [" ".join(text(p, LONGEST).split()) for p in points]
    if len({p.casefold() for p in out}) < len(out):
        raise ValueError("a point is there twice")
    return out


def yes_or_no(photo) -> bool:
    if photo is not None and not isinstance(photo, bool):
        raise ValueError("photo must be true or false")
    return bool(photo)


def split(words: str) -> tuple[str, list[str]]:
    """What stands before a list at the end of a message, and the list. Without a clear list: the words as they are, []."""
    lines = [line for line in words.splitlines() if line.strip()]
    first = next((i for i, line in enumerate(lines) if _BULLET.match(line)), 0)
    if not first or not all(_BULLET.match(line) for line in lines[first:]):
        return words, []
    try:
        points = checked([_BULLET.sub("", line) for line in lines[first:]])
    except ValueError:
        return words, []
    return "\n".join(lines[:first]).rstrip(" :-"), points


def asked(events: list[dict], step_id: str) -> dict | None:
    """The newest hand-out of this step, if it asks for points or a photo."""
    data = next((e["data"] for e in reversed(events) if e["step_id"] == step_id and e["kind"] == "step_waiting"), {})
    return data if data.get("points") or data.get("photo") else None


def proof(engine, case_id: str, step_id: str, events: list[dict] | None = None, also: str | None = None) -> dict | None:
    """How far it is: {step, points: [{n, text, done, by, at}], photo, photos: [ids of the originals],
    without: who let it go without a photo}. None when the step
    asks for neither. Photos count from whoever has or had the task, whoever finished it, and `also`."""
    events = engine.journal(case_id) if events is None else events
    want = asked(events, step_id)
    if want is None:
        return None
    given = [e for e in events if e["step_id"] == step_id and e["kind"] == "step_waiting"]
    holders = {e["data"].get("assignee") for e in given} | {also}
    holders |= {e["actor"] for e in events if e["step_id"] == step_id and e["kind"] == "step_succeeded"}
    ticks, added, without = {}, [], None
    for e in events:
        if e["kind"] == "point_ticked" and e["step_id"] == step_id:
            ticks[e["data"]["n"]] = e if e["data"]["done"] else None
        elif e["kind"] == "photo_not_needed" and e["step_id"] == step_id:
            without = e["actor"]
        elif e["kind"] == "original_added" and e["n"] > given[0]["n"] and e["actor"] in holders and e["data"].get("what") == "picture":
            added.append(e["data"]["original"])
    ended = next((e["n"] for e in reversed(events) if e["step_id"] == step_id and e["kind"] in ("step_succeeded", "step_skipped")), None)
    if ended is not None:  # what was added later belongs to a later step
        before = {e["data"]["original"] for e in events if e["kind"] == "original_added" and e["n"] < ended}
        added = [a for a in added if a in before]
    if added:
        kept = {r["original_id"] for r in engine.store.all("SELECT original_id FROM originals WHERE tenant = ? AND case_id = ? AND erased_at IS NULL",
                                                           (engine.tenant, case_id))}
        added = [a for a in added if a in kept]
    points = []
    for n, words in enumerate(want.get("points") or [], 1):
        t = ticks.get(n)
        points.append({"n": n, "text": words, "done": t is not None, "by": person(t and t["actor"]), "at": t and t["ts"]})
    return {"step": step_id, "points": points, "photo": bool(want.get("photo")), "photos": added, "without": person(without)}


def wants_photo(engine, case_id: str, user_id: str) -> bool:
    """Does this person have a task here that can't be finished without a photo?"""
    return any(t["status"] == "waiting" and engine.assignee(case_id, t["step_id"]) == user_id
               and (asked(engine.journal(case_id), t["step_id"]) or {}).get("photo") for t in engine.tasks(case_id))


def need(engine, case_id: str, step_id: str, actor: str) -> None:
    """Refuse to finish a step while something it asks for is missing."""
    p = proof(engine, case_id, step_id, also=actor)
    if p is None:
        return
    left = sum(not x["done"] for x in p["points"])
    if left:
        raise ValueError(f"tick every point first; {left} {'is' if left == 1 else 'are'} left")
    if p["photo"] and not p["photos"] and not p["without"]:
        raise ValueError("add a photo of the work first. If that can't be done, whoever asked for this can let it go without one")


def no_photo(engine, case_id: str, step_id: str, by: str) -> None:
    """The caller checks that `by` may."""
    with engine.store.tx():
        engine.store.one(engine.store.lock_case_sql(), (case_id,))
        task = engine.store.one("SELECT status FROM tasks WHERE case_id = ? AND step_id = ?", (case_id, step_id))
        p = proof(engine, case_id, step_id)
        if not task or task["status"] != "waiting" or not (p and p["photo"]):
            raise ValueError("this task needs no photo now")
        if not p["without"]:
            engine._append(case_id, "photo_not_needed", step_id, {}, by)


def under_way(engine, case_id: str) -> list[dict]:
    """How far the tasks that wait now are."""
    events = engine.journal(case_id)
    found = [proof(engine, case_id, t["step_id"], events) for t in engine.tasks(case_id) if t["status"] == "waiting"]
    return [p for p in found if p]


def tick(engine, case_id: str, step_id: str, n, done, by: str) -> None:
    """The caller checks that `by` may."""
    if type(n) is not int or not isinstance(done, bool):
        raise ValueError("say which point, and whether it is done")
    with engine.store.tx():
        engine.store.one(engine.store.lock_case_sql(), (case_id,))
        task = engine.store.one("SELECT status FROM tasks WHERE case_id = ? AND step_id = ?", (case_id, step_id))
        p = proof(engine, case_id, step_id)
        if not task or task["status"] != "waiting" or p is None:
            raise ValueError("this task has no points to tick now")
        if not 1 <= n <= len(p["points"]):
            raise ValueError("there is no such point")
        if p["points"][n - 1]["done"] != done:
            engine._append(case_id, "point_ticked", step_id, {"n": n, "done": done}, by)
