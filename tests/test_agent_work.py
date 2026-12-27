"""An agent that proposes, waits and goes on. The real LangGraph and the real `anthropic` package run here, only the model is a
script. "Killed" is an exception that no code of ours catches, after which another worker takes the step over."""
import asyncio
import json
import os
import re
import socket
import sys
import threading

import pytest

from devil_flow import Engine, FlowInvalid, FunctionStep
from devil_flow.errors import ApprovalError, DataError, PermanentError, TransientError
from devil_flow.security import sign
from test_agent_loop import Model, call, says

pytest.importorskip("langgraph")
from devil_flow import agent_graph, agent_place, proposals  # noqa: E402

T = {"type": "string"}
PEOPLE = {"asha": {"name": "Asha Rao", "address": "+919812345678"}, "vik": {"name": "Vikram Shah", "address": "+919898989898"}}
GATE = {"type": "approval.gate", "params": {"message": "Publish this?", "maker": "=case.started_by", "facts": {"where": "blog"},
                                            "policy": {"bands": [{"up_to": None, "approvers": ["asha", "vik"], "quorum": 1}]}}}
POST = {"flow": "publish_post", "steps": {"gate": GATE, "post": {"type": "x.publish", "params": {"text": "=trigger.text"}}},
        "edges": [{"from": "gate", "to": "post", "when": "=gate.approved"}]}
WORK = {"flow": "write_post", "steps": {
    "work": {"type": "agent.work", "params": {
        "job": "Write the post about the new shop.", "about": "=trigger.about",
        "looks": {"notes": {"type": "x.notes", "about": "Notes about a topic.", "into": "ask", "fields": {"topic": T}, "params": {"ask": {"shop": 7}}}},
        "changes": {"publish_post": {"flow": "publish_post", "about": "Publishes a post.", "fields": {"text": T}}},
        "answer": {"summary": T}}},
    "end": {"type": "core.set", "params": {"said": "=work.answer.summary"}}}, "edges": [{"from": "work", "to": "end"}]}
DONE = [says({"summary": "it is out"})]


class Killed(BaseException):
    pass


class World:
    def __init__(self, engine, model):
        self.engine, self.model, self.posts, self.looked, self.note = engine, model, [], [], "all is well"
        notes = FunctionStep("x.notes", self.notes, "read")
        notes.agent_fills = ("ask",)
        engine.registry.add(notes)
        engine.registry.add(FunctionStep("x.publish", self.publish, "write", "blog"))
        engine.secrets.put("default", "anthropic_api_key", "sk-ant-practice-key")
        self.config = {"people": PEOPLE, "ai": {"agents": True}, "claude": {"api_base": f"http://127.0.0.1:{model.httpd.server_address[1]}"}}
        engine.publish(POST)
        engine.publish(WORK)

    def notes(self, ctx, p):
        self.looked.append(p["ask"])
        return {"note": self.note}

    def publish(self, ctx, p):
        return ctx.effect("publish", lambda key: self.posts.append(p["text"]) or {"id": len(self.posts)})

    def start(self, flow="write_post", actor="ravi", **trigger):
        cid, _ = self.engine.start_case(flow, trigger, config=self.config, actor=actor)
        self.engine.run_until_idle()
        return cid

    def asked(self):
        return [a for a in self.engine.approvals() if a["status"] == "pending"]

    def says(self, decision="approve", who="asha", note=None, go=True):
        a = next(a for a in self.asked() if a["approver"] == who)
        self.engine.decide(a["approval_id"], who, decision, sign(a["approval_id"], decision), note=note)
        if go:
            self.engine.run_until_idle()
        return a["case_id"]

    def step(self, cid, step="work"):
        return next(t["status"] for t in self.engine.tasks(cid) if t["step_id"] == step)

    def out(self, cid):
        return self.engine.state(cid).outputs.get("work")

    def told(self, i=-1):
        """What the model was told after its last calls."""
        return [json.loads(r["content"]) if r["content"].startswith("{") else r["content"] for r in self.model.requests[i]["messages"][-1]["content"]]

    def why(self, cid):
        return next(e["data"]["error"] for e in reversed(self.engine.journal(cid)) if e["kind"] == "step_failed")


@pytest.fixture
def world(engine, monkeypatch):
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DEVIL_AGENT_RUNNER", "own")  # in a room, which is the usual way: test_agent_work_room.py
    m = Model()
    yield World(engine, m)
    m.httpd.shutdown()
    m.httpd.server_close()


def wants(text="Hello", n=1):
    return [call("publish_post", {"text": text}, n)]


def test_the_key_goes_only_where_the_owner_allows(world, monkeypatch):
    from devil_flow.access import Users
    Users(world.engine).add("default", "boss", "owner")
    cid = world.start()
    assert "the owner has to say first" in world.why(cid) and not world.model.requests
    seen = []
    monkeypatch.setattr(agent_graph.Job, "go", lambda job, *a: seen.append(a[-2:]) or {"waits": {"case": "x"}})
    del world.config["claude"]  # Claude's own address needs no yes
    world.start()
    assert seen == [("sk-ant-practice-key", None)]


# ---------------------------------------------------------------------- the whole way

