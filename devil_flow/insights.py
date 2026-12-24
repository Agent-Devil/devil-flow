"""HTTP routes and commands for the savings report and corrections. Every one names its client.

  GET  /savings?tenant=&month=YYYY-MM[&format=json|html|md]   the owner's report
  POST /savings/baselines      {tenant, flow, by, baseline, effective_from?}   flow "*" = client-wide settings
  GET  /corrections?tenant=[&skill=][&status=active|replaced|retired|all]
  POST /corrections            {tenant, case_id, skill, answer, actor, why}
  POST /corrections/{id}/retire  {tenant, actor, reason}
  POST /flows/check            {flow document}   run past corrections against a new version, publish nothing

With a person's token the same routes work for that person's own client. Managers, owners and engineers may read, add
and retire corrections, each only for cases they see in full (sight.py), owners and engineers see the savings report, and only
engineers enter baselines or check a flow. Their name comes from the token.
"""
from __future__ import annotations

import json
import re

from .learning import Learning, ReleaseBlocked, release
from .savings import Savings, narrate, to_html, to_markdown


def _own(eng, named: dict):
    """The engine locked to the client that was named."""
    return eng.for_tenant(named.get("tenant") or "")


def route(eng, method: str, path: str, q: dict, body: dict):
    """(status, content, content type) for a route of ours, or None."""
    if path == "/savings" and method == "GET":
        rep = Savings(_own(eng, q)).report(q.get("tenant", ""), q.get("month", ""))
        kind = q.get("format", "json")
        if kind == "html":
            return 200, to_html(rep), "text/html"
        if kind == "md":
            return 200, to_markdown(rep), "text/markdown"
        return 200, {**rep, "summary": narrate(rep)}, "application/json"
    if path == "/savings/baselines" and method == "POST":
        bid = Savings(_own(eng, body)).set_baseline(body["tenant"], body["flow"], body["baseline"], body["by"], body.get("effective_from"))
        return 201, {"baseline_id": bid}, "application/json"
    if path == "/corrections" and method == "GET":
        status = q.get("status", "active")
        rows = Learning(_own(eng, q)).corrections(q.get("tenant", ""), q.get("skill"), None if status == "all" else status)
        return 200, {"corrections": rows}, "application/json"
    if path == "/corrections" and method == "POST":
        cid = Learning(_own(eng, body)).correct(body["tenant"], body["case_id"], body["skill"], body["answer"], body["actor"], body["why"])
        return 201, {"correction_id": cid}, "application/json"
    m = re.fullmatch(r"/corrections/(cor_[0-9a-f]+)/retire", path)
    if m and method == "POST":
        Learning(_own(eng, body)).retire(body["tenant"], m[1], body["actor"], body["reason"])
        return 200, {"ok": True}, "application/json"
    if path == "/flows/check" and method == "POST":
        return 200, Learning(eng).check_release(body), "application/json"
    return None


PERSON_MAY = {("GET", "/savings"): "savings", ("POST", "/savings/baselines"): "build", ("GET", "/corrections"): "fix",
              ("POST", "/flows/check"): "build"}


def person_route(session, method: str, path: str, q: dict, body: dict):
    """The same routes for a logged-in person: the role is checked, and the client and name are theirs."""
    fixing = method == "POST" and re.fullmatch(r"/corrections(/cor_[0-9a-f]+/retire)?", path)
    action = "fix" if fixing else PERSON_MAY.get((method, path))
    if action is None:
        return None
    eng, me = session.engine_for(action), {"tenant": session.user.tenant}
    if path != "/flows/check":
        body = {**body, **me, "actor": session.user.user_id, "by": session.user.user_id}
    if fixing:
        retired = re.fullmatch(r"/corrections/(cor_[0-9a-f]+)/retire", path)
        row = eng.store.one("SELECT case_id FROM corrections WHERE correction_id = ? AND tenant = ?", (retired[1], me["tenant"])) if retired else body
        if row:
            session.need_full(row["case_id"])
    answer = route(eng, method, path, {**q, **me}, body)
    if path == "/flows/check":  # it replays private cases too; about those a person hears only whether they passed
        return answer[0], session.readable_report(answer[1]), *answer[2:]
    if action == "fix" and not fixing:
        rows = answer[1]["corrections"]
        levels = session.sight.levels(r["case_id"] for r in rows)
        answer[1]["corrections"] = [r for r in rows if levels.get(r["case_id"]) == "full"]
    return answer


# ------------------------------------------------------------------------------ commands

def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def add_commands(add, make_engine) -> None:
    def savings(a):
        rep = Savings(_own(make_engine(a), vars(a))).report(a.tenant, a.month)
        text = {"md": to_markdown, "html": to_html, "json": lambda r: json.dumps(r, indent=2, ensure_ascii=False)}[a.format](rep)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as fh:
                fh.write(text)
            print(f"wrote {a.out}")
        else:
            print(text)

    def baseline(a):
        s = Savings(_own(make_engine(a), vars(a)))
        for flow_id, doc in _load(a.file).items():
            print(f"{flow_id}: {s.set_baseline(a.tenant, flow_id, doc, a.by)}")

    def corrections(a):
        learning = Learning(_own(make_engine(a), vars(a)))
        learning.harvest(a.tenant)
        for c in learning.corrections(a.tenant, status=None if a.all else "active"):
            print(f"{c['correction_id']}  {c['status']:<8} {c['skill']}: {json.dumps(c['about'], ensure_ascii=False)} -> "
                  f"{json.dumps(c['answer'], ensure_ascii=False)}  ({c['why']})")

    def correct(a):
        print(Learning(_own(make_engine(a), vars(a))).correct(a.tenant, a.case, a.skill, json.loads(a.answer), a.actor, a.why))

    def retire(a):
        Learning(_own(make_engine(a), vars(a))).retire(a.tenant, a.correction, a.actor, a.why)
        print("retired")

    def check(a):
        rep = Learning(make_engine(a)).check_release(_load(a.flow))
        print(f"{rep['passed']} of {len(rep['tests'])} past corrections pass")
        for t in rep["tests"]:
            if not t["ok"]:
                print(f"  {t['reason']}")
        if not rep["ok"]:
            raise SystemExit(1)

    sp = add("savings", savings, "the owner's report of time and money saved in a month")
    sp.add_argument("--tenant", required=True)
    sp.add_argument("--month", required=True, help="YYYY-MM")
    sp.add_argument("--format", choices=["md", "html", "json"], default="md")
    sp.add_argument("--out")
    sp = add("baseline", baseline, "record how long work took by hand (JSON file: flow id -> baseline)")
    sp.add_argument("file")
    sp.add_argument("--tenant", required=True)
    sp.add_argument("--by", required=True)
    sp = add("corrections", corrections, "list a client's saved fixes")
    sp.add_argument("--tenant", required=True)
    sp.add_argument("--all", action="store_true", help="also show replaced and retired ones")
    sp = add("correct", correct, "say a finished case got the wrong answer")
    sp.add_argument("case")
    sp.add_argument("skill")
    sp.add_argument("--answer", required=True, help="the right answer as JSON")
    sp = _who(sp)
    sp = add("retire", retire, "stop using a saved fix")
    sp.add_argument("correction")
    sp = _who(sp)
    sp = add("check", check, "run past corrections against a new flow version without publishing it")
    sp.add_argument("flow")


def _who(sp):
    sp.add_argument("--tenant", required=True)
    sp.add_argument("--actor", required=True)
    sp.add_argument("--why", required=True)
    return sp


__all__ = ["route", "person_route", "add_commands", "release", "ReleaseBlocked"]
