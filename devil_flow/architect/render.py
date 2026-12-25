"""A proposal as a page a person can read. The steps are written from the flow itself, not from the model's
summary, so the page cannot describe something the flow does not do."""
from __future__ import annotations

import json

from ..flow import parse_flow, topo_order
from .checks import action_for
from .company import Company

HEAD = {"questions": "Questions before I can design this", "cannot_build": "This can't be built yet",
        "draft": "Draft ready for your approval", "failed": "I could not make a safe draft"}


def _step_line(step, company: Company, uses: str | None) -> str:
    p = step.params
    if step.type == "approval.gate":
        who = [a for b in p["policy"]["bands"] for a in b["approvers"]]
        return f"**{' or '.join(dict.fromkeys(who))} approves.** Asked: \"{p['message']}\""
    if step.type == "human.task":
        return f"**{p['assignee']} does by hand:** {p['title']}"
    if step.type == "notify.message":
        to = p["to"] if p["to"] in company.people else f"someone outside ({p['to'].lstrip('=')})"
        return f"Send a message to {to}: \"{p['text']}\""
    if step.type == "core.claim_keys":
        return "Stop if this was already handled (" + ", ".join(str(k).lstrip("=") for k in p["keys"]) + ")"
    if uses:
        return f"{company.actions[uses]['system']}: {company.actions[uses].get('does', uses)}"
    return step.name or company.registry.get(step.type).description


def step_lines(flow_doc: dict, company: Company) -> list[str]:
    """What happens, without the conditions."""
    flow = parse_flow(flow_doc)
    return [_step_line(s, company, action_for(s, company)[0] if company.registry.get(s.type).connector else None).replace("**", "")
            for s in (flow.steps[sid] for sid in topo_order(flow))]


def to_markdown(design: dict, company: Company, setup_needed: list[str] | None = None) -> str:
    out = [f"# {HEAD[design['outcome']]}", "", design["summary"], ""]

    def bullets(title, items):
        if items:
            out.extend([f"## {title}", "", *[f"- {i}" for i in items], ""])

    bullets("Please answer", [q["question"] for q in design["questions"]] if design["outcome"] == "questions" else [])
    plan = design.get("plan") or {}
    if design["outcome"] == "draft":
        bullets("The plan", [f"{label}: {plan[k]}" for k, label in (("what", "What"), ("how", "How"), ("why", "Why this way"))
                             if plan.get(k)])
    bullets("What is missing", [f"{m['need']}: {m['why']} Until then: {m['until_then']}" for m in design["missing"]])
    bullets("This may cause a problem", [f"{r['risk']} {r['prevent']}".strip() for r in design.get("risks") or []])
    bullets("What went wrong", design["problems"])
    if design["outcome"] == "draft":
        flow = parse_flow(design["flow"])
        order = topo_order(flow)
        numbers = {sid: i for i, sid in enumerate(order, 1)}
        out.extend(["## Steps", ""])
        for sid in order:
            step = flow.steps[sid]
            st = company.registry.get(step.type)
            uses = action_for(step, company)[0] if st.connector else None
            conds = [f"after step {numbers[e.src]}, only if `{e.when.lstrip('=')}`" for e in flow.incoming(sid) if e.when]
            out.append(f"{numbers[sid]}. {_step_line(step, company, uses)}" + (f" ({'; '.join(conds)})" if conds else ""))
        out.append("")
        practice = design["practice"]
        nothing = ["change nothing outside and message nobody"]
        has_gate = any(s.type == "approval.gate" for s in flow.steps.values())
        bullets(f"Practice run: {'if approved, ' if has_gate else ''}it would",
                [_would(w) for w in practice["approved"]] or nothing)
        if has_gate:
            bullets("Practice run: if refused, it would", [_would(w) for w in practice["refused"]] or nothing)
        bullets("Not covered by the practice run", [f"step {numbers[s]} ({s})" for s in practice["never_ran"]])
        bullets("Starts from this information", [f"{t['name']}: {t['meaning']}" for t in design["trigger_fields"]])
    bullets("Pages and screens for the Designer to make", [f"{x['what']}: {x['brief']}" for x in design.get("designs") or []])
    bullets("I assumed", design["assumptions"])
    bullets("Not done, or needs a check by eye", design["could_not_do"] + design["unchecked"])
    bullets("To connect before it can go live", setup_needed or [])
    return "\n".join(out).rstrip() + "\n"


def _would(w: dict) -> str:
    if isinstance(w["with"], dict) and set(w["with"]) >= {"to", "text"}:
        return f"message {w['with']['to']}: \"{w['with']['text']}\""
    return f"{(w['system'] + ': ') if w['system'] else ''}{w['does']} with `{json.dumps(w['with'], ensure_ascii=False)}`"
