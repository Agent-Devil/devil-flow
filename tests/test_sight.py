"""Who sees which case: what involves you, what the owner opened to you, and nothing else."""
import json

import pytest

from devil_flow import AccessDenied, FlowInvalid, SQLiteStore, Users, screen
from devil_flow.api import Api
from test_api import call, serve

A = "kaveri"
SECRET = "mother's operation"


def flow(name, private=False):
    """Someone asks, ravi decides, and hr writes it down."""
    return {"flow": name, "private": private, "case_key": "=trigger.id",
            "config": {"people": {"ravi": {"address": "ravi"}, "hr": {"address": "hr"}}}, "steps": {
        "gate": {"type": "approval.gate", "params": {
            "message": "Leave for {{ trigger.who }}?", "facts": {"reason": "=trigger.reason"}, "maker": "=case.started_by",
            "policy": {"bands": [{"up_to": None, "approvers": ["ravi"]}]}}},
        "note": {"type": "human.task", "params": {"assignee": "hr", "title": "Write it in the leave book"}}},
        "edges": [{"from": "gate", "to": "note", "when": "=gate.approved"}]}


@pytest.fixture
def team(engine):
    for name, private in (("leave", False), ("advance", True)):
        engine.publish(flow(name, private))
    users = Users(engine)
    people = {"imran": "member", "ravi": "manager", "hr": "member", "raju": "member", "meena": "manager", "vik": "viewer",
              "boss": "owner", "dev": "engineer"}
    return users, {who: users.login(users.add(A, who, role)) for who, role in people.items()}


def ids(people) -> list[str]:
    assert all(set(p) == {"id", "name", "title", "away_until", "for", "for_name"} for p in people)
    return [p["id"] for p in people]


def ask(engine, s, name, id_="1"):
    cid, _ = s.start_case(name, {"id": id_, "who": "Imran", "reason": SECRET})
    engine.run_until_idle()
    return cid


def yes(engine, s, cid):
    (a,) = [a for a in s.approvals(cid, "pending") if a["mine"]]
    s.decide(a["approval_id"], "approve", "get well soon")
    engine.run_until_idle()


def everything(s, cid) -> str:
    """All a person can get hold of about a case, as text."""
    out = [s.cases(), s.approvals(), s.card(cid), {k: v for k, v in screen.data(s).items() if k != "forms"}]
    for get in (s.case, s.journal, s.audit):
        try:
            out.append(get(cid))
        except (KeyError, AccessDenied) as e:
            out.append(str(e))
    return json.dumps(out, default=str)


LEVELS = {  # person: (ordinary flow, private flow)
    "imran": ("own", "own"), "ravi": ("own", "own"), "hr": ("own", "own"), "boss": ("full", "full"),
    "dev": ("full", "none"), "raju": ("none", "none"), "meena": ("none", "none"), "vik": ("none", "none")}


@pytest.mark.parametrize("name", ["leave", "advance"])
def test_each_person_sees_what_the_table_says(team, engine, name):
    users, s = team
    cid = ask(engine, s["imran"], name)
    yes(engine, s["ravi"], cid)
    for who, levels in LEVELS.items():
        want = levels[name == "advance"]
        card = s[who].card(cid)
        assert card["sees"] == want, who
        if want == "none":
            assert card == {"case_id": cid, "sees": "none", "state": "waiting"}
            assert s[who].cases() == [] and s[who].approvals() == []
            text = everything(s[who], cid)
            assert SECRET not in text and "Imran" not in text and "imran" not in text, who
            with pytest.raises(KeyError, match="no case"):
                s[who].case(cid)
        else:
            assert [c["case_id"] for c in s[who].cases()] == [cid]
        if want == "full":
            assert SECRET in json.dumps(s[who].journal(cid)) and cid in s[who].audit(cid)
        elif want == "own":
            for get in (s[who].journal, s[who].audit):
                with pytest.raises(AccessDenied):
                    get(cid)


