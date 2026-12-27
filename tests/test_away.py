"""Someone is away: their stand-in is asked, and what the stand-in may not answer waits."""
import pytest

from devil_flow import AccessDenied, Users, screen
from devil_flow.api import Api
from devil_flow.duties import end_of_day
from test_api import call, serve

A = "kaveri"
DAY = 86400


def publish(engine, private=False, quorum=1, both=("ravi",), escalate=(), **gate):
    engine.publish({"flow": "ask", "private": private, "config": {"people": {p: {"address": p, "channel": "file"} for p in ("ravi", "asha", "boss", "meena")}, "contacts": {"ops": "desk"}},
                    "steps": {"g": {"type": "approval.gate", "params": {
                        "message": "Buy a ladder?", "amount": "=trigger.amount", "maker": "=case.started_by", "timeout_hours": 24, "escalate_to": list(escalate), "policy": {"bands": [
                            {"up_to": 3000, "approvers": ["asha"]}, {"up_to": 50000, "approvers": list(both), "quorum": quorum}, {"up_to": None, "approvers": ["boss"]}]}, **gate}}}})


@pytest.fixture
def team(engine):
    users = Users(engine)
    publish(engine)
    return {who: users.login(users.add(A, who, role)) for who, role in
            {"imran": "member", "raju": "member", "ravi": "manager", "asha": "manager", "meena": "manager", "boss": "owner", "vik": "viewer"}.items()}


def ask(engine, team, amount=0, who="imran"):
    cid, _ = team[who].start_case("ask", {"amount": amount})
    engine.run_until_idle()
    return cid


def asked(engine, cid):
    return sorted(a["approver"] for a in engine.approvals(cid, "pending"))


def zero(engine):
    """No amount at all: anyone who may decide can stand in."""
    publish(engine, amount=0, policy={"bands": [{"up_to": None, "approvers": ["ravi"]}]})


UNTIL = "2026-01-06"


def test_the_stand_in_is_asked_and_answers_under_their_own_name(engine, team):
    zero(engine)
    assert team["ravi"].set_away(UNTIL, "asha") == {"passed_on": 0, "waiting": 0}
    cid = ask(engine, team)
    assert asked(engine, cid) == ["asha"]
    (w,) = team["imran"].card(cid)["with"]
    assert (w["id"], w["for"], w["away_until"]) == ("asha", "ravi", None)
    assert [m["body"]["text"] for m in engine.outbox() if m["recipient"] == "asha"] == ["Buy a ladder? (for ravi, who is away)"]
    (mine,) = screen.data(team["asha"])["mine"]
    assert mine["for"] == "ravi"
    team["asha"].decide(mine["approval_id"], "approve")
    engine.run_until_idle()
    answer = team["imran"].card(cid)["answer"]
    assert (answer["by"]["id"], answer["by"]["for"]) == ("asha", "ravi")
    assert "Approve for ravi" in team["boss"].audit(cid) and engine.verify_chain(cid)[0]


@pytest.mark.parametrize("limit,amount,who", [(None, 40000, "ravi"), (45000, 40000, "asha"), (30000, 40000, "ravi"), (None, 60000, "boss")])
def test_an_amount_above_the_stand_ins_limit_waits(engine, team, limit, amount, who):
    team["boss"].set_away(UNTIL, "asha", user_id="ravi", limit=limit)
    cid = ask(engine, team, amount)
    assert asked(engine, cid) == [who]
    if who == "ravi":
        assert team["imran"].card(cid)["with"][0]["away_until"] == end_of_day(UNTIL)


def test_the_stand_ins_own_limit_counts(engine, team):
    team["asha"].set_away(UNTIL, "ravi")  # asha decides up to 3,000 and ravi up to 50,000
    assert asked(engine, ask(engine, team, 2000)) == ["ravi"]


def test_private_requests_and_the_stand_ins_own_wait(engine, team):
    zero(engine)
    team["ravi"].set_away(UNTIL, "asha")
    assert asked(engine, ask(engine, team, who="asha")) == ["ravi"]
    publish(engine, private=True, amount=0, policy={"bands": [{"up_to": None, "approvers": ["ravi"]}]})
    cid = ask(engine, team)
    assert asked(engine, cid) == ["ravi"] and team["asha"].card(cid)["sees"] == "none"
    assert team["imran"].card(cid)["with"][0]["away_until"] == end_of_day(UNTIL)


