"""The one place this package talks to an AI model.

A model has two methods, so real Claude and the stand-in (standin.py) are interchangeable:

* ``chat(system, messages, note)``   the next message in a conversation
* ``ask(task, system, payload, schema)``   one question, answered as JSON in a fixed shape

NOT RUN AGAINST REAL CLAUDE YET: there is no API key. The request and reply handling is tested with the real
SDK against a fake server only. To use it: ``pip install -e ".[ai]"``, then ``ant auth login`` or set
ANTHROPIC_API_KEY. Claude Opus 5.6 needs 30-day data retention on Anthropic's side; decide that before
any real staff interview.
"""
from __future__ import annotations

import json
import os
from typing import Protocol

from ..errors import DataError, PermanentError, TransientError
from .schema import problems

DEFAULT_MODEL = "claude-opus-5-6"


class Model(Protocol):
    name: str

    def chat(self, system: str, messages: list[dict], note: str | None = None) -> str: ...

    def ask(self, task: str, system: str, payload: dict, schema: dict) -> dict: ...


class ClaudeModel:
    def __init__(self, client=None, model: str | None = None):
        if client is None:
            import anthropic
            client = anthropic.Anthropic()
        self.client = client
        self.name = model or os.environ.get("DEVIL_DISCOVERY_MODEL", DEFAULT_MODEL)
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    def _send(self, *, effort: str, max_tokens: int, schema: dict | None = None, **request) -> str:
        import anthropic

        output: dict = {"effort": effort}
        if schema:
            output["format"] = {"type": "json_schema", "schema": schema}
        try:
            with self.client.beta.messages.stream(
                model=self.name, max_tokens=max_tokens, output_config=output,
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **request,
            ) as stream:
                reply = stream.get_final_message()
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError) as e:
            raise TransientError(f"Claude is not reachable right now: {e}") from e
        except anthropic.APIStatusError as e:
            raise PermanentError(f"Claude refused the request ({e.status_code}): {e.message}") from e
        for k in self.usage:
            self.usage[k] += getattr(reply.usage, k) or 0
        if reply.stop_reason != "end_turn":
            raise DataError(f"no usable answer from Claude: {reply.stop_reason}", stop_reason=reply.stop_reason)
        texts = [b.text for b in reply.content if b.type == "text"]
        if not texts:
            raise DataError("Claude sent an empty answer")
        return texts[-1] if schema else "".join(texts)

    def chat(self, system, messages, note=None):
        msgs = list(messages)
        if note:  # an instruction from us, kept apart from what the person said
            msgs.append({"role": "system", "content": note})
        return self._send(effort="medium", max_tokens=16000, system=system, messages=msgs,
                          cache_control={"type": "ephemeral"}).strip()

    def ask(self, task, system, payload, schema):
        content = json.dumps(payload, ensure_ascii=False)
        wrong: list[str] = []
        for _ in range(2):
            extra = "" if not wrong else "\n\nYour last answer was refused:\n- " + "\n- ".join(wrong[:20])
            try:
                text = self._send(effort="high", max_tokens=64000, schema=schema, system=system,
                                  messages=[{"role": "user", "content": content + extra}])
                answer = json.loads(text)
            except json.JSONDecodeError as e:
                wrong = [f"not valid JSON: {e}"]
                continue
            except DataError as e:
                if e.details.get("stop_reason") != "schema_enforcement_failed":
                    raise
                wrong = ["it did not match the schema"]
                continue
            wrong = problems(answer, schema, task)
            if not wrong:
                return answer
        raise DataError(f"Claude's {task} answer has the wrong shape", problems=wrong)