def test_the_asker_follows_a_request_from_waiting_to_answered(team, engine):
    _, s = team
    cid = ask(engine, s["imran"], "leave")
    c = s["imran"].card(cid)
    assert (c["state"], ids(c["with"]), c["answer"], c["title"], c["asked_by"]["id"]) == ("waiting", ["ravi"], None, "Leave for Imran?", "imran")
    assert c["since"] == engine.clock.now()
    engine.clock.advance(7200)
    assert c["facts"]["reason"] == SECRET  # their own words
    yes(engine, s["ravi"], cid)
    c = s["imran"].card(cid)
    assert c["since"] == engine.clock.now()  # with hr now, no longer with ravi
    assert (c["state"], ids(c["with"]), c["answer"]["by"]["id"], c["answer"]["yes"], c["answer"]["note"]) == ("waiting", ["hr"], "ravi", True, "get well soon")
    s["hr"].finish_task(cid, "note", {"done": True})
    engine.run_until_idle()
    (c,) = screen.data(s["imran"])["asked"]
    assert c["state"] == "approved"
    other = ask(engine, s["imran"], "leave", "2")
    (a,) = s["ravi"].approvals(other)
    s["ravi"].decide(a["approval_id"], "reject", "stock count that day")
    engine.run_until_idle()
    c = s["imran"].card(other)
    assert (c["state"], c["answer"]["yes"], c["answer"]["note"]) == ("refused", False, "stock count that day")


def test_whoever_does_a_step_of_a_private_case_sees_the_step_and_not_the_request(team, engine):
    _, s = team
    cid = ask(engine, s["imran"], "advance")
    assert s["hr"].card(cid)["sees"] == "none"  # not their turn yet
    yes(engine, s["ravi"], cid)
    card = s["hr"].card(cid)
    assert (card["title"], card["asked_by"], card["answer"], "facts" in card) == ("Write it in the leave book", None, None, False)
    (task,) = screen.data(s["hr"])["stuck"]
    assert task["mine"] and task["title"] == "Write it in the leave book" and task["facts"] == {}
    text = everything(s["hr"], cid)
    assert SECRET not in text and "Imran" not in text and "imran" not in text and "get well" not in text
    s["hr"].finish_task(cid, "note", {"done": True})
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"
    assert "Imran" not in everything(s["hr"], cid)


def test_someone_who_did_a_step_does_not_see_what_was_decided_later(engine):
    engine.publish({"flow": "price", "case_key": "=trigger.id", "config": {"people": {"ravi": {"address": "r"}}}, "steps": {
        "count": {"type": "human.task", "params": {"assignee": "raju", "title": "Count the stock"}},
        "gate": {"type": "approval.gate", "params": {"message": "Give 15% off?", "maker": "=case.started_by",
                                                     "policy": {"bands": [{"up_to": None, "approvers": ["ravi"]}]}}}},
        "edges": [{"from": "count", "to": "gate"}]})
    users = Users(engine)
    s = {w: users.login(users.add(A, w, r)) for w, r in (("divya", "member"), ("raju", "member"), ("ravi", "manager"))}
    cid, _ = s["divya"].start_case("price", {"id": "1", "customer": "Nizam"})
    engine.run_until_idle()
    engine.clock.advance(60)
    s["raju"].finish_task(cid, "count", {"jars": 40})
    engine.run_until_idle()
    engine.clock.advance(60)
    assert s["raju"].approvals() == []
    yes(engine, s["ravi"], cid)
    card = s["raju"].card(cid)
    assert (card["sees"], card["title"], card["answer"]) == ("own", "Count the stock", None)
    assert "15%" not in everything(s["raju"], cid) and "get well" not in everything(s["raju"], cid)
    assert s["divya"].card(cid)["answer"]["yes"]


