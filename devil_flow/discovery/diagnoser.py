"""Agent 3, the Diagnoser: turns the map into a problem list ranked by what each problem costs.

Time and cost are a formula in code, the same for every client:

    hours a month = (runs a month x minutes each x people at once + runs x share that goes wrong x minutes to fix) / 60
    cost a month  = hours x the department's average hourly cost  +  money staff said is lost

Only steps done by hand count. When staff disagreed, the low answer sets the rank and the high answer is shown
beside it. A missing number stays missing; it is never treated as zero cost. The AI adds only fit and risk, and a
code rule can raise the risk but never lower it.
"""
from __future__ import annotations

import re

from . import prompts
from .llm import Model
from .mapper import _uniq
from .schema import STR, STRS, _list, _obj

DEFAULT_HOURLY_COST = 200.0  # rupees; a placeholder used only when the owner gave no figure for the department
_RISK = ["low", "medium", "high"]

FIT_RISK = _obj(answers=_list(_obj(
    id=STR, fit={"type": "string", "enum": ["good", "partly", "poor"]}, fit_reason=STR,
    risk={"type": "string", "enum": _RISK}, risk_reason=STR, keep_a_person_for=STRS)))

# work where a mistake is hard to undo is never low risk, whatever the AI says
_FLOOR = [
    ("high", re.compile(r"\b(pay|payment|refund|payout|salary|wages|bank|legal|contract|delete|dismiss|hire|reject candidate)\w*", re.I),
     "it touches money, contracts, jobs or deleting data"),
    ("medium", re.compile(r"\b(customer|lead|client|buyer|documents|personal|courier|instagram|public|supplier|vendor|price|discount|login|password|access)\w*", re.I),
     "people outside the company, personal documents, prices or logins are involved"),
]


def _hours(step: dict, end: str) -> float | None:
    """Hands-on hours a month for one step; None when a number is missing."""
    if step["is_manual"] is False:
        return 0.0
    runs, mins = step["runs_per_month"], step["minutes_each"]
    if not runs or not mins:
        return None
    if end == "low" and (step["by_hand_disputed"] or step["maybe_repeated"]):
        return 0.0
    wrong = step["wrong_share"][end] if step["wrong_share"] else 0.0
    fix = step["fix_minutes"][end] if step["fix_minutes"] else 0.0
    return runs[end] * (mins[end] * step["people_at_once"] + wrong * fix) / 60


def measure(op: dict, hourly_cost: dict[str, float]) -> dict:
    """Time and cost of one operation, with every assumption and hole listed."""
    missing, assumed = [], []
    hours = {"low": 0.0, "high": 0.0}
    cost = {"low": 0.0, "high": 0.0}
    lost = {"low": 0.0, "high": 0.0}
    known = False
    worst = []
    for s in op["steps"]:
        rate = hourly_cost.get(s["department"])
        if rate is None:
            rate = DEFAULT_HOURLY_COST
            assumed.append(f"hourly cost for {s['department'] or 'an unnamed department'}: a placeholder, not the client's figure")
        low, high = _hours(s, "low"), _hours(s, "high")
        if low is None or high is None:
            lacks = [n for n, v in (("how often", s["runs_per_month"]), ("how long", s["minutes_each"])) if not v]
            missing.append(f"{' and '.join(lacks)}: {s['action']}")
        else:
            if s["is_manual"] is not False:
                known = True
            hours["low"] += low
            hours["high"] += high
            cost["low"] += low * rate
            cost["high"] += high * rate
            if low:
                worst.append((low, s["action"]))
        if s["lost_per_month_inr"]:
            known = True
            for k in lost:
                lost[k] += s["lost_per_month_inr"][k]
        if s["wrong_share"] and not s["fix_minutes"]:
            missing.append(f"how long a mistake takes to fix: {s['action']}")
    waits = [s["minutes_waiting"]["low"] / 60 for s in op["steps"] if s["minutes_waiting"]]
    runs = [s["runs_per_month"]["low"] for s in op["steps"] if s["runs_per_month"]]
    return {
        "known": known,
        "runs_per_month": round(max(runs), 1) if runs else None,
        "hours_per_month": {k: round(v, 1) for k, v in hours.items()},
        "time_cost_per_month_inr": {k: round(v) for k, v in cost.items()},
        "losses_per_month_inr": {k: round(v) for k, v in lost.items()},
        "cost_per_month_inr": {k: round(cost[k] + lost[k]) for k in cost},
        "waiting_hours_each": round(sum(waits), 1) if waits else None,
        "slowest_steps": [a for _, a in sorted(worst, key=lambda w: -w[0])[:3]],
        "missing": missing, "assumed": _uniq(assumed),
    }


def risk_floor(op: dict) -> tuple[str, str]:
    text = " ".join([op["name"], op["end_point"]] + [" ".join([s["action"], *s["outputs"], *s["access_needed"]])
                                                    for s in op["steps"] if s["is_manual"] is not False])
    for level, pattern, why in _FLOOR:
        if pattern.search(text):
            return level, why
    return "low", ""


