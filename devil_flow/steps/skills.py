"""General step skills from the architecture's step library: Classify, Match and Report.

They work on any kind of record (support tickets, leads, posts, orders, shipments, files), not only bills.

  classify.item   put one item into one of a fixed set of labels: by keywords (rules) or by asking Claude
  match.records   pair up records from two systems (orders with shipments, leads with CRM contacts, ...)
  report.summary  turn rows into a short report: counts and sums by group, a Markdown table and a CSV
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import unicodedata
import urllib.error

from .. import outgoing
from ..agents import instructions
from ..errors import DataError, PermanentError, StepError, TransientError
from ..expr import _format_inr
from .base import StepType

_STOP = {"a", "an", "the", "or", "and", "of", "to", "for", "is", "in", "on", "about", "with", "it", "my", "our", "i"}


# "I don't want a refund" holds the word "refund" and asks for the opposite. English only, and only plain ways to say it.
# "No refund yet" and "not delivered" are complaints about the thing, so they still count for it.
_REFUSED_BEFORE = re.compile(r"\b(?:(?:do|does|did)(?:\s+not|n['’]?t)\s+(?:want|need|require|request|ask\s+for)|not\s+(?:asking|looking)\s+for|"
                             r"no\s+longer\s+(?:want|need|require)|no\s+need|never\s+(?:wanted|needed|requested|asked\s+for)|"
                             r"do(?:\s+not|n['’]?t)(?:\s+(?:issue|send|process|give))?)\s+(?:(?:to|for|a|an|the|my|any|this|your)\s+)*$")
_NOT_NEEDED = re.compile(r"\s+(?:is\s+|was\s+)?(?:not|no\s+longer)\s+(?:needed|required|necessary|wanted)\b")
_AFTER_NO = re.compile(r"\s+(?:is\s+)?(?:please|needed|required|necessary|thanks|thank\s+you)\b")


def _says_no_to(word: str, text: str) -> bool:
    for m in re.finditer(rf"\b{re.escape(word)}\b", text):
        before = text[max(0, m.start() - 60):m.start()]
        if (_REFUSED_BEFORE.search(before) or _NOT_NEEDED.match(text, m.end())
                or (re.search(r"\bno\s+$", before) and _AFTER_NO.match(text, m.end()))):
            return True
    return False


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in _STOP and len(w) > 1}


def _as_text(item) -> str:
    if isinstance(item, str):
        return item
    return json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)


def _labels(raw) -> list[dict]:
    out = []
    for lab in raw:
        if isinstance(lab, str):
            out.append({"label": lab, "description": lab.replace("_", " "), "keywords": []})
        else:
            out.append({"label": lab["label"], "description": lab.get("description") or lab["label"].replace("_", " "),
                        "keywords": list(lab.get("keywords") or [])})
    return out


# ---------------------------------------------------------------------- Classify

# models that refuse a request with an effort in it (-4-0 and -4-2: the first Claude 4 models, whose names go on with 0 or a date)
NO_EFFORT = ("claude-haiku-4", "claude-sonnet-4-5", "claude-sonnet-4-0", "claude-sonnet-4-2", "claude-opus-4-0", "claude-opus-4-1", "claude-opus-4-2",
             "claude-3")
_CUT_SHORT = {"max_tokens": "the answer was cut off", "model_context_window_exceeded": "the text is too long",
              "refusal": "Claude declined to answer this one", "schema_enforcement_failed": "the answer had the wrong form"}


def call_claude(ctx, model: str, system: str, user: str, schema: dict, max_tokens: int = 4000) -> dict:
    """One question to the Claude Messages API (or the practice stand-in, via config.claude.api_base), answered as JSON in
    the form of `schema`. Sends the text as it is: only call this inside ctx.ask_model, which masks private details first.

    `max_tokens` also has to hold what the model thinks before it answers, which current models do unasked."""
    base = ((ctx.config.get("claude") or {}).get("api_base") or "https://api.anthropic.com").rstrip("/")
    out: dict = {"format": {"type": "json_schema", "schema": schema}}
    if not model.startswith(NO_EFFORT):
        out["effort"] = "low"
    body = {"model": model, "max_tokens": max_tokens, "system": system, "output_config": out,
            "messages": [{"role": "user", "content": user}]}
    headers = {"x-api-key": ctx.secret("anthropic_api_key", base), "anthropic-version": "2023-06-01", "content-type": "application/json"}
    try:
        _, raw = outgoing.call("POST", base + "/v1/messages", headers, json.dumps(body).encode(), 120)
        return json.loads(raw.decode())
    except outgoing.NotAllowed as e:
        raise PermanentError(f"Claude's address can't be used: {e}")
    except urllib.error.HTTPError as e:
        raise _refused(ctx, model, e) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise TransientError(f"could not reach Claude: {e}", away=True)
    except (outgoing.TooBig, ValueError) as e:
        raise TransientError(f"Claude's answer could not be read: {e}")


def _refused(ctx, model: str, e: urllib.error.HTTPError) -> StepError:
    msg = ctx.scrub(outgoing.said(e, 20_000).decode("utf-8", "replace"))[:300]
    if e.code in (401, 403):
        return PermanentError(f"Claude refused the key (HTTP {e.code})", body=msg, answered=True)
    if e.code == 402 or (e.code in (400, 429) and re.search(r"credit balance|spend(ing)? limit|usage limit", msg, re.I)):
        return PermanentError("the account for Claude has no credit left, or has reached its spending limit", body=msg, answered=True)
    if e.code == 404:
        return PermanentError(f"Claude has no model called {model}", body=msg, answered=True)
    if e.code in (408, 409, 429) or (e.code >= 500 and e.headers.get("x-should-retry") != "false"):
        wait = outgoing.wait_asked(e.headers, ctx.now.timestamp())
        return TransientError(f"Claude is busy (HTTP {e.code})", body=msg, away=e.code in (502, 503, 504, 529), **({"retry_after_s": wait} if wait else {}))
    return DataError(f"Claude rejected the request (HTTP {e.code})", body=msg, answered=e.code < 500)


class ClassifyStep(StepType):
    name = "classify.item"
    side_effect = "read"
    connector = None  # works with no outside system (rules); engine "claude" uses the tenant's anthropic_api_key
    params = {
        "item": {"type": "any", "required": True},
        "labels": {"type": "list", "required": True},
        "engine": {"type": "string", "choices": ["rules", "claude"]},
        "min_confidence": {"type": "number"},
        "model": {"type": "string"},
        "instructions": {"type": "string"},
    }
    description = ("Put one item (a message, ticket, post, lead) into one of a fixed set of labels, by keywords "
                   "(engine rules) or by asking Claude (engine claude). Outputs {label (or null), confidence 0-1, "
                   "needs_human (true when unsure: branch to a human.task), engine, reason}.")

    def check(self, step, flow):
        labels = step.params.get("labels")
        if isinstance(labels, list):
            if len(labels) < 2:
                return ["labels needs at least two choices"]
            names = [x if isinstance(x, str) else (x or {}).get("label") for x in labels]
            if not all(names) or len(set(names)) != len(names):
                return ["every label needs a unique name"]
        return []

    def line(self, p):
        return "claude" if p.get("engine") == "claude" else None

    def run(self, ctx, p):
        labels = _labels(p["labels"])
        floor = float(p.get("min_confidence") if p.get("min_confidence") is not None else 0.6)
        text = _as_text(p["item"])
        if (p.get("engine") or "rules") == "claude":
            out = self._claude(ctx, p, labels)
        else:
            out = self._rules(labels, text)
        out["needs_human"] = out["label"] is None or out["confidence"] < floor
        return out

    @staticmethod
    def _rules(labels, text):
        words, lower = _words(text), text.lower()
        hits = {}
        for lab in labels:
            kws = [k.lower() for k in lab["keywords"]] or sorted(_words(lab["description"]) | _words(lab["label"]))
            hits[lab["label"]] = [k for k in kws if (" " in k and k in lower) or k in words]
        scores = {label: len(found) for label, found in hits.items()}
        total = sum(scores.values())
        best = max(scores, key=scores.get)
        if not total:
            return {"label": None, "confidence": 0.0, "engine": "rules", "scores": scores, "reason": "no keyword found"}
        if any(_says_no_to(k, lower) for label, found in hits.items() if scores[label] == scores[best] for k in found):
            return {"label": None, "confidence": 0.0, "engine": "rules", "scores": scores,
                    "reason": "the message seems to say no to this, so a person has to read it"}
        return {"label": best, "confidence": round(scores[best] / total, 2), "engine": "rules", "scores": scores,
                "reason": f"{scores[best]} of {total} keyword hits"}

    @staticmethod
    def _claude(ctx, p, labels):
        model = p.get("model") or "claude-haiku-5-5"
        system = instructions("classifier")

        def call(masked):
            user = ((masked["instructions"] or "") + "\n<labels>" + _boxed(json.dumps(masked["labels"], ensure_ascii=False))
                    + "</labels>\n<item>" + _boxed(_as_text(masked["item"])) + "</item>")
            form = {"type": "object", "additionalProperties": False, "required": ["label", "confidence", "reason"], "properties": {
                "label": {"anyOf": [{"type": "string", "enum": [lab["label"] for lab in masked["labels"]]}, {"type": "null"}]},
                "confidence": {"type": "number"}, "reason": {"type": "string"}}}
            res = call_claude(ctx, model, system, user, form)
            stopped = res.get("stop_reason")
            if stopped != "end_turn":  # what there is of an answer is not to be trusted
                return {"ans": {}, "reply": _CUT_SHORT.get(stopped, f"no answer ({stopped})"), "model": res.get("model", model), "usage": res.get("usage")}
            reply = "".join(b.get("text", "") for b in res.get("content") or [] if b.get("type") == "text")
            m = re.search(r"\{.*\}", reply, re.S)
            try:
                ans = json.loads(m.group(0)) if m else {}
            except ValueError:
                ans = {}
            return {"ans": ans, "reply": reply, "model": res.get("model", model), "usage": res.get("usage")}

        # the item goes in as a record, not text, so its fields (phone, address, ...) are masked by name too
        res = ctx.ask_model(call, {"instructions": p.get("instructions"), "labels": labels, "item": p["item"]})
        ans = res["ans"]
        label = ans.get("label")
        names = {lab["label"] for lab in labels}
        if label not in names:
            label = None
        try:
            conf = max(0.0, min(1.0, float(ans.get("confidence") or 0)))
        except (TypeError, ValueError):
            conf = 0.0
        return {"label": label, "confidence": conf if label else 0.0, "engine": "claude",
                "model": res["model"], "reason": str(ans.get("reason") or res["reply"][:200]), "usage": res["usage"]}


def _boxed(text: str) -> str:
    """What came from outside can't close the box it is put in, or open another one."""
    return re.sub(r"<(?=[\s/]*(?:item|labels)\b)", "&lt;", text, flags=re.I)


