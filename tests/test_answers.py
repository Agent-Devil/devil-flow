"""Whoever asks hears how it ended, and a message about a private request says nothing about it."""
import json

import pytest

from devil_flow import Users
from devil_flow.api import Api
from devil_flow.channels import Dispatcher, approval_payload, handle_whatsapp_replies
from devil_flow.security import sign
from test_api import call, serve

A = "kaveri"
SECRET = "mother's operation"


def gate(message="Leave for Imran, {{ trigger.reason }}?", **more):
    return {"type": "approval.gate", "params": {"message": message, "facts": {"reason": "=trigger.reason"}, "maker": "=case.started_by",
                                                "timeout_hours": 1, "policy": {"bands": [{"up_to": None, "approvers": ["ravi"]}]}, **more}}


PEOPLE = {"ravi": {"address": "+91 90000 00001", "channel": "whatsapp"}, "meena": {"address": "meena"}, "imran": {"address": "imran@door", "channel": "file"}}


@pytest.fixture
def team(engine):
    users = Users(engine)
    return {who: users.login(users.add(A, who, role)) for who, role in
            {"imran": "member", "ravi": "manager", "meena": "manager", "hr": "member", "boss": "owner"}.items()}


def start(engine, team, steps, edges=(), private=False, people=PEOPLE):
    engine.publish({"flow": "leave", "private": private, "config": {"people": people, "contacts": {"ops": "desk"}}, "steps": steps, "edges": list(edges)})
    cid, _ = team["imran"].start_case("leave", {"reason": SECRET})
    engine.run_until_idle()
    return cid


def answer(engine, s, cid, decision="approve", note=None):
    (a,) = [a for a in s.approvals(cid, "pending") if a["mine"]]
    s.decide(a["approval_id"], decision, note)
    engine.run_until_idle()


def heard(s):
    return [n["what"] for n in reversed(s.news())]


def sent(engine, to="imran@door"):
    return [m["body"]["text"] for m in engine.outbox() if m["recipient"] == to]


@pytest.mark.parametrize("decision,what", [("approve", "yes"), ("reject", "no")])
def test_yes_and_no_reach_the_asker(engine, team, decision, what):
    cid = start(engine, team, {"g": gate()})
    answer(engine, team["ravi"], cid, decision, "take care")
    (n,) = team["imran"].news()
    assert (n["what"], n["by"]["id"], n["note"], n["title"], n["seen"]) == (what, "ravi", "take care", f"Leave for Imran, {SECRET}?", False)
    assert sent(engine) == [f"ravi said {what}: Leave for Imran, {SECRET}? (take care)"]
    assert all(not team[who].news() for who in ("ravi", "meena", "hr", "boss"))


def test_silence_reaches_the_asker_each_time(engine, team, clock):
    cid = start(engine, team, {"g": gate(escalate_to=["meena"])})
    clock.advance(3601)
    engine.tick()
    assert heard(team["imran"]) == ["passed_on"]
    assert [p["id"] for p in team["imran"].card(cid)["with"]] == ["meena"]
    clock.advance(3601)
    engine.tick()
    assert heard(team["imran"]) == ["passed_on", "no_answer"]
    assert sent(engine)[-1] == f"Nobody answered in time: Leave for Imran, {SECRET}?"
    assert sent(engine, "meena") == [f"[Escalated] Leave for Imran, {SECRET}?"]
    team["boss"].resolve(cid, "g", "retry", note="ask ravi again")
    engine.run_until_idle()
    answer(engine, team["ravi"], cid)
    assert heard(team["imran"]) == ["passed_on", "no_answer", "yes"]


def test_a_stuck_step_reaches_the_asker_once_and_without_the_error(engine, team):
    cid = start(engine, team, {"g": gate(policy={"bands": [{"up_to": None, "approvers": ["nobody_we_know"]}]})})
    team["boss"].resolve(cid, "g", "retry", note="again")
    engine.run_until_idle()
    assert heard(team["imran"]) == ["held_up"]
    assert "nobody_we_know" not in json.dumps([team["imran"].news(), sent(engine)])
    team["boss"].resolve(cid, "g", "skip", note="agreed by phone")
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed" and heard(team["imran"]) == ["held_up", "done"]


def test_cancelled_reaches_the_asker_unless_they_did_it(engine, team):
    cid = start(engine, team, {"g": gate()})
    team["boss"].cancel(cid, "the office is closed that day")
    (n,) = team["imran"].news()
    assert (n["what"], n["by"]["id"], n["note"]) == ("cancelled", "boss", "the office is closed that day")
    own, _ = team["boss"].start_case("leave", {"reason": "x"})
    engine.run_until_idle()
    team["boss"].cancel(own, "not needed")
    assert team["boss"].news() == []


def test_done_is_told_when_someone_else_did_it_and_not_after_a_yes(engine, team):
    task = {"type": "human.task", "params": {"assignee": "hr", "title": "Mend the lamp"}}
    cid = start(engine, team, {"t": task})
    team["hr"].finish_task(cid, "t", {})
    engine.run_until_idle()
    engine.clock.advance(1)
    assert heard(team["imran"]) == ["done"] and team["hr"].news() == []
    cid = start(engine, team, {"g": gate(), "t": task}, [{"from": "g", "to": "t", "when": "=g.approved"}])
    answer(engine, team["ravi"], cid)
    team["hr"].finish_task(cid, "t", {})
    engine.run_until_idle()
    assert heard(team["imran"]) == ["done", "yes"]