class Diagnoser:
    def __init__(self, model: Model):
        self.model = model

    def diagnose(self, company_map: dict, hourly_cost: dict[str, float]) -> dict:
        ops = company_map["operations"]
        judged: dict[str, dict] = {}
        if ops:
            payload = {"operations": [{
                "id": o["id"], "name": o["name"], "departments": o["departments"], "trigger": o["trigger"],
                "end_point": o["end_point"], "pain_points": o["pain_points"],
                "steps": [{k: s[k] for k in ("action", "roles", "tools", "inputs", "outputs", "decision_rules", "exceptions",
                                             "handoff_to", "is_manual", "is_field_work")} for s in o["steps"]],
            } for o in ops]}
            answer = self.model.ask("fit_and_risk", prompts.DIAGNOSER, payload, FIT_RISK)
            judged = {a["id"]: a for a in answer["answers"]}
        problems, unmeasured = [], []
        for o in ops:
            m = measure(o, hourly_cost)
            j = judged.get(o["id"]) or {"fit": "unknown", "fit_reason": "not judged yet", "risk": "high",
                                        "risk_reason": "not judged yet, so treated as high", "keep_a_person_for": []}
            floor, why = risk_floor(o)
            risk, risk_reason = j["risk"], j["risk_reason"]
            if _RISK.index(floor) > _RISK.index(risk):
                risk, risk_reason = floor, f"Raised by a fixed rule: {why}."
            open_questions = [c["question"] for c in company_map["contradictions"]
                              if o["id"] in (c["operation"], c.get("other_operation")) and not c["settled"]]
            open_questions += [u["question"] for u in company_map["maybe_same"] if o["id"] in u["operations"]]
            row = {"id": o["id"].replace("op_", "prob_"), "operation": o["id"], "name": o["name"],
                   "departments": o["departments"], "pain_points": o["pain_points"], **m,
                   "fit": j["fit"], "fit_reason": j["fit_reason"], "risk": risk, "risk_reason": risk_reason,
                   "keep_a_person_for": j["keep_a_person_for"], "settle_first": _uniq(open_questions)}
            if not m["known"]:
                unmeasured.append(row)
            elif m["cost_per_month_inr"]["high"] > 0:
                problems.append(row)
        problems.sort(key=lambda p: (-p["cost_per_month_inr"]["low"], -p["cost_per_month_inr"]["high"], p["name"]))
        for i, p in enumerate(problems):
            p["rank"] = i + 1
        start = next((p for p in problems if p["fit"] == "good" and p["risk"] != "high"), None)
        return {"problems": problems, "not_enough_numbers": unmeasured, "suggested_start": start["id"] if start else None}


def architect_brief(tenant: str, company: dict, company_map: dict, problem: dict, by: str, at: float) -> dict:
    """What the Architect gets once the owner has picked a problem. The caller removes staff names."""
    op = next(o for o in company_map["operations"] if o["id"] == problem["operation"])

    def low(r: dict | None):
        return None if r is None else round(r["low"], 1)

    hours, cost = problem["hours_per_month"], problem["cost_per_month_inr"]
    timed = any(s["is_manual"] is not False and s["runs_per_month"] and s["minutes_each"] for s in op["steps"])
    summary = (f"Takes about {hours['low']:g} hours a month by hand" if timed else "Time not known")
    summary += f" and costs about ₹{cost['low']:,.0f} a month." if cost["low"] else "."
    return {
        "format": "architect_brief/1", "tenant": tenant,
        "company": {k: company[k] for k in ("name", "industry", "city")},
        "problem": {"id": problem["id"], "name": op["name"], "department": op["departments"][0], "summary": summary,
                    "trigger": op["trigger"], "end_point": op["end_point"], "people_say": op["pain_points"],
                    **{k: problem[k] for k in ("fit", "fit_reason", "risk", "risk_reason", "keep_a_person_for")}},
        "steps": [{
            "order": s["order"], "action": s["action"], "role": ", ".join(s["roles"]), "department": s["department"],
            "tools": s["tools"], "inputs": s["inputs"], "outputs": s["outputs"], "rules": s["decision_rules"],
            "exceptions": s["exceptions"], "access_needed": s["access_needed"], "handoff_to": s["handoff_to"],
            "handoff_channel": s["handoff_channel"], "is_manual": s["is_manual"], "is_field_work": s["is_field_work"],
            "runs_per_month": low(s["runs_per_month"]), "minutes_each": low(s["minutes_each"]),
        } for s in op["steps"]],
        "baseline": {"runs_per_month": problem["runs_per_month"], "hours_per_month": hours["low"] if timed else None,
                     "cost_per_month_inr": cost["low"] if problem["known"] else None,
                     "losses_per_month_inr": problem["losses_per_month_inr"]["low"] or None,
                     "waiting_hours_each": problem["waiting_hours_each"]},
        "tech": {**company_map.get("tech", {}),
                 "tools": [{k: v for k, v in t.items() if k != "sources"} for t in company_map.get("tech", {}).get("tools", [])]},
        "settle_first": problem["settle_first"], "missing": problem["missing"], "chosen_by": by, "chosen_at": at,
    }