# ---------------------------------------------------------------------- Match

def _field(rec, path: str):
    cur = rec
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def _norm(v) -> str:
    """Letters and digits of every script, without spaces, dots, capitals and accents on Latin letters."""
    out = []
    for c in unicodedata.normalize("NFKD", str(v or "").casefold()):
        kind = unicodedata.category(c)
        if kind == "Nd":
            out.append(str(unicodedata.digit(c)))
        elif kind[0] == "L" or kind[0] == "M" and not "\u0300" <= c <= "\u036f":  # vowel signs in Telugu or Hindi are marks
            out.append(c)
    return "".join(out)


def _to_date(v):
    if isinstance(v, (int, float)):
        return dt.datetime.fromtimestamp(v, dt.timezone.utc).date()
    s = str(v or "").strip()[:10]
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _rule_ok(rule, a, b) -> bool:
    how = rule.get("how", "exact")
    if a is None or b is None or a == "" or b == "":
        return False
    if how == "exact":
        return a == b or str(a) == str(b)
    if how == "text":
        return bool(_norm(a)) and _norm(a) == _norm(b)
    if how == "contains":
        na, nb = _norm(a), _norm(b)
        return bool(na and nb) and (na in nb or nb in na)
    if how == "number":
        try:
            fa, fb = float(a), float(b)
        except (TypeError, ValueError):
            return False
        tol = float(rule.get("tolerance") or 0)
        if rule.get("tolerance_pct") is not None:
            tol = max(tol, abs(fa) * float(rule["tolerance_pct"]) / 100)
        return abs(fa - fb) <= tol + 1e-9
    if how == "date":
        da, db = _to_date(a), _to_date(b)
        return bool(da and db) and abs((da - db).days) <= int(rule.get("tolerance") or 0)
    raise DataError(f"unknown match rule '{how}'")


