"""One phone that several people use: names, PINs, and how little it opens (counter.py)."""
import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest

from devil_flow import AccessDenied, Users, home_screen, screen
from devil_flow import counter as counter_file
from devil_flow.api import Api, person_route
from devil_flow.counter import LONGEST_TURN, REST, RESTS_AFTER, STOPS_AFTER, TURN, Counter, Turn
from devil_flow.demo_login import DemoLogin
from devil_flow.signin import CODE_LASTS, DEVICE_LASTS
from test_api import call, serve
from test_away import ask, publish, team  # noqa: F401  team is a fixture
from test_demo_login import KEY, bearer
from test_signin import A, everything, phone

PIN = "480913"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """The real hash is slow on purpose."""
    monkeypatch.setattr(counter_file, "_slow", lambda s, salt: f"{salt}:{s}")


@pytest.fixture
def here(engine):
    return Counter(engine)


@pytest.fixture
def till(engine, team, here):
    """The token of a phone at the till, with raju, imran, ravi and the boss on it, each with the same PIN."""
    made = post(team["ravi"], "/places", {"name": " The  till ", "people": ["raju", "imran", "ravi", "boss", "vik"]})
    for who in ("raju", "imran", "ravi", "boss"):
        post(team[who], "/pin", {"pin": PIN})
    return here.open(made["code"], "old phone")["token"]


def post(s, path, body=None):
    return person_route(s, "POST", path, {}, body or {})[1]


def get(s, path):
    return person_route(s, "GET", path, {}, {})[1]


def turn(here, till, who, pin=PIN) -> Turn:
    return here.turn(here.enter(till, who, pin)["token"])


def test_a_turn_from_name_to_done(engine, team, here, till):
    seen = here.look(till)
    assert seen["place"] == "The till" and {p["id"]: p["pin"] for p in seen["people"]} == {
        "raju": "set", "imran": "set", "ravi": "set", "boss": "set", "vik": "missing"}
    token = here.enter(till, "raju", PIN)["token"]
    raju = here.turn(token)
    assert get(raju, "/me")["place"] == "The till" and raju.user.user_id == "raju"
    assert PIN not in everything(engine) and token not in everything(engine) and till not in everything(engine)
    assert post(raju, "/sign-out") == {"signed_out": True} and here.turn(token) is None
    assert here.look(till)  # the phone stays


