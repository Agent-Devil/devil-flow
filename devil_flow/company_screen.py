"""The part of the screen that takes a new client from interviews to a running flow.

  GET  /app/data                  "company": what this person may see of it (None for everyone but the two below)
  POST /app/company/make_list     our team: build the problem list from the interviews
  POST /app/company/show_list     our team: the list was read, the owner may see it
  POST /app/company/answer        our team: answer a question that staff could not
  POST /app/company/try_again     our team: start a stuck step again
  POST /app/company/pick          the owner: work on this problem

The owner sees no list until our team has read it, because staff are promised that. The owner never sees who said no,
who is stuck or who told us what. The rules for that are in discovery/; this file only words them for a person.
"""
from __future__ import annotations

from . import connect_screen, design_screen
from .discovery.handover import Handover
from .discovery.report import _num
from .discovery.service import NotAllowed, Viewer
from .errors import AccessDenied

OVER = ("declined", "cannot_build", "failed_checks")  # the owner may pick the same problem again
STATUS = {"allowed": "Not invited yet", "to_ask": "Invitation goes out soon", "asked": "Invited, no time yet",
          "booked": "Booked", "ready": "Has the link, not started", "connected": "In the interview", "done": "Finished",
          "postponed": "Asked us to come back later", "declined": "Said no", "needs_person": "Needs our help"}


def _open(session, viewer_kind: str) -> tuple[Handover, Viewer]:
    engine = session.engine_for("interviews" if viewer_kind == "team" else "pick")
    return Handover(engine, session.user.tenant), Viewer(viewer_kind, session.user.user_id)


# -------------------------------------------------------------------- what the page shows

def data(session) -> dict | None:
    kind = "team" if session.can("interviews") else "owner" if session.can("pick") else None
    if not kind:
        return None
    h, viewer = _open(session, kind)
    if not h.discovery._get("company"):
        return None
    now = h.progress(viewer)
    for p in now["picked"]:
        if p["stage"] == "approval":
            p["waits_for"] = design_screen.approvers(h.company(), h.desk.get(h.tenant, p["proposal_id"]))
        elif p["stage"] == "live":
            p["connected"] = bool(connect_screen.started_by(h.engine, h.tenant, p["flow"])) or p["cases"] > 0
    shown = _shown(h)
    out = {"team": kind == "team", "interviews": now["interviews"], "picked": now["picked"], "shown": shown,
           "up_to_date": now["problems"]["up_to_date"], "problems": []}
    if now["problems"]["made"] and (shown or kind == "team"):
        out["problems"] = _problems(h, viewer, now["picked"])
    if kind == "owner":
        out["people"] = h.booking.overview(viewer)
        return out
    return {**out, "ready": bool(h.discovery._get("handover")), "profile": now["profile"], "making": h.list_wanted(),
            "ignored": _ignored(h), "running": connect_screen.data(session), "new_records": now["map"]["new_records"],
            "version": h.discovery._version("problems"), "people": _people(h, viewer), "care": _care(h, viewer, now),
            "stuck": [{**s, "what": _job(s["job"], now["picked"])} for s in now["stuck"]]}


def _shown(h: Handover) -> bool:
    """Whether our team has passed on the newest list."""
    seen = h.discovery._get("list_shown")
    return bool(seen) and seen["version"] == h.discovery._version("problems")


def _ignored(h: Handover) -> bool:
    """Whether the list was asked for a while ago and no worker has started on it, as on a server without a Claude key."""
    job, asked = h.discovery._get("handover_job", "list"), h.discovery._get("list_wanted")
    return h.list_wanted() and job == {"tries": 0, "next_at": 0} and asked.get("at", 0) < h.clock.now() - 10 * 60


def _problems(h: Handover, viewer: Viewer, picked: list[dict]) -> list[dict]:
    found = h.discovery.see_problems(viewer)
    busy = {p["problem_id"] for p in picked if p["stage"] not in OVER}
    return [{
        "id": p["id"], "name": p["name"], "suggested": p["id"] == found["suggested_start"], "taken": p["id"] in busy,
        "sum": _cost(p), "says": p["pain_points"],
        "facts": {k: v for k, v in {
            "department": ", ".join(p["departments"]),
            "most time goes to": "; ".join(p["slowest_steps"]),
            "money lost": f"{_rupees(p['losses_per_month_inr'])} a month" if p["losses_per_month_inr"]["high"] else "",
            "suits automation": f"{p['fit'].capitalize()}. {p['fit_reason']}",
            "risk": f"{p['risk'].capitalize()}. {p['risk_reason']}",
            "a person keeps": "; ".join(p["keep_a_person_for"]),
            "still to settle": " ".join(p["settle_first"]),
            "not known": "; ".join(p["missing"]),
            "our guess": "; ".join(p["assumed"]),
        }.items() if v},
    } for p in found["problems"] + found["not_enough_numbers"]]


