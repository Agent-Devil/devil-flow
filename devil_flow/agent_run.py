"""What an agent that looks around needs, whatever runs the loop: its looks, one Masker for the whole run, and the limits.

``ask`` hands these to a runner: a closed room (agent_room.py), which is what runs when nothing else is said. For comparing them on
made-up jobs there are the Claude Agent SDK (agent_sdk.py, DEVIL_AGENT_RUNNER=sdk) and our loop without a room (agent_loop.py, own).
A runner is one function, ``talk``: call the model, answer its tool calls with ``Run.show``, set ``run.answer``, turns and cost.
"""
from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable

from .discovery.llm import DEFAULT_MODEL, STAND_INS
from .discovery.schema import problems
from .errors import DataError, PermanentError, StepError, TransientError
from .privacy import Masker

MOST_LETTERS = 60_000  # of one look
LONGEST_TEXT = 1000  # letters of one text in it


def shorter(obj: Any) -> Any:
    """Cuts long texts, after masking and never inside a stand-in."""
    if isinstance(obj, str) and len(obj) > LONGEST_TEXT:
        cut = obj[:LONGEST_TEXT]
        if cut.rfind("[[") > cut.rfind("]]"):
            cut = cut[:cut.rfind("[[")]
        return cut.removesuffix("[") + "…"
    if isinstance(obj, dict):
        return {k: shorter(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [shorter(v) for v in obj]
    return obj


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
    seconds: float = 300  # a look that is running is not interrupted, so it can end later


@dataclass
class Run:
    masker: Masker
    answer: dict | None = None
    seen: list[tuple[str, Any]] = field(default_factory=list)  # (look, what it showed), with the private details in place
    asked: bool = False  # did anything go to the model
    turns: int = 0
    cost_usd: float | None = None
    cost_whole: bool = True  # False when a round was lost on the way, so its cost is missing
    on_round: Callable[[dict], None] | None = None  # told after each round, without what was said; the SDK can't do this

    def note(self, line: dict) -> None:
        if self.on_round:
            self.on_round(line)

    def _hide(self, obj: Any) -> Any:
        """What the model handed back as a stand-in must not come out in clear, also in an error or under another field's name."""
        return self.masker.hide_known(self.masker.mask(obj))

    def show(self, look: Look, args: dict) -> tuple[str, bool]:
        """(text for the model, did it work). A stand-in in the arguments is turned back only here, and what is shown is masked."""
        try:
            shown = shorter(self._hide(look.run(self.masker.unmask(args))))  # in this order: half a key is not recognised any more
        except (KeyError, ValueError, StepError) as e:
            return self._hide(f"not possible: {e}"), False
        except Exception as e:  # noqa: BLE001  the words could hold anything, so only the kind of fault goes out
            return f"not possible: {type(e).__name__}", False
        text = json.dumps(shown, ensure_ascii=False, default=str)
        if len(text) > MOST_LETTERS:
            return "not possible: too much to show", False
        self.seen.append((look.name, self.masker.unmask(shown)))
        return text, True


def runner() -> Callable:
    name = os.environ.get("DEVIL_AGENT_RUNNER") or "room"
    if name == "room":
        from .agent_room import talk
    elif name == "sdk":
        from .agent_sdk import talk
    elif name == "own":
        from .agent_loop import talk
    else:
        raise PermanentError("DEVIL_AGENT_RUNNER must be room, sdk or own")
    return talk


def ask(system: str, question: str, looks: list[Look], schema: dict, run: Run, *, model: str | None = None,
        limits: Limits = Limits(), talk=None) -> dict:
    """Let the agent look around until it answers in the given shape. `run` tells the cost also when this fails."""
    talk = talk or runner()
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
