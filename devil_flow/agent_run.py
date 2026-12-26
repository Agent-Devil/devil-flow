"""What an agent that looks around needs, whatever runs the loop: its looks, one Masker for the whole run, and the limits.

``ask`` hands these to a runner. Today that is the Claude Agent SDK (agent_sdk.py). Another one, such as a loop of our own,
needs only the same ``talk``: call the model, answer its tool calls with ``Run.show``, set ``run.answer``, turns and cost.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from .discovery.llm import DEFAULT_MODEL, STAND_INS
from .discovery.schema import problems
from .errors import DataError, StepError, TransientError
from .privacy import Masker

MOST_LETTERS = 60_000  # of one look


@dataclass
class Look:
    """Something the agent may look at. `run` gets the arguments as a dict and must change nothing."""
    name: str
    description: str
    fields: dict[str, dict]
    run: Callable[[dict], Any]

    @property
    def schema(self) -> dict:
        return {"type": "object", "properties": self.fields, "required": list(self.fields), "additionalProperties": False}


@dataclass
class Limits:
    turns: int = 12
    usd: float = 0.5  # by the runner's own estimate, so a run can end a little above it
    seconds: float = 300


@dataclass
class Run:
    masker: Masker
    answer: dict | None = None
    seen: list[tuple[str, Any]] = field(default_factory=list)  # (look, what it showed), with the private details in place
    turns: int = 0
    cost_usd: float | None = None

    def show(self, look: Look, args: dict) -> tuple[str, bool]:
        """(text for the model, did it work). A stand-in in the arguments is turned back only here, and what is shown is masked."""
        try:
            shown = self.masker.mask(look.run(self.masker.unmask(args)))
        except (KeyError, ValueError, StepError) as e:
            return self.masker.text(f"not possible: {e}"), False
        except Exception as e:  # noqa: BLE001  the words could hold anything, so only the kind of fault goes out
            return f"not possible: {type(e).__name__}", False
        text = json.dumps(shown, ensure_ascii=False, default=str)
        if len(text) > MOST_LETTERS:
            return "not possible: too much to show", False
        self.seen.append((look.name, self.masker.unmask(shown)))
        return text, True


def ask(system: str, question: str, looks: list[Look], schema: dict, run: Run, *, model: str | None = None,
        limits: Limits = Limits(), talk=None) -> dict:
    """Let the agent look around until it answers in the given shape. `run` tells the cost also when this fails."""
    if talk is None:
        from .agent_sdk import talk
    hide = run.masker.text
    try:
        asyncio.run(asyncio.wait_for(talk(hide(system) + STAND_INS, hide(question), looks, schema, run, model or DEFAULT_MODEL, limits), limits.seconds))
    except TimeoutError as e:
        raise TransientError(f"no answer within {limits.seconds:g} seconds") from e
    wrong = ["no answer"] if run.answer is None else problems(run.answer, schema, "answer")
    if wrong:
        run.answer = None
        raise DataError("the agent's answer has the wrong shape", problems=wrong)
    run.answer = run.masker.unmask(run.answer)
    return run.answer