def test_a_form_says_who_decides_unless_it_depends(engine):
    from devil_flow.flow import parse_flow
    from devil_flow.intake import who_decides

    def gate(*bands, **more):
        return {"type": "approval.gate", "params": {"message": "?", "policy": {"bands": list(bands)}, **more}}
    all_, small = {"up_to": None, "approvers": ["ravi", "asha"]}, {"up_to": 100, "approvers": ["asha"]}
    for steps, want in (({"g": gate(all_, maker="x")}, ["ravi"]), ({"g": gate(all_)}, ["ravi", "asha"]),
                        ({"g": gate(small, all_)}, None), ({"g": gate(all_), "h": gate(all_)}, None), ({}, None),
                        ({"g": gate({"up_to": None, "approvers": ["=config.boss"]})}, None),
                        ({"g": gate({"up_to": None, "approvers": ["asha"]}, maker="x")}, None)):
        got = who_decides(parse_flow({"flow": "f", "steps": steps}), "asha")
        assert (ids(got) if got else got) == want, steps


def test_a_form_can_say_who_decides_when_only_the_asker_and_the_settings_matter():
    from devil_flow.flow import parse_flow
    from devil_flow.intake import who_decides

    def decides(approver, asker="asha"):
        doc = {"flow": "f", "steps": {"g": {"type": "approval.gate", "params": {
            "message": "?", "maker": "=trigger.by", "policy": {"bands": [{"up_to": None, "approvers": [approver]}]}}}}}
        got = who_decides(parse_flow(doc), asker, {"lead": "ravi", "owner": "boss"}, "by")
        return ids(got) if got else got
    lead = "=if(trigger.by == config.lead, config.owner, config.lead)"
    assert decides(lead) == ["ravi"] and decides(lead, "ravi") == ["boss"]
    for depends in ("=trigger.team_lead", "=if(trigger.city == 'Pune', config.owner, config.lead)", "=get(trigger, 'x', config.lead)",
                    "=earlier.answer", "=config.nobody"):
        assert decides(depends) is None, depends


def test_an_opened_flow_shows_all_its_cases_until_it_is_closed(team, engine):
    users, s = team
    cid = ask(engine, s["imran"], "leave")
    s["boss"].open_flow("leave", "meena")
    s["boss"].open_flow("leave", "meena")  # twice does no harm
    assert s["meena"].card(cid)["sees"] == "full" and SECRET in json.dumps(s["meena"].journal(cid))
    assert [(o["flow_id"], o["user_id"], o["opened_by"]) for o in s["boss"].openings()] == [("leave", "meena", "boss")]
    s["meena"].cancel(cid, "asked twice")
    assert s["boss"].close_flow("leave", "meena") and s["meena"].cases() == []
    s["boss"].open_flow("leave", "meena")
    users.remove(A, "meena")
    assert users.openings(A) == []


def test_a_private_flow_cannot_be_opened_and_only_the_owner_opens(team, engine):
    _, s = team
    with pytest.raises(AccessDenied, match="private"):
        s["boss"].open_flow("advance", "meena")
    for who in ("meena", "imran", "dev", "vik"):
        with pytest.raises(AccessDenied):
            s[who].open_flow("leave", who)
    with pytest.raises(ValueError):
        s["boss"].open_flow("leave", "nobody")
    with pytest.raises(FlowInvalid, match="private"):
        engine.publish({**flow("odd"), "private": "yes"})


def test_cases_stay_private_when_the_flow_stops_being_private(team, engine):
    _, s = team
    cid = ask(engine, s["imran"], "advance")
    engine.publish(flow("advance", private=False))
    s["boss"].open_flow("advance", "meena")
    assert s["meena"].cases() == [] and s["dev"].cases() == []
    assert s["meena"].card(cid)["sees"] == "none"


