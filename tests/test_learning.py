"""A person's fix is used on the next similar case, stays with its client, and guards every release."""
import copy
import json
import os

import pytest

from devil_flow import DataError, FlowInvalid, FunctionStep
from devil_flow.learning import Learning, ReleaseBlocked, about_key, grade, release
from devil_flow.security import sign

FLOWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows")
CFG = {"people": {}, "support": {"lead": "lead"}, "helpdesk": {"assign_url": "https://x.invalid"},
       "access": {"it_lead": "it", "groups": {"developer": "deploy"}, "grant_url": "https://x.invalid"}}
CFG["people"] = {p: {"address": p} for p in ("lead", "it", "system_owner", "head")}


def load(name):
    with open(os.path.join(FLOWS, name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture
def eng(engine):
    engine.posts = []

    def post(ctx, p):
        engine.posts.append((ctx.tenant, p["json"]))
        return {"status": 201}

    engine.registry.add(FunctionStep("http.post", post, side_effect="write"))
    for f in ("ticket_routing", "access_request"):
        engine.publish(load(f))
    return engine


def ticket(eng, tid, subject="Which bulb fits?", tenant="a", product="lamp"):
    cid, _ = eng.start_case("ticket_routing", {"ticket_id": tid, "subject": subject, "product": product}, tenant=tenant, config=CFG)
    eng.run_until_idle()
    return cid


def team(eng, cid):
    return (eng.state(cid).outputs.get("route") or {}).get("team")


def teach(eng, cid, answer="product help"):
    eng.complete_human(cid, "person", {"team": answer, "why": "they know bulbs"}, actor="lead")
    eng.run_until_idle()


def test_a_persons_answer_is_used_on_the_next_similar_case(eng):
    c1 = ticket(eng, "1")
    assert eng.case(c1)["status"] == "waiting"
    teach(eng, c1)
    assert team(eng, c1) == "product help"
    c2 = ticket(eng, "2", "  which BULB fits? ")  # same facts, typed differently
    assert eng.case(c2)["status"] == "completed" and team(eng, c2) == "product help"
    look = eng.state(c2).outputs["recall"]
    assert look["found"] and look["from_case"] == c1 and look["why"] == "they know bulbs"
    fix = Learning(eng).corrections("a")[0]
    assert fix["actor"] == "lead" and fix["source"] == "human_task"
    assert eng.verify_chain(c1)[0]


def test_a_near_match_is_shown_to_the_person_but_never_used(eng):
    teach(eng, ticket(eng, "1", "Which bulb fits?"))
    c2 = ticket(eng, "2", "Which small bulb fits?")
    assert eng.case(c2)["status"] == "waiting"
    hints = eng.state(c2).outputs["recall"]["hints"]
    assert hints[0]["answer"] == {"team": "product help"}


def test_one_clients_fix_never_reaches_another(eng):
    c1 = ticket(eng, "1", tenant="a")
    teach(eng, c1)
    c2 = ticket(eng, "1", tenant="b")
    look = eng.state(c2).outputs["recall"]
    assert not look["found"] and look["hints"] == [] and eng.case(c2)["status"] == "waiting"
    L = Learning(eng)
    fix = L.corrections("a")[0]
    assert L.corrections("b") == []
    with pytest.raises(KeyError):
        L.retire("b", fix["correction_id"], "x", "y")
    with pytest.raises(KeyError):
        L.correct("b", c1, "ticket_team", {"team": "x"}, "x", "y")
    for bad in ("", None):
        with pytest.raises(ValueError):
            L.corrections(bad)
        with pytest.raises(ValueError):
            L.recall(bad, "ticket_team", {})
    teach(eng, c2, "sales")  # b answers differently; both keep their own
    assert team(eng, ticket(eng, "9", tenant="a")) == "product help"
    assert team(eng, ticket(eng, "9", tenant="b")) == "sales"


def test_wrong_answer_found_later_and_newest_fix_wins(eng):
    c1 = ticket(eng, "1", "Charged but lamp broken")
    assert team(eng, c1) == "payments"  # the rules were sure, and wrong
    L = Learning(eng)
    L.correct("a", c1, "ticket_team", {"team": "repairs"}, "lead", "broken lamp first")
    assert L.corrections("a")[0]["was"] == {"team": "payments"}
    eng.clock.advance(60)
    c2 = ticket(eng, "2", "Charged but lamp broken")
    assert team(eng, c2) == "repairs"
    L.correct("a", c2, "ticket_team", {"team": "returns"}, "lead", "rule changed")
    assert team(eng, ticket(eng, "3", "Charged but lamp broken")) == "returns"
    assert [c["status"] for c in L.corrections("a", status=None)] == ["replaced", "active"]
    L.retire("a", L.corrections("a")[0]["correction_id"], "lead", "no longer true")
    assert team(eng, ticket(eng, "4", "Charged but lamp broken")) == "payments"
    assert eng.verify_chain(c1)[0] and eng.verify_chain(c2)[0]


def judged_flow(judge="judge"):
    return {"flow": "judged", "case_key": "=trigger.id", "steps": {
        "look": {"type": "learn.recall", "params": {"skill": "s", "about": {"q": "=trigger.q"}, "for": "judge"}},
        "judge": {"type": judge, "params": {"q": "=trigger.q"}},
        "out": {"type": "core.set", "join": "any", "params": {"a": "=coalesce(look.answer.a, judge.a)"}}},
        "edges": [{"from": "look", "to": "judge", "when": "=not look.found"},
                  {"from": "look", "to": "out", "when": "=look.found"}, {"from": "judge", "to": "out"}]}


def add_judge(registry, name, answers):
    def fn(ctx, p):
        a = answers.get(p["q"])
        if a is None:
            raise DataError("not sure")
        return {"a": a}
    registry.add(FunctionStep(name, fn))


def test_a_result_typed_in_to_unstick_a_step_is_learned_once(eng):
    add_judge(eng.registry, "judge", {})
    eng.publish(judged_flow())
    c1, _ = eng.start_case("judged", {"id": "1", "q": "x"}, tenant="a")
    eng.run_until_idle()
    eng.resolve(c1, "judge", "output", "lead", {"a": "yes"}, note="because")
    c2, _ = eng.start_case("judged", {"id": "2", "q": "x"}, tenant="a")
    eng.run_until_idle()
    assert eng.state(c2).outputs["out"] == {"a": "yes"}
    L = Learning(eng)
    assert L.harvest("a") == [] and len(L.corrections("a")) == 1 and L.corrections("a")[0]["why"] == "because"


@pytest.mark.parametrize("answer", [{}, {"team": ""}, {"api_token": "abc"}, {"team": "x" * 30_000}, "billing"])
def test_bad_corrections_are_refused(eng, answer):
    c1 = ticket(eng, "1", "Order is late")
    with pytest.raises(ValueError):
        Learning(eng).correct("a", c1, "ticket_team", answer, "lead", "why")


@pytest.mark.parametrize("target", ["gate", "grant", "person", "remember"])
def test_a_fix_can_never_stand_in_for_an_approval_a_person_or_a_write(eng, target):
    doc = load("access_request")
    doc["steps"]["recall"]["params"]["for"] = target
    with pytest.raises(FlowInvalid):
        eng.publish(doc)


def test_a_saved_fix_still_needs_approval(eng):
    def ask(i):
        c, _ = eng.start_case("access_request", {"request_id": i, "person": "p", "role": "Analyst", "system": "db",
                                                 "requested_by": "head"}, tenant="a", config=CFG)
        eng.run_until_idle()
        return c
    c1 = ask("1")
    eng.complete_human(c1, "person", {"group": "read-only", "why": "reads"}, actor="it")
    eng.run_until_idle()
    c2 = ask("2")
    assert eng.state(c2).outputs["choice"]["group"] == "read-only"
    assert eng.case(c2)["status"] == "waiting" and eng.posts == []
    a = eng.approvals(c2, "pending")[0]
    eng.decide(a["approval_id"], "system_owner", "approve", sign(a["approval_id"], "approve"))
    eng.run_until_idle()
    assert [p[1]["group"] for p in eng.posts] == ["read-only"]


def test_dry_run_saves_nothing(eng):
    eng.dry_run(load("ticket_routing"), [{"ticket_id": "1", "subject": "odd", "product": "lamp"}], tenant="a", config=CFG)
    assert Learning(eng).corrections("a", status=None) == []


# ---------------------------------------------------------------- release tests

def test_release_is_stopped_when_a_past_fix_would_be_forgotten(eng):
    teach(eng, ticket(eng, "1"))
    posts = list(eng.posts)
    good = load("ticket_routing")
    good["description"] = "clearer"
    assert release(eng, good) == ("ticket_routing", 2)
    bad = copy.deepcopy(good)
    bad["steps"]["recall"]["params"]["about"] = {"id": "=trigger.ticket_id"}
    with pytest.raises(ReleaseBlocked) as e:
        release(eng, bad)
    assert "product help" in str(e.value) and eng.flow("ticket_routing").version == 2
    gone = copy.deepcopy(good)
    gone["steps"]["recall"]["params"]["skill"] = "renamed"
    with pytest.raises(ReleaseBlocked):
        release(eng, gone)
    assert eng.posts == posts  # testing touched nothing outside


def test_release_is_stopped_when_the_step_alone_gets_worse(eng):
    teach(eng, ticket(eng, "1"))
    worse = load("ticket_routing")
    worse["steps"]["classify"]["params"]["team"] = "=coalesce(null, 'payments')"  # now always sure
    rep = Learning(eng).check_release(worse)
    t = rep["tests"][0]
    assert (t["with_fixes"], t["alone_before"], t["alone"], rep["ok"]) == ("right", "unsure", "wrong", False)
    better = load("ticket_routing")
    better["steps"]["classify"]["params"]["team"] = "=if(contains(lower(trigger.subject), 'bulb'), 'product help', null)"
    rep = Learning(eng).check_release(better)
    assert rep["ok"] and rep["tests"][0]["alone"] == "right"


def test_release_check_covers_every_client_and_keeps_their_fixes_apart(eng):
    teach(eng, ticket(eng, "1", tenant="a"), "product help")
    teach(eng, ticket(eng, "1", tenant="b"), "sales")
    rep = Learning(eng).check_release(load("ticket_routing"))
    assert rep["ok"] and {t["tenant"]: t["expected"]["team"] for t in rep["tests"]} == {"a": "product help", "b": "sales"}


def test_a_clients_own_version_is_checked_against_its_own_fixes_only(eng):
    teach(eng, ticket(eng, "1", tenant="a"), "product help")
    teach(eng, ticket(eng, "1", tenant="b"), "sales")
    a = eng.for_tenant("a")
    forgets = load("ticket_routing")
    forgets["steps"]["recall"]["params"]["about"] = {"id": "=trigger.ticket_id"}
    with pytest.raises(ReleaseBlocked) as e:
        release(a, forgets)
    assert "product help" in str(e.value) and "sales" not in str(e.value)
    own = {**load("ticket_routing"), "description": "a's own"}
    release(a, own)
    assert eng.flow("ticket_routing").doc.get("description") != "a's own"
    # fixes on the client's own flow are saved, corrected and guarded too, also when asked from the plain engine
    cid = ticket(eng, "2", "Which plug fits?", tenant="a")
    teach(eng, cid, "sales")
    Learning(eng).correct("a", cid, "ticket_team", {"team": "payments"}, "lead", "changed")
    assert len(Learning(a).check_release(own)["tests"]) == 2
    # a new shared version does not reach client a any more, so only b's fixes count
    assert [t["tenant"] for t in Learning(eng).check_release(load("ticket_routing"))["tests"]] == ["b"]


def test_an_ai_step_can_open_its_key_during_release_tests(eng):
    seen = []

    def judge(ctx, p):
        seen.append(ctx.secret("ai_key", "https://ai.example"))
        return {"a": "yes"}

    eng.registry.add(FunctionStep("t.ai", judge))
    eng.secrets.put("a", "ai_key", "key-123456")
    eng.publish(judged_flow("t.ai"))
    cid, _ = eng.start_case("judged", {"id": "1", "q": "x"}, tenant="a")
    eng.run_until_idle()
    Learning(eng).correct("a", cid, "s", {"a": "yes"}, "lead", "checked")
    seen.clear()
    rep = Learning(eng).check_release({**judged_flow("t.ai"), "description": "new"})
    assert rep["ok"] and rep["tests"][0]["alone"] == "right" and seen and set(seen) == {"key-123456"}


def test_new_step_code_is_tested_and_reads_come_from_the_record(eng):
    from devil_flow import default_registry

    live = []

    def read(ctx, p):
        live.append(1)
        return {"q": "x"}

    def registry(answers):
        r = default_registry()
        r.add(FunctionStep("reader", read, side_effect="read"))
        add_judge(r, "judge", answers)
        return r

    doc = judged_flow()
    doc["steps"]["get"] = {"type": "reader", "params": {}}
    doc["steps"]["look"]["params"]["about"] = {"q": "=get.q"}
    doc["steps"]["judge"]["params"] = {"q": "=get.q"}
    doc["edges"].insert(0, {"from": "get", "to": "look"})
    eng.registry = registry({"x": "no"})
    eng.publish(doc)
    c, _ = eng.start_case("judged", {"id": "1"}, tenant="a")
    eng.run_until_idle()
    Learning(eng).correct("a", c, "s", {"a": "yes"}, "lead", "why")
    before = len(live)
    ok = Learning(eng).check_release(doc, registry({"x": "yes"}), trials=3)
    assert ok["ok"] and ok["tests"][0]["alone"] == "right" and ok["tests"][0]["alone_before"] == "wrong"
    assert len(live) == before


def test_grading_and_keys():
    assert grade({"team": "A b"}, {"team": "a  B", "extra": 1}) == "right"
    assert grade({"team": "a"}, {"team": None}) == "unsure" and grade({"team": "a"}, {"team": "b"}) == "wrong"
    assert about_key({"a": 1, "b": "X"}) == about_key({"b": " x", "a": 1.0}) != about_key({"a": True, "b": "x"})