def test_it_looks_proposes_waits_and_ends(world):
    world.model.moves = [[call("notes", {"topic": "shop"}, 0)], wants(), DONE]
    cid = world.start()
    assert world.looked == [{"topic": "shop", "shop": 7}] and not world.posts and world.step(cid) == "waiting" and len(world.model.requests) == 2
    waiting = next(e["data"] for e in world.engine.journal(cid) if e["kind"] == "step_waiting")
    child = world.says()
    assert waiting["case"] == child and world.posts == ["Hello"]
    assert world.told() == [{"result": "done", "steps": {"post": {"id": 1}}}]
    out = world.out(cid)
    assert out["answer"] == {"summary": "it is out"} and out["turns"] == 3 and out["cost_whole"]
    assert out["proposals"] == [{"name": "publish_post", "case": child, "result": "done"}]
    assert out["cost_usd"] == pytest.approx(3 * (1000 * 4 + 100 * 20) / 1e6)
    assert world.engine.case(cid)["status"] == "completed" and not world.engine.store.all("SELECT * FROM agent_places")


def test_any_number_of_proposals_up_to_the_limit(world):
    world.model.moves = [wants("a"), wants("b"), wants("c"), wants("d"), DONE]
    cid = world.start()
    for _ in range(3):
        world.says()
    assert world.posts == ["a", "b", "c"] and world.told() == [{"result": "not started", "why": "this job may make at most 3 proposals"}]
    assert world.out(cid)["answer"]


def test_two_calls_in_one_reply_are_answered_together(world):
    world.model.moves = [[*wants("a", 1), call("notes", {"topic": "x"}, 2), *wants("b", 3)], DONE]
    world.start()
    assert len(world.asked()) == 2 and not world.looked  # one after the other
    world.says()
    world.says()
    first, note, second = world.told()
    assert first["result"] == second["result"] == "done" and note == {"note": "all is well"} and world.posts == ["a", "b"]
    assert len(world.model.requests) == 2 and len(world.looked) == 1


def test_a_refusal_is_told_with_the_reason_and_the_same_is_not_asked_again(world):
    world.model.moves = [wants(), wants(n=2), DONE]
    cid = world.start()
    world.says("reject", note="Too loud. " + "x" * 1000 + " Call +91 98123 45678")
    refused = json.loads(world.model.requests[1]["messages"][-1]["content"][0]["content"])
    assert refused["result"] == "refused" and refused["what_the_person_wrote"].startswith("Too loud") and len(refused["what_the_person_wrote"]) == 300
    assert world.told() == [{"result": "not started", "why": "exactly this was refused before"}]
    assert not world.posts and world.out(cid)["proposals"][0]["result"] == "refused"


def test_what_a_person_wrote_is_masked(world):
    world.model.moves = [wants(), DONE]
    world.start()
    world.says("reject", note="Ask Vikram Shah on +91 98989 89898")
    assert "Vikram" not in json.dumps(world.model.requests) and "98989" not in json.dumps(world.model.requests)


def test_the_card_says_that_an_ai_wrote_it_and_shows_every_field(world):
    world.model.moves = [wants("Buy now"), DONE]
    world.start(actor="vik")
    (a,) = world.asked()
    assert a["request"]["message"] == "Proposed by an AI, for Vikram Shah. Publish this?"
    assert a["request"]["facts"]["AI wrote: text"] == "Buy now" and "shown to the AI" in a["request"]["facts"]["What you write"] and a["request"]["facts"]["where"] == "blog"


def test_nobody_asked(world):
    world.model.moves = [wants(), DONE]
    world.start(actor="timer:monday")
    assert world.asked()[0]["request"]["message"].startswith("Proposed by an AI, no person asked for it.")


def test_who_started_the_agent_can_not_approve_what_it_proposes(world):
    world.model.moves = [wants(), DONE]
    world.start(actor="asha")
    (a,) = world.asked()
    assert a["approver"] == "vik"
    with pytest.raises(ApprovalError, match="someone else"):
        world.engine.decide(a["approval_id"], "asha", "approve", sign(a["approval_id"], "approve"))


# ---------------------------------------------------------------------- killed, and gone on by another worker

def goes_on(world, clock, cid):
    clock.advance(10_000)
    world.engine = Engine(world.engine.store, world.engine.registry, clock, worker_id="w2", seed=7)
    world.engine.run_until_idle()
    return cid


def killed(world, monkeypatch, where, name, after, nth=1):
    real, seen = getattr(where, name), []

    def once(*a, **k):
        seen.append(1)
        if len(seen) != nth:
            return real(*a, **k)
        if after:
            real(*a, **k)
        raise Killed()
    monkeypatch.setattr(where, name, once)