def test_two_answers_stay_two_people(engine, team):
    publish(engine, quorum=2, both=("ravi", "asha"))
    team["ravi"].set_away(UNTIL, "asha")
    assert asked(engine, ask(engine, team, 9000)) == ["asha", "ravi"]
    team["ravi"].set_away(UNTIL, "meena")
    team["asha"].set_away(UNTIL, "meena")
    zero(engine)
    publish(engine, amount=0, policy={"bands": [{"up_to": None, "approvers": ["ravi", "asha"], "quorum": 2}]})
    assert len(asked(engine, ask(engine, team))) == 2


def test_a_stand_in_who_is_away_too_is_not_asked(engine, team):
    zero(engine)
    team["ravi"].set_away(UNTIL, "asha")
    team["asha"].set_away(UNTIL, "meena")
    assert asked(engine, ask(engine, team)) == ["ravi"]


def test_what_already_waits_is_counted_first_and_then_passed_on(engine, team):
    big = ask(engine, team, 40000)
    zero(engine)
    small = ask(engine, team)
    deadline = engine.approvals(small)[0]["deadline"]
    engine.clock.advance(60)
    assert team["ravi"].preview_away("asha") == {"passed_on": 1, "waiting": 1} and asked(engine, small) == ["ravi"]
    assert team["ravi"].set_away(UNTIL, "asha") == {"passed_on": 1, "waiting": 1}
    assert asked(engine, small) == ["asha"] and asked(engine, big) == ["ravi"]
    assert engine.approvals(small, "pending")[0]["deadline"] == deadline
    engine.tick()
    assert len(engine.approvals(small)) == 2
    assert "asha was asked instead of ravi" in team["boss"].audit(small)


def test_it_starts_and_ends_by_itself(engine, team):
    zero(engine)
    cid = ask(engine, team)
    team["ravi"].set_away("2026-01-04", "asha", start="2026-01-02")
    engine.tick()
    assert asked(engine, cid) == ["ravi"] and team["imran"].card(cid)["with"][0]["away_until"] is None
    engine.clock.t = end_of_day("2026-01-01") + 2
    engine.tick()
    assert asked(engine, cid) == ["asha"]
    engine.clock.t = end_of_day("2026-01-04") + 1
    assert asked(engine, ask(engine, team)) == ["ravi"] and team["imran"].away() == []


def test_coming_back_early(engine, team):
    zero(engine)
    team["ravi"].set_away(UNTIL, "asha")
    old = ask(engine, team)
    assert team["ravi"].end_away() and not team["ravi"].end_away()
    assert asked(engine, old) == ["asha"] and asked(engine, ask(engine, team)) == ["ravi"]


def test_new_tasks_go_to_the_stand_in_but_not_private_ones(engine, team):
    team["raju"].set_away(UNTIL, "imran")
    for private, who in ((False, "imran"), (True, "raju")):
        engine.publish({"flow": "job", "private": private, "steps": {"t": {"type": "human.task", "params": {"assignee": "raju", "title": "Sweep"}}}})
        cid, _ = team["boss"].start_case("job", {})
        engine.run_until_idle()
        assert engine.assignee(cid, "t") == who


def test_who_may_say_what(engine, team):
    for bad in (lambda: team["ravi"].set_away(UNTIL, "raju"),  # a member can't say yes
                lambda: team["ravi"].set_away(UNTIL, "ravi"), lambda: team["ravi"].set_away(UNTIL, "vik"), lambda: team["ravi"].set_away(UNTIL, "nobody"),
                lambda: team["ravi"].set_away("2025-12-01", "asha"), lambda: team["ravi"].set_away("2026-06-01", "asha"), lambda: team["ravi"].set_away(None, "asha"),
                lambda: team["ravi"].set_away("2026-01-03", "asha", start="2026-01-05"), lambda: team["boss"].set_away(UNTIL, "asha", limit="lots"),
                lambda: team["boss"].set_away(UNTIL, "asha", limit=float("nan")), lambda: team["boss"].set_away(UNTIL, "asha", user_id="nobody")):
        with pytest.raises(ValueError):
            bad()
    for denied in (lambda: team["ravi"].set_away(UNTIL, "asha", limit=10), lambda: team["ravi"].set_away(UNTIL, "asha", user_id="meena"),
                   lambda: team["ravi"].end_away("meena"), lambda: team["vik"].set_away(UNTIL)):
        with pytest.raises(AccessDenied):
            denied()
    assert team["ravi"].away() == []


