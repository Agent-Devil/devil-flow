"""Whoever asks hears how it ended: yes, no, nobody answered, stuck, cancelled or done.

| what       | when                                                                                      |
| yes, no    | the people who decide have settled it                                                     |
| passed_on  | nobody answered in time, so someone else was asked                                        |
| no_answer  | nobody answered in time and there is no one left to ask                                   |
| held_up    | a step is stuck; the asker hears that much and never the error                            |
| cancelled  | someone else cancelled it                                                                 |
| done       | it ended without a yes or no, and another person had a part in it, or it had been held up |

Every ending goes into `news`, the person's own list in the app. The row holds no text: the words are looked up when
the person reads it, so nothing is left behind here when a request is erased. Someone with an address in
config.people also gets a message there, except when the flow is about to tell them the yes or no in its own words.

A message about a private request leaves the building without a word of what it is about.
"""
from __future__ import annotations

from .engine import new_id
from .sight import ASKER, PRIVATE_TITLE, person
from .store import loads

PRIVATE_REQUEST = "A private request is waiting for you. Open the app to read it."
PRIVATE_TASK = "A task about a private request is waiting for you. Open the app to read it."
PRIVATE_NEWS = "There is news about a private request. Open the app to read it."
WORDS = {
    "yes": "{by} said yes: {title}", "no": "{by} said no: {title}",
    "passed_on": "No answer yet, so someone else was asked: {title}",
    "no_answer": "Nobody answered in time: {title}",
    "held_up": "Held up: {title}", "cancelled": "{by} cancelled this: {title}", "done": "Done: {title}"}


def quiet(body: dict) -> dict:
    """What may be sent about a private request. The buttons go too: nobody should decide on something they can't read."""
    if body.get("kind") == "tally_post":  # for a machine; a kind nobody thought of here is for a person and says nothing
        return body
    text = {"approval_request": PRIVATE_REQUEST, "human_task": PRIVATE_TASK}.get(body.get("kind"), PRIVATE_NEWS)
    return {"kind": body.get("kind"), "text": text, **{k: body[k] for k in ("approval_id", "idem_key") if k in body}}


def askers(store, case_id: str) -> list[str]:
    """The people who asked for this. A timer or a website form ("timer:daily") is not a person."""
    rows = store.all(f"SELECT DISTINCT user_id FROM case_people WHERE case_id = ? AND part IN ({', '.join('?' * len(ASKER))}) "
                     "ORDER BY user_id", (case_id, *ASKER))
    return [r["user_id"] for r in rows if ":" not in r["user_id"]]


def tell(engine, case_id: str, what: str, by: str | None = None, event: int | None = None, skip: tuple | set = ()) -> None:
    """Tell the askers. Call it in the transaction that makes it true. `event` is the journal entry that says
    why (the newest one if left out); `skip` names people who get no message outside the app."""
    store = engine.store
    case = engine.case(case_id)
    if case["dry_run"]:
        return
    event = event or case["last_n"]
    for who in askers(store, case_id):
        last = _last(store, case_id, who)
        if who == by or (what == last and what == "held_up"):
            continue
        store.run("INSERT INTO news (tenant, news_id, user_id, case_id, what, by_user, event_n, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                  (case["tenant"], new_id("news"), who, case_id, what, by, event, engine.clock.now()))
        to = ((case["config"] or {}).get("people") or {}).get(who)
        if to and who not in skip:
            text = WORDS[what].format(by=by, title=_title(engine, case))
            reason = _reason(engine, case_id, what, event)
            engine.enqueue_message(case_id, to.get("channel", "console"), to.get("address", who),
                                   {"kind": "notice", "text": f"{text} ({reason})" if reason else text})


def finished(engine, case_id: str) -> None:
    """The case is through. Whoever has heard no yes or no about it hears that it is done."""
    others = {r["user_id"] for r in engine.store.all(
        "SELECT user_id FROM case_people WHERE case_id = ? AND part IN ('decides', 'does')", (case_id,))}
    who = askers(engine.store, case_id)
    last = {_last(engine.store, case_id, w) for w in who}
    if who and not last & {"yes", "no"} and (last - {None} or others - set(who)):
        tell(engine, case_id, "done")


def told_by_the_flow(flow, step_id: str, edges: dict, who: list[str]) -> set[str]:
    """The askers this flow tells itself, in a message step on the way it takes from here."""
    maker = flow.steps[step_id].params.get("maker")
    ahead, todo = set(), [dst for dst, taken in edges.items() if taken]
    while todo:
        sid = todo.pop()
        if sid not in ahead:
            ahead.add(sid)
            todo += [e.dst for e in flow.outgoing(sid)]
    to = {flow.steps[s].params.get("to") for s in ahead if flow.steps[s].type == "notify.message"}
    return set(who) if to & ({maker, "=case.started_by"} - {None}) else to & set(who)


def _last(store, case_id: str, who: str) -> str | None:
    row = store.one("SELECT what FROM news WHERE case_id = ? AND user_id = ? ORDER BY created_at DESC, event_n DESC LIMIT 1", (case_id, who))
    return row["what"] if row else None


def _title(engine, case: dict) -> str:
    """The question that was asked, or the flow's name."""
    row = engine.store.one("SELECT request FROM approvals WHERE case_id = ? ORDER BY deadline DESC LIMIT 1", (case["case_id"],))
    return (loads(row["request"]).get("message") if row else None) or case["flow_id"].replace("_", " ")


def _reason(engine, case_id: str, what: str, event: int) -> str | None:
    """What the person who said yes or no, or cancelled, wrote with it."""
    if what not in ("yes", "no", "cancelled"):
        return None
    data = loads(engine.store.one("SELECT data FROM journal WHERE case_id = ? AND n = ?", (case_id, event))["data"])
    return data.get("reason") if what == "cancelled" else data.get("note")


class News:
    """One person's own list. `sight` decides what they may still read about each case."""

    def __init__(self, engine, user, sight):
        self.engine, self.store, self.user, self.sight = engine, engine.store, user, sight

    def list(self, unseen: bool = False, limit: int = 50) -> list[dict]:
        rows = self.store.all("SELECT news_id, case_id, what, by_user, event_n, created_at, seen_at FROM news WHERE tenant = ? AND user_id = ? "
                              + ("AND seen_at IS NULL " if unseen else "") + "ORDER BY created_at DESC, event_n DESC, news_id LIMIT ?",
                              (self.user.tenant, self.user.user_id, limit))
        levels = self.sight.levels(r["case_id"] for r in rows)
        out = []
        for r in rows:
            level = levels.get(r["case_id"])
            out.append({"id": r["news_id"], "case_id": r["case_id"], "what": r["what"], "by": person(r["by_user"]), "at": r["created_at"],
                        "title": self.sight.title(r["case_id"], level) if level else PRIVATE_TITLE,
                        "note": _reason(self.engine, r["case_id"], r["what"], r["event_n"]) if level else None, "seen": r["seen_at"] is not None})
        return out

    def seen(self, ids: list[str]) -> int:
        """Mark this person's own news as read. Returns how many were new."""
        return sum(self.store.run("UPDATE news SET seen_at = ? WHERE tenant = ? AND user_id = ? AND news_id = ? AND seen_at IS NULL",
                                  (self.engine.clock.now(), self.user.tenant, self.user.user_id, i)) for i in dict.fromkeys(ids))
