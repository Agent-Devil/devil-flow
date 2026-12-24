"""A question stays with the person who owes the answer, and shows nobody anything new."""
import json

import pytest

from devil_flow import AccessDenied, Users
from devil_flow.api import Api
from devil_flow.questions import CLOSES, DAY, MANY, OLD
from test_api import call, serve

A = "kaveri"
WORDS = "Is it three chairs or four?"


@pytest.fixture
def team(engine):
    users = Users(engine)
    return {who: users.login(users.add(A, who, role)) for who, role in
            {"imran": "member", "ravi": "manager", "hr": "member", "raju": "member", "boss": "owner", "vik": "viewer", "dev": "engineer"}.items()}


def start(engine, team, private=False):
    engine.publish({"flow": "buy", "private": private, "config": {"people": {"ravi": {"address": "ravi"}, "imran": {"address": "imran"}}}, "steps": {
        "t": {"type": "human.task", "params": {"assignee": "hr", "title": "Look it up"}},
        "g": {"type": "approval.gate", "params": {"message": "Buy chairs?", "policy": {"bands": [{"up_to": None, "approvers": ["ravi"]}]}}}}})
    cid, _ = team["imran"].start_case("buy", {"what": "chairs"})
    engine.run_until_idle()
    return cid


def test_asked_and_answered(engine, team):
    cid = start(engine, team)
    qid = team["ravi"].questions.ask(cid, "imran", f"  {WORDS} ")
    (q,) = team["imran"].questions.open()["for_me"]
    assert (q["words"], q["title"], q["asker"]["id"], q["late"]) == (WORDS, "Buy chairs?", "ravi", False)
    assert [q["id"] for q in team["ravi"].questions.open()["mine"]] == [qid]
    team["imran"].questions.answer(qid, "Four")
    assert team["imran"].questions.open() == {"for_me": [], "mine": [], "answered": []}
    for who, n in (("ravi", 1), ("imran", 1), ("boss", 1), ("hr", 0)):
        assert [(q["answer"], q["state"]) for q in team[who].questions.about(cid)] == [("Four", "answered")] * n
    with pytest.raises(ValueError, match="closed"):
        team["imran"].questions.answer(qid, "Five")
    # the words are nowhere they could not be erased from, and they never leave the app
    outside = json.dumps([engine.journal(cid), engine.outbox()], default=str)
    assert WORDS not in outside and "Four" not in outside and "Asked imran a question" in team["boss"].audit(cid)
    assert [m["recipient"] for m in engine.outbox() if m["body"]["kind"] == "question"] == ["imran", "ravi"]
    assert engine.verify_chain(cid)[0]


def test_a_question_never_shows_anyone_something_new(engine, team):
    for private in (False, True):
        cid = start(engine, team, private)
        for to in ["raju", "vik", "nobody", "ravi", None, ["imran"]] + ["hr", "dev"] * private:
            with pytest.raises(ValueError):
                team["ravi"].questions.ask(cid, to, WORDS)
        for who in ["raju"] + ["hr", "dev"] * private:
            with pytest.raises(KeyError):
                team[who].questions.ask(cid, "imran", WORDS)
            if who == "raju":
                with pytest.raises(KeyError):
                    team[who].questions.about(cid)
        assert team["ravi"].questions.ask(cid, "boss", WORDS)
    with pytest.raises(AccessDenied):
        team["vik"].questions.open()


def test_only_the_two_of_them_can_end_it(engine, team):
    cid = start(engine, team)
    qid = team["ravi"].questions.ask(cid, "imran", WORDS)
    for who in ("ravi", "boss", "hr", "raju"):
        with pytest.raises(AccessDenied):
            team[who].questions.answer(qid, "Four")
    for who in ("imran", "boss", "raju"):
        for act in ("withdraw", "again"):
            with pytest.raises(AccessDenied):
                getattr(team[who].questions, act)(qid)
    team["imran"].questions.answer(qid, elsewhere=True)
    (q,) = team["ravi"].questions.about(cid)
    assert (q["state"], q["answer"]) == ("elsewhere", None)
    other = team["ravi"].questions.ask(cid, "imran", WORDS)
    team["ravi"].questions.withdraw(other)
    assert team["imran"].questions.open()["for_me"] == []


def test_it_grows_old_and_closes_by_itself(engine, team):
    cid = start(engine, team)
    qid = team["ravi"].questions.ask(cid, "imran", WORDS)

    def seen():
        q = team["ravi"].questions.about(cid)[0]
        return q["state"], q["late"], q["old"]
    engine.clock.advance(DAY)
    assert seen() == ("open", True, False)
    engine.clock.advance(OLD - DAY)
    assert seen() == ("open", True, True) and not team["boss"].questions.about(cid)[0]["late"]
    team["ravi"].questions.again(qid)
    assert seen() == ("open", False, False)
    engine.clock.advance(CLOSES)
    assert seen() == ("closed", False, False) and team["imran"].questions.open()["for_me"] == []
    with pytest.raises(ValueError):
        team["imran"].questions.answer(qid, "Four")


def test_one_message_a_day_for_all_questions_together(engine, team):
    cid = start(engine, team)
    told = lambda: len([m for m in engine.outbox() if m["recipient"] == "imran" and m["body"]["kind"] == "question"])  # noqa: E731
    qid = team["ravi"].questions.ask(cid, "imran", WORDS)
    team["boss"].questions.ask(cid, "imran", WORDS)
    assert told() == 1
    engine.clock.advance(DAY)
    team["ravi"].questions.again(qid)
    assert told() == 2


