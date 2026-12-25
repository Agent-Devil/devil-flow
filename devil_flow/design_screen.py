"""The part of the screen where a named person reads a finished design and lets it go live, or says no.

  GET  /app/data              "designs": the designs this person may decide on
  POST /app/design/approve    {proposal_id, seen}
  POST /app/design/decline    {proposal_id, seen, note}

The steps shown come from the flow itself (architect/render.py), not from the AI's own summary, so the page cannot
describe something the flow does not do. ``seen`` is the fingerprint of what was on the page: a design that changed
meanwhile is refused. Every other rule (who may approve, that the one who asked may not, what must be connected
first) is in architect/desk.py.
"""
from __future__ import annotations

import re

from .architect.checks import action_for
from .architect.company import Company
from .architect.core import Architect
from .architect.desk import ArchitectDesk, DeskError, fingerprint
from .architect.render import _step_line
from .discovery.service import Discovery
from .flow import parse_flow, topo_order


def _open(session) -> tuple[ArchitectDesk, Company | None]:
    engine = session.engine_for("approve")
    profile = (Discovery(engine.store, session.user.tenant, None, engine.clock)._get("handover") or {}).get("profile")
    return ArchitectDesk(engine, Architect(None)), Company(profile, engine.registry) if profile else None


def data(session) -> list[dict]:
    if not session.can("approve"):
        return []
    desk, company = _open(session)
    if company is None or session.user.user_id not in company.go_live_approvers:
        return []
    keys = desk.engine.secrets.names(session.user.tenant)
    return [_card(p, company, keys, session.user.user_id) for p in desk.list(session.user.tenant, "ready_for_approval")]


def approvers(company: Company, proposal: dict) -> list[str]:
    """Who can still approve this one: nobody approves what they asked for."""
    return [a for a in company.go_live_approvers if a != proposal["asked_by"]]


def _card(p: dict, company: Company, keys: list[str], me: str) -> dict:
    d, flow = p["design"], parse_flow(p["design"]["flow"])
    ran = d["practice"]
    asks = any(s.type == "approval.gate" for s in flow.steps.values())
    order = topo_order(flow)
    return {
        "proposal_id": p["proposal_id"], "seen": fingerprint(d["flow"]), "title": d["flow"].get("name") or flow.flow_id.replace("_", " "),
        "summary": d["summary"], "asked_by": p["asked_by"], "own": p["asked_by"] == me, "steps": _steps(flow, order, company),
        "practice": [_would(w) for w in ran["approved"]], "asks": asks, "refused": [_would(w) for w in ran["refused"]] if asks else [],
        "not_tried": [f"Step {order.index(s) + 1}" for s in ran["never_ran"]],
        "starts_from": [t["meaning"] or t["name"] for t in d["trigger_fields"]],
        "risks": [f"{r['risk']} {r['prevent']}".strip() for r in d.get("risks") or []],
        "designs": [f"{x['what']}: {x['brief']}" for x in d.get("designs") or []],
        "assumed": d["assumptions"], "check": d["could_not_do"] + d["unchecked"],
        "connect_first": company.setup_needed(set(d["uses"]), keys),
    }


def _steps(flow, order: list[str], company: Company) -> list[str]:
    out = []
    for sid in order:
        step = flow.steps[sid]
        uses = action_for(step, company)[0] if company.registry.get(step.type).connector else None
        when = [_condition(e, flow, order) for e in flow.incoming(sid) if e.when]
        out.append(_plain(_step_line(step, company, uses)) + (f" ({'; '.join(when)})" if when else ""))
    return out


def _condition(edge, flow, order: list[str]) -> str:
    n, rule = order.index(edge.src) + 1, edge.when.lstrip("=").strip()
    if flow.steps[edge.src].type == "approval.gate" and rule in (f"{edge.src}.approved", f"not {edge.src}.approved"):
        return f"only if step {n} is {'refused' if rule.startswith('not') else 'approved'}"
    return f"after step {n}, only if {rule}"


def _plain(text: str) -> str:
    """``{{ lead.name }}`` -> [name]; no bold marks."""
    text = re.sub(r"\{\{\s*(.+?)\s*\}\}", lambda m: f"[{m[1].split('.')[-1].replace('_', ' ')}]" if re.fullmatch(r"[\w.]+", m[1])
                  else f"[{m[1]}]", text)
    return text.replace("**", "")


def _would(w: dict) -> str:
    sent = w["with"]
    if isinstance(sent, dict) and set(sent) >= {"to", "text"}:
        return f"Message {sent['to']}: \"{sent['text']}\""
    if isinstance(sent, dict):
        sent = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in sent.items())
    return f"{(w['system'] + ': ') if w['system'] else ''}{w['does']}. {sent}"


def act(session, what: str, body: dict) -> dict:
    desk, company = _open(session)
    tenant, me = session.user.tenant, session.user.user_id
    if company is None:
        raise DeskError("no such proposal")
    if me not in company.go_live_approvers:
        raise DeskError(f"{me} may not decide on designs; ask {' or '.join(company.go_live_approvers)}")
    proposal_id, seen, note = str(body.get("proposal_id")), body.get("seen"), str(body.get("note") or "").strip()
    if what == "approve":
        p = desk.approve(tenant, proposal_id, seen, company, me, note)
        return {"ok": True, "flow": p["published"]["flow"]}
    if what != "decline":
        raise ValueError("no such action")
    p = desk.get(tenant, proposal_id)
    if p["status"] != "ready_for_approval" or seen != fingerprint(p["design"]["flow"]):
        raise DeskError("this design changed after you opened it; look at it again first")
    if not note:
        raise DeskError("say why, so the next design can do better")
    desk.decline(tenant, proposal_id, me, note)
    return {"ok": True}
