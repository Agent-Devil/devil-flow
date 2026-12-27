"""Runs an agent's loop ourselves, on the plain `anthropic` package. The other way is the Claude Agent SDK (agent_sdk.py).

    pip install -e ".[ai]"
    DEVIL_AGENT_RUNNER=own      the SDK stays the default until this one has done as well on the same jobs

Ask the model, let the gate check every look it wants, show it the results, and repeat until it answers. Stage 1: an agent
can only look, so everything here is refused unless it is a look we handed in, with arguments of the right shape.

* Nothing is done with a reply that was cut off, declined or broken. A look runs only from a whole reply that asks for it.
* What was said is never changed afterwards, only added to. Claude checks that.
* The price of the next round is reckoned before it is sent, as if every byte were a token, and the length of the reply is cut
  to the money that is left. So a run stays under its limit, except that a request the package sends again may be charged twice.
* No other model steps in when Claude declines: the price and the notes it thinks with belong to one model.

The parts that know Claude are `Claude` and PRICES. NOT RUN AGAINST REAL CLAUDE YET.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import dataclass
from typing import Any

from .agent_run import Limits, Look, Run
from .discovery.schema import problems
from .errors import DataError, PermanentError, TransientError

LONGEST_REPLY = 16_000  # tokens, what it thinks included
SHORTEST_REPLY = 1_000  # with money for less than this another round is no use
MOST_CALLS = 8          # looks in one reply
SECOND_TRIES = 1        # after a reply that can't be used
STAND_IN = re.compile(r"\[\[[A-Z]+_\d+_[0-9a-f]{8}\]\]")


@dataclass
class Price:
    """Dollars for a million tokens."""
    read: float     # new to the model
    write: float    # and kept for the next round
    again: float    # kept from an earlier round
    reply: float


# Checked 26 December 2026. A model that isn't here is refused, because its cost could not be limited.
PRICES = {"claude-opus-5-6": Price(4, 5, 0.2, 20), "claude-sonnet-5-6": Price(2, 2.5, 0.1, 10)}


@dataclass
class Call:
    id: str
    name: str
    args: Any


@dataclass
class Reply:
    content: Any       # goes back to the model exactly as it came
    calls: list[Call]
    text: str
    end: str           # looks, answer, bad_shape, cut_off, declined, broke_off, or another word that we don't know
    tokens: int        # everything up to and with this reply
    usd: float


# ---------------------------------------------------------------------- the gate

def refusal(looks: dict[str, Look], call: Call, run: Run) -> str | None:
    """Why this call may not happen, or None. Never repeats what the model sent, as that could be a private detail."""
    look = looks.get(call.name)
    if look is None:
        return "there is no such look. You have: " + ", ".join(looks)
    if not isinstance(call.args, dict):
        return "the arguments must be an object"
    try:
        args = run.masker.unmask(call.args)
        strange = STAND_IN.search(json.dumps(args, ensure_ascii=False, default=str))
        wrong = problems(args, look.schema)
    except RecursionError:
        return "the arguments are nested too deep"
    if strange:
        return "it holds a stand-in that was not given in this run"
    if wrong:
        fields = ", ".join(f"{k} ({v.get('type', 'see its description')})" for k, v in look.fields.items())
        return "the arguments have the wrong shape. " + (f"Exactly these are needed: {fields}" if fields else "This look takes none")
    return None


# ---------------------------------------------------------------------- the loop

async def talk(system: str, question: str, looks: list[Look], schema: dict, run: Run, model: str, limits: Limits) -> None:
    by_name = {k.name: k for k in looks}
    if len(by_name) != len(looks):
        raise PermanentError("two looks have the same name")
    async with Claude(model, system, looks, schema, limits.seconds) as claude:
        said: list[dict] = [{"role": "user", "content": question}]
        spent, tokens, new, tries = 0.0, 0, claude.size + _size(question), 0
        while True:
            if run.turns >= limits.turns:
                raise DataError(f"no answer after {limits.turns} turns")
            longest = min(LONGEST_REPLY, claude.affordable(limits.usd - spent, tokens + new))
            if longest < SHORTEST_REPLY:
                raise DataError(f"no answer for {limits.usd:g} dollars")
            run.asked = True
            try:
                reply = await claude.reply(said, longest)
            except BaseException as e:  # also when the time is up
                run.cost_whole = False
                run.note({"round": run.turns + 1, "end": "no reply", "why": type(e).__name__, "cost_usd": "not known"})
                raise
            spent, tokens = spent + reply.usd, reply.tokens
            run.turns, run.cost_usd = run.turns + 1, spent
            line = {"round": run.turns, "end": reply.end, "cost_usd": round(reply.usd, 6)}
            if reply.end == "broke_off":  # its last count never came
                run.cost_whole, line["cost_usd"] = False, f"at least {reply.usd:.6f}"

            if reply.end == "looks":
                shown, line["looks"] = [], []
                for i, call in enumerate(reply.calls):
                    await asyncio.sleep(0)  # so that the time limit is seen between two looks
                    no = f"at most {MOST_CALLS} looks at once" if i >= MOST_CALLS else refusal(by_name, call, run)
                    text, worked = (f"refused: {no}", False) if no else run.show(by_name[call.name], call.args)
                    shown.append({"type": "tool_result", "tool_use_id": call.id, "content": text, "is_error": not worked})
                    line["looks"].append({"look": call.name if call.name in by_name else "not a look", "result": "refused" if no else "shown" if worked else "failed"})
                run.note(line)
                said += [{"role": "assistant", "content": reply.content}, {"role": "user", "content": shown}]
                new = sum(_size(s["content"]) for s in shown)
                continue

            run.note(line)
            if reply.end == "answer":
                wrong = _answer(reply.text, schema, run)
                if not wrong:
                    return
                more = [{"role": "assistant", "content": reply.content},
                        {"role": "user", "content": "This answer can't be used. " + wrong + " Answer again, in the given shape."}]
            elif reply.end == "bad_shape":
                more, wrong = [], "the reply never fitted the given shape"  # it is thrown away, and the same is asked again
            elif reply.end == "cut_off":
                raise DataError(f"no answer for {limits.usd:g} dollars" if longest < LONGEST_REPLY else "the reply was too long and was cut off")
            elif reply.end == "declined":
                raise DataError("Claude declined to answer")
            else:
                raise TransientError("Claude's reply broke off or ended in a way we don't know")
            tries += 1
            if tries > SECOND_TRIES:
                raise DataError("the agent's answer has the wrong shape", problems=[wrong])
            said += more
            new = sum(_size(m["content"]) for m in more if m["role"] == "user")


def _answer(text: str, schema: dict, run: Run) -> str:
    """Takes the answer, or says what is wrong with it."""
    try:
        answer = json.loads(text)
        json.dumps(answer, ensure_ascii=False).encode()  # half a letter can be read, but not written
    except (ValueError, RecursionError):
        return "It is not JSON that can be used."
    if problems(answer, schema, "answer"):
        return "A field is missing, unknown or of the wrong kind."
    run.answer = answer
    return ""


def _whole(written: str | None, parsed: Any) -> Any:
    """The arguments, or None if what the model wrote is not whole."""
    if not written:
        return parsed
    try:
        return json.loads(written)
    except (ValueError, RecursionError):
        return None


def _size(text: str) -> int:
    """The most tokens it can be: one for each byte, and some for what goes around it. Ordinary English takes about a quarter."""
    return len(text.encode(errors="replace")) + 100


# ---------------------------------------------------------------------- the model

class Claude:
    """One conversation's model. Another company's model needs the same: size, affordable, reply."""

    def __init__(self, model: str, system: str, looks: list[Look], schema: dict, seconds: float, key: str | None = None,
                 address: str | None = None, request: dict | None = None):
        """`request` is that of an earlier start of the same conversation. Claude checks that nothing in it has changed."""
        try:
            import anthropic
        except ImportError as e:
            raise PermanentError('the anthropic package is not installed. Run: pip install -e ".[ai]"') from e
        key, model = key or os.environ.get("ANTHROPIC_API_KEY"), request["model"] if request else model
        if not key:
            raise PermanentError("ANTHROPIC_API_KEY is not set")
        if model not in PRICES:
            raise PermanentError(f"no price is known for the model {model}, so its cost can't be limited")
        self.price = PRICES[model]
        tools = [{"name": k.name, "description": k.description, "input_schema": k.schema, "strict": True} for k in looks]
        self.request = request or {"model": model, "system": system, "tools": tools, "cache_control": {"type": "ephemeral"},
                        "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": schema}}}
        self.size = _size(json.dumps(self.request, ensure_ascii=False)) + 1000  # Anthropic adds a text of its own when there are tools
        self.errors = anthropic
        self.sent = False  # did anything of the last question leave us, at any of its tries?
        self.client = anthropic.AsyncAnthropic(api_key=key, base_url=address, max_retries=3, timeout=seconds,  # the only place that tries again
                                               http_client=anthropic.DefaultAsyncHttpxClient(event_hooks={"request": [self._watch]}))

    async def _watch(self, request) -> None:
        async def saw(event: str, info: dict) -> None:
            if event.endswith("send_request_headers.started"):
                self.sent = True
        request.extensions["trace"] = saw

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        await self.client.close()

    def affordable(self, usd: float, tokens: int) -> int:
        """How long a reply may be, if this many tokens go in and nothing of them was kept."""
        return int((usd * 1e6 - tokens * self.price.write) / self.price.reply)

    async def reply(self, said: list[dict], longest: int) -> Reply:
        self.sent = False
        written: dict[int, str] = {}  # the arguments letter by letter: the package itself fills in what is missing at the end
        try:
            async with self.client.messages.stream(messages=said, max_tokens=longest, **self.request) as stream:
                async for event in stream:
                    if event.type == "content_block_delta" and event.delta.type == "input_json_delta":
                        written[event.index] = written.get(event.index, "") + event.delta.partial_json
                got = await stream.get_final_message()
        except (self.errors.RateLimitError, self.errors.InternalServerError, self.errors.APIConnectionError) as e:
            raise TransientError(f"Claude is not reachable right now ({type(e).__name__})",
                                 not_charged=isinstance(e, self.errors.APIStatusError) or not self.sent) from e
        except self.errors.APIStatusError as e:
            if e.status_code < 400:  # the fault came in the middle of a reply that had begun well
                raise TransientError("Claude's reply broke off") from e
            raise PermanentError(f"Claude refused the request ({e.status_code})", not_charged=True) from e
        except Exception as e:  # noqa: BLE001  a broken line or a reply that can't be read
            raise TransientError(f"Claude's reply broke off ({type(e).__name__})") from e
        calls = [Call(b.id, b.name, _whole(written.get(i), b.input)) for i, b in enumerate(got.content) if b.type == "tool_use"]
        texts = [b.text for b in got.content if b.type == "text"]
        end = {"tool_use": "looks", "end_turn": "answer", "schema_enforcement_failed": "bad_shape", "max_tokens": "cut_off",
               "model_context_window_exceeded": "cut_off", "refusal": "declined",
               None: "broke_off"}.get(got.stop_reason, "unknown")
        if (end == "looks") != bool(calls) and end in ("looks", "answer"):
            end = "unknown"  # it says one thing and holds another
        u, p = got.usage, self.price
        write, again = u.cache_creation_input_tokens or 0, u.cache_read_input_tokens or 0
        usd = (u.input_tokens * p.read + write * p.write + again * p.again + u.output_tokens * p.reply) / 1e6
        return Reply(got.content, calls, texts[-1] if texts else "", end, u.input_tokens + write + again + u.output_tokens, usd)
