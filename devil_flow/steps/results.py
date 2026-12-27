"""Read the results of posts, pages or messages without seeing more in them than there is.

Small companies have small numbers: two enquiries from 140 views against one from 120 says nothing about which was better.
So the rule for the decision is written before the test starts, and this step only applies it. The counts always stand beside
the rate. It counts enquiries; likes and other applause are no part of it.
"""
from __future__ import annotations

from datetime import date
from math import exp, lgamma

from .base import StepType

CHANCE = 0.05  # how often luck alone may look like a winner


def _ways(n: int, k: int) -> float:
    return lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1)


def by_luck(a: int, of_a: int, b: int, of_b: int) -> float:
    """How likely a gap at least this uneven is when both are equally good (Fisher's exact test, two-sided)."""
    both, all_ = a + b, of_a + of_b
    base = _ways(all_, both)
    each = [_ways(of_a, k) + _ways(of_b, both - k) - base for k in range(max(0, both - of_b), min(both, of_a) + 1)]
    here = _ways(of_a, a) + _ways(of_b, b) - base
    return min(1.0, sum(exp(x) for x in each if x <= here + 1e-7))


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _count(value) -> int | None:
    """A whole number of things, or None. A sheet gives "1,240" as text."""
    try:
        n = float(str(value).replace(",", "")) if not isinstance(value, bool) else -1
        return int(n) if n >= 0 and n == int(n) else None
    except (ValueError, OverflowError):
        return None


class ResultsCountStep(StepType):
    name = "results.count"
    side_effect = "pure"
    params = {"rows": {"type": "list", "required": True}, "rule": {"type": "object"}, "on": {"type": "string"}}
    description = ("Compare results without reading too much into them. rows: a list of {name, views, enquiries} and, where known, customers and "
                   "author (for posts, give it for all of them). rule, written before the start: {written, starts, ends (dates like 2026-03-01), "
                   "least_views (for each row), least_enquiries (all rows together)}. on: the day the numbers were taken. Outputs lines (counts beside every rate), "
                   "decided, winner, verdict (no rule, not finished, too little data, not comparable, no difference shown, or better), why (a "
                   "sentence for a person) and problems (rows that can't be right).")

    def check(self, step, flow):
        rule = step.params.get("rule")
        if not isinstance(rule, dict):
            return []
        return [f"rule: unknown part '{k}'" for k in rule if k not in ("written", "starts", "ends", "least_views", "least_enquiries")]

    def run(self, ctx, p):
        rows, lines, wrong = [], [], []
        for n, r in enumerate(p["rows"] or [], 1):
            r = r if isinstance(r, dict) else {}
            name, views, asked = str(r.get("name") or f"row {n}"), _count(r.get("views")), _count(r.get("enquiries"))
            if views is None or asked is None:
                wrong.append(f"{name}: views and enquiries must both be whole numbers.")
                continue
            if asked > views:
                wrong.append(f"{name}: {asked:,} enquiries from {views:,} views can't be right.")
                continue
            line = f"{name}: {asked:,} {'enquiry' if asked == 1 else 'enquiries'} from {views:,} views" + (f" ({asked / views:.1%})" if views else "")
            bought = _count(r.get("customers"))
            lines.append(line + (f", {bought:,} became {'a customer' if bought == 1 else 'customers'}" if bought is not None else ""))
            rows.append({"name": name, "views": views, "enquiries": asked, "author": str(r.get("author") or "").strip()})
        verdict, why, winner = ("not comparable", "Some rows can't be right, so nothing is compared.", None) if wrong else self._judge(rows, p.get("rule") or {}, p.get("on"))
        return {"lines": lines, "decided": winner is not None, "winner": winner, "verdict": verdict, "why": why, "problems": wrong}

    @staticmethod
    def _judge(rows, rule, on):
        if len(rows) < 2:
            return "not comparable", "There is only one result, and nothing to compare it with.", None
        authors = {r["author"].casefold() for r in rows if r["author"]}
        if len(authors) > 1:
            return "not comparable", "The posts are by different people. Their followers differ, so this says nothing about the posts.", None
        if authors and any(not r["author"] for r in rows):
            return "not comparable", "It is not known who wrote some of the posts, so they may be by different people.", None
        written, starts, ends, now = (_day(x) for x in (rule.get("written"), rule.get("starts"), rule.get("ends"), on))
        views, asked = _count(rule.get("least_views")), _count(rule.get("least_enquiries"))
        if not (written and starts and ends and views and asked):
            return "no rule", ("No full rule was written down before the start (dates, least views, least enquiries). These counts can suggest the next "
                               "test, not settle this one."), None
        if written > starts:
            return "no rule", f"The rule was written on {written}, after the start on {starts}. A rule made with the numbers in sight settles nothing.", None
        if now is None or now <= ends:
            return "not finished", f"The test runs until the end of {ends}. Stopping early because it looks good picks luck.", None
        few = [r for r in rows if r["views"] < views]
        if few:
            return "too little data", f"{few[0]['name']} has {few[0]['views']:,} views; the rule asks for at least {views:,} each.", None
        total = sum(r["enquiries"] for r in rows)
        if total < asked:
            return "too little data", f"There are {total:,} enquiries in all; the rule asks for at least {asked:,}.", None
        best, *others = sorted(rows, key=lambda r: -r["enquiries"] / r["views"])
        luck = max(by_luck(best["enquiries"], best["views"], o["enquiries"], o["views"]) for o in others)
        pairs = len(rows) * (len(rows) - 1) // 2  # with many posts, one of them looks good by luck
        if luck * pairs >= CHANCE:
            return "no difference shown", "Luck alone could make a gap like this. That does not prove they are equally good.", None
        return "better", f"{best['name']} brought more enquiries for its views than the others, and luck alone would rarely do that.", best["name"]