@pytest.mark.parametrize("nth", range(1, 9))
@pytest.mark.parametrize("after", [False, True])
def test_killed_at_any_save(world, clock, monkeypatch, nth, after):
    """Whatever was saved is not asked again, a lost round counts, and the post goes out once."""
    world.model.moves = [lambda b: [[call("notes", {"topic": "shop"}, 0)], wants(), DONE][(len(b["messages"]) - 1) // 2]]
    killed(world, monkeypatch, agent_place, "write", after, nth)
    cid = world.engine.start_case("write_post", {}, config=world.config, actor="ravi")[0]
    with pytest.raises(Killed):
        world.engine.run_until_idle()
        world.says()
    goes_on(world, clock, cid)
    if not world.posts:
        world.says()
    assert world.posts == ["Hello"] and world.out(cid)["answer"] and len(world.model.requests) in (3, 4)
    assert world.out(cid)["cost_whole"] or world.out(cid)["cost_usd"] > 0.3


def test_killed_between_starting_the_case_and_writing_it_down(world, clock, monkeypatch):
    world.model.moves = [wants(), DONE]
    real = Engine._append

    def append(self, case_id, kind, *a, **k):
        if kind == "proposed_by_agent" and not dead:
            dead.append(1)
            raise Killed()
        return real(self, case_id, kind, *a, **k)
    dead = []
    monkeypatch.setattr(Engine, "_append", append)
    with pytest.raises(Killed):
        world.start()
    assert len(world.engine.cases(flow_id="publish_post")) == 0
    goes_on(world, clock, None)
    assert len(world.engine.cases(flow_id="publish_post")) == 1 and len(world.model.requests) == 1


def test_killed_after_the_case_was_started(world, clock, monkeypatch):
    world.model.moves = [wants(), DONE]
    killed(world, monkeypatch, proposals, "propose", True)
    with pytest.raises(Killed):
        world.start()
    goes_on(world, clock, None)
    assert len(world.engine.cases(flow_id="publish_post")) == 1 and len({a["case_id"] for a in world.asked()}) == 1


def test_killed_between_the_end_and_the_wake_up(world, clock, monkeypatch):
    world.model.moves = [wants(), DONE]
    cid = world.start()
    killed(world, monkeypatch, proposals, "wake", False)
    with pytest.raises(Killed):
        world.says()
    assert world.posts == ["Hello"] and world.step(cid) == "waiting"
    goes_on(world, clock, cid)
    assert world.out(cid)["answer"] and world.posts == ["Hello"]


def test_a_worker_that_was_given_up_saves_nothing_more(world, clock, monkeypatch):
    """It was only slow. Another worker has the step now, and the first one must not write over the newer place."""
    world.model.moves = [lambda b: wants() if len(b["messages"]) == 1 else DONE]
    real, late = agent_graph.Claude.reply, []

    async def reply(self, said, longest):
        got = await real(self, said, longest)
        if not late:
            late.append(1)
            clock.advance(10_000)
            at_once(Engine(world.engine.store, world.engine.registry, clock, worker_id="w2").run_once)
            late.append(world.engine.store.one("SELECT sealed FROM agent_places")["sealed"])
        return got
    monkeypatch.setattr(agent_graph.Claude, "reply", reply)
    cid = world.start()
    assert world.engine.store.one("SELECT sealed FROM agent_places")["sealed"] == late[1]
    assert len(world.engine.cases(flow_id="publish_post")) == 1
    world.says()
    assert world.posts == ["Hello"] and world.out(cid)["answer"]


# ---------------------------------------------------------------------- waking up

def test_a_yes_before_the_step_is_waiting(world, monkeypatch):
    """The step is still running when its proposal is decided, made and over."""
    world.model.moves = [wants(), DONE]
    real, early = Engine._finish, []

    def finish(self, task, status, kind, data, *a, **k):
        if kind == "step_waiting" and data.get("flow") == "publish_post" and not early:
            early.append(1)
            world.says()
            assert world.posts == ["Hello"] and world.step(task["case_id"]) == "running"
        return real(self, task, status, kind, data, *a, **k)
    monkeypatch.setattr(Engine, "_finish", finish)
    # the case of the proposal needs its approval opened first, so it runs before the agent's step comes to rest
    real_propose = proposals.propose

    def propose(ctx, *a):
        got = real_propose(ctx, *a)
        world.engine.run_until_idle()
        return got
    monkeypatch.setattr(proposals, "propose", propose)
    cid = world.start()
    assert early and world.out(cid)["proposals"][0]["result"] == "done"


def test_try_again_while_it_is_open_only_waits_again(world):
    world.model.moves = [wants(), DONE]
    cid = world.start()
    for _ in range(3):
        world.engine.resolve(cid, "work", "retry", "ravi", note="come on")
        world.engine.run_until_idle()
    assert world.step(cid) == "waiting" and len(world.model.requests) == 1 and len(world.engine.cases(flow_id="publish_post")) == 1
    world.says()
    assert world.out(cid)["answer"]


def decided_and_made(world):
    """The proposal is over, and nobody has woken the agent's step yet."""
    world.says(go=False)
    while (t := world.engine.claim()) is not None:
        world.engine.for_tenant(t["tenant"])._execute(t)


def test_the_clock_wakes_too(world):
    world.model.moves = [wants(), DONE]
    cid = world.start()
    decided_and_made(world)
    assert world.posts == ["Hello"] and world.step(cid) == "waiting"
    world.engine.tick()
    assert world.step(cid) == "ready"


def at_once(*jobs):
    """Runs them in threads of their own that begin together. What they gave back, or the fault."""
    start, got = threading.Barrier(len(jobs)), [None] * len(jobs)

    def run(i):
        start.wait()
        try:
            got[i] = jobs[i]()
        except Exception as e:  # noqa: BLE001
            got[i] = e
    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(jobs))]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    return got


def test_one_bad_row_holds_up_nobody(world, clock, capsys):
    """And the clock still gets to the approvals whose time is over."""
    world.model.moves = [wants("a"), wants("b"), wants("c"), DONE]
    first, second, third = world.start(), world.start(), world.start()
    for a in world.asked():
        if a["approver"] == "asha" and a["request"]["facts"]["AI wrote: text"] != "c":
            world.engine.decide(a["approval_id"], "asha", "approve", sign(a["approval_id"], "approve"))
    while (task := world.engine.claim()):
        world.engine._execute(task)
    world.engine.store.run("DELETE FROM tasks WHERE case_id = ? AND step_id = 'work'", (first,))
    world.engine.run_until_idle()
    assert world.step(second) == "done" and not capsys.readouterr().out
    clock.advance(25 * 3600)
    assert world.engine.tick() and "waking the agent" in capsys.readouterr().out


