"""Agent 2, the Mapper: joins every interview record into one company map and flags contradictions.

The AI decides whether two people described the same work and which steps match. Code finds the candidate pairs,
does the joining, and finds the contradictions that can be found by comparing (numbers, by hand or automatic,
handoff channels, limits in rules). When staff disagree the map keeps both answers as a range and a question; it
never picks a winner.
"""
from __future__ import annotations

import hashlib
import re
from itertools import combinations

from .. import tech
from . import prompts
from .llm import Model
from .schema import STR, STRS, _list, _obj

HOURS_A_DAY = 8
DAYS_A_MONTH = 26
PER_MONTH = {"hour": HOURS_A_DAY * DAYS_A_MONTH, "day": DAYS_A_MONTH, "week": 52 / 12, "month": 1,
             "quarter": 1 / 3, "year": 1 / 12}
MINUTES = {"minutes": 1, "hours": 60, "days": 60 * HOURS_A_DAY}
DISAGREE = 1.5  # two estimates further apart than this many times are a contradiction, not rounding

SAME_WORK = _obj(answers=_list(_obj(pair_id=STR, verdict={"type": "string", "enum": ["same", "different", "unsure"]},
                                    reason=STR)))
SAME_STEPS = _obj(pairs=_list(_obj(a={"type": "integer"}, b={"type": "integer"})),
                  contradictions=_list(_obj(text_a=STR, text_b=STR, question=STR)))

_STOP = set("a an and are as at by do does doing each every for from get getting give in into is it of off on one or our "
            "out over that the their them then they this to up when with all any new put go goes".split())
_SAME_WORD = {"chat": "message", "msg": "message", "whatsapp": "message", "email": "message", "mail": "message",
              "query": "message", "quotation": "quote", "client": "customer", "buyer": "customer", "reply": "answer",
              "respond": "answer", "post": "publish", "enquiry": "lead", "refund": "return", "replacement": "return",
              "dispatch": "ship", "discount": "quote", "newjoiner": "joiner", "hire": "joiner"}


def words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in _STOP:
            continue
        for end in ("ies", "ing", "es", "ed", "s"):
            if w.endswith(end) and len(w) - len(end) >= 3:
                w = w[: -len(end)] + ("y" if end == "ies" else "")
                break
        w = re.sub(r"([bcdfghjklmnpqrstvwxz])\1$", r"\1", w)  # logg -> log
        w = w[:-1] if w.endswith("e") and len(w) > 4 else w  # prepare, prepares -> prepar
        out.add(_SAME_WORD.get(w, w))
    return out


def overlap(a: str, b: str) -> float:
    """Shared words as a share of the shorter text's words (0 to 1)."""
    x, y = words(a), words(b)
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def mentions(text: str, name: str) -> bool:
    """Does the text name this department or role? "IT" must be in capitals, or every "it" would match."""
    if len(name) <= 3:
        return re.search(rf"\b{re.escape(name)}\b", text) is not None
    return overlap(text, name) >= 0.5


def _hands_to(a: dict, b: dict) -> bool:
    """Step a passes work to the person who does step b, so they cannot be the same step."""
    return bool(a["handoff_to"] and mentions(a["handoff_to"], b["actor"]) and a["actor"] != b["actor"])


def _id(prefix: str, *parts: str) -> str:
    return f"{prefix}_{hashlib.sha256('|'.join(parts).lower().encode()).hexdigest()[:8]}"


def runs_per_month(how_often: dict) -> float | None:
    if how_often["count"] is None or how_often["per"] is None:
        return None
    return how_often["count"] * PER_MONTH[how_often["per"]]


def minutes(duration: dict) -> float | None:
    if duration["amount"] is None or duration["unit"] is None:
        return None
    return duration["amount"] * MINUTES[duration["unit"]]


def _range(values: list[float]) -> dict | None:
    return {"low": min(values), "high": max(values)} if values else None