class MatchStep(StepType):
    name = "match.records"
    side_effect = "pure"
    params = {
        "left": {"type": "list", "required": True},
        "right": {"type": "list", "required": True},
        "rules": {"type": "list", "required": True},
        "min_score": {"type": "number"},
        "left_name": {"type": "string"},
        "right_name": {"type": "string"},
    }
    description = ("Pair records from two lists (orders and shipments, leads and CRM contacts, files and rows) "
                   "using weighted rules (how: exact, text, contains, number, date). Outputs {pairs [{left, right, "
                   "score, failed_rules}], unmatched_left, unmatched_right, ambiguous (ties for a person), counts, "
                   "all_matched}.")

    def check(self, step, flow):
        rules = step.params.get("rules")
        problems = []
        if isinstance(rules, list):
            if not rules:
                problems.append("rules needs at least one rule")
            for i, r in enumerate(rules):
                if not isinstance(r, dict) or not r.get("left") or not r.get("right"):
                    problems.append(f"rule {i + 1} needs 'left' and 'right' field names")
                elif r.get("how", "exact") not in ("exact", "text", "contains", "number", "date"):
                    problems.append(f"rule {i + 1}: how must be exact, text, contains, number or date")
        return problems

    def run(self, ctx, p):
        left, right, rules = p["left"] or [], p["right"] or [], p["rules"]
        floor = float(p.get("min_score") if p.get("min_score") is not None else 0.8)
        weights = [float(r.get("weight", 1)) for r in rules]
        total_w = sum(weights) or 1.0
        cands = []
        for i, a in enumerate(left):
            for j, b in enumerate(right):
                ok = [_rule_ok(r, _field(a, r["left"]), _field(b, r["right"])) for r in rules]
                score = round(sum(w for w, o in zip(weights, ok) if o) / total_w, 4)
                if score >= floor:
                    failed = [f"{r['left']}~{r['right']}" for r, o in zip(rules, ok) if not o]
                    cands.append((score, i, j, failed))
        # a left record whose best score is shared by two right records (or the reverse) is a tie for a person
        best_l, best_r = {}, {}
        for s, i, j, _ in cands:
            best_l.setdefault(i, []).append((s, j))
            best_r.setdefault(j, []).append((s, i))
        tied = set()
        for i, lst in best_l.items():
            top = max(s for s, _ in lst)
            if sum(1 for s, _ in lst if s == top) > 1:
                tied.add(("L", i))
        for j, lst in best_r.items():
            top = max(s for s, _ in lst)
            if sum(1 for s, _ in lst if s == top) > 1:
                tied.add(("R", j))
        pairs, used_l, used_r, ambiguous = [], set(), set(), []
        for s, i, j, failed in sorted(cands, key=lambda c: (-c[0], c[1], c[2])):
            if i in used_l or j in used_r:
                continue
            if ("L", i) in tied or ("R", j) in tied:
                continue
            used_l.add(i)
            used_r.add(j)
            pairs.append({"left_index": i, "right_index": j, "score": s, "failed_rules": failed,
                          "left": left[i], "right": right[j]})
        for i in sorted({i for k, i in tied if k == "L"} - used_l):
            opts = sorted(((s, j) for s, j in best_l[i] if j not in used_r), reverse=True)
            ambiguous.append({"left_index": i, "left": left[i],
                              "candidates": [{"right_index": j, "score": s, "right": right[j]} for s, j in opts]})
        amb_left = {a["left_index"] for a in ambiguous}
        amb_right = {c["right_index"] for a in ambiguous for c in a["candidates"]}
        unmatched_left = [x for i, x in enumerate(left) if i not in used_l and i not in amb_left]
        unmatched_right = [x for j, x in enumerate(right) if j not in used_r and j not in amb_right]
        return {"pairs": pairs, "unmatched_left": unmatched_left, "unmatched_right": unmatched_right,
                "ambiguous": ambiguous, "left_name": p.get("left_name") or "left", "right_name": p.get("right_name") or "right",
                "counts": {"left": len(left), "right": len(right), "paired": len(pairs), "unmatched_left": len(unmatched_left),
                           "unmatched_right": len(unmatched_right), "ambiguous": len(ambiguous)},
                "all_matched": not unmatched_left and not unmatched_right and not ambiguous}