def test_two_workers_wake_the_same_step(world, clock):
    world.model.moves = [wants(), DONE]
    cid = world.start()
    decided_and_made(world)
    others = [Engine(world.engine.store, world.engine.registry, clock, worker_id=w) for w in ("w2", "w3")]
    assert sorted(at_once(*(lambda e=e: proposals.wake(e) for e in others))) == [0, 1]
    at_once(*(e.run_until_idle for e in others))
    assert len(world.model.requests) == 2 and world.out(cid)["answer"]
    assert [e["kind"] for e in world.engine.journal(cid)].count("step_woken") == 1


def test_called_off_at_the_moment_of_the_yes(world, clock):
    """Either it was in time and nothing goes out, or the post goes out once. Never a lock that both wait for."""
    for i in range(12):
        world.model.requests.clear()
        world.model.moves, world.posts[:] = [wants(str(i)), DONE], []
        cid = world.start()
        (child,) = {a["case_id"] for a in world.asked()}
        other = Engine(world.engine.store, world.engine.registry, clock, worker_id=f"x{i}")
        got = at_once(world.says, lambda: other.cancel(cid, "ravi", "stop"))
        assert all(g is None or g == child or isinstance(g, (ApprovalError, StopIteration)) for g in got), got
        world.engine.run_until_idle()
        assert world.engine.case(cid)["status"] == "cancelled" and not world.asked()
        assert (world.engine.case(child)["status"], world.posts) in (("cancelled", []), ("completed", [str(i)])), got


# ---------------------------------------------------------------------- called off, on both sides

def test_the_agents_work_is_cancelled(world):
    world.model.moves = [wants(), DONE]
    cid = world.start()
    (child,) = {a["case_id"] for a in world.asked()}
    world.engine.cancel(cid, "ravi", "not needed")
    world.engine.run_until_idle()
    assert world.engine.case(child)["status"] == "cancelled" and not world.asked() and not world.posts
    assert not world.engine.store.all("SELECT * FROM agent_places")


@pytest.mark.parametrize("action", ["skip", "output"])
def test_a_person_ends_the_agents_step(world, action):
    world.model.moves = [wants(), DONE]
    cid = world.start()
    world.engine.resolve(cid, "work", action, "ravi", note="I did it", output={"answer": {"summary": "by hand"}})
    world.engine.run_until_idle()
    assert not world.asked() and world.engine.case(cid)["status"] == "completed" and not world.engine.store.all("SELECT * FROM agent_places")


def test_what_has_begun_outside_goes_on(world):
    world.model.moves = [wants(), DONE]
    cid = world.start()
    fails = [1]
    world.engine.registry.add(FunctionStep("x.publish", lambda c, p: c.effect("publish", lambda k: (_ for _ in ()).throw(TransientError("?")) if fails else {}), "write"))
    child = world.says()
    assert world.engine.case(child)["status"] == "needs_human"
    world.engine.cancel(cid, "ravi", "not needed")
    assert world.engine.case(child)["status"] == "needs_human"  # somebody has to look what happened there


def test_the_proposal_is_cancelled(world):
    world.model.moves = [wants(), DONE]
    cid = world.start()
    world.engine.cancel(world.asked()[0]["case_id"], "asha", "no")
    world.engine.run_until_idle()
    assert world.told() == [{"result": "cancelled"}] and world.out(cid)["answer"]


def test_a_skipped_change_is_not_called_done(world):
    world.model.moves = [wants(), DONE]
    world.start()
    world.engine.registry.add(FunctionStep("x.publish", lambda c, p: (_ for _ in ()).throw(DataError("no")), "write"))
    child = world.says()
    world.engine.resolve(child, "post", "skip", "asha", note="leave it")
    world.engine.run_until_idle()
    assert world.told() == [{"result": "not done"}]


def test_a_result_typed_by_hand_is_told_as_such(world):
    world.model.moves = [wants(), DONE]
    world.start()
    world.engine.registry.add(FunctionStep("x.publish", lambda c, p: (_ for _ in ()).throw(DataError("no")), "write"))
    child = world.says()
    world.engine.resolve(child, "post", "output", "asha", note="did it myself", output={"id": 5})
    world.engine.run_until_idle()
    assert world.told() == [{"result": "done", "steps": {"post": {"a person says": {"id": 5}}}}]


# ---------------------------------------------------------------------- which flows may be proposed

def changed(**kw):
    return {**POST, **kw}


def gate(**kw):
    return changed(steps={**POST["steps"], "gate": {**GATE, "params": {**GATE["params"], **kw}}})


def bands(*approvers):
    return {"bands": [{"up_to": None if i == len(approvers) - 1 else 100 * (i + 1), "approvers": a, "quorum": 1} for i, a in enumerate(approvers)]}


SECOND = {**GATE, "params": {**GATE["params"], "message": "Really not?"}}
TWO_GATES = {"flow": "publish_post", "steps": {**POST["steps"], "second": SECOND}, "edges": [
    {"from": "gate", "to": "second", "when": "=not gate.approved"}, {"from": "second", "to": "post", "when": "=second.approved"}]}

YES_THEN = {**TWO_GATES, "edges": [{"from": "gate", "to": "second", "when": "=gate.approved"}, TWO_GATES["edges"][1]]}