def test_managers_and_engineers_fix_only_what_they_see_in_full(team, engine):
    _, s = team
    leave, advance = ask(engine, s["imran"], "leave"), ask(engine, s["imran"], "advance")
    with pytest.raises(AccessDenied, match="owner"):
        s["ravi"].cancel(leave, "x")  # he decides it, which is not the same as running it
    for who, cid in (("meena", leave), ("dev", advance), ("ravi", "case_0")):
        with pytest.raises(KeyError, match="no case"):
            s[who].cancel(cid, "x")
        with pytest.raises(KeyError, match="no case"):
            s[who].resolve(cid, "gate", "retry", note="x")
    s["dev"].cancel(leave, "x")
    s["boss"].cancel(advance, "x")
    assert s["imran"].card(advance)["state"] == "cancelled"


def test_sending_in_the_same_request_does_not_let_you_read_it(team, engine):
    _, s = team
    cid = ask(engine, s["imran"], "leave")
    assert s["raju"].start_case("leave", {"id": "1", "who": "x", "reason": "x"}) == (cid, False)
    assert s["raju"].card(cid)["sees"] == "none"


def test_an_old_task_stays_on_the_list_however_much_comes_after(team, engine, monkeypatch):
    _, s = team
    monkeypatch.setattr(screen, "MAX_CASES", 5)
    first = ask(engine, s["imran"], "leave", "first")
    yes(engine, s["ravi"], first)
    for i in range(12):
        engine.clock.advance(60)
        yes(engine, s["ravi"], ask(engine, s["imran"], "leave", str(i)))
    d = screen.data(s["hr"])
    assert d["stuck"][0]["case_id"] == first and len(d["stuck"]) == 5
    assert d["more"]["stuck"] == 8
    assert screen.data(s["imran"])["asked"][0]["case_id"] == first
    monkeypatch.setattr(screen, "RECENT", 3)
    assert screen.data(s["imran"])["more"]["asked"] == 10


def test_corrections_are_shown_only_from_cases_seen_in_full(team, engine):
    users, s = team
    cid = ask(engine, s["imran"], "leave")
    engine.store.run("INSERT INTO corrections (correction_id, tenant, skill, about_key, about, answer, why, actor, source, case_id, step_id, "
                     "flow_id, version, event_n, status, created_at) VALUES ('cor_1', ?, 's', 'k', '{}', '{}', ?, 'x', 'x', ?, 'gate', 'leave', "
                     "1, 1, 'active', 0)", (A, SECRET, cid))
    srv, base = serve(Api(engine, token="t0ken").handler())
    try:
        def get(who, role, method="GET", path="/corrections", body=None):
            return call(base, method, path, body, {"Authorization": "Bearer " + users.add(A, who, role)})
        assert get("meena", "manager") == (200, {"corrections": []})
        assert get("meena", "manager", "POST", "/corrections/cor_1/retire", {"reason": "x"})[0] == 400
        assert len(get("boss", "owner")[1]["corrections"]) == 1
        assert get("boss", "owner", "GET", f"/cases/{cid}/card")[1]["sees"] == "full"
        assert get("raju", "member", "GET", f"/cases/{cid}/card")[1] == {"case_id": cid, "sees": "none", "state": "waiting"}
        assert get("boss", "owner", "POST", "/flows/open", {"flow": "leave", "user_id": "meena"})[0] == 200
        assert get("boss", "owner", "GET", "/flows/open")[1]["open"][0]["user_id"] == "meena"
        assert len(get("meena", "manager")[1]["corrections"]) == 1
        assert get("boss", "owner", "POST", "/flows/close", {"flow": "leave", "user_id": "meena"})[1] == {"closed": True}
    finally:
        srv.shutdown()


def test_another_client_gets_nothing_not_even_the_state(team, engine):
    users, s = team
    cid = ask(engine, s["imran"], "leave")
    other = users.login(users.add("lotus", "imran", "owner"))
    with pytest.raises(KeyError):
        other.card(cid)
    assert other.cases() == [] and screen.data(other)["asked"] == []


