"""An agent as a step of a flow: it looks around, proposes changes, waits for people's decisions, and ends with an answer."""
from __future__ import annotations

import copy
import json
import re

from ..errors import PermanentError, Suspend
from ..flow import Step
from .base import StepType

NAME = re.compile(r"[a-z][a-z0-9_]{0,47}")
KINDS = ("string", "integer", "number", "boolean")


def _fields(fields, where: str) -> list[str]:
    if not isinstance(fields, dict):
        return [f"{where}: fields must be like {{\"order\": {{\"type\": \"string\"}}}}"]
    return [f"{where}: field '{k}' must have a name in small letters and a type: {', '.join(KINDS)}"
            for k, f in fields.items() if not NAME.fullmatch(str(k)) or not isinstance(f, dict) or f.get("type") not in KINDS or not set(f) <= {"type", "description"}]


class AgentWorkStep(StepType):
    """
    params
      job       what to do, in words. Everything about this one company belongs here or in `about`
      about     data the agent needs from the start. Private details in it are masked
      looks     {"orders": {"type": "http.get", "about": "What the look shows", "params": {"url": ...}, "into": "query",
                            "fields": {"status": {"type": "string"}}}}
                What the agent may look at. It fills only the fields, and they go only `into` the param named there
      changes   {"publish_post": {"flow": "publish_post", "about": "When to use it", "fields": {"text": {"type": "string"}}}}
                What it may propose. Each proposal starts a case of that flow, with the fields as its trigger. The flow needs an
                approval with a `maker` before everything that reaches outside, and may not move money (proposals.py)
      answer    {"summary": {"type": "string"}}   what it has to say at the end
      limits    {"usd": 1, "turns": 20, "seconds": 300, "proposals": 3}   usd, turns and proposals for the whole job,
                seconds for each stretch of work between two waits

    The client has to agree (config ai.agents: true) and to have a Claude key of its own (secret anthropic_api_key).
    Output: {"answer": {...}, "proposals": [{"name", "case", "result"}], "turns", "cost_usd", "cost_whole"}
    """

    name = "agent.work"
    side_effect = "write"
    params = {"job": {"type": "string", "required": True}, "answer": {"type": "object", "required": True}, "about": {"type": "any"},
              "looks": {"type": "object"}, "changes": {"type": "object"}, "limits": {"type": "object"},
              "agent": {"type": "string"}, "model": {"type": "string"}}
    usual_empty = ("agent", "model", "about", "limits")
    description = ("An AI agent does a job of several rounds: it looks (looks), proposes changes (changes: each becomes a case of the named flow, "
                   "with its own approval), waits for people's decisions and ends with an answer in the given fields. It changes nothing itself.")

    def line(self, p):
        return "claude"

    def settles(self, params):
        return True  # it sends nothing that can't be asked again

    def check(self, step, flow):
        from ..agents import names
        p, problems = step.params, []
        for part in ("looks", "changes", "answer", "limits"):
            if not isinstance(p.get(part, {}), dict):
                problems.append(f"{part} must be written out, not computed")  # it could widen what the agent may do
        if problems:
            return problems
        if p.get("agent", "worker") not in names():
            problems.append(f"there is no agent '{p.get('agent')}'")
        problems += _fields(p["answer"], "answer") + ([] if p["answer"] else ["answer needs at least one field"])
        for kind, needed, known in (("looks", {"type", "about"}, {"type", "about", "params", "into", "fields"}),
                                    ("changes", {"flow", "about", "fields"}, {"flow", "about", "fields"})):
            for name, c in p.get(kind, {}).items():
                where = f"{kind}.{name}"
                if not NAME.fullmatch(name) or not isinstance(c, dict) or not needed <= set(c) <= known:
                    problems.append(f"{where} needs a name in small letters, and {', '.join(sorted(needed))}")
                    continue
                problems += _fields(c.get("fields", {}), where)
                if any(isinstance(c.get(k), str) and (c[k].startswith("=") or "{{" in c[k]) for k in ("type", "flow", "into")):
                    problems.append(f"{where}: type, flow and into must be written out, not computed")
                if c.get("fields") and kind == "looks" and not isinstance(c.get("into"), str):
                    problems.append(f"{where}: into must name the param that the fields go into")
        both = set(p.get("looks", {})) & set(p.get("changes", {}))
        problems += [f"'{name}' is a look and a change" for name in sorted(both)]
        for k, v in p.get("limits", {}).items():
            if k not in ("usd", "turns", "seconds", "proposals") or isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
                problems.append("limits: usd, turns, seconds and proposals must be numbers above 0")
        return problems

    def _look(self, ctx, name: str, c: dict):
        from ..agent_run import Look
        st, fixed, into = ctx.engine.registry.get(c["type"]), c.get("params") or {}, c.get("into")
        if st is None or st.side_effect != "read" or st.agent_fills is None:
            raise PermanentError(f"looks.{name}: an agent can't look with {c['type']}")
        if c.get("fields") and into not in st.agent_fills:
            raise PermanentError(f"looks.{name}: an agent may fill only {', '.join(st.agent_fills) or 'nothing'} of {c['type']}")

        def run(args):
            p = {**fixed, into: {**args, **(fixed.get(into) or {})}} if args else fixed  # what the flow fixed can't be changed
            own = copy.copy(ctx)
            own.step = Step(ctx.step_id, c["type"], p)
            return ctx.scrub(st.run(own, p))
        return Look(name, c["about"], c.get("fields") or {}, run)

    def run(self, ctx, p):
        from .. import outgoing
        from ..agent_run import Limits, Look, Run
        from ..agents import instructions
        from ..discovery.llm import DEFAULT_MODEL, STAND_INS
        from ..key_places import HOME
        from ..privacy import Masker

        if ((ctx.config.get("ai") or {}).get("agents")) is not True:
            raise PermanentError("this client has not agreed that an AI agent works here (config ai.agents)")
        from ..agent_graph import Job  # needs LangGraph, which only a server with agents has

        lim = p.get("limits") or {}
        limits = Limits(turns=int(lim.get("turns", 20)), usd=float(lim.get("usd", 1)), seconds=float(lim.get("seconds", 300)))
        masker = Masker.for_client(ctx.config, ctx.engine.secrets.values(ctx.tenant))
        run = Run(masker, on_round=lambda line: ctx.note("the AI model's round", **line))
        looks = [self._look(ctx, name, c) for name, c in (p.get("looks") or {}).items()]
        changes = {name: (c["flow"], Look(name, "PROPOSES a change; people decide. " + c["about"], c["fields"], None)) for name, c in (p.get("changes") or {}).items()}
        schema = {"type": "object", "properties": p["answer"], "required": list(p["answer"]), "additionalProperties": False}
        address = (ctx.config.get("claude") or {}).get("api_base")
        if address:
            try:
                outgoing.usable(address)
            except outgoing.NotAllowed as e:
                raise PermanentError(f"Claude's address can't be used: {e}") from e
        job = Job(ctx, run, looks, changes, schema, limits, int(lim.get("proposals", 3)))
        about = "" if p.get("about") is None else "\n\n" + json.dumps(masker.mask(p["about"]), ensure_ascii=False, default=str)
        end = job.go(p.get("model") or DEFAULT_MODEL, masker.text(instructions(p.get("agent") or "worker")) + STAND_INS,
                     masker.text(p["job"]) + about, ctx.secret("anthropic_api_key", address or HOME["anthropic_api_key"]), address)
        if "waits" in end:
            raise Suspend(f"waiting until people have decided what the agent proposed in {end['waits']['case']}", **end["waits"])
        ctx.note("the AI agent is done", masked=dict(masker.counts))
        kept = job.place.kept
        return {"answer": masker.unmask(end["answer"]), "proposals": end["results"], "turns": end["turns"] + kept["lost_turns"],
                "cost_usd": round(end["usd"] + kept["lost"], 6), "cost_whole": not kept["lost_turns"]}

    def simulate(self, ctx, p):
        """No model is asked. The answer is empty text and zeros, so that the steps after it can be tried."""
        empty = {"string": "", "integer": 0, "number": 0, "boolean": False}
        return {"simulated": True, "answer": {k: empty[f["type"]] for k, f in p["answer"].items()}, "proposals": [], "turns": 0, "cost_usd": 0, "cost_whole": True}