@pytest.mark.parametrize("doc, why", [
    (changed(edges=[]), "without an approval"),
    (changed(edges=[{"from": "gate", "to": "post"}]), "was a yes"),
    (changed(private=True), "private"),
    (changed(steps={**POST["steps"], "gate": {**GATE, "params": {k: v for k, v in GATE["params"].items() if k != "maker"}}}), "no maker"),
    (changed(steps={**POST["steps"], "before": {"type": "http.get", "params": {"url": "https://x.example", "query": {"t": "=trigger.text"}}}},
             edges=[{"from": "before", "to": "gate"}, *POST["edges"]]), "'before' can be reached"),
    (changed(steps={**POST["steps"], "pay": {"type": "x.pay"}}, edges=[*POST["edges"], {"from": "gate", "to": "pay", "when": "=gate.approved"}]), "x.pay"),
    (changed(steps={**POST["steps"], "again": WORK["steps"]["work"]}, edges=[*POST["edges"], {"from": "post", "to": "again"}]), "agent.work"),
    (changed(steps={"gate": GATE}, edges=[]), "nothing in it"),
    (changed(edges=[{"from": "gate", "to": "post", "when": "=not gate.approved"}]), "was a yes"),
    (changed(edges=[{"from": "gate", "to": "post", "when": "=gate.approved or trigger.text == 'x'"}]), "was a yes"),
    (changed(steps={**POST["steps"], "between": {"type": "core.set", "params": {"a": 1}}, "tell": {"type": "x.publish", "params": {"text": "no"}}},
             edges=[*POST["edges"], {"from": "gate", "to": "between", "when": "=not gate.approved"}, {"from": "between", "to": "tell"}]), "'tell' can be reached"),
    (gate(policy=bands(["=trigger.text"])), "who may say yes"),
    (gate(policy=bands(["=config.bosses[trigger.text]"])), "who may say yes"),
    (gate(escalate_to=["{{ trigger.text }}"]), "who may say yes"),
    (changed(case_key="=trigger.text", steps=gate(policy=bands(["=case.key"]))["steps"]), "who may say yes"),
    (changed(case_key="=trigger.text", steps=gate(policy=bands(["asha"], ["vik"]), amount="=case.key")["steps"]), "between the bands"),
    (gate(policy=bands(["=if(config.a, case['key'], 'vik')"])), "who may say yes"),
    ({**YES_THEN, "edges": [YES_THEN["edges"][0], {"from": "second", "to": "post", "when": "=not second.approved"}]}, "'post' can be reached"),
    ({**YES_THEN, "steps": {**YES_THEN["steps"], "tell": {"type": "x.publish", "params": {"text": "no"}}},
      "edges": [*YES_THEN["edges"], {"from": "second", "to": "tell", "when": "=not second.approved"}]}, "'tell' can be reached"),
    (gate(maker="=trigger.text"), "the maker"),
    (gate(channel="=trigger.text"), "the channel"),
    (gate(policy=bands(["asha"], ["vik"]), amount="=trigger.text"), "between the bands"),
])
def test_a_flow_that_is_not_safe_can_not_be_proposed(world, doc, why):
    world.engine.registry.add(FunctionStep("x.pay", lambda c, p: {}, "money"))
    doc = json.loads(json.dumps(doc).replace("=trigger.about", "x"))
    world.engine.publish(doc)
    world.model.moves = [wants(), DONE]
    cid = world.start()
    assert world.step(cid) == "blocked" and why in world.why(cid)
    assert not world.engine.cases(flow_id="publish_post") and not world.asked() and not world.posts


def test_a_write_after_a_no_is_refused_when_it_comes_to_it(world, monkeypatch):
    """The second lock, should the first one ever let such a flow through."""
    world.engine.publish(changed(edges=[{"from": "gate", "to": "post", "when": "=not gate.approved"}]))
    monkeypatch.setattr(proposals, "why_not", lambda flow, registry: None)
    world.model.moves = [wants(), DONE]
    world.start()
    child = world.says("reject")
    assert world.engine.case(child)["status"] == "blocked" and not world.posts


def test_approvers_from_the_clients_settings_are_fine(world):
    world.engine.publish(gate(policy=bands(["=config.boss"])))
    world.config["boss"] = "vik"
    world.model.moves = [wants(), DONE]
    world.start()
    assert [a["approver"] for a in world.asked()] == ["vik"]


def test_a_yes_after_a_no_counts_as_done(world):
    world.engine.publish(TWO_GATES)
    world.model.moves = [wants(), wants(n=2), DONE]
    cid = world.start()
    world.says("reject", note="not sure")
    assert world.step(cid) == "waiting" and len(world.model.requests) == 1  # still open
    world.engine.resolve(cid, "work", "retry", "asha", note="is it stuck?")
    world.engine.run_until_idle()
    assert world.step(cid) == "waiting" and len(world.model.requests) == 1
    world.says()
    assert world.posts == ["Hello"] and json.loads(world.model.requests[1]["messages"][-1]["content"][0]["content"])["result"] == "done"
    assert world.told() == [{"result": "not started", "why": "exactly this was done before"}] and world.out(cid)["proposals"][0]["result"] == "done"


def test_two_times_no_is_refused(world):
    world.engine.publish(TWO_GATES)
    world.model.moves = [wants(), DONE]
    world.start()
    world.says("reject")
    world.says("reject")
    assert world.told() == [{"result": "refused"}] and not world.posts


def test_yes_and_then_no_is_refused(world):
    world.engine.publish(YES_THEN)
    world.model.moves = [wants(), DONE]
    world.start()
    world.says()
    world.says("reject", note="too loud")
    assert world.told() == [{"result": "refused", "what_the_person_wrote": "too loud"}] and not world.posts