def test_empty_long_and_too_many(engine, team):
    cid = start(engine, team)
    for words in (None, "", "  ", 5, "x" * 1001):
        with pytest.raises(ValueError):
            team["ravi"].questions.ask(cid, "imran", words)
    for _ in range(MANY):
        team["ravi"].questions.ask(cid, "imran", WORDS)
    with pytest.raises(ValueError, match="already"):
        team["ravi"].questions.ask(cid, "imran", WORDS)


def test_over_http_and_not_across_clients(engine, team):
    cid = start(engine, team)
    users = Users(engine)
    ravi, imran, other = ({"Authorization": "Bearer " + users.add(t, who, role)} for t, who, role in
                          ((A, "ravi", "manager"), (A, "imran", "member"), ("lotus", "imran", "owner")))
    srv, base = serve(Api(engine, "admin-token").handler())
    try:
        code, d = call(base, "POST", f"/cases/{cid}/questions", {"to": "imran", "words": WORDS}, ravi)
        assert code == 201
        at = f"/questions/{d['id']}/"
        assert call(base, "GET", "/questions", headers=other)[1] == {"for_me": [], "mine": [], "answered": []}
        assert call(base, "POST", at + "answer", {"words": "x"}, other)[0] == 403
        assert call(base, "GET", f"/cases/{cid}/questions", headers=other)[0] == 400
        assert call(base, "POST", at + "again", {}, ravi)[0] == 200
        assert call(base, "POST", at + "answer", {"words": "Four"}, imran)[0] == 200
        assert call(base, "GET", f"/cases/{cid}/questions", headers=ravi)[1]["questions"][0]["answer"] == "Four"
    finally:
        srv.shutdown()


def test_not_now_and_not_me(engine, team):
    import datetime as dt

    from devil_flow.duties import IST, end_of_day
    cid = start(engine, team)
    qid = team["ravi"].questions.ask(cid, "imran", WORDS)
    day = lambda n: dt.datetime.fromtimestamp(engine.clock.now() + n * DAY, IST).date().isoformat()  # noqa: E731
    for wrong in (None, "soon", 5, day(-1), day(9)):
        with pytest.raises(ValueError):
            team["imran"].questions.later(qid, wrong)
    with pytest.raises(AccessDenied):
        team["ravi"].questions.later(qid, day(3))
    team["imran"].questions.later(qid, day(3))
    engine.clock.advance(2 * DAY)
    (q,) = team["ravi"].questions.open()["mine"]
    assert (q["later"], q["late"], q["state"]) == (end_of_day(day(1)), False, "open")
    engine.clock.advance(2 * DAY)
    assert team["ravi"].questions.open()["mine"][0]["late"]
    engine.clock.advance(6 * DAY)
    with pytest.raises(ValueError, match="closes"):
        team["imran"].questions.later(qid, day(6))
    team["ravi"].questions.again(qid)
    assert team["ravi"].questions.open()["mine"][0]["later"] is None
    with pytest.raises(AccessDenied):
        team["ravi"].questions.not_me(qid)
    team["imran"].questions.not_me(qid)
    (q,) = team["ravi"].questions.about(cid)
    assert (q["state"], q["answer"]) == ("not_me", None) and team["imran"].questions.open()["for_me"] == []
    assert "came back" in [m["body"]["text"] for m in engine.outbox() if m["recipient"] == "ravi"][-1]
    assert team["ravi"].questions.ask(cid, "boss", WORDS)


def test_a_question_does_not_wait_for_someone_who_left(engine, team):
    cid = start(engine, team)
    qid = team["ravi"].questions.ask(cid, "imran", WORDS)
    own = team["imran"].questions.ask(cid, "ravi", WORDS)
    Users(engine).remove(A, "imran")
    assert {q["id"]: q["state"] for q in team["ravi"].questions.about(cid)} == {qid: "not_me", own: "withdrawn"}
    assert not team["ravi"].questions.open()["for_me"] and not team["ravi"].questions.open()["mine"]


def test_the_asker_finds_the_answers_until_they_have_read_them(engine, team):
    cid = start(engine, team)
    ravi, imran = team["ravi"], team["imran"]
    ids = [ravi.questions.ask(cid, "imran", f"Question {n}?") for n in range(4)]
    imran.questions.answer(ids[0], "Three chairs")
    engine.clock.advance(1)
    imran.questions.answer(ids[1], elsewhere=True)
    engine.clock.advance(1)
    imran.questions.not_me(ids[2])
    rows = ravi.questions.open()["answered"]
    assert [(q["id"], q["state"], q["answer"]) for q in rows] == [(ids[2], "not_me", None), (ids[1], "elsewhere", None), (ids[0], "answered", "Three chairs")]
    assert rows[0]["title"] and imran.questions.open()["answered"] == []
    assert imran.questions.seen(ids) == 0
    assert ravi.questions.seen([ids[0], ids[0], ids[3], "que_x"]) == 1 and ravi.questions.seen(ids[:1]) == 0
    assert [q["id"] for q in ravi.questions.open()["answered"]] == [ids[2], ids[1]] and len(ravi.questions.open()["mine"]) == 1


def test_who_can_be_asked(engine, team):
    cid = start(engine, team)
    people = [p["id"] for p in team["ravi"].questions.may_be_asked(cid)]
    assert "ravi" not in people and "vik" not in people and "imran" in people and "boss" in people
    for who in team:
        if who == "ravi":
            continue
        if who in people:
            team["ravi"].questions.ask(cid, who, "Well?")
        else:
            with pytest.raises(ValueError):
                team["ravi"].questions.ask(cid, who, "Well?")
    outside = next(w for w in ("raju", "asha", "meena") if w in team and w not in people)
    with pytest.raises(KeyError):
        team[outside].questions.may_be_asked(cid)
