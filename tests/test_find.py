"""Where was it said? Only among what the person reads anyway."""
import pytest

from devil_flow import Users, find
from devil_flow.api import Api
from devil_flow.find import split, terms
from test_api import call, serve
from test_rooms import A, keys, place, say, team  # noqa: F401 - fixtures


def words(session, q, kind="message"):
    return [p.get("words") or p.get("title") for p in session.find(q)["found"] if p["kind"] == kind]


def test_the_best_place_comes_first(team, place, clock):  # noqa: F811
    for w in ("The van is at the workshop", "The door of the van squeaks", "The code of the back door is under the red pot", "Good morning", "The door is open"):
        say(team["ravi"], place["open"], w)
        clock.advance(1)
    found = team["hr"].find("What is the code of the back door?")["found"]
    assert found[0]["words"].startswith("The code of the back door") and found[0]["room"]["name"] == "Open" and found[0]["by"]["id"] == "ravi"
    assert team["hr"].rooms.messages(found[0]["room"]["id"], before=found[0]["n"] + 1)["messages"][-1]["words"] == found[0]["words"]
    assert len(found) == 1  # one word of three is too little
    assert words(team["hr"], "door") == ["The door is open", "The code of the back door is under the red pot", "The door of the van squeaks"]
    assert team["hr"].find("elephant") == {"found": [], "cut": False}


def test_nobody_finds_what_they_can_not_open(team, place, clock):  # noqa: F811
    say(team["ravi"], place["back"], "The secret colour is teal")
    gone = say(team["ravi"], place["open"], "The wrong colour is teal")["id"]
    team["ravi"].rooms.delete(gone)
    assert words(team["imran"], "colour teal") == ["The secret colour is teal"]
    for who in ("hr", "vik", "boss"):
        assert team[who].find("colour teal")["found"] == []
    clock.advance(10)
    team["boss"].servers.set_person(place["shop"], "hr", True)
    assert team["hr"].find("colour teal")["found"] == []  # written before they came in
    clock.advance(1)
    say(team["ravi"], place["back"], "The new colour is teal")
    assert words(team["hr"], "colour teal") == ["The new colour is teal"]
    with pytest.raises(Exception):
        team["dev"].find("colour")


def test_what_came_after_a_question_comes_along(team, place, clock):  # noqa: F811
    say(team["hr"], place["open"], "What is the wifi password?")
    for w in ("lotus-2027", "thanks", "see you"):
        clock.advance(1)
        say(team["ravi"], place["open"], w)
    p = team["raju"].find("wifi password")["found"][0]
    assert [x["words"] for x in p["next"]] == ["lotus-2027", "thanks"] and p["next"][0]["by"]["id"] == "ravi"


def test_other_scripts_word_forms_and_signs(team, place):  # noqa: F811
    for w in ("తలుపు కోడ్ ఎర్ర కుండ కింద ఉంది", "दुकान की चाबी मीना के पास है", "He painted 50% of the gate", "Suresh is painting the wall", "a_b"):
        say(team["ravi"], place["open"], w)
    assert split("चाबी, మీనా") == ["चाबी", "మీనా"]
    assert words(team["hr"], "తలుపు కోడ్") == ["తలుపు కోడ్ ఎర్ర కుండ కింద ఉంది"] and words(team["hr"], "चाबी") == ["दुकान की चाबी मीना के पास है"]
    assert set(words(team["hr"], "PAINTED")) == {"He painted 50% of the gate", "Suresh is painting the wall"}
    assert words(team["hr"], "50%") == ["He painted 50% of the gate"] and terms("what is the") == ["what", "is", "the"]
    for bad in ("", "  ", "?!", None, 5, "x" * 201):
        with pytest.raises(ValueError):
            team["hr"].find(bad)


def test_lessons_and_requests_as_this_person_sees_them(team, place, engine, store):  # noqa: F811
    lid = team["ravi"].lessons.add("How to pack a lamp", "practice", words="Use two boxes")["id"]
    assert words(team["ravi"], "pack lamp", "lesson") == ["Use two boxes"] and words(team["hr"], "pack lamp", "lesson") == []
    team["ravi"].lessons.give(lid, user_id="hr")
    assert words(team["hr"], "pack lamp", "lesson") == ["Use two boxes"]
    engine.publish({"flow": "buy", "steps": {"g": {"type": "human.task", "params": {"assignee": "raju", "title": "Fetch the blue ladder", "instructions": "from తలుపు"}}}})
    cid, _ = team["imran"].start_case("buy", {"what": "ladder"})
    engine.run_until_idle()
    for who in ("imran", "raju"):
        got = [p for p in team[who].find("blue ladder")["found"] if p["kind"] == "request"]
        assert [(p["case_id"], p["title"]) for p in got] == [(cid, "Fetch the blue ladder")], who
    assert team["hr"].find("blue ladder")["found"] == []
    store.run("INSERT INTO private_cases (tenant, case_id) VALUES (?, ?)", (A, cid))
    for who in team:  # exactly those whose own card of it says so
        if who != "dev":
            title = team[who].card(cid).get("title") if team[who].sight.level(cid) else None
            assert bool(team[who].find("blue ladder")["found"]) == (title == "Fetch the blue ladder"), who
    assert team["ravi"].find("blue ladder")["found"] == team["raju"].find("private")["found"] == []


def test_a_title_in_another_script_is_found_in_the_stored_json(team, engine):  # noqa: F811
    engine.publish({"flow": "buy", "steps": {"g": {"type": "human.task", "params": {"assignee": "raju", "title": "నిచ్చెన తెండి"}}}})
    team["imran"].start_case("buy", {})
    engine.run_until_idle()
    assert [p["title"] for p in team["raju"].find("నిచ్చెన")["found"]] == ["నిచ్చెన తెండి"]


def test_a_long_message_shows_the_part_and_too_many_are_cut(team, place, clock, monkeypatch):  # noqa: F811
    say(team["ravi"], place["open"], "blah " * 200 + "the kettle is broken " + "blah " * 100)
    got = words(team["hr"], "kettle")[0]
    assert "kettle is broken" in got and len(got) < 320 and got.startswith("…") and got.endswith("…")
    monkeypatch.setattr(find, "LOOKED", 10)
    for i in range(12):
        clock.advance(3)
        say(team["ravi"], place["open"], f"kettle {i}")
    out = team["hr"].find("kettle")
    assert out["cut"] is True and len(out["found"]) == 10 and out["found"][0]["words"] == "kettle 11"


def test_another_company_finds_nothing(engine, team, place):  # noqa: F811
    say(team["ravi"], place["open"], "The kettle is broken")
    users = Users(engine)
    other = users.login(users.add("other", "zed", "owner"))
    assert other.find("kettle")["found"] == []


def test_over_http(engine, team, place):  # noqa: F811
    say(team["ravi"], place["open"], "The kettle is broken")
    me = {"Authorization": "Bearer " + Users(engine).add(A, "hr", "member")}
    srv, base = serve(Api(engine, token="t0ken").handler())
    try:
        code, out = call(base, "POST", "/find", {"words": "kettle"}, me)
        assert code == 200 and out["found"][0]["words"] == "The kettle is broken" and "start" not in out["found"][0]
        assert call(base, "POST", "/find", {"words": ""}, me)[0] == 400 and call(base, "POST", "/find", {"words": "x"})[0] == 401
        assert call(base, "GET", "/find", None, me)[0] == 404
    finally:
        srv.shutdown()