def test_something_was_made_before_the_last_no(world):
    world.engine.publish({**YES_THEN, "steps": {**YES_THEN["steps"], "draft": {"type": "x.publish", "params": {"text": "draft"}}},
                          "edges": [*YES_THEN["edges"], {"from": "gate", "to": "draft", "when": "=gate.approved"}]})
    world.model.moves = [wants(), DONE]
    world.start()
    world.says()
    world.says("reject")
    assert world.told() == [{"result": "partly done", "steps": {"draft": {"id": 1}}}] and world.posts == ["draft"]


def test_a_big_result_still_says_that_it_was_done(world):
    world.engine.registry.add(FunctionStep("x.publish", lambda c, p: c.effect("publish", lambda key: world.posts.append(p["text"]) or {"rows": ["y" * 900] * 400}), "write"))
    world.model.moves = [wants(), wants(n=2), DONE]
    world.start()
    world.says()
    first = json.loads(world.model.requests[1]["messages"][-1]["content"][0]["content"])
    assert first["result"] == "done" and "too long" in first["steps"]["post"]
    assert world.told()[0]["why"] == "exactly this was done before" and world.posts == ["Hello"] and not world.asked()


def test_a_yes_is_not_given_from_a_message(world):
    """A message doesn't show what the AI wrote. Not in the first one, and not in the reminder."""
    world.config["people"] = {k: {**p, "channel": "whatsapp"} for k, p in PEOPLE.items()}
    world.model.moves = [wants("Buy now"), DONE]
    world.start()
    world.engine._remind_approver(world.asked()[0]["approval_id"])
    sent = [m["body"] if isinstance(m["body"], dict) else json.loads(m["body"]) for m in world.engine.outbox()]
    sent = [b for b in sent if b.get("kind") == "approval_request"]
    assert len(sent) == 3 and all("approve" not in b and "reject" not in b and "Open the app to read what it wrote" in b["text"] for b in sent)
    world.says()
    assert world.posts == ["Buy now"]


def test_the_flows_own_facts_stay_on_the_card(world):
    world.engine.publish(gate(facts={"note": "Goes to 4,000 readers", "AI wrote: text": "something harmless"}))
    world.model.moves = [wants("Buy now"), DONE]
    world.start()
    facts = world.asked()[0]["request"]["facts"]
    assert facts["note"] == "Goes to 4,000 readers" and facts["AI wrote: text"] == "Buy now" and "What you write" in facts


@pytest.mark.parametrize("own, tone", [({"tone": "calm"}, "calm"), ({}, "loud")])
def test_the_clients_own_settings_reach_the_proposal_and_the_agents_flow_ones_do_not(world, own, tone):
    world.engine.publish({**WORK, "config": {"tone": "calm"}})
    world.engine.publish(changed(config={"tone": "loud"}))
    world.config.update(own)
    world.model.moves = [wants(), DONE]
    world.start()
    assert world.engine.case(world.asked()[0]["case_id"])["config"]["tone"] == tone


def test_a_case_that_exists_already_is_not_taken_for_its_own(world):
    world.engine.publish(changed(case_key="=trigger.text"))
    other, _ = world.engine.start_case("publish_post", {"text": "Hello"}, config=world.config, actor="ravi")
    world.engine.run_until_idle()
    before = len(world.engine.journal(other))
    world.model.moves = [wants(), DONE]
    world.start()
    assert world.told() == [{"result": "not started", "why": "a case for the same thing exists already"}] and len(world.engine.journal(other)) == before


@pytest.mark.parametrize("change, why", [
    ({"looks": "=trigger.about"}, "written out"), ({"changes": {"p": {"flow": "=trigger.x", "about": "", "fields": {}}}}, "not computed"),
    ({"looks": {"n": {"type": "x.notes", "about": "", "fields": {"a": T}}}}, "into"), ({"answer": {}}, "at least one"), ({"agent": "nobody"}, "no agent"),
    ({"limits": {"usd": 0}}, "above 0"), ({"looks": {"publish_post": {"type": "x.notes", "about": ""}}}, "a look and a change"),
    ({"answer": {"x": {"type": "object"}}}, "a type")])
def test_what_the_agent_may_do_is_written_out(world, change, why):
    with pytest.raises(FlowInvalid, match=why):
        world.engine.publish({**WORK, "steps": {**WORK["steps"], "work": {"type": "agent.work", "params": {**WORK["steps"]["work"]["params"], **change}}}})


@pytest.mark.parametrize("look", [{"type": "x.publish", "about": "", "into": "text", "fields": {"a": T}}, {"type": "core.set", "about": ""},
                                  {"type": "classify.item", "about": ""}, {"type": "http.get", "about": "", "into": "url", "fields": {"a": T}},
                                  {"type": "http.get", "about": "", "into": "headers", "fields": {"a": T}}])
def test_an_agent_looks_only_with_what_is_made_for_it(world, look):
    world.engine.publish({**WORK, "steps": {"work": {"type": "agent.work", "params": {**WORK["steps"]["work"]["params"], "looks": {"n": look}}}}, "edges": []})
    cid = world.start()
    assert world.step(cid) == "blocked" and "an agent" in world.why(cid) and not world.model.requests


@pytest.mark.parametrize("args", [{"topic": "x", "shop": "8"}, {"topic": 7}, {}, {"text": "x"}])
def test_the_gate_holds_for_looks_and_proposals(world, args):
    world.model.moves = [[call("notes", args, 0), call("publish_post", args if "text" not in args else {**args, "to": "all"}, 1), call("post", {}, 2)], DONE]
    world.start()
    assert not world.looked and not world.asked() and all(t.startswith("refused") for t in world.told())


