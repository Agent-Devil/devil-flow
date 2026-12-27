"""The map and problem list as Markdown a person can read."""
from __future__ import annotations

from ..tech import open_questions


def _num(r: dict | None, money: bool = False) -> str:
    if r is None:
        return "not known"
    f = (lambda v: f"₹{v:,.0f}") if money else (lambda v: f"{v:,.0f}" if v >= 10 else f"{round(v, 1):g}")
    return f(r["low"]) if r["low"] == r["high"] else f"{f(r['low'])} to {f(r['high'])}"


def _cell(text) -> str:
    return str(text).replace("|", "/").replace("\n", " ")


def problem_list(found: dict) -> str:
    out = ["# What costs the most", "",
           "Time and cost come from a fixed formula on what staff said, so they are estimates. Where staff disagreed, both "
           "ends are shown and the lower one sets the rank.", "",
           "This is what the work costs today, not what automating it would save: checking and upkeep still take time.", "",
           "| # | Work | Department | Hours a month | Cost a month | Fit for automation | Risk |", "|---|---|---|---|---|---|---|"]
    for p in found["problems"]:
        out.append(f"| {p['rank']} | {_cell(p['name'])} | {', '.join(p['departments'])} | {_num(p['hours_per_month'])} | "
                   f"{_num(p['cost_per_month_inr'], True)} | {p['fit']} | {p['risk']} |")
    start = next((p for p in found["problems"] if p["id"] == found["suggested_start"]), None)
    if start:
        out += ["", f"**Suggested start: {start['name']}.** It is the costliest one that fits well and is not high risk. "
                    "The owner picks."]
    for p in found["problems"]:
        out += ["", f"## {p['rank']}. {p['name']}", ""]
        out += [f"- People say: {t}" for t in p["pain_points"]]
        if p["slowest_steps"]:
            out.append(f"- Most time goes to: {'; '.join(p['slowest_steps'])}")
        if p["losses_per_month_inr"]["high"]:
            out.append(f"- Of the cost, {_num(p['losses_per_month_inr'], True)} is money staff said is lost, not time")
        if p["waiting_hours_each"]:
            out.append(f"- Work waits about {p['waiting_hours_each']:g} hours each time (not priced)")
        out += [f"- Fit: {p['fit']}. {p['fit_reason']}", f"- Risk: {p['risk']}. {p['risk_reason']}"]
        if p["keep_a_person_for"]:
            out.append(f"- Keep a person for: {'; '.join(p['keep_a_person_for'])}")
        out += [f"- Settle first: {q}" for q in p["settle_first"]]
        out += [f"- Number missing ({m})" for m in p["missing"]]
        out += [f"- Assumed: {a}" for a in p["assumed"]]
    if found["not_enough_numbers"]:
        out += ["", "## Not ranked: nobody could give enough numbers", ""]
        out += [f"- {p['name']}: {'; '.join(p['missing'])}" for p in found["not_enough_numbers"]]
    return "\n".join(out) + "\n"


def company_map(m: dict) -> str:
    names = {o["id"]: o["name"] for o in m["operations"]}
    out = ["# How work runs", ""]
    for o in m["operations"]:
        out += [f"## {o['name']} ({', '.join(o['departments'])})", "", f"Starts: {o['trigger']}. Ends: {o['end_point']}.", ""]
        for s in o["steps"]:
            tail = [", ".join(s["roles"])]
            if s["tools"]:
                tail.append("uses " + ", ".join(s["tools"]))
            if s["by_hand_disputed"]:
                tail.append("by hand or automatic: staff disagree")
            elif s["is_manual"] is False:
                tail.append("happens by itself")
            if s["maybe_repeated"]:
                tail.append("may repeat another step")
            if s["runs_per_month"]:
                tail.append(f"{_num(s['runs_per_month'])} times a month")
            if s["minutes_each"]:
                tail.append(f"{_num(s['minutes_each'])} min each" + (f", {s['people_at_once']:g} people" if s["people_at_once"] > 1 else ""))
            out.append(f"{s['order']}. {s['action']} ({'; '.join(t for t in tail if t)})")
        out += [""] + [f"- Pain point: {p}" for p in o["pain_points"]] + [""]
    if m["handoffs"]:
        out += ["# Work passed between teams", ""]
        out += [f"- {h['from_name']} → {h['to_name']}, by {h['channel']}" for h in m["handoffs"]]
    if m["contradictions"]:
        out += ["", "# Where staff gave different answers", ""]
        for c in m["contradictions"]:
            state = "" if not c["settled"] else " (settled)"
            out.append(f"- **{names.get(c['operation'], 'Another team')}**: {c['question']} Answers: "
                       + " / ".join(str(v["value"]) for v in c["values"]) + state)
    if m.get("tech", {}).get("tools"):
        out += ["", "# Tools, data and what they cost", "",
                "| Tool | Used for | Holds | Passes data to | Cost |", "|---|---|---|---|---|"]
        for t in m["tech"]["tools"]:
            cost = " or ".join(f"₹{c['amount']:,.0f} a {c['per']}" for c in t["costs"]) or "; ".join(t["cost_notes"]) or "not known"
            cells = [t["name"], ", ".join(t["used_for"]), ", ".join(t["holds"]), ", ".join(t["connects_to"]), cost]
            out.append("| " + " | ".join(_cell(c) for c in cells) + " |")
        out += [""] + [f"- Still to ask: {q['question']}" for q in open_questions(m["tech"])]
    if m["flags"]:
        out += ["", "# Reports passed on by our team", ""] + [f"- {f['text']}" for f in m["flags"]]
    return "\n".join(out) + "\n"