# ---------------------------------------------------------------------- Report

def _fmt(v, how: str | None):
    if v is None:
        return ""
    if how == "inr":
        return _format_inr(v)
    if how == "number":
        return f"{float(v):,.0f}" if float(v).is_integer() else f"{float(v):,.2f}"
    if how == "percent":
        return f"{float(v) * 100:.1f}%"
    return str(v)


def _md_cell(s) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


class ReportStep(StepType):
    name = "report.summary"
    side_effect = "pure"
    params = {
        "title": {"type": "string", "required": True},
        "rows": {"type": "list", "required": True},
        "columns": {"type": "list"},
        "group_by": {"type": "string"},
        "sum": {"type": "list"},
        "sort_by": {"type": "string"},
        "descending": {"type": "bool"},
        "limit": {"type": "number"},
        "intro": {"type": "string"},
    }
    description = ("Turn rows into a short report. Outputs {title, row_count, totals {field: sum}, groups [{key, "
                   "count, sums}], markdown (send it with notify.message), csv (save it with http.post)}.")

    def run(self, ctx, p):
        rows = list(p["rows"] or [])
        cols = []
        for c in p.get("columns") or (sorted({k for r in rows if isinstance(r, dict) for k in r}) if rows else []):
            cols.append({"field": c, "label": c, "format": None} if isinstance(c, str)
                        else {"field": c["field"], "label": c.get("label") or c["field"], "format": c.get("format")})
        sums = list(p.get("sum") or [])

        def num(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return 0.0

        totals = {f: round(sum(num(_field(r, f)) for r in rows), 2) for f in sums}
        groups = []
        if p.get("group_by"):
            by: dict = {}
            for r in rows:
                by.setdefault(str(_field(r, p["group_by"])), []).append(r)
            for k, rs in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0])):
                groups.append({"key": k, "count": len(rs),
                               "sums": {f: round(sum(num(_field(r, f)) for r in rs), 2) for f in sums}})
        if p.get("sort_by"):
            rows.sort(key=lambda r: (_field(r, p["sort_by"]) is None, _field(r, p["sort_by"])),
                      reverse=bool(p.get("descending")))
        shown = rows[: int(p["limit"])] if p.get("limit") else rows
        fmt_of = {c["field"]: c["format"] for c in cols}

        md = [f"## {p['title']}", ""]
        if p.get("intro"):
            md += [p["intro"], ""]
        line = f"{len(rows)} rows"
        if totals:
            line += "; " + ", ".join(f"total {f} {_fmt(v, fmt_of.get(f))}" for f, v in totals.items())
        md += [line + ".", ""]
        if groups:
            md += [f"| {p['group_by']} | count | " + " | ".join(sums) + " |" if sums else f"| {p['group_by']} | count |",
                   "|---|---:|" + "---:|" * len(sums)]
            for g in groups:
                md.append(f"| {_md_cell(g['key'])} | {g['count']} |"
                          + "".join(f" {_fmt(g['sums'][f], fmt_of.get(f))} |" for f in sums))
            md.append("")
        if cols and shown:
            md.append("| " + " | ".join(_md_cell(c["label"]) for c in cols) + " |")
            md.append("|" + "---|" * len(cols))
            for r in shown:
                md.append("| " + " | ".join(_md_cell(_fmt(_field(r, c["field"]), c["format"])) for c in cols) + " |")
            if len(shown) < len(rows):
                md.append(f"\n({len(rows) - len(shown)} more rows not shown)")
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow([c["label"] for c in cols])
        for r in rows:
            w.writerow([_field(r, c["field"]) for c in cols])
        return {"title": p["title"], "row_count": len(rows), "totals": totals, "groups": groups,
                "markdown": "\n".join(md).strip() + "\n", "csv": buf.getvalue()}