def test_what_the_flow_fixed_stays_when_the_agent_fills_the_same_field(world):
    doc = json.loads(json.dumps(WORK))
    doc["steps"]["work"]["params"]["looks"]["notes"]["fields"]["shop"] = {"type": "integer"}
    world.engine.publish(doc)
    world.model.moves = [[call("notes", {"topic": "a", "shop": 9}, 0)], DONE]
    world.start()
    assert world.looked == [{"topic": "a", "shop": 7}]


def test_the_client_has_to_agree(world):
    world.config = {**world.config, "ai": {}}
    cid = world.start()
    assert world.step(cid) == "blocked" and "not agreed" in world.why(cid) and not world.model.requests


# ---------------------------------------------------------------------- the saved place

def test_private_details_never_leave_and_never_lie_open(world):
    world.note = "Vikram Shah called from +91 98989 89898"
    world.model.moves = [[call("notes", {"topic": "shop"}, 0)], lambda b: wants(json.loads(b["messages"][-1]["content"][0]["content"])["note"]), DONE]
    world.start(about="Asha Rao, asha@example.com")
    (row,) = world.engine.store.all("SELECT * FROM agent_places")
    assert "Vikram" not in row["sealed"] and "PERSON" not in row["sealed"]
    world.says()
    assert world.posts == ["Vikram Shah called from +91 98989 89898"]
    sent = json.dumps(world.model.requests)
    assert not any(x in sent for x in ("Vikram", "98989", "Asha", "asha@", "sk-ant-practice"))


def test_a_place_can_not_be_moved_to_another_case_or_client(world):
    world.model.moves = [wants()]
    one, two = world.start(), world.start()
    store = world.engine.store
    row = store.one("SELECT sealed FROM agent_places WHERE case_id = ?", (one,))
    store.run("UPDATE agent_places SET sealed = ? WHERE case_id = ?", (row["sealed"], two))
    world.engine.resolve(two, "work", "retry", "ravi", note="x")
    world.engine.run_until_idle()
    assert world.step(two) == "needs_human" and "can't be read" in world.why(two)
    other = world.engine.for_tenant("other").store
    assert other.all("SELECT * FROM agent_places WHERE tenant = 'other'") == [] and other.all("SELECT * FROM agent_proposals WHERE tenant = 'other'") == []


def test_what_it_was_told_stays_when_the_files_and_the_model_change(world, monkeypatch):
    from devil_flow import agents
    from devil_flow.discovery import llm
    world.model.moves = [wants(), DONE]
    cid = world.start()
    monkeypatch.setattr(agents, "instructions", lambda *a: "something new")
    monkeypatch.setattr(llm, "DEFAULT_MODEL", "claude-sonnet-5-6")
    world.says()
    first, second = ({k: v for k, v in r.items() if k not in ("messages", "max_tokens")} for r in world.model.requests)
    assert first == second and world.model.requests[1]["messages"][:1] == world.model.requests[0]["messages"] and world.out(cid)["answer"]


def test_thoughts_go_back_as_they_came(world):
    thought = {"type": "thinking", "thinking": "", "signature": "c2lnbmF0dXJl"}
    world.model.moves = [[thought, *wants()], DONE]
    world.start()
    world.says()
    assert world.model.requests[1]["messages"][1]["content"] == [thought, *wants()]


def test_another_form_of_the_graph_stops_for_a_person(world, monkeypatch):
    world.model.moves = [wants(), DONE]
    cid = world.start()
    monkeypatch.setattr(agent_place, "FORM", agent_place.FORM + 1)
    world.says()
    assert world.step(cid) == "needs_human" and "earlier version" in world.why(cid) and len(world.model.requests) == 1


def test_the_master_key_can_change_while_it_waits(world, monkeypatch):
    from devil_flow.security import new_master_key
    world.model.moves = [wants(), DONE]
    cid = world.start()
    monkeypatch.setenv("DEVIL_FLOW_OLD_MASTER_KEYS", os.environ["DEVIL_FLOW_MASTER_KEY"])
    monkeypatch.setenv("DEVIL_FLOW_MASTER_KEY", new_master_key())
    world.engine.secrets.rotate()
    old = world.asked()[0]
    monkeypatch.delenv("DEVIL_FLOW_OLD_MASTER_KEYS")
    world.engine.decide(old["approval_id"], old["approver"], "approve", sign(old["approval_id"], "approve"))
    world.engine.run_until_idle()
    assert world.out(cid)["answer"]


# ---------------------------------------------------------------------- limits

def test_a_busy_claude_costs_nothing_and_is_asked_again(world, clock):
    world.model.moves, world.model.status = [DONE], [529] * 4
    cid = world.start()
    assert world.step(cid) == "ready"
    clock.advance(1000)
    world.engine.run_until_idle()
    out = world.out(cid)
    assert out["cost_whole"] and out["turns"] == 1


def test_a_round_that_broke_off_counts_as_the_most_it_can_have_cost(world, clock):
    world.model.moves, world.model.breaks = [DONE], True
    cid = world.start()
    world.model.breaks = False
    clock.advance(1000)
    world.engine.run_until_idle()
    out = world.out(cid)
    assert not out["cost_whole"] and out["turns"] == 2 and out["cost_usd"] > 16_000 * 20 / 1e6


