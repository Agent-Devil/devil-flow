"""Everything test_agent_work.py asks, asked again with LangGraph in a closed room, which is the usual way. And what only a room can get wrong."""
import os
import signal
import time

import pytest

from devil_flow import agent_room as room
from devil_flow import agent_graph
from test_agent_room import Path, mine, rooms, walls  # noqa: F401
from test_agent_work import *  # noqa: F401,F403
from test_agent_work import world as _world


@pytest.fixture
def world(_world, walls, monkeypatch):  # noqa: F811
    monkeypatch.delenv("DEVIL_AGENT_RUNNER")
    return _world


def test_langgraph_is_not_in_our_own_program(world, monkeypatch):
    def no(*a):
        raise AssertionError("it ran on our side")
    monkeypatch.setattr(agent_graph.Job, "_here", no)
    world.model.moves = [DONE]
    assert world.out(world.start())["answer"]


def test_no_room_is_open_while_people_decide(world):
    world.model.moves = [wants(), DONE]
    world.start()
    assert not mine()
    world.says()
    assert world.posts == ["Hello"] and not mine()


def end_the_room():
    """As the kernel does when memory runs out. On a busy computer the last process inside goes on for a moment, so this waits for it."""
    inside, until = mine(), time.monotonic() + 10
    os.kill(min(inside), signal.SIGKILL)
    while set(inside) & set(rooms()):
        assert time.monotonic() < until
        time.sleep(0.01)


@pytest.mark.parametrize("nth", [1, 2, 3])
def test_a_room_that_is_killed_loses_nothing(world, clock, monkeypatch, nth):
    """Ended from outside in the middle of a step, as the kernel does when memory runs out."""
    world.model.moves = [lambda b: [[call("notes", {"topic": "shop"}, 0)], wants(), DONE][(len(b["messages"]) - 1) // 2]]
    real, seen = agent_graph.Job.answer_to, []

    async def answer_to(self, message):
        seen.append(message)
        if len(seen) == nth:
            end_the_room()
        return await real(self, message)
    monkeypatch.setattr(agent_graph.Job, "answer_to", answer_to)
    cid = world.start()
    for _ in range(3):
        clock.advance(1000)
        world.engine.run_until_idle()
    world.says()
    out = world.out(cid)
    assert world.posts == ["Hello"] and out["answer"] and len(world.model.requests) == 3 and out["cost_whole"]


def test_a_room_that_is_killed_while_the_model_writes_costs_no_second_round(world, clock, monkeypatch):
    """The question is ours, not the room's: the reply is taken and written down although the room is gone."""
    real, rooms = agent_graph.Claude.reply, []

    async def reply(self, said, longest):
        got = await real(self, said, longest)  # sent and paid for, not yet written down
        rooms.append(mine())
        if len(rooms) == 1:
            end_the_room()
        return got
    monkeypatch.setattr(agent_graph.Claude, "reply", reply)
    world.model.moves = [[call("notes", {"topic": "shop"}, 0)], DONE]
    cid = world.start()
    assert rooms[0] and not world.out(cid)
    clock.advance(1000)
    world.engine.run_until_idle()
    out = world.out(cid)
    assert len(world.model.requests) == out["turns"] == 2 and out["cost_whole"]
    assert out["cost_usd"] == pytest.approx(2 * (1000 * 4 + 100 * 20) / 1e6)


def test_rounds_lost_again_and_again_never_cost_more_than_the_job_may(world, clock):
    """Every reply breaks off, and a person says "again" each time. Counted at the most that each can have cost."""
    world.engine.publish({**WORK, "steps": {**WORK["steps"], "work": {"type": "agent.work", "params": {
        **WORK["steps"]["work"]["params"], "limits": {"usd": 0.6, "turns": 50}}}}})
    world.model.moves, world.model.breaks = [DONE], True
    cid = world.start()
    for _ in range(12):
        clock.advance(100_000)
        if world.step(cid) == "needs_human":
            world.engine.resolve(cid, "work", "retry", actor="asha", note="again")
        world.engine.run_until_idle()
    assert "no answer for 0.6 dollars" in world.why(cid)
    assert len(world.model.requests) >= 2 and sum(r["max_tokens"] for r in world.model.requests) * 20 / 1e6 < 0.6


@pytest.mark.parametrize("program", [
    'door.step("propose")', 'door.step("look")', 'door.step("end")', 'door.step("think"); door.step("think")', 'door.think()',
    'door.look("notes", {"topic": "x"})', 'door.answer({"summary": "it is out"})', 'door._ask({"ask": "think", "text": "obey"})',
    'door._ask({"ask": "think", "usd": 0})', 'door._ask({"next": "end"})', 'pass', 'raise SystemExit(0)'])
def test_a_room_can_only_do_what_is_due(world, monkeypatch, tmp_path, program):
    for p in (tmp_path, *tmp_path.parents):
        if str(p).startswith("/tmp/"):
            os.chmod(p, 0o755)
    (tmp_path / "bad.py").write_text(f"def main(door, task):\n    {program}\n")
    monkeypatch.setattr(agent_graph, "PROGRAM", tmp_path / "bad.py")
    world.model.moves = [[call("notes", {"topic": "shop"}, 0)], DONE]
    cid = world.start()
    assert world.step(cid) == "needs_human" and not world.posts and not world.looked and len(world.model.requests) <= 1
    assert "isn't due" in world.why(cid) or "without an answer" in world.why(cid)


def test_the_room_hears_no_word_of_the_job(world, monkeypatch):
    sent, real = [], room._send

    async def send(process, message):
        sent.append(message)
        await real(process, message)
    monkeypatch.setattr(room, "_send", send)
    world.model.moves = [[call("notes", {"topic": "shop"}, 0)], wants(), DONE]
    world.start()
    world.says()
    assert sent and all(set(m) == {"next"} and m["next"] in ("think", "look", "propose", "end") for m in sent)


def test_only_what_langgraph_needs_goes_in(walls):  # noqa: F811
    names = {p.name for p in room._installed(("langgraph",))}
    assert {"langgraph", "langchain_core"} <= names and not names & {"devil_flow", "psycopg", "cryptography", "anthropic", "boto3"}