def _cost(p: dict) -> str:
    if not p["known"]:
        return "Nobody could give enough numbers to say what this costs."
    hours = p["hours_per_month"]
    return f"About {_rupees(p['cost_per_month_inr'])} a month" + (f" and {_num(hours)} hours of work" if hours["high"] else "")


def _rupees(r: dict) -> str:
    """Two figures only, because these are estimates, with commas the Indian way: ₹1,70,000."""
    low, high = (_indian(int(float(f"{r[k]:.2g}"))) for k in ("low", "high"))
    return low if low == high else f"{low} to {high}"


def _indian(n: int) -> str:
    head, tail = str(n)[:-3], str(n)[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return "₹" + tail


def _people(h: Handover, viewer: Viewer) -> list[dict]:
    rows = h.booking.overview(viewer)["people"]
    talked = {r["person_id"] for r in h.store.all(
        "SELECT person_id FROM discovery_interviews WHERE tenant = ? AND status = 'closed'", (h.tenant,))}
    booked = {r["person_id"] for r in rows}
    out = [{"name": r["name"], "status": STATUS.get(r["status"], r["status"]),
            "time": r["time"] if r["status"] in ("booked", "ready") else None, "help": r["status"] == "needs_person",
            "why": r["why"] if r["status"] == "needs_person" else None,
            "last_words": r["last_words"] if r["status"] == "needs_person" else None,
            "send_error": r["send_error"]} for r in rows]
    for p in h.discovery._need("company")["people"]:
        if p["id"] not in booked:
            out.append({"name": p["name"], "status": STATUS["done"] if p["id"] in talked else "Has not agreed to messages yet"})
    return sorted(out, key=lambda p: not (p.get("help") or p.get("send_error")))


def _care(h: Handover, viewer: Viewer, now: dict) -> list[str]:
    """What to look at before the owner sees the list."""
    if not now["map"]["made"]:
        return []
    m = h.discovery.see_map(viewer)
    guess = [o["name"] for o in m["operations"] if o["may_reveal_who"]]
    out = [f"The owner may guess who complained, because only one person told us about: {'; '.join(guess)}."] if guess else []
    out += [f"Reported to us, and not shown to the owner: {f['text']}" for f in m["flags"]
            if not h.discovery._get("released_flag", f["id"])]
    return out


def _job(job: str, picked: list[dict]) -> str:
    what, _, rest = job.partition(":")
    if what == "record":
        return "Writing up an interview"
    if what == "list":
        return "Making the problem list"
    name = next((p["name"] for p in picked if rest.startswith(p["proposal_id"] or p["problem_id"]) or rest == p["problem_id"]), "a problem")
    return f"Designing: {name}"


# -------------------------------------------------------------------- what the buttons do

def act(session, what: str, body: dict) -> dict:
    h, viewer = _open(session, "owner" if what == "pick" else "team")
    try:
        if what == "make_list":
            h.ask_for_list(viewer.name)
        elif what == "show_list":
            if body.get("version") != h.discovery._version("problems") or not h.progress(viewer)["problems"]["up_to_date"]:
                raise ValueError("the list changed after you opened it; read it again first")
            h.discovery._put("list_shown", {"version": body["version"], "by": viewer.name})
        elif what == "answer":
            if not isinstance(body.get("answer"), str) or not body["answer"].strip():
                raise ValueError("write the answer first")
            h.wingman.answer_for(str(body.get("question_id")), body["answer"].strip())
        elif what == "try_again":
            h.try_again(str(body.get("job")))
        elif what == "pick":
            _pick(h, viewer, body.get("problem_id"))
        else:
            raise ValueError("no such action")
    except NotAllowed as e:
        raise AccessDenied(str(e)) from e
    except LookupError as e:
        raise ValueError(str(e.args[0] if e.args else e)) from e
    return {"ok": True}


def _pick(h: Handover, viewer: Viewer, problem_id) -> None:
    if not _shown(h):
        raise ValueError("the list is not ready yet")
    if any(p["problem_id"] == problem_id and p["stage"] not in OVER for p in h.progress(viewer)["picked"]):
        raise ValueError("this one is already being worked on")
    h.discovery.pick(str(problem_id), viewer)