def test_nobody_is_told_about_what_ran_without_people(engine, team):
    start(engine, team, {"s": {"type": "core.set", "params": {"x": 1}}})
    assert team["imran"].news() == []
    engine.start_case("leave", {"reason": "x"}, tenant=A, actor="timer:daily")
    engine.run_until_idle()
    engine.publish({"flow": "leave", "steps": {"g": gate(policy={"bands": [{"up_to": None, "approvers": ["ghost"]}]})}})
    cid, _ = engine.start_case("leave", {"reason": "x"}, tenant=A, actor="timer:daily")
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "needs_human"
    assert engine.store.all("SELECT * FROM news") == []


@pytest.mark.parametrize("told_on", ["yes", "no"])
def test_no_second_message_when_the_flow_tells_them_itself(engine, team, told_on):
    steps = {"g": gate(), "wait": {"type": "core.set", "params": {"x": 1}},
             "say": {"type": "notify.message", "params": {"to": "=case.started_by", "text": "in our own words"}}}
    when = "=g.approved" if told_on == "yes" else "=not g.approved"
    cid = start(engine, team, steps, [{"from": "g", "to": "wait", "when": when}, {"from": "wait", "to": "say"}])
    answer(engine, team["ravi"], cid)
    assert heard(team["imran"]) == ["yes"]
    assert sent(engine) == (["in our own words"] if told_on == "yes" else [f"ravi said yes: Leave for Imran, {SECRET}?"])


def test_nothing_about_a_private_request_leaves_the_building(engine, team, clock):
    steps = {"g": gate(escalate_to=["meena"]), "say": {"type": "notify.message", "params": {"to": "hr", "text": "Imran is off: {{ trigger.reason }}"}},
             "bad": {"type": "approval.gate", "params": {"message": SECRET, "policy": {"bands": [{"up_to": None, "approvers": ["ghost"]}]}}}}
    cid = start(engine, team, steps, [{"from": "g", "to": "say"}, {"from": "say", "to": "bad"}], private=True)
    clock.advance(3601)
    engine.tick()
    answer(engine, team["meena"], cid, note=f"sorry about the {SECRET}")
    team["boss"].cancel(cid, SECRET)
    out = engine.outbox()
    assert {m["recipient"] for m in out} == {"+91 90000 00001", "meena", "imran@door", "hr", "desk"}
    text = json.dumps(out, default=str)
    for word in ("operation", "Imran", "Leave", "ghost", '"sig"'):
        assert word not in text, word
    assert heard(team["imran"]) == ["passed_on", "yes", "held_up", "cancelled"]
    assert SECRET in team["imran"].news()[0]["note"]


def test_a_private_task_goes_out_without_its_words_and_keeps_them_in_the_app(engine, team, tmp_path, monkeypatch):
    from devil_flow import screen
    monkeypatch.setenv("DEVIL_FLOW_OUTBOX_FILE", str(tmp_path / "out"))
    steps = {"t": {"type": "human.task", "params": {"assignee": "hr", "title": "Book Imran's leave", "channel": "file",
                                                    "instructions": "=trigger.reason", "data": {"why": "=trigger.reason"}}}}
    start(engine, team, steps, private=True)
    assert Dispatcher(engine, printer=lambda *_: None).deliver() == {"sent": 1, "failed": 0}
    text = (tmp_path / "out").read_text()
    assert "private request" in text and "Imran" not in text and SECRET not in text
    (task,) = screen.data(team["hr"])["stuck"]
    assert task["title"] == "Book Imran's leave" and task["why"] == SECRET


def test_the_facts_do_not_go_out_by_whatsapp(engine, team):
    start(engine, team, {"g": gate("Leave for Imran?")})
    (m,) = [m for m in engine.outbox() if m["channel"] == "whatsapp"]
    assert SECRET not in json.dumps(m, default=str) and '"sig"' not in json.dumps(m, default=str)


def test_an_answer_by_whatsapp_carries_no_technical_note(engine, team):
    cid = start(engine, team, {"g": gate()})
    (a,) = engine.approvals(cid)
    msg = {"from": "919000000001", "id": "wamid.77", "type": "button", "button": {"payload": approval_payload(a["approval_id"], "reject", sign(a["approval_id"], "reject"))}}
    handle_whatsapp_replies(engine, {"entry": [{"changes": [{"value": {"messages": [msg]}}]}]})
    (n,) = team["imran"].news()
    assert (n["what"], n["note"]) == ("no", None) and "wamid" not in sent(engine)[0]
    assert "wamid.77" in json.dumps(engine.journal(cid))


def test_news_over_http_is_ones_own_and_can_be_marked_read(engine, team):
    cid = start(engine, team, {"g": gate()})
    answer(engine, team["ravi"], cid)
    users = Users(engine)
    imran, ravi = ({"Authorization": "Bearer " + users.add(A, who, role)} for who, role in (("imran", "member"), ("ravi", "manager")))
    httpd, base = serve(Api(engine, "admin-token").handler())
    try:
        (n,) = call(base, "GET", "/news", headers=imran)[1]["news"]
        assert call(base, "GET", "/news", headers=ravi)[1] == {"news": []}
        assert call(base, "POST", "/news/seen", {"ids": [n["id"]]}, ravi)[1] == {"seen": 0}
        assert call(base, "POST", "/news/seen", {"ids": "all"}, imran)[0] == 400
        assert call(base, "POST", "/news/seen", {"ids": [n["id"]]}, imran)[1] == {"seen": 1}
        assert call(base, "GET", "/news?unseen=1", headers=imran)[1] == {"news": []}
        assert call(base, "GET", "/news", headers=imran)[1]["news"][0]["seen"] is True
    finally:
        httpd.shutdown()


def test_a_kind_of_message_nobody_thought_of_says_nothing_either():
    from devil_flow.answers import quiet
    assert SECRET not in json.dumps(quiet({"kind": "new_thing", "text": SECRET, "title": SECRET, "data": [SECRET]}))
    assert quiet({"kind": "tally_post", "xml": "<x/>"})["xml"] == "<x/>"