def _uniq(items) -> list:
    out: list = []
    for i in items:
        if i and i not in out:
            out.append(i)
    return out


class Mapper:
    def __init__(self, model: Model, settled: dict[str, dict] | None = None):
        """``settled``: contradiction id -> {"choice": index of the right value, or None, "answer": text, ...}."""
        self.model = model
        self.settled = settled or {}

    # ---------------------------------------------------------------- joining

    def _group(self, told: list[dict]) -> tuple[list[list[dict]], list[dict]]:
        pairs = []
        for a, b in combinations(told, 2):
            if a["session"] == b["session"]:
                continue  # one person's own operations are separate because they said so
            score = overlap(a["op"]["name"], b["op"]["name"]) + overlap(self._gist(a), self._gist(b))
            if score >= 0.4:
                pairs.append((score, a, b))
        pairs.sort(key=lambda p: (-p[0], p[1]["order"], p[2]["order"]))
        verdicts: dict[str, dict] = {}
        if pairs:
            payload = {"pairs": [{"pair_id": f"p{i}", "a": self._brief(a), "b": self._brief(b)}
                                 for i, (_, a, b) in enumerate(pairs)]}
            answer = self.model.ask("same_work", prompts.SAME_WORK, payload, SAME_WORK)
            verdicts = {v["pair_id"]: v for v in answer["answers"]}
        group = {t["key"]: [t] for t in told}
        unsure = []
        for i, (_, a, b) in enumerate(pairs):
            v = verdicts.get(f"p{i}", {"verdict": "unsure", "reason": "the AI gave no answer for this pair"})
            pair_id = _id("pair", *sorted([a["key"], b["key"]]))
            told_us = (self.settled.get(pair_id) or {}).get("choice")
            if told_us is not None:
                v = {"verdict": ("same", "different")[told_us], "reason": "a person settled it"}
            ga, gb = group[a["key"]], group[b["key"]]
            if ga is gb or v["verdict"] == "different":
                continue
            clash = {t["session"] for t in ga} & {t["session"] for t in gb}
            if v["verdict"] == "same" and not clash:
                ga.extend(gb)
                for t in gb:
                    group[t["key"]] = ga
                continue
            if v["verdict"] == "unsure" and clash:
                continue  # one person told both as separate work, which answers the question
            unsure.append({"id": pair_id, "a": a["op"]["name"], "b": b["op"]["name"],
                           "question": f"Is \"{a['op']['name']}\" the same work as \"{b['op']['name']}\"?",
                           "values": [{"value": "the same work"}, {"value": "separate work"}],
                           "keys": [a["key"], b["key"]], "reason": v["reason"] if v["verdict"] == "unsure"
                           else "joining them would also join two operations that one person keeps apart"})
        groups = _by_identity(group.values())
        # a pair that ended up joined through a third person is no longer a question
        unsure = [u for u in unsure if group[u["keys"][0]] is not group[u["keys"][1]]]
        return groups, unsure

    @staticmethod
    def _gist(t: dict) -> str:
        return " ".join([t["op"]["name"], t["op"]["trigger"], t["op"]["end_point"]])

    @staticmethod
    def _brief(t: dict) -> dict:
        op = t["op"]
        return {"name": op["name"], "department": t["department"], "trigger": op["trigger"], "end_point": op["end_point"],
                "steps": [{k: s[k] for k in ("action", "actor", "receives_from", "handoff_to", "tools")} for s in op["steps"]]}

    def _join(self, group: list[dict]) -> tuple[dict, list[dict]]:
        """Merge everyone's telling of one operation. Returns the operation and its contradictions."""
        # the earliest telling is the base, so ids stay the same when later interviews are added
        group = sorted(group, key=lambda t: t["order"])
        base = group[0]
        merged = [[(base["session"], s)] for s in base["op"]["steps"]]
        found: list[dict] = []
        for t in group[1:]:
            mine = [m[0][1] for m in merged]
            theirs = t["op"]["steps"]
            answer = self.model.ask("same_steps", prompts.SAME_STEPS, {"a": mine, "b": theirs}, SAME_STEPS)
            match: dict[int, int] = {}
            for p in answer["pairs"]:
                a, b = p["a"], p["b"]
                if 0 <= a < len(mine) and 0 <= b < len(theirs) and b not in match and a not in match.values() \
                        and not _hands_to(mine[a], theirs[b]) and not _hands_to(theirs[b], mine[a]):
                    match[b] = a
            blob_a, blob_b = str(mine), str(theirs)
            found += [c for c in answer["contradictions"]
                      if c["text_a"] and c["text_b"] and c["text_a"] in blob_a and c["text_b"] in blob_b]
            rows = {id(merged[a]): b for b, a in match.items()}
            place = {b: merged[a] for b, a in match.items()}
            after: list | None = None
            for b, s in enumerate(theirs):
                if b in place:
                    place[b].append((t["session"], s))
                    after = place[b]
                else:  # a step only this person told: put it after the last one both know
                    at = 0 if after is None and rows else len(merged) if after is None else _index(merged, after) + 1
                    row = [(t["session"], s)]
                    merged.insert(at, row)
                    after = row
        op_id = _id("op", base["op"]["name"], base["department"])
        contradictions: list[dict] = []
        _asker_before_doer(merged)
        repeats = self._maybe_repeated(op_id, merged, contradictions)
        steps = [self._step(op_id, i + 1, row, contradictions) for i, row in enumerate(merged)]
        for row, s in zip(merged, steps):
            s["maybe_repeated"] = id(row) in repeats
        sessions = _uniq(t["session"] for t in group)
        for c in found:
            texts = [c["text_a"], c["text_b"]]
            if not any(set(texts) <= {v["value"] for v in x["values"]} for x in contradictions):
                contradictions.append({
                    "id": _id("diff", op_id, *texts), "kind": "other", "operation": op_id, "step": None,
                    "values": [{"value": v, "sources": []} for v in texts], "question": c["question"]})
        pains = _uniq(p for t in group for p in t["op"]["pain_points"]) + _uniq(
            p for row in merged for _, s in row for p in s["pain_points"])
        op = {
            "id": op_id, "name": base["op"]["name"], "also_called": _uniq(t["op"]["name"] for t in group[1:]),
            "departments": _uniq([base["department"]] + [t["department"] for t in group[1:]]),
            "trigger": base["op"]["trigger"], "end_point": base["op"]["end_point"], "steps": steps,
            "pain_points": _uniq(pains), "sources": sessions, "one_teller": len(sessions) == 1,
        }
        return op, contradictions

    def _maybe_repeated(self, op_id: str, merged: list[list], contradictions: list[dict]) -> set[int]:
        """Steps told by one person each that sound alike but were not matched. Counting both could double the time,
        so the smaller one is left out of the low estimate until someone says whether they are the same."""
        repeats: set[int] = set()
        for x, y in list(combinations(merged, 2)):
            if x not in merged or y not in merged or {s for s, _ in x} & {s for s, _ in y}:
                continue
            a, b = x[0][1], y[0][1]
            if overlap(a["action"], b["action"]) < 0.4 or _hands_to(a, b) or _hands_to(b, a):
                continue
            id_ = _id("diff", op_id, "same_step", a["action"], b["action"])
            contradictions.append({
                "id": id_, "kind": "same_step", "operation": op_id, "step": None,
                "question": f"Are \"{a['action']}\" and \"{b['action']}\" the same step?",
                "values": [{"value": "the same step", "sources": []}, {"value": "two separate steps", "sources": []}]})
            choice = (self.settled.get(id_) or {}).get("choice")
            if choice == 0:
                x.extend(y)
                merged[:] = [r for r in merged if r is not y]
            elif choice is None:
                def load(row):
                    return (runs_per_month(row[0][1]["how_often"]) or 0) * (minutes(row[0][1]["time_each"]) or 0)
                repeats.add(id(min((y, x), key=load)))
        return repeats

    def _step(self, op_id: str, order: int, row: list, contradictions: list[dict]) -> dict:
        tellings = [s for _, s in row]
        first = tellings[0]
        step_id = _id("step", op_id, first["action"])

        def differ(kind: str, values: list, question: str) -> int | None:
            """Note a contradiction. Returns which value a person has since said is right, if any."""
            id_ = _id("diff", step_id, kind, *(str(v) for _, v in values))
            contradictions.append({"id": id_, "kind": kind, "operation": op_id, "step": step_id, "question": question,
                                   "values": [{"value": v, "sources": [src]} for src, v in values]})
            return (self.settled.get(id_) or {}).get("choice")

        def numbers(field: str, convert, show, question: str) -> dict | None:
            got = [(src, convert(s[field]), show(s[field])) for src, s in row if convert(s[field]) is not None]
            if len(got) > 1 and min(g[1] for g in got) * DISAGREE <= max(g[1] for g in got):
                right = differ(field, [(src, text) for src, _, text in got], question)
                if right is not None:
                    got = [got[right]]
            return _range([g[1] for g in got])

        what = f"\"{first['action']}\""
        runs = self._runs(row, differ, what)
        mins = numbers("time_each", minutes, _say_time, f"How long does {what} take each time?")
        wait = numbers("wait_before", minutes, _say_time, f"How long does work wait before {what}?")
        by_hand = [(src, s["is_manual"]) for src, s in row if s["is_manual"] is not None]
        disputed = len({v for _, v in by_hand}) > 1
        if disputed:
            right = differ("by_hand", [(src, "done by hand" if v else "happens by itself") for src, v in by_hand],
                   f"Is {what} done by hand, or does it happen by itself?")
            if right is not None:
                by_hand, disputed = [by_hand[right]], False
        for (s1, a), (s2, b) in combinations(row, 2):
            for r1 in a["decision_rules"]:
                for r2 in b["decision_rules"]:
                    n1, n2 = re.findall(r"\d[\d,.]*", r1), re.findall(r"\d[\d,.]*", r2)
                    if n1 and n2 and n1 != n2 and overlap(re.sub(r"\d[\d,.]*", "", r1), re.sub(r"\d[\d,.]*", "", r2)) >= 0.5:
                        differ("rule", [(s1, r1), (s2, r2)], f"Which limit is right for {what}?")
        wrong = [(s["goes_wrong"]["count"] / s["goes_wrong"]["out_of"]) for s in tellings
                 if s["goes_wrong"]["count"] is not None and s["goes_wrong"]["out_of"]]
        fix = [m for s in tellings if (m := minutes(s["goes_wrong"]["fix_time"])) is not None]
        lost = [s["money_lost"]["amount_inr"] * PER_MONTH[s["money_lost"]["per"]] for s in tellings
                if s["money_lost"]["amount_inr"] is not None and s["money_lost"]["per"]]
        order_of = {"confirmed": 0, "stated": 1, "inferred": 2}
        return {
            "id": step_id, "order": order, "action": first["action"],
            "roles": _uniq(s["actor"] for s in tellings), "department": first["actor_department"],
            **{k: _uniq(x for s in tellings for x in s[k]) for k in
               ("tools", "inputs", "outputs", "decision_rules", "exceptions", "access_needed")},
            **{k: next((s[k] for s in tellings if s[k]), "") for k in
               ("receives_from", "receives_channel", "handoff_to", "handoff_channel")},
            # when they disagree, the low estimate counts no time for this step and the high one does
            "is_manual": True if any(v for _, v in by_hand) else (False if by_hand else None),
            "by_hand_disputed": disputed,
            "is_field_work": any(s["is_field_work"] for s in tellings),
            "runs_per_month": runs, "minutes_each": mins, "minutes_waiting": wait,
            "people_at_once": min((s["people_at_once"] for s in tellings if s["people_at_once"]), default=1),
            "wrong_share": _range(wrong), "fix_minutes": _range(fix), "lost_per_month_inr": _range(lost),
            "lost_why": next((s["money_lost"]["why"] for s in tellings if s["money_lost"]["why"]), ""),
            "confidence": min((s["confidence"] for s in tellings), key=order_of.get),
            "sources": _uniq(src for src, _ in row),
        }

    @staticmethod
    def _runs(row: list, differ, what: str) -> dict | None:
        """Two people's own counts add up; two counts for the whole team should agree."""
        got = [(src, s["how_often"], n) for src, s in row if (n := runs_per_month(s["how_often"])) is not None]
        if not got:
            return None
        own = [n for _, h, n in got if h["covers"] == "me"]
        team = [(src, h, n) for src, h, n in got if h["covers"] != "me"]
        if not team:
            return {"low": sum(own), "high": sum(own)}
        ns = [n for _, _, n in team]
        if len(ns) > 1 and min(ns) * DISAGREE <= max(ns):
            right = differ("how_often", [(src, _say_often(h)) for src, h, _ in team],
                           f"How often does {what} really happen?")
            if right is not None:
                return {"low": ns[right], "high": ns[right]}
        low, high = min(ns), max(ns)
        if own and sum(own) > high:
            right = differ("how_often", [(src, _say_often(h)) for src, h, _ in got],
                           f"How often does {what} really happen?")
            if right is not None:
                return {"low": got[right][2], "high": got[right][2]}
            high = sum(own)
        return {"low": low, "high": high}

    # ---------------------------------------------------------------- links between operations

    @staticmethod
    def _handoffs(ops: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
        links, contradictions, gaps = [], [], []
        for a in ops:
            for s in a["steps"]:
                if not s["handoff_to"]:
                    continue
                best, score = None, 0.0
                for b in ops:
                    if b is a:
                        continue
                    for t in b["steps"]:
                        if not t["receives_from"]:
                            continue
                        # both ends must name each other, and talk about the same thing
                        to = any(mentions(s["handoff_to"], x) for x in [t["department"], *t["roles"]])
                        back = any(mentions(t["receives_from"], x) for x in [s["department"], *s["roles"]])
                        thing = overlap(" ".join([s["action"], *s["outputs"]]), " ".join([t["action"], *t["inputs"], b["trigger"]]))
                        total = thing if to and back else 0.0
                        if total > score:
                            best, score = (b, t), total
                if best is None or score < 0.25:
                    if not any(mentions(s["handoff_to"], x) for x in [s["department"], *s["roles"], "customer"]):
                        gaps.append({"question": f"After \"{s['action']}\", work goes to {s['handoff_to']}. What do they "
                                                 "do with it?", "who_can_answer": s["handoff_to"], "priority": "medium",
                                     "operation": a["id"], "sources": s["sources"]})
                    continue
                b, t = best
                links.append({"from": a["id"], "to": b["id"], "from_name": a["name"], "to_name": b["name"], "from_step": s["id"], "to_step": t["id"],
                              "channel": s["handoff_channel"] or t["receives_channel"]})
                c1, c2 = s["handoff_channel"], t["receives_channel"]
                if c1 and c2 and overlap_plain(c1, c2) == 0:
                    contradictions.append({
                        "id": _id("diff", s["id"], t["id"], "channel"), "kind": "handoff", "operation": a["id"],
                        "step": s["id"], "other_operation": b["id"],
                        "values": [{"value": f"sent by {c1}", "sources": s["sources"]},
                                   {"value": f"arrives by {c2}", "sources": t["sources"]}],
                        "question": f"How does work get from \"{a['name']}\" to \"{b['name']}\"?"})
        return links, contradictions, gaps

    def build(self, sessions: list[dict]) -> dict:
        """``sessions``: [{"id", "department", "record"}], earliest interview first."""
        told = [{"key": f"{s['id']}#{i}", "order": (n, i), "session": s["id"], "department": s["department"], "op": op}
                for n, s in enumerate(sessions) for i, op in enumerate(s["record"]["operations"])]
        groups, unsure = self._group(told)
        ops, diffs = [], []
        home = {}
        for g in groups:
            op, found = self._join(g)
            ops.append(op)
            diffs += found
            home.update({t["key"]: op["id"] for t in g})
        ops.sort(key=lambda o: (o["departments"][0], o["name"]))
        links, more, gaps = self._handoffs(ops)
        diffs += more
        for d in diffs:
            d["settled"] = self.settled.get(d["id"])
        for u in unsure:
            u["operations"] = [home[k] for k in u.pop("keys")]
        for s in sessions:
            gaps += [{**g, "operation": None, "sources": [s["id"]]} for g in s["record"]["gaps"]]
        return {
            "tech": tech.merge([(s["id"], s["record"].get("tech") or []) for s in sessions],
                               {t for s in sessions for t in s["record"].get("tech_asked") or []}),
            "operations": ops, "handoffs": links, "contradictions": diffs, "maybe_same": unsure, "gaps": gaps,
            "interview_next": [{**p, "sources": [s["id"]]} for s in sessions for p in s["record"]["people_to_interview"]],
            "flags": [{"id": _id("flag", s["id"], f), "text": f, "sources": [s["id"]]}
                      for s in sessions for f in s["record"]["flags_for_coo"]],
        }


def overlap_plain(a: str, b: str) -> float:
    """Like overlap, but WhatsApp and email stay different words. Used to compare channels."""
    x, y = (set(re.findall(r"[a-z]+", t.lower())) - _STOP for t in (a, b))
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def _asker_before_doer(rows: list[list]) -> None:
    """A step that passes work to someone comes before the step where they receive it."""
    for row in list(rows):
        a = row[0][1]
        for other in list(rows):
            b = other[0][1]
            if _hands_to(a, b) and mentions(b["receives_from"], a["actor"]) and _index(rows, row) > _index(rows, other):
                rows.pop(_index(rows, row))
                rows.insert(_index(rows, other), row)


def _index(rows: list, row) -> int:
    return next(i for i, r in enumerate(rows) if r is row)


def _by_identity(groups) -> list[list]:
    seen: dict[int, list] = {}
    for g in groups:
        seen.setdefault(id(g), g)
    return list(seen.values())


def _say_often(h: dict) -> str:
    return f"{h['count']:g} a {h['per']}"


def _say_time(d: dict) -> str:
    unit = d["unit"][:-1] if d["amount"] == 1 else d["unit"]
    return f"{d['amount']:g} {unit}"


def graph(company_map: dict) -> tuple[list[dict], list[dict]]:
    """The map as two lists, things and the links between them (the operations graph)."""
    things: dict[str, dict] = {}
    links: list[dict] = []

    def thing(kind: str, name: str, id_: str | None = None) -> str:
        id_ = id_ or _id(kind, name)
        things.setdefault(id_, {"id": id_, "kind": kind, "name": name})
        return id_

    def link(src: str, dst: str, kind: str) -> None:
        row = {"from": src, "to": dst, "kind": kind}
        if row not in links:
            links.append(row)

    for op in company_map["operations"]:
        o = thing("operation", op["name"], op["id"])
        for d in op["departments"]:
            link(thing("department", d), o, "runs")
        prev = None
        for s in op["steps"]:
            st = thing("step", s["action"], s["id"])
            link(st, o, "part_of")
            if prev:
                link(prev, st, "then")
            prev = st
            for r in s["roles"]:
                link(thing("role", r), st, "does")
            for t in s["tools"]:
                link(st, thing("tool", t), "uses")
    for h in company_map["handoffs"]:
        link(h["from"], h["to"], "hands_to")
    return list(things.values()), links
