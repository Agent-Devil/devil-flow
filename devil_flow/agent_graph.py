"""An agent that can wait: LangGraph runs its thinking and keeps its place, our engine decides and makes the changes.

    pip install -e ".[graph]"

The graph has three nodes. `think` asks the model once, `look` answers one look, `propose` hands one proposal to proposals.py
and stops until people have decided. After each node the place is saved in our own database (agent_place.py), before going on.
The gate, the masking, the prices and the limits are those of agent_loop.py.

* LangGraph is a library in our own process. No server and no account, and what it would tell LangSmith is switched off here,
  whatever the server's settings say.
* It is never told what people decided. A node that goes on asks the engine itself, so a wake-up too many does no harm.
* Money counts for the whole job, over restarts and waits. A round that was lost on the way counts as the most it can have cost.
* What the model was told at the start stays as it was, also when the files or the usual model change during a wait.

NOT RUN AGAINST REAL CLAUDE YET.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, TypedDict

from . import agent_place, proposals
from .agent_loop import (LONGEST_REPLY, MOST_CALLS, SECOND_TRIES, SHORTEST_REPLY, Call, Claude, _answer, _size, refusal)
from .agent_run import Limits, Look, Run
from .errors import DataError, PermanentError, StepError, TransientError

try:
    from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt
    from langsmith import tracing_context
except ImportError as e:
    raise PermanentError('LangGraph is not installed. Run: pip install -e ".[graph]"') from e

OUR_OWN = ("__interrupt__", "__resume__", "__error__")  # what stopped the graph is known better by the engine


class State(TypedDict, total=False):
    """Plain JSON only."""
    said: list
    calls: list      # [id, name, arguments] still to be answered
    shown: list      # the answers so far
    tokens: int      # up to and with the last reply
    new: int         # at most this many since then
    turns: int
    tries: int
    usd: float
    proposed: int
    results: list    # [{name, case, result}]
    answer: dict | None


# ---------------------------------------------------------------------- keeping the place

class Place(BaseCheckpointSaver):
    """LangGraph's way of saving, onto one sealed row. Only the newest state is kept, as JSON."""

    def __init__(self, ctx, run: Run):
        super().__init__()
        self.ctx, self.run = ctx, run
        self.kept = agent_place.read(ctx) or {"form": agent_place.FORM, "request": None, "at": None, "about": None, "writes": [],
                                              "asking": 0.0, "lost": 0.0, "lost_turns": 0, "masker": None}
        if self.kept["masker"]:
            run.masker.take_back(self.kept["masker"])
        if self.kept["asking"]:  # it was asked, and nobody wrote down what came of it
            self.kept.update(lost=self.kept["lost"] + self.kept["asking"], lost_turns=self.kept["lost_turns"] + 1, asking=0.0)
            run.cost_whole = False

    def save(self) -> None:
        agent_place.write(self.ctx, {**self.kept, "masker": self.run.masker.kept()})

    def asking(self, usd: float) -> None:
        """Written down before it is sent. A saved state takes it back."""
        self.kept["asking"] = usd
        self.save()

    def get_tuple(self, config):
        at = self.kept["at"]
        if at is None:
            return None
        return CheckpointTuple({"configurable": {**_name(self.ctx), "checkpoint_id": at["id"]}}, at, self.kept["about"], None,
                               [tuple(w) for w in self.kept["writes"]])

    def put(self, config, checkpoint, metadata, new_versions):
        self.kept.update(at=checkpoint, about=dict(metadata), writes=[], asking=0.0)
        self.save()
        return {"configurable": {**_name(self.ctx), "checkpoint_id": checkpoint["id"]}}

    def put_writes(self, config, writes, task_id, task_path=""):
        ours = [[task_id, channel, value] for channel, value in writes if channel not in OUR_OWN]
        if not ours:
            return
        if config["configurable"]["checkpoint_id"] != self.kept["at"]["id"]:
            raise RuntimeError("LangGraph saves in an order that this saver doesn't know")
        self.kept["writes"] += ours
        self.kept["asking"] = 0.0
        self.save()

    async def aget_tuple(self, config):
        return self.get_tuple(config)

    async def aput(self, config, checkpoint, metadata, new_versions):
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config, writes, task_id, task_path=""):
        self.put_writes(config, writes, task_id, task_path)


