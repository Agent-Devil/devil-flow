"""Steps that use and save a person's corrections. The logic is in devil_flow/learning.py."""
from __future__ import annotations

from .base import StepType


class RecallStep(StepType):
    """Put it before a judgement step. If a person already fixed a case with the same facts, use their answer.

    params
      skill   name of the judgement, e.g. "ticket_team"; fixes are shared by flows that use the same name
      about   the facts that make two cases alike, e.g. {"product": ..., "problem": ...}. Leave out ids and dates:
              with them no two cases ever match
      for     the judgement step this stands in for

    Output: {"found", "answer", "correction_id", "why", "from_case", "hints", "skill", "about", "key"}
    Route on it with ``when: "=recall.found"`` and ``when: "=not recall.found"``.
    """

    name = "learn.recall"
    side_effect = "pure"
    params = {"skill": {"type": "string", "required": True}, "about": {"type": "object", "required": True},
              "for": {"type": "string", "required": True}}
    description = "Use a person's earlier fix if this client had a case with the same facts."

    def check(self, step, flow):
        from . import default_registry
        from ..learning import teachable

        problems = []
        for p in ("skill", "for"):
            v = step.params.get(p)
            if not isinstance(v, str) or v.startswith("=") or "{{" in v:
                problems.append(f"'{p}' must be plain text, not an expression")
        if problems:
            return problems
        if not isinstance(step.params.get("about"), dict) or not step.params["about"]:
            problems.append("'about' must list at least one fact")
        judge = step.params["for"]
        if judge not in flow.steps:
            return problems + [f"'for' names step '{judge}', which is not in the flow"]
        if step.id not in flow.ancestors(judge):
            problems.append(f"must run before step '{judge}'")
        reg = default_registry()
        if reg.get(flow.steps[judge].type):  # client-specific types are checked again at run time
            why = teachable(flow, judge, reg)
            if why:
                problems.append(why)
        return problems

    def run(self, ctx, p):
        from ..errors import PermanentError
        from ..learning import Learning, teachable

        why = teachable(ctx.flow, p["for"], ctx.engine.registry)
        if why:
            raise PermanentError(why)
        learning = Learning(ctx.engine)
        if not ctx.dry_run:
            learning.harvest(ctx.tenant)
        return learning.recall(ctx.tenant, p["skill"], p["about"])


class RememberStep(StepType):
    """Put it after a human task. Saves the person's answer for the next case with the same facts.

    params
      recall  the learn.recall step whose facts this answers
      from    the human.task step where the person answered (their name is read from the journal)
      answer  the right answer, using the same field names as the judgement step's output
      was     what the judgement step said (optional)
      why     the reason the person gave (optional)
    """

    name = "learn.remember"
    side_effect = "pure"
    params = {"recall": {"type": "string", "required": True}, "from": {"type": "string", "required": True},
              "answer": {"type": "object", "required": True}, "was": {"type": "any"}, "why": {"type": "string"}}
    description = "Save a person's answer so this client's next case with the same facts goes right."

    def check(self, step, flow):
        problems = []
        for p, want in (("recall", "learn.recall"), ("from", "human.task")):
            ref = flow.steps.get(step.params.get(p))
            if ref is None or ref.type != want:
                problems.append(f"'{p}' must name a {want} step")
            elif ref.id not in flow.ancestors(step.id):
                problems.append(f"must run after step '{ref.id}'")
        return problems

    def run(self, ctx, p):
        from ..learning import Learning

        if ctx.dry_run:
            return {"simulated": True, "would_save": p["answer"]}
        return {"correction_id": Learning(ctx.engine).remember(ctx, p["recall"], p["from"], p["answer"],
                                                               p.get("was"), p.get("why"))}
