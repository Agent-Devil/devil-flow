"""The fixed shape of an interview record, and a small checker for it.

Differences from the v0.1 prompt's shape: numbers are split into a count and a unit ("110" per "day") so that
code does the arithmetic, never the AI, and each count says whether it covers one person or the whole team.
"""
from __future__ import annotations

from typing import Any

from ..tech import KINDS

PERIODS = ["hour", "day", "week", "month", "quarter", "year"]
UNITS = ["minutes", "hours", "days"]
CONFIDENCE = ["confirmed", "stated", "inferred"]


def _obj(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _list(item: dict) -> dict:
    return {"type": "array", "items": item}


def _enum_or_null(values: list[str]) -> dict:
    return {"anyOf": [{"type": "string", "enum": values}, {"type": "null"}]}


STR = {"type": "string"}
NUM = {"type": ["number", "null"]}
BOOL = {"type": ["boolean", "null"]}
STRS = _list(STR)
DURATION = _obj(amount=NUM, unit=_enum_or_null(UNITS))

STEP = _obj(
    action=STR, actor=STR, actor_department=STR, inputs=STRS, outputs=STRS, tools=STRS,
    receives_from=STR, receives_channel=STR, handoff_to=STR, handoff_channel=STR,
    decision_rules=STRS, is_manual=BOOL, is_field_work=BOOL, access_needed=STRS, exceptions=STRS,
    pain_points=STRS, evidence_offered=STRS,
    how_often=_obj(count=NUM, per=_enum_or_null(PERIODS),
                   covers={"type": "string", "enum": ["me", "team", "unclear"]}),
    time_each=DURATION,
    people_at_once=NUM,
    wait_before=DURATION,
    goes_wrong=_obj(count=NUM, out_of=NUM, fix_time=DURATION),
    money_lost=_obj(amount_inr=NUM, per=_enum_or_null(PERIODS), why=STR),
    confidence={"type": "string", "enum": CONFIDENCE},
)
OPERATION = _obj(name=STR, trigger=STR, end_point=STR, pain_points=STRS, steps=_list(STEP))
TOOL = _obj(
    name=STR, kind={"type": "string", "enum": KINDS}, used_for=STR, holds=STRS, connects_to=STRS, connects_by=STR,
    cost=_obj(amount=NUM, per=_enum_or_null(PERIODS)), cost_note=STR,
)
RECORD = _obj(
    status={"type": "string", "enum": ["complete", "partial", "stopped_by_interviewee"]},
    language=STR,
    operations=_list(OPERATION),
    tech=_list(TOOL),
    people_to_interview=_list(_obj(name_or_role=STR, why=STR)),
    gaps=_list(_obj(question=STR, who_can_answer=STR,
                    priority={"type": "string", "enum": ["high", "medium", "low"]})),
    skipped_topics=STRS, flags_for_coo=STRS, key_quotes=STRS,
)


def blank_step(**known) -> dict:
    """A step with nothing known, plus what is given. Unknown means null or empty, never a guess."""
    none = {"amount": None, "unit": None}
    step = {
        "action": "", "actor": "", "actor_department": "", "inputs": [], "outputs": [], "tools": [],
        "receives_from": "", "receives_channel": "", "handoff_to": "", "handoff_channel": "",
        "decision_rules": [], "is_manual": None, "is_field_work": None, "access_needed": [], "exceptions": [],
        "pain_points": [], "evidence_offered": [],
        "how_often": {"count": None, "per": None, "covers": "unclear"},
        "time_each": dict(none), "people_at_once": None, "wait_before": dict(none),
        "goes_wrong": {"count": None, "out_of": None, "fix_time": dict(none)},
        "money_lost": {"amount_inr": None, "per": None, "why": ""},
        "confidence": "stated",
    }
    unknown = set(known) - set(step)
    if unknown:
        raise KeyError(f"not a step field: {sorted(unknown)}")
    step.update(known)
    return step


def tool(name: str, kind: str = "app", **known) -> dict:
    """A tool with nothing known but its name, plus what is given."""
    return {"name": name, "kind": kind, "used_for": "", "holds": [], "connects_to": [], "connects_by": "",
            "cost": {"amount": None, "per": None}, "cost_note": "", **known}


def _is(value: Any, kind: str) -> bool:
    if kind == "null":
        return value is None
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, {"object": dict, "array": list, "string": str, "boolean": bool}[kind])


def problems(value: Any, schema: dict, where: str = "record") -> list[str]:
    """Every way ``value`` breaks ``schema``. Covers only the JSON Schema keywords used in this package."""
    if "anyOf" in schema:
        if any(not problems(value, s, where) for s in schema["anyOf"]):
            return []
        return [f"{where}: {value!r} is not allowed"]
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if not any(_is(value, k) for k in kinds):
        return [f"{where}: expected {' or '.join(kinds)}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{where}: {value!r} is not one of {schema['enum']}"]
    out: list[str] = []
    if isinstance(value, dict):
        props = schema["properties"]
        out += [f"{where}.{k}: missing" for k in schema["required"] if k not in value]
        out += [f"{where}.{k}: not a known field" for k in value if k not in props]
        for k in props:
            if k in value:
                out += problems(value[k], props[k], f"{where}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out += problems(v, schema["items"], f"{where}[{i}]")
    return out