def _name(ctx) -> dict:
    return {"thread_id": f"{ctx.case_id}/{ctx.step_id}", "checkpoint_ns": ""}


# ---------------------------------------------------------------------- the graph

class Job:
    """`changes` are looks whose `run` is never called: {name: (flow, Look)}."""

    def __init__(self, ctx, run: Run, looks: list[Look], changes: dict[str, tuple[str, Look]], schema: dict, limits: Limits, most: int):
        self.ctx, self.run, self.schema, self.limits, self.most = ctx, run, schema, limits, most
        self.looks = {k.name: k for k in looks}
        self.changes = changes
        self.all = {**self.looks, **{name: look for name, (_, look) in changes.items()}}
        if len(self.all) != len(looks) + len(changes):
            raise PermanentError("two looks or changes have the same name")
        self.place = Place(ctx, run)

    async def think(self, s: State) -> State:
        kept, limits = self.place.kept, self.limits
        if s["turns"] + kept["lost_turns"] >= limits.turns:
            raise DataError(f"no answer after {limits.turns} turns")
        before = s["tokens"] + s["new"]
        longest = min(LONGEST_REPLY, self.claude.affordable(limits.usd - s["usd"] - kept["lost"], before))
        if longest < SHORTEST_REPLY:
            raise DataError(f"no answer for {limits.usd:g} dollars")
        self.place.asking((before * self.claude.price.write + longest * self.claude.price.reply) / 1e6)
        try:
            reply = await self.claude.reply(s["said"], longest)
        except StepError as e:
            if e.details.get("not_charged"):
                self.place.asking(0.0)
            raise
        except asyncio.CancelledError:  # the time is up
            if not self.claude.sent:
                self.place.asking(0.0)
            raise
        turns, usd = s["turns"] + 1, s["usd"] + reply.usd
        self.run.note({"round": turns + kept["lost_turns"], "end": reply.end, "cost_usd": round(reply.usd, 6),
                       **({"calls": [c.name if c.name in self.all else "not a look" for c in reply.calls]} if reply.calls else {})})
        now: State = {"turns": turns, "usd": usd, "tokens": reply.tokens, "new": 0}
        said = [*s["said"], {"role": "assistant", "content": [b.to_dict() for b in reply.content]}]
        if reply.end == "looks":
            return {**now, "said": said, "calls": [[c.id, c.name, c.args] for c in reply.calls], "shown": []}
        if reply.end in ("cut_off", "declined"):  # the state stays as it was, so the cost is kept beside it
            self.place.asking(reply.usd)
            raise DataError("Claude declined to answer" if reply.end == "declined" else
                            f"no answer for {limits.usd:g} dollars" if longest < LONGEST_REPLY else "the reply was too long and was cut off")
        if reply.end not in ("answer", "bad_shape"):
            raise TransientError("Claude's reply broke off or ended in a way we don't know")
        wrong = "the reply never fitted the given shape"
        if reply.end == "answer":
            wrong = _answer(reply.text, self.schema, self.run)
            if not wrong:
                return {**now, "said": said, "answer": self.run.answer}
        if s["tries"] >= SECOND_TRIES:
            self.place.asking(reply.usd)
            raise DataError("the agent's answer has the wrong shape", problems=[wrong])
        now["tries"] = s["tries"] + 1
        if reply.end == "bad_shape":  # it is thrown away, and the same is asked again
            return {**now, "tokens": before}
        again = "This answer can't be used. " + wrong + " Answer again, in the given shape."
        return {**now, "said": [*said, {"role": "user", "content": again}], "new": _size(again)}

    async def look(self, s: State) -> State:
        call = Call(*s["calls"][0])
        no = self._too_many(s) or refusal(self.all, call, self.run)
        text, worked = (f"refused: {no}", False) if no else self.run.show(self.looks[call.name], call.args)
        return self._answered(s, call, text, worked)

    async def propose(self, s: State) -> State:
        call, n = Call(*s["calls"][0]), s["proposed"] + 1
        no = self._too_many(s) or refusal(self.all, call, self.run)
        if no:
            return self._answered(s, call, f"refused: {no}", False)
        flow = self.changes[call.name][0]
        child, why = proposals.propose(self.ctx, n, call.name, flow, self.run.masker.unmask(call.args), self.most)
        if child is None:
            return self._answered(s, call, json.dumps({"result": "not started", "why": why}), False)
        end = proposals.outcome(self.ctx.engine, child)
        if end is None:
            interrupt({"case": child, "flow": flow})
            raise RuntimeError("LangGraph went on without a decision")
        proposals.taken(self.ctx, n, end["result"])
        for told in (end, {**end, "steps": {k: "it was made, but what came back is too long to show" for k in end.get("steps", {})}}):
            text, worked = self.run.show(Look(call.name, "", {}, lambda a, told=told: self.ctx.scrub(told)), {})  # how it ended always arrives
            if worked:
                break
        return {**self._answered(s, call, text, worked), "proposed": n,
                "results": [*s["results"], {"name": call.name, "case": child, "result": end["result"]}]}

    @staticmethod
    def _too_many(s: State) -> str | None:
        return f"at most {MOST_CALLS} at once" if len(s["shown"]) >= MOST_CALLS else None

    @staticmethod
    def _answered(s: State, call: Call, text: str, worked: bool) -> State:
        shown = [*s["shown"], {"type": "tool_result", "tool_use_id": call.id, "content": text, "is_error": not worked}]
        if s["calls"][1:]:
            return {"calls": s["calls"][1:], "shown": shown}
        return {"calls": [], "shown": [], "said": [*s["said"], {"role": "user", "content": shown}], "new": sum(_size(r["content"]) for r in shown)}

    def next(self, s: State) -> str:
        if s["calls"]:
            return "propose" if s["calls"][0][1] in self.changes else "look"
        return END if s["answer"] is not None else "think"

    # ------------------------------------------------------------------ running it

    def go(self, model: str, system: str, question: str, key: str, address: str | None) -> dict | None:
        """The saved state when it is done, or {"waits": ...}."""
        try:
            return asyncio.run(asyncio.wait_for(self._go(model, system, question, key, address), self.limits.seconds))
        except TimeoutError as e:
            raise TransientError(f"no answer within {self.limits.seconds:g} seconds of work") from e

    async def _go(self, model, system, question, key, address) -> dict:
        kept = self.place.kept
        async with Claude(model, system, list(self.all.values()), self.schema, self.limits.seconds, key, address, kept["request"]) as self.claude:
            kept["request"] = self.claude.request
            graph = StateGraph(State)
            for node in (self.think, self.look, self.propose):
                graph.add_node(node.__name__, node)
                graph.add_conditional_edges(node.__name__, self.next)
            graph.add_edge(START, "think")
            app = graph.compile(checkpointer=self.place)
            config = {"configurable": _name(self.ctx), "recursion_limit": 10_000}
            first: Any = None if kept["at"] else State(
                said=[{"role": "user", "content": question}], calls=[], shown=[], tokens=0, new=self.claude.size + _size(question),
                turns=0, tries=0, usd=0.0, proposed=0, results=[], answer=None)
            with tracing_context(enabled=False):
                now = await app.ainvoke(first, config, durability="sync")
                rest = (await app.aget_state(config)).tasks
        if now.get("__interrupt__"):
            return {"waits": now["__interrupt__"][0].value}
        if rest or now.get("answer") is None:  # never a silent end
            raise DataError("the agent stopped without an answer")
        return now
