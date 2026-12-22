"""The owner's report: how much staff time a client's flows freed, and what that time is worth.

Every number is computed here, from the run journal and from a baseline: how long the work took by hand.
An AI may only write sentences around the numbers (``narrate``), and may not type a digit itself.

How a saving is worked out, per flow and month
----------------------------------------------
    time by hand     = finished units x minutes per unit by hand          (count: journal, minutes: baseline)
    time still spent = approvals, tasks and fixes by people x minutes     (count: journal, minutes: baseline)
    time freed       = time by hand - time still spent                    (can be negative, and is shown so)
    worth            = time freed x hourly staff cost
    after Devil.ai   = worth - what Devil.ai costs for the period

Rules that keep it honest
-------------------------
* No baseline, no saving: the flow is listed with its counts only.
* Only baselines the owner agreed to count in the headline. The rest are shown apart as not agreed yet.
* Dry runs, unfinished and cancelled cases earn nothing, but people's time on them is still subtracted.
* A case whose journal fails its hash check earns nothing and is named.
* "Worth" is the value of the time, not cash in the bank, and the report says so.
* Problems stopped and repeat requests are counted, never turned into rupees.
"""
from __future__ import annotations

import calendar
import datetime as dt
import html
import re
import statistics
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable

from . import expr
from .learning import RECALL
from .store import dumps, loads

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CLIENT = "*"  # the baseline row that holds client-wide settings
BASIS = {"measured": "timed", "told_us": "what staff told us", "estimate": "a guess"}
TOUCHES = {"approval": ("approval", "approvals"), "human_task": ("task done by a person", "tasks done by people"),
           "fix": ("fix by a person", "fixes by people")}


# ------------------------------------------------------------------------------ baselines

def check_baseline(flow_id: str, doc: dict) -> dict:
    """Refuse a baseline an owner could not question: every number needs its source."""
    problems = []

    def number(name, required=False, zero=True):
        v = doc.get(name)
        if v is None:
            if required:
                problems.append(f"'{name}' is missing")
            return
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"),) or v < 0 or (v == 0 and not zero):
            problems.append(f"'{name}' must be a number, zero or more" if zero else f"'{name}' must be a number above zero")

    if flow_id == CLIENT:
        allowed = {"company", "sample", "devil_monthly_cost", "devil_cost_source"}
        number("devil_monthly_cost")
        if doc.get("devil_monthly_cost") is not None and not doc.get("devil_cost_source"):
            problems.append("say where the Devil.ai cost comes from in 'devil_cost_source'")
    else:
        allowed = {"department", "work", "unit", "unit_plural", "minutes_per_unit", "basis", "source", "agreed_by",
                   "agreed_on", "hourly_cost", "hourly_cost_source", "units", "counts_when", "people_minutes",
                   "people_minutes_source", "turnaround_hours", "sample"}
        for k in ("department", "work", "unit", "source", "people_minutes_source"):
            if not isinstance(doc.get(k), str) or not doc[k].strip():
                problems.append(f"'{k}' is missing")
        number("minutes_per_unit", required=True, zero=False)
        number("hourly_cost", zero=False)
        number("turnaround_hours", zero=False)
        if doc.get("basis") not in BASIS:
            problems.append(f"'basis' must be one of {', '.join(BASIS)}")
        if doc.get("hourly_cost") is not None and not doc.get("hourly_cost_source"):
            problems.append("say where the hourly cost comes from in 'hourly_cost_source'")
        if bool(doc.get("agreed_by")) != bool(doc.get("agreed_on")):
            problems.append("'agreed_by' and 'agreed_on' go together")
        pm = doc.get("people_minutes")
        if not isinstance(pm, dict) or set(pm) != set(TOUCHES) or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < 1e6 for v in pm.values()):
            problems.append(f"'people_minutes' must give minutes for each of {', '.join(TOUCHES)}")
        for k in ("units", "counts_when"):
            if doc.get(k) is not None:
                if not (isinstance(doc[k], str) and doc[k].startswith("=")):
                    problems.append(f"'{k}' must be an expression starting with '='")
                else:
                    try:
                        expr.roots(doc[k][1:])
                    except expr.ExprError as e:
                        problems.append(f"'{k}': {e}")
    for k in sorted(set(doc) - allowed):
        problems.append(f"unknown field '{k}'")
    if problems:
        raise ValueError(f"baseline for {flow_id}: " + "; ".join(problems))
    return doc


