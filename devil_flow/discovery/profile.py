"""Drafts the company profile the Architect works from (architect/company.py) out of what staff said in the interviews.

No AI: it copies from the staff list and the company map. What the interviews cannot tell is left empty and listed as
to do: who approves, where people get their messages, and how each system is connected. ``Handover.set_up`` refuses the
profile until somebody can approve.

Drafting again after more interviews keeps everything a person typed. Only the documents named ``interviews_...`` are
written anew.
"""
from __future__ import annotations

import copy
import re

from .. import tech

OURS = "interviews_"


def draft(info: dict, company_map: dict, no_names, current: dict | None = None) -> tuple[dict, list[str]]:
    """Returns (profile, what a person still has to fill in). ``no_names`` takes staff names out of a text."""
    p = copy.deepcopy(current or {})
    company = info["company"]
    p.setdefault("name", company["name"])
    p.setdefault("about", _about(company))
    people = p.setdefault("people", {})
    for x in info["people"]:
        people.setdefault(x["id"], {"role": x["role"]})
    p.setdefault("go_live_approvers", [])
    p.setdefault("channels", ["console"])
    p.setdefault("config", {})
    p.setdefault("systems", {})
    p["tech"] = _tech(company_map.get("tech") or {}, p.get("tech") or {}, no_names)
    p["documents"] = {k: v for k, v in (p.get("documents") or {}).items() if not k.startswith(OURS)}
    p["documents"].update(_documents(company_map, no_names))
    return p, _to_do(p)


def _about(company: dict) -> str:
    size = f"{company['employee_count']} people" if company.get("employee_count") else ""
    where = f"in {company['city']}" if company.get("city") else ""
    return ". ".join(s[:1].upper() + s[1:] for s in (company.get("industry") or "", " ".join(x for x in (size, where) if x)) if s)


def _tech(found: dict, typed: dict, no_names) -> dict:
    """The tools a person typed stay as they are; the ones only the interviews know are added."""
    have = {tech._key(t["name"]) for t in typed.get("tools") or []}
    new = [{k: [no_names(v) if isinstance(v, str) else v for v in x] if isinstance(x, list) else x
            for k, x in t.items() if k != "sources"}
           for t in found.get("tools") or [] if tech._key(t["name"]) not in have]
    return {"tools": (typed.get("tools") or []) + new,
            "settled": sorted({*(typed.get("settled") or []), *(found.get("settled") or [])})}


def _documents(company_map: dict, no_names) -> dict[str, dict]:
    """How each piece of work is done today, for the Architect to look up. No complaints, reports or money lost."""
    out = {}
    for op in company_map["operations"]:
        name = OURS + (re.sub(r"[^a-z0-9]+", "_", op["name"].lower()).strip("_") or "work")
        while name in out:
            name += "_2"
        lines = [f"Starts when: {op['trigger']}"] if op["trigger"] else []
        for s in op["steps"]:
            lines.append(f"{s['order']}. {s['action']}" + (f" ({', '.join(s['roles'])})" if s["roles"] else ""))
            for label, values in (("with", s["tools"]), ("rule", s["decision_rules"]), ("except", s["exceptions"]),
                                  ("goes to", [" by ".join(x for x in (s["handoff_to"], s["handoff_channel"]) if x)])):
                if any(values):
                    lines.append(f"   {label}: {'; '.join(v for v in values if v)}")
        if op["end_point"]:
            lines.append(f"Done when: {op['end_point']}")
        for c in company_map["contradictions"]:
            if op["id"] in (c["operation"], c.get("other_operation")):
                lines.append(_differ(c))
        out[name] = {"description": no_names(f"How \"{op['name']}\" is done today ({', '.join(op['departments'])}), as staff told it"),
                     "text": no_names("\n".join(lines) or op["name"])}
    return out


def _differ(c: dict) -> str:
    said = " / ".join(str(v["value"]) for v in c["values"])
    settled = c.get("settled")
    if not settled:
        return f"Not settled, staff said different things: {c['question']} {said}"
    right = settled["answer"] if settled.get("choice") is None else c["values"][settled["choice"]]["value"]
    return f"Settled: {c['question']} {right}"


def _to_do(p: dict) -> list[str]:
    out = []
    if not p["go_live_approvers"]:
        out.append("go_live_approvers: put in the id of whoever approves a finished design. The person who picks the "
                   "problem cannot approve it as well, so name somebody else too.")
    silent = [i for i, x in p["people"].items() if not x.get("address")]
    if silent:
        out.append(f"people: add an address and a channel for everyone who will get approvals or tasks. Missing for: {', '.join(silent)}.")
    linked = {tech._key(s.get("label") or "") for s in p["systems"].values()} | {tech._key(k) for k in p["systems"]}
    loose = [t["name"] for t in p["tech"]["tools"] if tech._key(t["name"]) not in linked]
    if loose:
        out.append(f"systems: describe how to reach the tools a flow must read or change. Staff use: {', '.join(loose)}.")
    if any("Not settled, " in d["text"] for k, d in p["documents"].items() if k.startswith(OURS)):
        out.append("documents: some say \"Not settled\". Ask the company which answer is right, or the Architect has to ask.")
    return out