def test_the_turn_ends_when_nobody_touches_it_or_the_next_one_begins(engine, clock, here, till):
    token = here.enter(till, "raju", PIN)["token"]
    for _ in range(5):
        clock.advance(TURN - 1)
        assert here.turn(token)
    clock.advance(TURN)
    assert here.turn(token) is None
    first, second = here.enter(till, "raju", PIN)["token"], here.enter(till, "imran", PIN)["token"]
    assert here.turn(first) is None and here.turn(second).user.user_id == "imran"
    for _ in range(LONGEST_TURN // 100):
        clock.advance(100)
        here.turn(second)
    assert here.turn(second) is None


def test_nobody_is_more_than_staff_here(engine, team, here, till):
    cid = ask(engine, team, 5000)
    ravi, boss = turn(here, till, "ravi"), turn(here, till, "boss")
    assert (ravi.user.role, boss.user.role) == ("member", "member")
    (a,) = engine.approvals(cid, "pending")
    boss = turn(here, till, "boss")
    for path in (f"/approvals/{a['approval_id']}/decide", "/people", "/places", "/pin", "/people/raju/pin-code", "/sign-in/codes", "/join-code", "/cases",
                 "/flows", "/secrets", "/rooms/room_1/messages", "/away", "/hand-over", "/look", f"/cases/{cid}/cancel", f"/cases/{cid}/steps/g/resolve"):
        with pytest.raises(AccessDenied, match="your own phone"):
            person_route(boss, "POST", path, {}, {"decision": "approve", "pin": "918273"})
    for path in ("/rooms", "/people", "/people/log", "/days", "/stories", "/learning", "/devices", "/locks", "/cases", "/day-sheet", f"/cases/{cid}/journal", "/me/", "/me/x"):
        with pytest.raises(AccessDenied, match="your own phone"):
            get(boss, path)
    with pytest.raises(AccessDenied):  # and not only because the page is closed
        ravi.decide(a["approval_id"], "approve")
    assert boss.card(cid)["sees"] == "none"  # the owner sees everything elsewhere, here only their own part
    assert get(boss, "/app/data")["mine"] == [] and engine.approvals(cid, "pending")


def test_own_work_can_be_done_here(engine, team, here, till):
    engine.publish({"flow": "count", "steps": {"t": {"type": "human.task", "params": {"title": "Count the shelf", "assignee": "raju"}}}})
    cid, _ = team["imran"].start_case("count", {})
    engine.run_until_idle()
    raju = turn(here, till, "raju")
    (mine,) = [s for s in get(raju, "/app/data")["stuck"] if s["mine"]]
    assert mine["case_id"] == cid and get(raju, f"/cases/{cid}/card")["sees"] == "own"
    post(raju, f"/cases/{cid}/steps/t/finish", {"output": {}})
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed" and engine.verify_chain(cid)[0]
    assert "This was done at a shared phone: The till" in team["boss"].audit(cid)
    with pytest.raises(Exception, match="not waiting|no longer|already|is done|not"):
        post(raju, f"/cases/{cid}/steps/t/finish", {"output": {}})
    assert [e["actor"] for e in engine.journal(cid) if e["kind"] == "at_place"] == ["raju"]  # nothing done, nothing noted


def test_a_day_a_no_and_handing_on(engine, team, here, till):
    engine.publish({"flow": "count", "steps": {"t": {"type": "human.task", "params": {"title": "Count the shelf", "assignee": "raju"}}}})
    cid, _ = team["imran"].start_case("count", {})
    engine.run_until_idle()
    raju = turn(here, till, "raju")
    post(raju, f"/cases/{cid}/steps/t/new-date", {"day": "2026-01-03", "reason": "busy"})
    post(raju, f"/cases/{cid}/steps/t/cannot", {"reason": "no ladder"})
    post(raju, f"/cases/{cid}/steps/t/hand-on", {"to": "imran"})
    assert engine.assignee(cid, "t") == "imran" and len([e for e in engine.journal(cid) if e["kind"] == "at_place"]) == 3


def test_questions_photos_and_forms_say_where_too(engine, team, here, till):
    cid = ask(engine, team, 0)
    imran = turn(here, till, "imran")
    asked = post(imran, f"/cases/{cid}/questions", {"to": get(imran, f"/cases/{cid}/people")["people"][0]["id"], "words": "When?"})["id"]
    post(imran, f"/questions/{asked}/withdraw")
    post(imran, f"/cases/{cid}/originals", {"words": "a ladder"})
    assert len([e for e in engine.journal(cid) if e["kind"] == "at_place"]) == 3 and engine.verify_chain(cid)[0]


def test_what_customers_can_read_on_the_phone(engine, team, here, till):
    for who, name in (("raju", "Raju Rao"), ("imran", "Imran Khan"), ("ravi", "raju Sen")):
        team["boss"].name_person(who, name, "Cashier")
    people = here.look(till)["people"]
    assert [p["name"] for p in people] == ["boss", "Imran", "Raju R.", "raju S.", "vik"]
    assert all(set(p) == {"id", "name", "pin", "rests_until"} for p in people)


def test_a_wrong_pin_says_how_many_tries_are_left(engine, team, here, till):
    said = []
    for _ in range(RESTS_AFTER):
        with pytest.raises(AccessDenied) as e:
            here.enter(till, "raju", "918273")
        said.append(str(e.value))
    assert said[0].endswith("4 more tries") and said[3].endswith("1 more try") and said[4] == "that is not the PIN"
    assert get(team["raju"], "/me")["user_id"] == "raju"  # their own phone goes on


def test_what_waits_for_a_yes_is_not_shown_here(engine, team, here, till):
    cid = ask(engine, team, 60000)
    assert screen.data(team["boss"])["mine"]
    boss = turn(here, till, "boss")
    assert "60000" not in str(get(boss, "/app/data")) and "ladder" not in str(get(boss, "/app/data"))
    assert get(boss, f"/cases/{cid}/card") == {"case_id": cid, "sees": "none", "state": "waiting"}
    assert get(turn(here, till, "imran"), f"/cases/{cid}/card")["sees"] == "own"


def test_a_private_request_is_not_shown_here(engine, team, here, till):
    publish(engine, private=True)
    cid = ask(engine, team, 0, "imran")
    ask(engine, team, 0, "imran")
    (a, *_) = engine.approvals(cid, "pending")
    team["asha"].decide(a["approval_id"], "reject", "no money")
    engine.run_until_idle()
    assert team["imran"].news() and team["imran"].card(cid)["sees"] == "own"
    imran = turn(here, till, "imran")
    data = get(imran, "/app/data")
    assert get(imran, "/news") == {"news": []} and data["asked"] == [] and data["done"] == [] and "ladder" not in str(data)
    assert get(imran, f"/cases/{cid}/card") == {"case_id": cid, "sees": "none", "state": "refused"}


def test_wrong_pins(engine, clock, team, here, till):
    def no(pin, why):
        with pytest.raises(AccessDenied, match=why):
            here.enter(till, "raju", pin)
    for bad in ("480914", None, 480913, "", "4" * 5000)[:RESTS_AFTER]:
        no(bad, "not the PIN")
    no(PIN, "quarter of an hour")
    assert {p["id"]: p["pin"] for p in here.look(till)["people"]}["raju"] == "resting"
    assert turn(here, till, "imran")  # only that name rests
    clock.advance(REST)
    for _ in range(STOPS_AFTER - RESTS_AFTER):
        no("111222", "not the PIN")
    clock.advance(REST)
    no(PIN, "ask the owner")
    post(team["raju"], "/pin", {"pin": "918274"})
    assert turn(here, till, "raju", "918274")
    no(PIN, "not the PIN")
    turn(here, till, "raju", "918274")
    assert engine.store.one("SELECT wrong FROM pins WHERE user_id = 'raju'")["wrong"] == 0


def test_many_guesses_at_the_same_moment(engine, here, till):
    def guess(n):
        try:
            here._check(A, "raju", f"77{n:04}")
        except AccessDenied as e:
            return str(e)
    with ThreadPoolExecutor(8) as pool:
        said = list(pool.map(guess, range(24)))
    assert sum("not the PIN" in (s or "") for s in said) == RESTS_AFTER


@pytest.mark.parametrize("pin", ["111111", "121212", "123456", "654321", "890123", "123123", "12345", "1234567", "12a456", "१२३४५७", 480913, None])
def test_pins_that_are_refused(team, pin):
    with pytest.raises(ValueError, match="six digits|too easy"):
        post(team["raju"], "/pin", {"pin": pin})


def test_a_pin_set_at_the_counter_with_the_owners_code(engine, clock, team, here, till):
    for who in ("ravi", "raju"):  # a manager could ask in vik's name and then say yes
        with pytest.raises(AccessDenied):
            post(team[who], "/people/vik/pin-code")
    code = post(team["boss"], "/people/vik/pin-code")["code"]
    with pytest.raises(ValueError, match="too easy"):
        here.choose_pin(till, "vik", code, "123456")  # the code is still good
    with pytest.raises(AccessDenied):
        here.choose_pin(till, "raju", code, "918274")  # and only for vik
    vik = here.turn(here.choose_pin(till, "vik", code, "918274")["token"])
    assert vik.user.role == "viewer"  # someone who may only look doesn't get more here
    for late in (code, None, 5, ""):
        with pytest.raises(AccessDenied):
            here.choose_pin(till, "vik", late, "918274")
    code = post(team["boss"], "/people/vik/pin-code")["code"]
    clock.advance(CODE_LASTS)
    with pytest.raises(AccessDenied):
        here.choose_pin(till, "vik", code, "918274")
    log = [(x["what"], x["by"]["id"], x["who"]["id"]) for x in team["boss"].people_log() if x["who"]]
    assert ("pin_code", "boss", "vik") in log and ("pin_set", "vik", "vik") in log


def test_taking_the_phone_or_the_person_away(engine, clock, team, here, till):
    (place,) = get(team["ravi"], "/places")["places"]
    assert place["signed_in"] and place["device"] == "old phone" and [p["id"] for p in place["people"]] == ["boss", "imran", "raju", "ravi", "vik"]
    token = here.enter(till, "raju", PIN)["token"]
    post(team["ravi"], f"/places/{place['id']}/people", {"people": ["imran"]})
    assert here.turn(token) is None
    with pytest.raises(AccessDenied, match="not on this phone"):
        here.enter(till, "raju", PIN)
    token = here.enter(till, "imran", PIN)["token"]
    team["boss"].sign_out_person("imran")
    assert here.turn(token) is None and here.look(till)["people"][0]["pin"] == "missing"
    token = here.turn(here.choose_pin(till, "imran", post(team["boss"], "/people/imran/pin-code")["code"], PIN)["token"]) and here.enter(till, "imran", PIN)["token"]
    team["boss"].remove_person("imran")
    assert here.turn(token) is None and here.look(till)["people"] == []
    new = here.open(post(team["ravi"], f"/places/{place['id']}/code")["code"])["token"]
    with pytest.raises(AccessDenied):
        here.look(till)  # one phone per place
    post(team["ravi"], f"/places/{place['id']}/remove")
    with pytest.raises(AccessDenied):
        here.look(new)
    assert get(team["ravi"], "/places") == {"places": []}


def test_a_phone_nobody_uses_is_signed_out(clock, here, till):
    clock.advance(DEVICE_LASTS - 1)
    here.look(till)
    clock.advance(DEVICE_LASTS - 1)
    here.look(till)
    clock.advance(DEVICE_LASTS)
    with pytest.raises(AccessDenied):
        here.look(till)


def test_companies_stay_apart(engine, team, here, till):
    users = Users(engine)
    other = users.login(users.add("lotus", "raju", "owner"))
    (place,) = get(team["ravi"], "/places")["places"]
    for what in ("code", "remove", "people"):
        with pytest.raises(ValueError, match="no such place"):
            post(other, f"/places/{place['id']}/{what}", {"people": ["raju"]})
    assert get(other, "/places") == {"places": []}
    post(other, "/pin", {"pin": "918274"})
    with pytest.raises(AccessDenied):
        here.enter(till, "raju", "918274")
    with pytest.raises(ValueError):
        post(other, "/places", {"name": "x", "people": ["imran"]})


def test_who_may_not(engine, team, here, till):
    users = Users(engine)
    eng = users.login(users.add(A, "dev", "engineer"))
    with pytest.raises(AccessDenied):
        post(eng, "/pin", {"pin": PIN})
    with pytest.raises(ValueError):
        post(team["boss"], "/places", {"name": "x", "people": ["dev"]})
    for who in ("raju", "vik"):
        with pytest.raises(AccessDenied):
            post(team[who], "/places", {"name": "x", "people": []})
    _, shared = phone(engine, team["boss"].sign_in_code("raju")["code"], shared=True)
    with pytest.raises(AccessDenied):
        post(shared, "/pin", {"pin": "918274"})
    users.change_role(A, "ravi", "engineer")
    assert "ravi" not in {p["id"] for p in here.look(till)["people"]}


def test_a_pin_still_works_after_the_servers_key_changed(engine, here, till, monkeypatch):
    from devil_flow import security
    before = security._signing_keys()
    monkeypatch.setattr(security, "_signing_keys", lambda: [b"new", *before])
    assert turn(here, till, "raju")
    monkeypatch.setattr(security, "_signing_keys", lambda: [b"new"])
    with pytest.raises(AccessDenied):
        turn(here, till, "raju")


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_says_whose_turn_it_is(here, till):
    """From what /me really answers during a turn, with a name on file and without one."""
    me = turn(here, till, "raju").me()
    web = {name: (home_screen.WEB / f"{name}.js").read_text(encoding="utf-8") for name in ("home", "counter")}
    parts = [re.search(rf"^const {name} = .*$", web[file], re.M)[0] for file, name in (("home", "words"), ("home", "who"), ("counter", "turnName"))]
    code = "\n".join(parts) + f"\nlet org = {{me: {json.dumps(me | {'name': None})}}};\nconst seen = [turnName()]; org.me.name = 'Raju K'; seen.push(turnName()); org = null; seen.push(turnName()); console.log(JSON.stringify(seen));"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert json.loads(out.stdout or "null") == ["Raju", "Raju K", ""], out.stderr
    assert "inTurn() ? turnName()" in web["home"]


def test_over_http_also_in_the_made_up_company(engine, team, monkeypatch):
    monkeypatch.undo()  # with the real hash
    demo = DemoLogin(KEY)
    srv, base = serve(Api(engine, token="t0ken", demo=demo).handler())
    try:
        real = Users(engine).add(A, "boss", "owner")
        for owner, who in ((real, "raju"), (f"{KEY}-kavya", "lakshmi")):
            made = call(base, "POST", "/places", {"name": "Counter", "people": [who], "page": "https://x.example/home"}, bearer(owner))[1]
            assert made["link"].endswith("#place=" + made["code"]) and made["qr"]
            place = call(base, "POST", "/place/open", {"code": made["code"]})[1]["token"]
            assert call(base, "POST", "/place/look", {"token": place})[1]["people"][0]["pin"] == "missing"
            code = call(base, "POST", f"/people/{who}/pin-code", {}, bearer(owner))[1]["code"]
            assert call(base, "POST", "/place/pin", {"token": place, "user_id": who, "code": code, "pin": PIN})[0] == 200
            status, begun = call(base, "POST", "/place/enter", {"token": place, "user_id": who, "pin": PIN})
            assert status == 200 and call(base, "GET", "/me", headers=bearer(begun["token"]))[1]["user_id"] == who
            assert call(base, "GET", "/app/data", headers=bearer(begun["token"]))[0] == 200
            assert call(base, "GET", "/rooms", headers=bearer(begun["token"]))[0] == 403
            assert call(base, "POST", "/personal/start", {"name": "x", "adult": True}, bearer(begun["token"]))[0] == 401
            assert call(base, "GET", "/me", headers=bearer(place))[0] == 401  # the phone alone is nobody
            assert call(base, "POST", "/place/enter", {"token": place, "user_id": who, "pin": "000001"})[0] == 403
            assert call(base, "POST", "/sign-out", {}, bearer(begun["token"]))[1] == {"signed_out": True}
        assert call(base, "POST", "/place/look", {})[0] == 403 and call(base, "POST", "/place/look", ["x"])[0] == 400
        assert call(base, "POST", "/place/what", {})[0] == 401
        assert call(base, "POST", "/place/enter", {"token": place, "user_id": ["x"], "pin": PIN})[0] == 403
    finally:
        srv.shutdown()
        demo.close()


def test_points_and_a_photo_at_the_shared_phone(engine, team, here, till):
    from test_points import PNG
    engine.publish({"flow": "round", "steps": {"walk": {"type": "human.task", "params": {
        "assignee": "raju", "title": "Walk round", "points": ["The back door is shut"], "photo": True}}}})
    cid, _ = team["imran"].start_case("round", {})
    engine.run_until_idle()
    raju = turn(here, till, "raju")
    assert get(raju, "/app/data")["stuck"][0]["proof"]["photo"] is True
    with pytest.raises(ValueError, match="tick"):
        post(raju, f"/cases/{cid}/steps/walk/finish")
    post(raju, f"/cases/{cid}/steps/walk/tick", {"n": 1, "done": True})
    post(raju, f"/cases/{cid}/originals", {"content": PNG})
    post(raju, f"/cases/{cid}/steps/walk/finish")
    at_place = [e["step_id"] for e in engine.for_tenant(A).journal(cid) if e["kind"] == "at_place"]
    assert at_place == ["walk", None, "walk"] and engine.for_tenant(A).case(cid)["status"] == "completed"