def test_people_of_cases_from_before_are_filled_in_once(tmp_path, registry, clock):
    from devil_flow import Engine
    path = str(tmp_path / "old.db")
    engine = Engine(SQLiteStore(path), registry, clock)
    engine.publish(flow("leave"))
    users = Users(engine)
    imran, ravi = (users.login(users.add(A, w, r)) for w, r in (("imran", "member"), ("ravi", "manager")))
    cid = ask(engine, imran, "leave")
    yes(engine, ravi, cid)
    before = engine.store.all("SELECT user_id, part, step_id FROM case_people ORDER BY user_id, part")
    for t in ("case_people", "private_cases", "flow_openings"):
        engine.store.run(f"DROP TABLE {t}")
    again = SQLiteStore(path)
    after = again.all("SELECT user_id, part, step_id FROM case_people ORDER BY user_id, part")
    assert [r for r in before if r["part"] != "asked"] == after and {r["user_id"] for r in after} == {"imran", "ravi", "hr"}


def test_the_case_key_is_only_for_who_sees_the_whole_case(team, engine):
    _, s = team
    engine.publish({**flow("advance", True), "case_key": "=trigger.reason"})
    cid = ask(engine, s["imran"], "advance")
    yes(engine, s["ravi"], cid)
    assert [c["case_key"] for c in s["hr"].cases()] == [None] and SECRET not in everything(s["hr"], cid)
    assert [c["case_key"] for c in s["boss"].cases()] == [SECRET]


def test_a_removed_persons_id_is_not_given_to_someone_else(team, engine):
    users, s = team
    cid = ask(engine, s["imran"], "advance")
    assert users.add(A, "imran", "manager")  # a new key or role for the same person is fine
    assert users.remove(A, "imran") and not users.remove(A, "imran")
    with pytest.raises(ValueError, match="another id"):
        users.add(A, "imran", "member")
    assert users.login(users.add(A, "imran2", "member")).card(cid)["sees"] == "none"
    assert users.add("lotus", "imran", "member")  # another client's list is its own
    assert not users.remove(A, "never_here") and users.add(A, "never_here", "member")


@pytest.mark.parametrize("private,sees", [(True, "none"), (False, "own")])
def test_a_typed_name_opens_nothing_private(team, engine, private, sees):
    _, s = team
    doc = flow("typed", private)
    doc["steps"]["gate"]["params"]["maker"] = "=trigger.for"
    engine.publish(doc)
    cid, _ = s["imran"].start_case("typed", {"id": "1", "who": "x", "reason": SECRET, "for": "raju"})
    engine.run_until_idle()
    assert s["raju"].card(cid)["sees"] == sees and s["imran"].card(cid)["sees"] == "own"


def test_checking_a_new_version_says_nothing_about_private_cases(team, engine, monkeypatch):
    from devil_flow import insights
    from devil_flow.learning import Learning, ReleaseBlocked
    _, s = team
    seen, hidden = ask(engine, s["imran"], "leave"), ask(engine, s["imran"], "advance")

    def report(self, doc, *a, **k):
        tests = [{"correction_id": "cor_" + c[-4:], "case_id": c, "expected": {"why": SECRET}, "ok": False, "reason": f"{SECRET} {c}"} for c in (seen, hidden)]
        return {"flow": "x", "tests": tests, "passed": 0, "ok": False}
    monkeypatch.setattr(Learning, "check_release", report)
    answer = insights.person_route(s["dev"], "POST", "/flows/check", {}, {})[1]
    assert [t["case_id"] for t in answer["tests"]] == [seen, None] and "expected" not in answer["tests"][1]
    with pytest.raises(ReleaseBlocked) as e:
        s["dev"].publish({})
    for text in (json.dumps(answer), str(e.value) + json.dumps(e.value.report)):
        assert seen in text and hidden not in text and hidden[-4:] not in text.replace(seen, "")