def test_a_removed_person_neither_is_away_nor_stands_in(engine, team):
    zero(engine)
    team["ravi"].set_away(UNTIL, "asha")
    team["meena"].set_away(UNTIL, "ravi")
    Users(engine).remove(A, "asha")
    assert asked(engine, ask(engine, team)) == ["ravi"]
    Users(engine).remove(A, "ravi")
    assert [(a["user_id"]["id"], a["stand_in"]) for a in team["boss"].away()] == [("meena", None)]


def test_when_only_the_asker_could_answer_the_next_person_is_asked_at_once(engine, team):
    zero(engine)
    assert engine.case(ask(engine, team, who="ravi"))["status"] == "needs_human"
    publish(engine, amount=0, policy={"bands": [{"up_to": None, "approvers": ["ravi"]}]}, escalate=("boss",))
    assert asked(engine, ask(engine, team, who="ravi")) == ["boss"]
    publish(engine, amount=0, policy={"bands": [{"up_to": None, "approvers": ["ravi", "asha"], "quorum": 2}]}, escalate=("boss",))
    assert asked(engine, ask(engine, team, who="ravi")) == ["asha", "boss"]
    publish(engine, amount=9000, policy={"bands": [{"up_to": None, "approvers": ["ravi"]}]}, escalate=("meena",))
    assert engine.case(ask(engine, team, who="ravi"))["status"] == "needs_human"  # nobody gave meena a say over money


def test_a_stand_in_never_makes_one_person_two(engine, team):
    """ravi and asha must both agree. asha says yes, ravi is silent and then away with asha standing in."""
    publish(engine, amount=0, escalate=("ravi",), policy={"bands": [{"up_to": None, "approvers": ["ravi", "asha"], "quorum": 2}]})
    cid = ask(engine, team)
    (a,) = [a for a in team["asha"].approvals(cid, "pending") if a["mine"]]
    assert team["asha"].decide(a["approval_id"], "approve")["pending"]
    assert team["ravi"].set_away(UNTIL, "asha") == {"passed_on": 0, "waiting": 1}
    engine.clock.advance(DAY + 1)
    engine.tick()
    engine.tick()
    assert asked(engine, cid) == ["ravi"]
    assert team["ravi"].set_away(UNTIL, "meena") == {"passed_on": 1, "waiting": 0}
    (a,) = [a for a in team["meena"].approvals(cid, "pending") if a["mine"]]
    assert team["meena"].decide(a["approval_id"], "approve")["approvers"] == ["asha", "meena"]


def test_a_silent_stand_in_is_reminded_for_the_same_person(engine, team):
    publish(engine, amount=0, escalate=("ravi",), policy={"bands": [{"up_to": None, "approvers": ["ravi"]}]})
    team["ravi"].set_away(UNTIL, "asha")
    cid = ask(engine, team)
    engine.clock.advance(DAY + 1)
    engine.tick()
    (a,) = engine.approvals(cid, "pending")
    assert (a["approver"], a["request"]["for"]) == ("asha", "ravi")


def test_a_form_shows_the_stand_in_before_it_is_sent(engine, team):
    from devil_flow.flow import parse_flow
    from devil_flow.intake import who_decides
    team["ravi"].set_away(UNTIL, "asha")
    eng = engine.for_tenant(A)

    def decides(private=False, asker="imran", **more):
        params = {"message": "?", "maker": "=case.started_by", "policy": {"bands": [{"up_to": None, "approvers": ["ravi"]}]}, **more}
        doc = {"flow": "f", "private": private, "steps": {"g": {"type": "approval.gate", "params": params}}}
        return [(p["id"], p["for"], p["away_until"]) for p in who_decides(parse_flow(doc), asker, engine=eng)]
    waits = [("ravi", None, end_of_day(UNTIL))]
    assert decides() == [("asha", "ravi", None)]
    assert decides(private=True) == decides(asker="asha") == decides(amount="=trigger.amount") == waits


