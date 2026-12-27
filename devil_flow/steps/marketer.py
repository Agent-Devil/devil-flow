"""The Marketer as a step of a flow: each run is one move towards a post (a refusal, questions, a fact sheet or a draft).

It asks Claude with the client's own key, private details masked, and gives back text for the next step. It posts nothing.
"""
from __future__ import annotations

import json

from ..errors import DataError
from .base import StepType
from .skills import _CUT_SHORT, call_claude

MODEL = "claude-opus-5-6"
NOTHING = {"why": "", "instead": [], "questions": [], "facts": [], "text": "", "lines": [], "used": [], "left_out": [], "unproved": []}


class _Claude:
    """What marketer.py needs of a model, inside a step: ask_model masks what goes out and restores what comes back."""

    def __init__(self, ctx, name):
        self.ctx, self.name = ctx, name

    def ask(self, task, system, payload, schema):
        from ..discovery.schema import problems as shape_problems  # discovery needs the engine, which needs the steps

        def call(masked):
            res = call_claude(self.ctx, self.name, system, json.dumps(masked, ensure_ascii=False), schema, max_tokens=16_000)
            if res.get("stop_reason") != "end_turn":
                raise DataError(f"no usable draft: {_CUT_SHORT.get(res.get('stop_reason'), 'no answer')}")
            try:
                return json.loads("".join(b.get("text", "") for b in res.get("content") or [] if b.get("type") == "text"))
            except ValueError:
                raise DataError("Claude's answer could not be read") from None
        answer = self.ctx.ask_model(call, payload)
        if wrong := shape_problems(answer, schema, task):
            raise DataError("Claude's answer has the wrong shape", problems=wrong[:10])
        return answer


def _lines(value) -> list[str]:
    """A list of texts, or a text with one on each line, as a person types it."""
    return [x.strip() for x in (value.splitlines() if isinstance(value, str) else map(str, value or [])) if x.strip()]


class MarketerPostStep(StepType):
    name = "marketer.post"
    side_effect = "read"
    params = {"job": {"type": "string", "required": True}, "company": {"type": "object"}, "answers": {"type": "list"}, "facts": {"type": "any"},
              "draft": {"type": "string"}, "problems": {"type": "any"}, "at_once": {"type": "number"}, "model": {"type": "string"}}
    usual_empty = ("company",)
    description = ("One move of the Marketer towards a post, by asking Claude. It never posts. outcome says which move: refused (why, instead: "
                   "honest topics), questions (questions for the person who knows; at_once is the most it may ask now, 0 for none), facts (facts "
                   "[{fact, quote}]: a person has to approve this sheet) or draft (text, unproved: lines without a fact). It drafts only when "
                   "facts holds the approved sheet (a list, or a text with one fact on each line). answers: [{questions, answer}]. To "
                   "improve a draft give draft and problems. company: {about, key_messages, facts, languages, voice}. A draft still needs "
                   "text.check, source.check and an approval.")

    def line(self, p):
        return "claude"

    def run(self, ctx, p):
        from .. import marketer

        answers = [a for a in p.get("answers") or [] if isinstance(a, dict) and str(a.get("answer") or "").strip()]
        most = 1 if p.get("at_once") is None else int(p["at_once"])
        out = marketer.post(_Claude(ctx, p.get("model") or MODEL), p.get("company") or {}, p["job"], answers, _lines(p.get("facts")),
                            _lines(p.get("problems")), p.get("draft") or "", most)
        return {**NOTHING, **out}
