"""What the model is told on each call, and the shape it must answer in."""
from __future__ import annotations

import json

from .. import expr
from ..agents import instructions
from .company import Company

BRIEF = {
    "deliverable": "What exactly should come out of this: what it looks like, and where should it go?",
    "volume": "How many times a month does this happen, normally and in your busiest month?",
    "success": "How will you know it worked? What would you check?",
    "tools": "Which tools or logins does this work use today, and where is the information kept?",
    "originals": "Can we get the original files or data, not a photo or a retyped copy?",
}

_STR = {"type": "string"}
_NSTR = {"type": ["string", "null"]}
_STRS = {"type": "array", "items": _STR}


def _obj(**props):
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _list(**props):
    return {"type": "array", "items": _obj(**props)}


_ANSWER = _obj(answer=_STR, quote=_STR, not_applicable={"type": "boolean"})

SCHEMA = _obj(
    outcome={"type": "string", "enum": ["fetch", "questions", "cannot_build", "draft"]},
    fetch=_STRS,
    summary=_STR,
    plan=_obj(what=_STR, how=_STR, why=_STR),
    brief=_obj(**{k: _ANSWER for k in BRIEF}),
    questions=_list(about={"type": "string", "enum": [*BRIEF, "costs", "other"]}, question=_STR),
    missing=_list(need=_STR, kind={"type": "string", "enum": ["step", "connection", "person"]}, why=_STR, until_then=_STR),
    risks=_list(risk=_STR, prevent=_STR),
    flow={"anyOf": [{"type": "null"}, _obj(
        id=_STR, name=_STR, case_key=_STR, settings_json=_STR,
        steps=_list(id=_STR, type=_STR, name=_STR, params_json=_STR,
                    join={"type": "string", "enum": ["all", "any"]}),
        edges=_list(**{"from": _STR, "to": _STR, "when": _NSTR}))]},
    trigger_fields=_list(name=_STR, meaning=_STR, example_json=_STR),
    person_enters=_list(step=_STR, example_json=_STR),
    designs=_list(kind={"type": "string", "enum": ["page", "screen"]}, what=_STR, brief=_STR),
    assumptions=_STRS,
    could_not_do=_STRS,
)

# who it is, its protocol and its skill: devil_flow/agents/architect and devil_flow/skills/building-flows
SYSTEM = instructions("architect").replace("@FUNCTIONS@", ", ".join(sorted(expr.FUNCTIONS)))


def user_message(job: str, answers: list[dict], company: Company, masker, last: dict | None = None,
                 problems: list[str] | None = None, feedback: list[str] | None = None, tech: dict | None = None,
                 library: dict | None = None, fetched: list[str] = ()) -> list[str]:
    """[what is the same for every job of this company, the job and what happened to it so far]. The first part is long and is
    sent again in every round, so the brain caches it: nothing that changes may go in it.
    library: {name: {description, text}}. Only names and descriptions are shown until something is fetched."""
    steps = [{k: d[k] for k in ("type", "side_effect", "params", "description")}
             for d in company.registry.describe() if company.step_available(d["type"])]
    same = [_section("step_types", steps), _section("company", {**company.for_model(masker), "tech": masker.mask(tech or {})})]
    parts = [f"<job>\n{masker.text(job)}\n</job>", masker.text(_section("answers", answers))]
    library = library or {}
    unread = {n: masker.text(d["description"]) for n, d in library.items() if n not in fetched}
    if unread:
        parts.append(_section("library", unread))
    parts += [f'<fetched name="{n}">\n{masker.text(library[n]["text"])}\n</fetched>' for n in fetched]
    if feedback:
        parts.append(masker.text(_section("changes_the_person_asked_for", feedback)))
    if last is not None:
        parts.append(masker.text(_section("your_last_design", last)))
    if problems:
        parts.append(masker.text(_section("problems_found_by_the_checks", problems)))
        parts.append("Fix these problems and change nothing else. If one cannot be fixed with what is available, "
                     "say so through questions or missing instead.")
    return ["\n\n".join(same), "\n\n".join(parts)]


def _section(tag: str, value) -> str:
    return f"<{tag}>\n{json.dumps(value, indent=1, ensure_ascii=False, sort_keys=True)}\n</{tag}>"