def test_over_http(engine, team):
    zero(engine)
    ravi = {"Authorization": "Bearer " + Users(engine).add(A, "ravi", "manager")}
    srv, base = serve(Api(engine, "admin-token").handler())
    try:
        assert call(base, "POST", "/away/preview", {"stand_in": "asha"}, ravi) == (200, {"passed_on": 0, "waiting": 0})
        assert call(base, "POST", "/away", {"stand_in": "asha"}, ravi)[0] == 400
        assert call(base, "POST", "/away", {"until": UNTIL, "stand_in": ["asha"]}, ravi)[0] == 400
        assert call(base, "POST", "/away", {"until": UNTIL, "user_id": ["ravi"]}, ravi)[0] == 403
        assert call(base, "POST", "/away", {"until": UNTIL, "stand_in": "asha"}, ravi)[0] == 200
        assert call(base, "GET", "/away", headers=ravi)[1]["away"][0]["stand_in"]["id"] == "asha"
        assert call(base, "POST", "/away/end", {}, ravi) == (200, {"ended": True})
    finally:
        srv.shutdown()


def say(engine, who, cid, decision="approve"):
    """Answer with the buttons in a message, which ask for no login."""
    from devil_flow.security import sign
    (a,) = [a for a in engine.approvals(cid, "pending") if a["approver"] == who]
    return engine.decide(a["approval_id"], who, decision, sign(a["approval_id"], decision))


def test_whoever_lost_the_right_is_not_asked_and_old_buttons_stop_working(engine, team):
    from devil_flow import ApprovalError
    zero(engine)
    team["ravi"].set_away(UNTIL, "asha")
    cid = ask(engine, team)
    Users(engine).add(A, "asha", "viewer")
    with pytest.raises(ApprovalError, match="any more"):
        say(engine, "asha", cid)
    assert asked(engine, ask(engine, team)) == ["ravi"]
    Users(engine).remove(A, "ravi")
    with pytest.raises(ApprovalError, match="any more"):
        say(engine, "ravi", ask(engine, team))


def test_a_stand_ins_yes_and_that_of_the_person_are_one(engine, team):
    """ravi and meena must both agree. asha says yes for ravi, meena is silent, ravi comes back."""
    team["boss"].set_away(UNTIL, "asha", user_id="ravi", limit=50000)
    publish(engine, amount=40000, escalate=("ravi",), policy={"bands": [{"up_to": None, "approvers": ["ravi", "meena"], "quorum": 2}]})
    cid = ask(engine, team)
    assert asked(engine, cid) == ["asha", "meena"] and say(engine, "asha", cid)["pending"]
    team["ravi"].end_away()
    assert team["meena"].set_away(UNTIL, "ravi") == {"passed_on": 0, "waiting": 1}  # not the other way round either
    team["meena"].end_away()
    engine.clock.advance(DAY + 1)
    engine.tick()
    assert asked(engine, cid) == ["meena"]
    assert team["meena"].set_away("2026-01-08", "ravi") == {"passed_on": 0, "waiting": 1}
    assert say(engine, "meena", cid)["approvers"] == ["asha", "meena"]


def test_a_reminder_does_not_ask_for_one_seat_twice(engine, team):
    """asha stands in for ravi and is silent, meena too. ravi is back, so he is asked himself, and asha is not."""
    team["boss"].set_away(UNTIL, "asha", user_id="ravi", limit=50000)
    publish(engine, amount=40000, escalate=("ravi",), policy={"bands": [{"up_to": None, "approvers": ["ravi", "meena"], "quorum": 2}]})
    cid = ask(engine, team)
    team["ravi"].end_away()
    engine.clock.advance(DAY + 1)
    engine.tick()
    assert asked(engine, cid) == ["meena", "ravi"]
    # nobody new: whoever stood in is reminded, still for the same person
    team["boss"].set_away("2026-01-20", "asha", user_id="ravi", limit=50000)
    publish(engine, amount=40000, escalate=("meena",), policy={"bands": [{"up_to": None, "approvers": ["ravi", "meena"], "quorum": 2}]})
    cid = ask(engine, team)
    engine.clock.advance(DAY + 1)
    engine.tick()
    assert {(a["approver"], a["request"].get("for")) for a in engine.approvals(cid, "pending")} == {("asha", "ravi"), ("meena", None)}
