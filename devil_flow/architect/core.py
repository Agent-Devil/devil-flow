"""Architect: job in plain words -> questions, "cannot build", or a checked draft."""
from __future__ import annotations

import json
import re

from .. import tech as company_tech
from ..agents import field_skills
from ..privacy import Masker
from . import checks
from .company import Company
from .prompt import BRIEF, SCHEMA, SYSTEM, user_message
from .rehearse import rehearse


def job_from_brief(brief: dict) -> tuple[str, list[str]]:
    """Turn the Diagnoser's architect_brief/1 into (job text, questions a person must settle first)."""
    if brief.get("format") != "architect_brief/1":
        raise ValueError(f"unknown brief format {brief.get('format')!r}")
    # brief["tech"] is not part of the job: pass it to design(tech=...)
    keep = {k: brief.get(k) for k in ("problem", "steps", "baseline", "missing")}
    p = brief["problem"]
    return (f"{p['name']}: {p.get('summary', '')}\n\nWhat we found out about how this work is done today:\n"
            + json.dumps(keep, indent=1, ensure_ascii=False)), [str(q) for q in brief.get("settle_first") or []]


class Architect:
    def __init__(self, brain, max_attempts: int = 3, skills: dict[str, dict] | None = None):
        """skills: {name: {description, text}} it may read, by default every field skill in devil_flow/skills."""
        self.brain = brain
        self.skills = field_skills() if skills is None else skills
        self.max_attempts = max_attempts

    def design(self, job: str, company: Company, answers: list[dict] | None = None, feedback: list[str] | None = None,
               last: dict | None = None, settle_first: list[str] | None = None, prefix: str = "",
               secrets: list[str] | None = None, tech: dict | None = None) -> dict:
        """answers: [{question, answer}]. feedback/last: a person's change requests and the reply they are about.
        secrets: the client's stored secret values, so none can reach the model. Private details are masked before
        each call and put back in the reply, so everything after the call works on the real text.
        tech: what the interviews found out about the company's tools; the company profile's own ``tech`` otherwise.
        What nobody has said about it is asked before the model is called.

        Returns a dict whose ``outcome`` is questions | cannot_build | draft | failed. "failed" means the model's
        design still broke a rule after every attempt; its problems are listed and it can never be approved.
        """
        answers = answers or []
        if not job.strip():
            raise ValueError("describe the job first")
        answered = {a["question"] for a in answers if str(a.get("answer") or "").strip()}
        open_questions = [q for q in settle_first or [] if q not in answered]
        tech = company.tech if tech is None else tech
        about_tech = [q for q in company_tech.open_questions(tech) if q["question"] not in answered]
        if open_questions or about_tech:
            why = (["Your team described this work differently. Settle this first."] if open_questions else []) + (
                ["I need to know what you already use before I design anything, so that it fits."] if about_tech else [])
            return _result("questions", summary=" ".join(why),
                           questions=[{"about": "other", "question": q} for q in open_questions] + about_tech)

        said = _norm(job + "\n" + "\n".join(str(a.get("answer") or "") for a in answers))
        usage = {"model": None, "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0}
        attempts: list[dict] = []
        problems: list[str] | None = None
        result = None
        masker = _masker(company, secrets or [])
        library = {**self.skills, **{f"company/{n}": d for n, d in company.documents.items()}}
        fetched: list[str] = []
        while len(attempts) < self.max_attempts:
            reply, used = self.brain.complete(
                SYSTEM, user_message(job, answers, company, masker, last, problems, feedback, tech, library, fetched), SCHEMA)
            reply = masker.unmask(reply)
            usage = {"model": used["model"], **{k: usage[k] + used.get(k, 0) for k in usage if k != "model"}}
            wanted = _wanted(reply, library, fetched)
            if wanted:  # reading is not an attempt at a design; it ends because each round must read something new
                fetched += wanted
                continue
            result = self._judge(reply, said, company, prefix)
            problems = result["problems"]
            attempts.append({"attempt": len(attempts) + 1, "outcome": reply.get("outcome"), "problems": problems})
            if not problems:
                break
            last = reply
        if problems:
            result["outcome"] = "failed"
        return {**result, "attempts": attempts, "usage": usage, "fetched": fetched}

    # -------------------------------------------------------------------------------------------- one reply

    def _judge(self, reply: dict, said: str, company: Company, prefix: str) -> dict:
        try:
            outcome = reply["outcome"]
            common = {k: reply[k] for k in ("summary", "brief", "assumptions", "could_not_do", "missing", "plan", "risks")}
            common["designs"] = reply.get("designs") or []
            if outcome == "fetch":
                return _result("failed", problems=["outcome is 'fetch' but nothing new from <library> was named; go on "
                                                  "with what you have"], reply=reply, **common)
            questions = [q for q in reply["questions"] if q["question"].strip()]
            if outcome == "questions":
                problems = [] if questions else ["outcome is 'questions' but no question was asked"]
                return _result("questions", questions=questions, problems=problems, reply=reply, **common)
            if outcome == "cannot_build":
                problems = [] if reply["missing"] else ["outcome is 'cannot_build' but nothing is listed as missing"]
                return _result("cannot_build", problems=problems, reply=reply, **common)

            # a draft may not start while the brief has a blank: ask, whatever the model preferred
            blank = [k for k in BRIEF if _blank(k, reply["brief"][k])]
            if blank:
                asked = {q["about"] for q in questions}
                questions += [{"about": k, "question": BRIEF[k]} for k in blank if k not in asked]
                return _result("questions", questions=questions, reply=reply, **common)

            problems = [f"brief.{k}: the quote \"{a['quote']}\" is not in what the person said; quote them exactly "
                        "or leave it empty" for k, a in reply["brief"].items()
                        if a["quote"].strip() and _norm(a["quote"]) not in said]
            doc, trigger, person_enters, decode_problems = _decode(reply, prefix)
            problems += decode_problems
            if doc is None or decode_problems:
                return _result("draft", problems=problems, reply=reply, **common)
            verdict = inspect(doc, company, trigger, person_enters)
            return _result("draft", flow=doc, trigger_fields=reply["trigger_fields"], trigger_example=trigger,
                           person_enters=person_enters, problems=problems + verdict["problems"], reply=reply,
                           **{k: verdict[k] for k in ("unchecked", "uses", "gated", "practice")}, **common)
        except (KeyError, TypeError, AttributeError) as e:
            return _result("draft", problems=[f"the answer did not have the agreed shape: {type(e).__name__}: {e}"],
                           reply=reply)


def _wanted(reply: dict, library: dict, fetched: list[str]) -> list[str]:
    names = reply.get("fetch") if reply.get("outcome") == "fetch" else None
    return [n for n in dict.fromkeys(names or []) if n in library and n not in fetched]


def _masker(company: Company, secrets: list[str]) -> Masker:
    """Everyone's name and address is hidden. Ids and roles stay: the model must be able to name an approver."""
    people = {pid: {k: v for k, v in p.items() if str(v).lower() not in company.people}
              for pid, p in company.people.items()}
    return Masker.for_client({"people": people}, secrets)


def inspect(doc: dict, company: Company, trigger: dict, person_enters: dict) -> dict:
    """All checks on a finished draft. Also run again at approval time, against the step library as it is then."""
    report = checks.check(doc, company, trigger, person_enters)
    out = {"problems": report.problems, "unchecked": report.unchecked, "uses": sorted(set(report.actions.values())),
           "gated": sorted(report.gated), "practice": None}
    if not report.problems:  # only a draft that passes the static checks is worth playing
        out["practice"] = rehearse(doc, company, trigger, person_enters, report)
        out["problems"] = out["practice"].pop("problems")
    return out


def _result(outcome: str, **kw) -> dict:
    base = {"outcome": outcome, "summary": "", "plan": {}, "risks": [], "designs": [], "fetched": [], "brief": {}, "questions": [], "missing": [], "assumptions": [],
            "could_not_do": [], "flow": None, "trigger_fields": [], "trigger_example": {}, "person_enters": {},
            "problems": [], "unchecked": [], "uses": [], "gated": [], "practice": None, "reply": None,
            "attempts": [], "usage": {"model": None, "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0}}
    return {**base, **kw}


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w₹%.@/:-]+", " ", s.lower()).split())


def _blank(field: str, a: dict) -> bool:
    if a["not_applicable"] and field == "originals":
        return False
    if not a["answer"].strip():
        return True
    return field != "tools" and len(_norm(a["quote"])) < 2  # an answer nobody gave is a guess


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _decode(reply: dict, prefix: str) -> tuple[dict | None, dict, dict, list[str]]:
    """The model's lists and JSON strings -> a flow document, an example trigger and example human answers."""
    problems: list[str] = []

    def load(text, where, want=None):
        try:
            v = json.loads(text)
        except (ValueError, TypeError):
            problems.append(f"{where} is not valid JSON")
            return want() if want else None
        if want and not isinstance(v, want):
            problems.append(f"{where} must be a JSON object")
            return want()
        return v

    f = reply["flow"]
    if f is None:
        return None, {}, {}, ["outcome is 'draft' but flow is null"]
    steps: dict = {}
    for s in f["steps"]:
        if s["id"] in steps:
            problems.append(f"two steps have the id '{s['id']}'")
        steps[s["id"]] = {"type": s["type"], "name": s["name"], "join": s["join"],
                          "params": load(s["params_json"], f"step '{s['id']}': params_json", dict)}
    edges = [{"from": e["from"], "to": e["to"], **({"when": e["when"]} if e["when"] else {})} for e in f["edges"]]
    settings = load(f["settings_json"] or "{}", "settings_json", dict)
    flow_id = "_".join(x for x in (_slug(prefix), _slug(f["id"])) if x)[:48].strip("_")
    doc = {"flow": flow_id, "name": f["name"], "description": reply["summary"], "case_key": f["case_key"],
           **({"config": {"settings": settings}} if settings else {}), "steps": steps, "edges": edges}
    trigger = {t["name"]: load(t["example_json"], f"trigger_fields '{t['name']}': example_json")
               for t in reply["trigger_fields"]}
    enters = {p["step"]: load(p["example_json"], f"person_enters '{p['step']}': example_json", dict)
              for p in reply["person_enters"]}
    for sid in enters:
        if steps.get(sid, {}).get("type") != "human.task":
            problems.append(f"person_enters names '{sid}', which is not a human.task step")
    return doc, trigger, enters, problems