def baseline_from_brief(brief: dict, **rest) -> dict:
    """Start a baseline from the Diagnoser's brief (hours_per_month, runs_per_month from interviews).
    The figures are what staff told us, so it is never marked as agreed: the owner still has to confirm it."""
    b = brief.get("baseline") or brief
    runs, hours = b.get("runs_per_month"), b.get("hours_per_month")
    if not runs or hours is None:
        raise ValueError("the brief has no runs or hours per month, so time the work before claiming a saving")
    for k in ("agreed_by", "agreed_on"):
        rest.pop(k, None)
    out = {**rest, "minutes_per_unit": round(hours * 60 / runs, 2), "basis": "told_us",
           "source": rest.get("source") or f"staff interviews: about {hours:g} hours a month over {runs:g} runs"}
    if b.get("waiting_hours_each"):
        out.setdefault("turnaround_hours", b["waiting_hours_each"])
    return out


class Savings:
    def __init__(self, engine):
        self.engine = engine
        self.store = engine.store

    def set_baseline(self, tenant: str, flow_id: str, doc: dict, by: str, effective_from: float | None = None) -> str:
        """Add a baseline. Old ones are kept, so a report can always be explained."""
        from .engine import new_id

        if not tenant or not by:
            raise ValueError("a baseline needs a client (tenant) and who entered it")
        check_baseline(flow_id, doc)
        bid, now = new_id("base"), self.engine.clock.now()
        with self.store.tx():
            self.store.run("INSERT INTO savings_baselines (baseline_id, tenant, flow_id, doc, effective_from, created_at, created_by) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (bid, tenant, flow_id, dumps(doc), now if effective_from is None else effective_from, now, by))
        return bid

    def baselines(self, tenant: str, before: float) -> dict[str, dict]:
        """The baseline in force for each flow at the end of a period. A month uses one baseline per flow."""
        out: dict[str, dict] = {}
        for r in self.store.all("SELECT * FROM savings_baselines WHERE tenant = ? AND effective_from < ? "
                                "ORDER BY effective_from, created_at, baseline_id", (tenant, before)):
            prev = out.get(r["flow_id"])
            out[r["flow_id"]] = {**loads(r["doc"]), "baseline_id": r["baseline_id"], "effective_from": r["effective_from"],
                                 "revisions": (prev["revisions"] + 1) if prev else 0}
        return out

    # -------------------------------------------------------------------------- the report

    def report(self, tenant: str, month: str) -> dict:
        """Everything the owner sees for one calendar month (India time), as data. ``month`` is 'YYYY-MM'."""
        if not tenant:
            raise ValueError("name the client (tenant)")
        start, end = month_bounds(month)
        now = self.engine.clock.now()
        if start >= now:
            raise ValueError(f"{month} has not started yet")
        until = min(end, now)
        base = self.baselines(tenant, end)
        client = base.pop(CLIENT, {})
        flows: dict[str, dict] = {}
        broken: list[str] = []
        lessons = {"saved": 0, "used": 0, "active": self.store.one(
            "SELECT COUNT(*) AS n FROM corrections WHERE tenant = ? AND status = 'active'", (tenant,))["n"]}
        cases = self.store.all("SELECT case_id, flow_id FROM cases WHERE tenant = ? AND dry_run = 0 AND created_at < ? "
                               "AND (updated_at >= ? OR status NOT IN ('completed', 'cancelled')) ORDER BY created_at, case_id",
                               (tenant, end, start))
        for c in cases:
            f = flows.setdefault(c["flow_id"], {"started": 0, "finished": 0, "not_counted": 0, "still_open": 0, "units": 0.0,
                                                "touches": dict.fromkeys(TOUCHES, 0), "stopped": 0, "repeats": 0, "hours_each": []})
            self._add_case(f, c, base.get(c["flow_id"]), start, end, broken, lessons)
        rows = [self._row(tenant, fid, f, base.get(fid)) for fid, f in flows.items()
                if f["started"] or f["finished"] or f["still_open"] or any(f["touches"].values())]
        rows.sort(key=lambda r: (-(r["minutes_freed"] or 0), r["flow"]))
        return self._total(tenant, month, start, end, until, client, rows, broken, lessons)

    def _add_case(self, f, c, base, start, end, broken, lessons) -> None:
        events = [e for e in self.engine.journal(c["case_id"]) if e["ts"] < end]
        types = {e["step_id"]: e["data"].get("type") for e in events if e["kind"] == "step_scheduled"}
        closed = False
        typed_in: set[str] = set()  # steps whose next result was typed in, already counted as a fix
        for e in events:
            inside, k, d = e["ts"] >= start, e["kind"], e["data"]
            if k == "case_completed" and not closed:
                closed = True
                if inside:
                    f["finished"] += 1
                    f["hours_each"].append((e["ts"] - events[0]["ts"]) / 3600)
                    self._credit(f, c, base, broken)
            elif k == "case_cancelled":
                closed = True
            if k == "step_resolved" and d.get("action") in ("output", "confirm_effect"):
                typed_in.add(e["step_id"])
            person_answered = False
            if k == "step_succeeded" and e["actor"]:
                person_answered = types.get(e["step_id"]) == "human.task" and e["step_id"] not in typed_in
                typed_in.discard(e["step_id"])
            if not inside:
                continue
            if k == "case_started":
                f["started"] += 1
            elif k == "approval_given":
                f["touches"]["approval"] += 1
            elif k == "step_resolved" or (k == "correction_saved" and d.get("source") == "correction"):
                f["touches"]["fix"] += 1
            elif person_answered:
                f["touches"]["human_task"] += 1
            elif k == "step_failed" and d.get("kind") == "data":
                f["stopped"] += 1
            elif k == "trigger_deduped":
                f["repeats"] += 1
            if k == "correction_saved":
                lessons["saved"] += 1
            elif k == "step_succeeded" and types.get(e["step_id"]) == RECALL and (d.get("output") or {}).get("found"):
                lessons["used"] += 1
        f["still_open"] += not closed

    def _credit(self, f, c, base, broken) -> None:
        """Count a finished case's units, if its record is intact and the work was really done."""
        if not self.engine.verify_chain(c["case_id"])[0]:
            broken.append(c["case_id"])
            f["not_counted"] += 1
            return
        if base is None:
            f["units"] += 1
            return
        case = self.engine.case(c["case_id"])
        steps = self.engine._case_flow(c["case_id"]).steps
        # steps that were never reached read as empty rather than failing
        env = {**dict.fromkeys(steps), **self.engine._env(case, self.engine.state(c["case_id"]))}
        try:
            done = base.get("counts_when") is None or bool(expr.render(base["counts_when"], env))
            units = 1 if base.get("units") is None else expr.render(base["units"], env)
        except expr.ExprError:
            done, units = False, 0
        if not done or isinstance(units, bool) or not isinstance(units, (int, float)) or units < 0:
            f["not_counted"] += 1
            return
        f["units"] += units

    def _row(self, tenant: str, flow_id: str, f: dict, base: dict | None) -> dict:
        try:
            name = self.engine.flow(flow_id, tenant=tenant).name
        except KeyError:
            name = flow_id
        hours = f.pop("hours_each")
        row = {"flow": flow_id, "name": name, **f, "units": _tidy(f["units"]),
               "turnaround_hours": _round(statistics.median(hours), 2) if hours else None, "baseline": base,
               "minutes_by_hand": None, "minutes_by_people": None, "minutes_freed": None, "hours_freed": None,
               "worth": None, "breakeven_minutes": None, "agreed": False}
        if base is None:
            return row
        by_hand = Decimal(str(row["units"])) * Decimal(str(base["minutes_per_unit"]))
        people = sum(Decimal(n) * Decimal(str(base["people_minutes"][k])) for k, n in f["touches"].items())
        freed = by_hand - people
        row.update(minutes_by_hand=_tidy(by_hand), minutes_by_people=_tidy(people), minutes_freed=_tidy(freed),
                   hours_freed=_round(freed / 60, 1), agreed=bool(base.get("agreed_by")),
                   breakeven_minutes=_round(people / Decimal(str(row["units"])), 1) if row["units"] else None)
        if base.get("hourly_cost") is not None:
            row["worth"] = int(_round(freed / 60 * Decimal(str(base["hourly_cost"])), 0))
        return row

    def _total(self, tenant, month, start, end, until, client, rows, broken, lessons) -> dict:
        counted = [r for r in rows if r["agreed"]]
        waiting = [r for r in rows if r["baseline"] and not r["agreed"]]
        cost = None
        if client.get("devil_monthly_cost") is not None:
            share = Decimal(str((until - start) / (end - start)))
            cost = int(_round(Decimal(str(client["devil_monthly_cost"])) * share, 0))
        priced = [r for r in counted if r["worth"] is not None]
        worth = sum(r["worth"] for r in priced) if priced else None

        def hours(rs):  # adds the rounded rows, so the table adds up on a calculator
            return float(sum(Decimal(str(r["hours_freed"])) for r in rs))

        return {
            "tenant": tenant, "company": client.get("company") or tenant, "month": month,
            "month_name": dt.datetime.fromtimestamp(start, IST).strftime("%B %Y"), "complete": until == end,
            "until": dt.datetime.fromtimestamp(until, IST).strftime("%d %b %Y").lstrip("0"),
            "sample": bool(client.get("sample") or any((r["baseline"] or {}).get("sample") for r in rows)),
            "hours_freed": hours(counted), "worth": worth, "unpriced_hours": hours([r for r in counted if r["worth"] is None]),
            "devil_cost": cost, "devil_cost_source": client.get("devil_cost_source"),
            "after_cost": worth - cost if worth is not None and cost is not None else None,
            "hours_not_agreed": hours(waiting), "flows": rows,
            "finished": sum(r["finished"] for r in rows), "still_open": sum(r["still_open"] for r in rows),
            "stopped": sum(r["stopped"] for r in rows), "repeats": sum(r["repeats"] for r in rows),
            "lessons": lessons, "broken_records": broken,
        }


def month_bounds(month: str) -> tuple[float, float]:
    m = re.fullmatch(r"(\d{4})-(\d{2})", month or "")
    if not m or not 1 <= int(m[2]) <= 12 or int(m[1]) < 2000:
        raise ValueError("month must look like 2026-12")
    first = dt.datetime(int(m[1]), int(m[2]), 1, tzinfo=IST)
    return first.timestamp(), (first + dt.timedelta(days=calendar.monthrange(first.year, first.month)[1])).timestamp()


def _round(x, places: int):
    q = Decimal(str(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return float(q) if places else int(q)


def _tidy(x):
    x = _round(x, 2)
    return int(x) if x == int(x) else x


# ------------------------------------------------------------------------------ words

def num(x) -> str:
    """12345.5 -> '12,345.5' with Indian grouping and no trailing zeros."""
    s = expr.evaluate("format_inr(x)", {"x": x}).replace("₹", "")
    return s.rstrip("0").rstrip(".")


def inr(x) -> str:
    return ("-" if x < 0 else "") + "₹" + expr.evaluate("format_inr(x)", {"x": abs(x)}).replace("₹", "").removesuffix(".00")


def hrs(x) -> str:
    return f"{num(x)} hour" + ("" if x == 1 else "s")


def many(n, one: str, more: str | None = None) -> str:
    return f"{num(n)} {one if n == 1 else more or one + 's'}"


def span(hours) -> str:
    return hrs(hours) if hours >= 1 else "under 5 minutes" if hours * 60 < 5 else many(int(_round(hours * 60, 0)), "minute")


def _units(r: dict) -> str:
    b = r["baseline"]
    return many(r["units"], b["unit"], b.get("unit_plural"))


def facts(rep: dict) -> dict[str, str]:
    """The only numbers a written summary may use, already formatted. Missing ones are left out."""
    out = {"company": rep["company"], "month": rep["month_name"], "hours_freed": hrs(rep["hours_freed"]),
           "finished": num(rep["finished"]), "still_open": num(rep["still_open"]), "stopped": num(rep["stopped"]),
           "lessons_saved": num(rep["lessons"]["saved"]), "lessons_used": num(rep["lessons"]["used"])}
    for k in ("worth", "devil_cost", "after_cost"):
        if rep[k] is not None:
            out[k] = inr(rep[k])
    top = next((r for r in rep["flows"] if r["agreed"] and r["minutes_freed"] > 0), None)
    if top:
        out.update(top_work=top["baseline"]["work"], top_hours=hrs(top["hours_freed"]))
    return out


NUMBER_WORDS = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|"
    r"eighty|ninety|hundreds?|thousands?|lakhs?|crores?|millions?|dozens?|half|halves|halved|quarter|third|"
    r"double[ds]?|triple[ds]?|twice|percent|per cent)\b", re.I)


def check_wording(text: str, allowed: dict[str, str]) -> list[str]:
    """Problems with a written summary: a number the writer typed itself, or a fact that doesn't exist."""
    if not isinstance(text, str) or not text.strip():
        return ["the summary is empty"]
    problems = [f"unknown fact '{n}'" for n in re.findall(r"\{(\w+)\}", text) if n not in allowed]
    rest = re.sub(r"\{\w+\}", " ", text)
    if any(ch.isnumeric() for ch in rest) or re.search(r"[%₹$]", rest):
        problems.append("it contains a number that code did not supply")
    problems += [f"it says '{m[0]}', which is a number code did not supply" for m in NUMBER_WORDS.finditer(rest)]
    if "{" in rest or "}" in rest:
        problems.append("it has a broken placeholder")
    return problems


def narrate(rep: dict, writer: Callable[[dict[str, str]], str] | None = None) -> dict:
    """The opening sentences. ``writer`` may be an AI: it gets the facts and returns text with {placeholders}.
    If it types any number itself, its text is dropped and our plain wording is used."""
    allowed, problems = facts(rep), []
    if writer is not None:
        try:
            text = writer(dict(allowed))
            problems = check_wording(text, allowed)
        except Exception as e:  # noqa: BLE001  a failed writer must not stop the report
            problems = [f"the writer failed: {type(e).__name__}"]
        if not problems:
            return {"text": _fill(text, allowed), "by": "ai", "problems": []}
    return {"text": _fill(_plain(rep, allowed), allowed), "by": "template", "problems": problems}


def _fill(text: str, allowed: dict[str, str]) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: allowed[m[1]], text)


def _plain(rep: dict, allowed: dict) -> str:
    if not any(r["agreed"] for r in rep["flows"]):
        return "No saving is claimed for {month}, because no starting point has been agreed yet."
    if rep["hours_freed"] <= 0:
        return "Devil.ai did not free any staff time in {month}. The working below shows where people's time went."
    out = "The biggest part: {top_work}, {top_hours}." if "top_work" in allowed else ""
    if rep["after_cost"] is not None:
        out += (" After taking off what Devil.ai costs, {after_cost} is left." if rep["after_cost"] >= 0 else
                " Devil.ai cost more than the time was worth this month: {after_cost} after its cost.")
    if rep["lessons"]["used"]:
        out += " Fixes your team made earlier answered later cases {lessons_used} times." if rep["lessons"]["used"] > 1 else \
            " A fix your team made earlier answered a later case."
    return out.strip()


def working(r: dict) -> list[tuple[str, str]]:
    """One flow's sum, line by line, so an owner can check it on a calculator."""
    b = r["baseline"]
    if not b:
        return []
    pm = b["people_minutes"]
    out = [("By hand", f"{_units(r)} × {num(b['minutes_per_unit'])} min = {num(r['minutes_by_hand'])} min")]
    parts = [f"{many(r['touches'][k], *label)} × {num(pm[k])} min" for k, label in TOUCHES.items() if r["touches"][k]]
    out.append(("Still done by people", f"{' + '.join(parts)} = {num(r['minutes_by_people'])} min" if parts else "none"))
    out.append(("Time freed", f"{num(r['minutes_by_hand'])} − {num(r['minutes_by_people'])} = {num(r['minutes_freed'])} min, or {hrs(r['hours_freed'])}"))
    out.append(("Worth", f"{num(r['minutes_freed'])} min ÷ 60 × {inr(b['hourly_cost'])} an hour = {inr(r['worth'])}"
                if r["worth"] is not None else "no hourly cost given, so no rupee figure"))
    out.append(("Where the minutes by hand come from", f"{b['source']} ({BASIS[b['basis']]})"))
    out.append(("Where the people minutes come from", b["people_minutes_source"]))
    if b.get("hourly_cost_source"):
        out.append(("Where the hourly cost comes from", b["hourly_cost_source"]))
    out.append(("Agreed by", f"{b['agreed_by']}, {b['agreed_on']}" if r["agreed"] else "not agreed yet, so left out of the total"))
    if b["revisions"]:
        out.append(("Changed", f"this starting point has been changed {many(b['revisions'], 'time')}; the latest is used for the whole month"))
    if r["breakeven_minutes"]:
        out.append(("If the starting point is wrong",
                    f"time is still saved as long as each {b['unit']} took more than {num(r['breakeven_minutes'])} min by hand"))
    if r["turnaround_hours"] is not None:
        was = f"; by hand it took about {span(b['turnaround_hours'])}" if b.get("turnaround_hours") else ""
        out.append(("Start to finish", f"typically {span(r['turnaround_hours'])}{was}"))
    if r["not_counted"]:
        out.append(("Finished but not counted", f"{num(r['not_counted'])}: the work was not done or its record failed the check"))
    return out


NOTES = (
    "Counts come from the run journal, the record Devil Flow writes at every step.",
    "The value is what the freed time costs you, not cash saved. It becomes cash only if the time is put to use or the cost goes away.",
    "Practice runs, unfinished work and cancelled work earn no saving. Time people spent on them is still taken off.",
)


def extras(rep: dict) -> list[str]:
    """Things that were counted but not priced, and anything the owner should know."""
    out = []
    L = rep["lessons"]
    if rep["stopped"]:
        out.append(f"Checks stopped work and asked a person {many(rep['stopped'], 'time')}. No rupee value is put on this.")
    if rep["repeats"]:
        out.append(f"Repeat requests caught before the work was done twice: {num(rep['repeats'])}. No rupee value is put on this.")
    out.append(f"Your team's fixes: {num(L['saved'])} saved this month, used {many(L['used'], 'time')}, {num(L['active'])} in use now. No other client can see or use them.")
    if rep["still_open"]:
        out.append(f"Cases still open at the end, not counted: {num(rep['still_open'])}.")
    if rep["hours_not_agreed"]:
        out.append(f"{hrs(rep['hours_not_agreed'])} more may have been freed, but the starting point isn't agreed yet, so it is not in the total.")
    for r in rep["flows"]:
        if not r["baseline"]:
            out.append(f"{r['name']}: {num(r['finished'])} finished. No starting point was recorded, so no saving is claimed.")
    if rep["unpriced_hours"]:
        out.append(f"{hrs(rep['unpriced_hours'])} of the time freed has no hourly cost, so it is not in the rupee figure.")
    if rep["devil_cost"] is None:
        out.append("What Devil.ai costs has not been entered, so it is not taken off.")
    if rep["broken_records"]:
        out.append(f"Cases that failed the record check and earn no saving: {', '.join(rep['broken_records'])}.")
    return out


def money_lines(rep: dict) -> list[tuple[str, str]]:
    out = []
    if rep["worth"] is not None:
        out.append(("Worth of the time", inr(rep["worth"])))
        if rep["devil_cost"] is not None:
            out += [("Cost of Devil.ai", inr(rep["devil_cost"])), ("Left after its cost", inr(rep["after_cost"]))]
    return out


SAMPLE = "Sample report. The company, the work and every figure are made up."


def headline(rep: dict) -> str:
    when = rep["month_name"] if rep["complete"] else f"{rep['month_name']}, up to {rep['until']}"
    if not any(r["agreed"] for r in rep["flows"]):
        return f"No saving claimed yet for {when}"
    return f"{hrs(rep['hours_freed'])} of staff time freed in {when}"


def to_markdown(rep: dict, writer=None) -> str:
    def cell(s):
        return str(s).replace("|", "/").replace("\n", " ")

    out = [f"# {rep['company']}: {headline(rep)}", ""]
    if rep["sample"]:
        out += [f"**{SAMPLE}**", ""]
    out += [narrate(rep, writer)["text"], ""]
    out += [f"- {k}: **{v}**" for k, v in money_lines(rep)] + ["", "## By kind of work", "",
            "| Team | Work | By hand | Still by people | Freed | Worth |", "| --- | --- | --- | --- | --- | --- |"]
    for r in (r for r in rep["flows"] if r["baseline"]):
        b = r["baseline"]
        out.append("| " + " | ".join(map(cell, (b["department"], b["work"] + ("" if r["agreed"] else " (not agreed yet)"),
                   f"{num(r['minutes_by_hand'])} min", f"{num(r['minutes_by_people'])} min", hrs(r["hours_freed"]),
                   inr(r["worth"]) if r["worth"] is not None else "not priced"))) + " |")
    out += ["", "## Also this month", ""] + [f"- {x}" for x in extras(rep)] + ["", "## The working", ""]
    for r in (r for r in rep["flows"] if r["baseline"]):
        out += [f"### {r['baseline']['department']}: {r['baseline']['work']}", ""] + [f"- {k}: {v}" for k, v in working(r)] + [""]
    if rep["devil_cost_source"]:
        out += [f"Cost of Devil.ai: {rep['devil_cost_source']}.", ""]
    return "\n".join(out + ["## How to read this", ""] + [f"- {n}" for n in NOTES] + [""])


CSS = """
:root{color-scheme:light dark;--gold:#d9a520;--bg:light-dark(#fff,#000);--ink:light-dark(#000,#fff);--soft:light-dark(#5f5a4d,#b9b3a4);--pale:light-dark(#fbf6e8,#17130a);--line:light-dark(#8b8574,#7d7767)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:400 18px/1.5 "Anek Latin",system-ui,sans-serif}
main{max-width:980px;margin:auto;padding:clamp(28px,5vw,64px) clamp(18px,4vw,44px) 80px}
h1{font-size:clamp(36px,6vw,64px);line-height:1.04;font-weight:600;letter-spacing:-.015em;margin:10px 0 18px;text-wrap:balance}
h2{font-size:28px;font-weight:600;line-height:1.15;margin:60px 0 14px}h3{font-size:20px;font-weight:600;margin:0}
p{max-width:64ch;margin:0 0 12px}.soft{color:var(--soft)}.sample{border:2px solid var(--gold);background:var(--pale);border-radius:14px;padding:12px 18px;font-weight:600;max-width:none}
.money{display:flex;flex-wrap:wrap;gap:18px 52px;margin:30px 0 0;padding:0}.money dt{color:var(--soft)}.money dd{margin:0;font-size:34px;font-weight:600;line-height:1.15;font-variant-numeric:tabular-nums}
.flow{border-top:1.5px solid var(--line);padding:22px 0}.top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 24px}.top b{font-weight:600;font-size:20px}
.bar{display:grid;grid-template-columns:9.5em 1fr 6.5em;gap:12px;align-items:center;font-size:16px;margin-top:8px}.bar i{display:block;height:10px;border-radius:10px;background:var(--line);min-width:2px}.bar i.p{background:var(--gold);outline:1.5px solid var(--ink)}.bar span:last-child{text-align:end;font-variant-numeric:tabular-nums}
summary{cursor:pointer;min-height:44px;display:flex;align-items:center;font-weight:600;text-decoration:underline;text-decoration-color:var(--gold);text-decoration-thickness:2px;text-underline-offset:5px;margin-top:8px}:focus-visible{outline:3px solid var(--ink);outline-offset:3px}
.sum{margin:4px 0 0;display:grid;gap:9px}.sum div{display:grid;grid-template-columns:minmax(0,14em) minmax(0,1fr);gap:2px 24px}.sum dt{color:var(--soft)}.sum dd{margin:0;overflow-wrap:anywhere}
ul{padding-inline-start:1.1em;margin:0;max-width:68ch}li{margin:0 0 9px}li::marker{color:var(--soft)}
@media(max-width:560px){.sum div{grid-template-columns:1fr}.bar{grid-template-columns:7.5em 1fr 5.5em}}
@media print{summary{display:none}details:not([open])>*{display:block}}
"""


def to_html(rep: dict, writer=None) -> str:
    e = lambda s: html.escape(str(s))  # noqa: E731
    out = ["<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>",
           f"<title>{e(rep['company'])}: time saved in {e(rep['month_name'])}</title><style>{CSS}</style><main>",
           f"<p class=soft>{e(rep['company'])}</p><h1>{e(headline(rep))}</h1>"]
    if rep["sample"]:
        out.append(f"<p class=sample>{SAMPLE}</p>")
    out.append(f"<p>{e(narrate(rep, writer)['text'])}</p>")
    if money_lines(rep):
        out.append("<dl class=money>" + "".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in money_lines(rep)) + "</dl>")
    shown = [r for r in rep["flows"] if r["baseline"]]
    if shown:
        out.append("<h2>Where the time was freed</h2>")
    for r in shown:
        b, big = r["baseline"], max(r["minutes_by_hand"], r["minutes_by_people"], 1)
        note = "" if r["agreed"] else " <span class=soft>(starting point not agreed yet, not in the total)</span>"
        worth = f" · worth {e(inr(r['worth']))}" if r["worth"] is not None else ""
        bars = "".join(
            f"<div class=bar><span>{label}</span>{f'<i{cls} style=width:{100 * v / big:.1f}%></i>' if v else '<em></em>'}<span>{e(num(v))} min</span></div>"
            for label, cls, v in (("By hand", "", r["minutes_by_hand"]), ("Still by people", " class=p", r["minutes_by_people"])))
        rows = "".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in working(r))
        out.append(f"<section class=flow><div class=top><h3>{e(b['department'])}: {e(b['work'])}{note}</h3>"
                   f"<b>{e(hrs(r['hours_freed']))}{worth}</b></div>{bars}"
                   f"<details><summary>Show the working</summary><dl class=sum>{rows}</dl></details></section>")
    out.append("<h2>Also this month</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in extras(rep)) + "</ul>")
    notes = list(NOTES) + ([f"Cost of Devil.ai: {rep['devil_cost_source']}."] if rep["devil_cost_source"] else [])
    out.append("<h2>How to read this</h2><ul>" + "".join(f"<li>{e(n)}</li>" for n in notes) + "</ul></main></html>")
    return "\n".join(out)


__all__ = ["Savings", "check_baseline", "baseline_from_brief", "narrate", "to_markdown", "to_html", "facts", "check_wording"]