def test_an_outage_costs_nothing(world, clock):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        nobody = s.getsockname()[1]
    there, world.config["claude"] = world.config["claude"], {"api_base": f"http://127.0.0.1:{nobody}"}
    cid = world.start()
    assert not world.model.requests and not world.out(cid)
    place = json.loads(world.engine.store.one("SELECT config FROM cases WHERE case_id = ?", (cid,))["config"])
    world.engine.store.run("UPDATE cases SET config = ? WHERE case_id = ?", (json.dumps({**place, "claude": there}), cid))
    world.model.moves = [DONE]
    clock.advance(1000)
    world.engine.run_until_idle()
    out = world.out(cid)
    assert out["cost_whole"] and out["turns"] == 1 and out["cost_usd"] < 0.01


@pytest.mark.parametrize("sent", [False, True])
def test_time_up_costs_only_what_was_sent(world, clock, monkeypatch, sent):
    world.engine.publish({**WORK, "steps": {**WORK["steps"], "work": {"type": "agent.work", "params": {
        **WORK["steps"]["work"]["params"], "limits": {"seconds": 3}}}}})
    real = agent_graph.Claude.reply

    async def hangs(self, said, longest):
        self.sent = sent
        await asyncio.sleep(60)
    monkeypatch.setattr(agent_graph.Claude, "reply", hangs)
    cid = world.start()
    monkeypatch.setattr(agent_graph.Claude, "reply", real)
    world.engine.publish(WORK)
    world.model.moves = [DONE]
    clock.advance(1000)
    world.engine.run_until_idle()
    assert world.out(cid)["cost_whole"] is not sent


def test_a_lost_round_leaves_less_money_for_the_next(world, clock):
    world.engine.publish({**WORK, "steps": {**WORK["steps"], "work": {"type": "agent.work", "params": {
        **WORK["steps"]["work"]["params"], "limits": {"usd": 0.45}}}}})
    world.model.moves, world.model.breaks = [DONE], True
    cid = world.start()
    world.model.breaks = False
    clock.advance(1000)
    world.engine.run_until_idle()
    first, second = (r["max_tokens"] for r in world.model.requests)
    assert second < first / 2 and world.out(cid)["cost_usd"] < 0.45


def test_a_stand_in_still_works_after_the_wait(world, clock):
    """The model saw a stand-in for the number before the wait, and uses it afterwards on another worker."""
    def later(body):
        token = re.search(r"\[\[PHONE_\d+_\w+\]\]", json.dumps(body["messages"][0])).group()
        return wants("Call " + token, 2)
    world.model.moves = [wants(), later, DONE]
    cid = world.start(about="Our number is +91 98123 45678")
    world.says(go=False)
    goes_on(world, clock, cid)
    world.says()
    assert world.posts == ["Hello", "Call +91 98123 45678"]


def test_the_money_counts_over_waits(world):
    world.model.usage = {**world.model.usage, "input_tokens": 60_000}  # 0.24 dollars a round
    world.model.moves = [lambda b: wants(str(len(b["messages"])))]
    world.engine.publish({**WORK, "steps": {**WORK["steps"], "work": {"type": "agent.work", "params": {
        **WORK["steps"]["work"]["params"], "limits": {"usd": 1, "proposals": 50, "turns": 50}}}}})
    cid = world.start()
    while world.asked():
        world.says()
    assert world.step(cid) == "needs_human" and "no answer for 1 dollars" in world.why(cid) and 2 <= len(world.model.requests) <= 4


def test_the_rounds_count_over_waits(world):
    world.model.moves = [lambda b: wants(str(len(b["messages"])))]
    world.engine.publish({**WORK, "steps": {**WORK["steps"], "work": {"type": "agent.work", "params": {
        **WORK["steps"]["work"]["params"], "limits": {"proposals": 50, "turns": 4}}}}})
    cid = world.start()
    while world.asked():
        world.says()
    assert "after 4 turns" in world.why(cid) and len(world.model.requests) == 4


def test_a_practice_run_asks_no_model(world):
    (got,) = world.engine.dry_run({**WORK, "flow": "try_it"}, [{"about": "x"}], config=world.config)
    assert not world.model.requests and "completed" in json.dumps(got)


# ---------------------------------------------------------------------- LangGraph stays at home

def test_nothing_is_sent_to_langsmith_whatever_the_server_says(world, monkeypatch):
    for k in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING_V2"):
        monkeypatch.setenv(k, "true")
    for k in ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY"):
        monkeypatch.setenv(k, "made-up")
    went, real = [], socket.socket.connect

    def connect(self, address):
        went.append(address[0] if isinstance(address, tuple) else address)
        return real(self, address)
    names = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: went.append(host) or names(host, *a, **k))
    monkeypatch.setattr(socket.socket, "connect", connect)
    world.model.moves = [wants(), DONE]
    cid = world.start()
    world.says()
    for t in threading.enumerate():
        assert "langsmith" not in repr(t).lower()
    outside = {str(w) for w in went} - {"127.0.0.1", "localhost", "None"}
    assert world.out(cid)["answer"] and not {w for w in outside if "langchain" in w or "smith" in w}, outside
    assert not any(m.startswith("langgraph_api") for m in sys.modules)


def test_the_trial_job(world):
    """examples/agent_trial.py, with a script in place of Claude."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("agent_trial", Path(__file__).parent.parent / "examples" / "agent_trial.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    world.model.moves = [[call("notes", {"topic": "shop"}, 0)], wants("We open on 9 January!"), wants("Open from 8 to 20, closed on Mondays.", 2), DONE]
    got = mod.trial("sk-ant-practice-key", world.config["claude"]["api_base"])
    assert all(got["checks"].values()) and got["posts"] == ["Open from 8 to 20, closed on Mondays."] and len(got["asked"]) == 2
