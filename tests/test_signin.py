"""Phones sign in with a code, new people are let in face to face, and whoever leaves is out at once."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from devil_flow import AccessDenied, Users, qr
from devil_flow.access import SignIn
from devil_flow.api import Api
from devil_flow.signin import CODE_LASTS, DEVICE_LASTS, JOIN_LASTS, MANY_JOINS, SHARED_LASTS
from devil_flow.store import CLIENT_TABLES
from test_api import call, serve
from test_away import DAY, ask, asked, publish, team, zero  # noqa: F401  team is a fixture

A, B = "kaveri", "lotus"


@pytest.fixture
def door(engine):
    return SignIn(engine)


@pytest.fixture
def base(engine):
    srv, url = serve(Api(engine, token="t0ken").handler())
    yield url
    srv.shutdown()


def phone(engine, code, name="a phone", shared=False):
    token = SignIn(engine).enter(code, name, shared)["token"]
    return token, Users(engine).login(token)


def everything(engine):
    return json.dumps({t: engine.store.all(f"SELECT * FROM {t}") for t in CLIENT_TABLES}, default=str)


# ---------------------------------------------------------------- signing in

def test_a_code_signs_in_one_device_once(engine, team, door):
    made = team["boss"].sign_in_code("raju")
    code = made["code"]
    assert door.look(code) == {"for": "sign_in", "company": A, "name": "raju"} == door.look(code.lower().replace("-", " "))
    token, raju = phone(engine, code, "  Raju's   phone ")
    assert (raju.user.user_id, raju.user.role) == ("raju", "member")
    for again in (door.look, door.enter):
        with pytest.raises(AccessDenied, match="ask for a new one"):
            again(code)
    stored = everything(engine)
    assert code not in stored and token not in stored
    (d,) = raju.devices()
    assert (d["name"], d["this"], d["shared"], d["let_in_by"]["id"]) == ("Raju's phone", True, False, "boss")


def test_a_code_dies_after_ten_minutes_or_when_there_is_a_newer_one(engine, team, door):
    first, second = (team["boss"].sign_in_code("raju")["code"] for _ in range(2))
    with pytest.raises(AccessDenied):
        door.enter(first)
    engine.clock.advance(CODE_LASTS)
    for bad in (second, None, "", 5, ["x"], {}, "x" * 5000, "AAAA-AAAA-AAAA"):
        with pytest.raises(AccessDenied):
            door.enter(bad)


def test_two_phones_with_one_code_at_the_same_moment(engine, team, door):
    code = team["boss"].sign_in_code("raju")["code"]

    def enter(_):
        try:
            return bool(door.enter(code))
        except AccessDenied:
            return False
    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(enter, range(4))) == 1


def test_every_device_has_its_own_session(engine, team):
    old = team["raju"]
    t1, one = phone(engine, old.sign_in_code()["code"], "phone")
    t2, two = phone(engine, one.sign_in_code()["code"], "laptop")
    login = Users(engine).login
    assert {d["name"] for d in two.devices()} == {"phone", "laptop"}
    ravis = phone(engine, team["ravi"].sign_in_code()["code"])[1].devices()[0]["id"]
    assert not two.sign_out(ravis) and team["ravi"].devices()
    (first,) = [d["id"] for d in two.devices() if not d["this"]]
    assert two.sign_out(first) and login(t1) is None and login(t2)
    assert two.sign_out() and login(t2) is None
    with pytest.raises(ValueError, match="access key"):
        old.sign_out()
    assert team["boss"].sign_in_code("raju") and team["boss"].sign_out_person("raju") == 0


def test_a_device_stays_signed_in_while_it_is_used_and_a_shared_one_for_a_shift(engine, team):
    t, _ = phone(engine, team["raju"].sign_in_code()["code"])
    s, shared = phone(engine, team["raju"].sign_in_code()["code"], shared=True)
    with pytest.raises(AccessDenied, match="shared"):
        shared.sign_in_code()
    login = Users(engine).login
    engine.clock.advance(SHARED_LASTS - 1)
    assert login(s)
    engine.clock.advance(1)
    assert login(s) is None and login(t)
    for _ in range(3):
        engine.clock.advance(DEVICE_LASTS - 1)
        assert login(t)
    engine.clock.advance(DEVICE_LASTS)
    assert login(t) is None


def test_who_may_make_a_code_for_whom(engine, team):
    dev = Users(engine).login(Users(engine).add(A, "dev", "engineer"))
    for who, to in (("ravi", "raju"), ("raju", "boss"), ("ravi", "boss"), ("vik", "raju"), ("boss", "dev")):
        with pytest.raises(AccessDenied):
            team[who].sign_in_code(to)
    with pytest.raises(ValueError):
        team["boss"].sign_in_code("nobody")
    assert dev.sign_in_code() and team["vik"].sign_in_code()


def test_a_lost_phone(engine, team):
    raju = team["raju"]
    t, _ = phone(engine, raju.sign_in_code()["code"])
    waiting = raju.sign_in_code()["code"]
    assert team["boss"].sign_out_person("raju") == 1
    assert Users(engine).login(t) is None
    with pytest.raises(AccessDenied):
        phone(engine, waiting)
    for who in ("ravi", "raju"):
        with pytest.raises(AccessDenied):
            team[who].sign_out_person("imran")
    assert phone(engine, team["boss"].sign_in_code("raju")["code"])[1].user.user_id == "raju"


# ---------------------------------------------------------------- joining

def test_joining_with_both_phones_in_the_same_place(engine, team, door):
    wall = team["boss"].join_code()["code"]
    assert door.look(wall) == {"for": "join", "company": A, "name": None}
    with pytest.raises(AccessDenied):
        door.enter(wall)  # the wall code never signs anyone in
    new = door.ask(wall, " Sunil  Kumar ", "I drive the van")
    assert Users(engine).login(new["token"]) is None and door.asked(new["token"]) == {"state": "waiting"}
    (j,) = team["ravi"].joining()
    assert (j["name"], j["job"]) == ("Sunil Kumar", "I drive the van") and "number" not in j
    for who in ("raju", "vik"):
        with pytest.raises(AccessDenied):
            team[who].joining()
        with pytest.raises(AccessDenied):
            team[who].let_in(j["id"], new["number"])
    assert team["ravi"].let_in(j["id"], f" {new['number']} ", title="Driver") == {"user_id": "sunil"}
    assert door.asked(new["token"]) == {"state": "in"}
    sunil = Users(engine).login(new["token"])
    assert sunil.me() == {"tenant": A, "user_id": "sunil", "role": "member", "name": "Sunil Kumar", "title": "Driver"}
    assert (team["boss"].people_log()[1]["what"], team["boss"].people_log()[1]["by"]["id"]) in (("joined", "ravi"), ("signed_in", "ravi"))
    with pytest.raises(ValueError, match="over"):
        team["ravi"].let_in(j["id"], new["number"])


def test_the_number_cannot_be_guessed(engine, team, door):
    wall = team["boss"].join_code()["code"]
    new = door.ask(wall, "Sunil")
    (j,) = team["ravi"].joining()
    wrong = [n for n in range(10, 100) if str(n) != new["number"]]

    def guess(n):
        try:
            return team["ravi"].let_in(j["id"], n)
        except ValueError as e:
            return str(e)
    with ThreadPoolExecutor(6) as pool:
        said = list(pool.map(guess, wrong[:6]))
    assert sum("that is not the number" in s for s in said) == 3 and sum("is over" in s for s in said) == 3
    assert "is over" in guess(new["number"]) and door.asked(new["token"]) == {"state": "over"}
    assert Users(engine).login(new["token"]) is None


def test_a_manager_can_only_let_in_staff(engine, team, door):
    """Otherwise one person could be the one who asks and, under a made-up name, the one who says yes."""
    wall = team["boss"].join_code()["code"]
    new = door.ask(wall, "Sunil")
    (j,) = team["ravi"].joining()
    for role in ("manager", "owner", "engineer", "king", None):
        with pytest.raises(AccessDenied):
            team["ravi"].let_in(j["id"], new["number"], role)
    for role in ("engineer", "king"):
        with pytest.raises(AccessDenied):
            team["boss"].let_in(j["id"], new["number"], role)
    team["boss"].let_in(j["id"], new["number"], "manager")
    assert Users(engine).login(new["token"]).user.role == "manager"


def test_a_photo_of_the_wall(engine, team, door):
    wall = team["boss"].join_code()["code"]
    asked_ = [door.ask(wall, f"Person {i}") for i in range(MANY_JOINS)]
    with pytest.raises(AccessDenied, match="too many"):
        door.ask(wall, "Sunil")
    fresh = team["boss"].join_code()["code"]
    assert team["boss"].joining() == [] and door.asked(asked_[0]["token"]) == {"state": "over"}
    with pytest.raises(AccessDenied):
        door.ask(wall, "Sunil")
    new = door.ask(fresh, "Sunil")
    engine.clock.advance(JOIN_LASTS)
    assert team["ravi"].joining() == [] and door.asked(new["token"]) == {"state": "over"}
    refused = door.ask(fresh, "Sunil")
    team["ravi"].refuse_join(team["ravi"].joining()[0]["id"])
    assert door.asked(refused["token"]) == {"state": "refused"} and Users(engine).login(refused["token"]) is None
    assert team["boss"].stop_joining() and not team["boss"].stop_joining()
    with pytest.raises(AccessDenied):
        door.ask(fresh, "Sunil")
    with pytest.raises(AccessDenied):
        team["ravi"].join_code()


def test_another_company_cannot_let_them_in(engine, team, door):
    theirs = Users(engine).login(Users(engine).add(B, "boss", "owner"))
    new = door.ask(team["boss"].join_code()["code"], "Sunil")
    (j,) = team["boss"].joining()
    assert theirs.joining() == []
    for act in (lambda: theirs.let_in(j["id"], new["number"]), lambda: theirs.refuse_join(j["id"])):
        with pytest.raises(ValueError):
            act()
    with pytest.raises(ValueError):
        theirs.sign_in_code("raju")


def test_ids_are_never_shared_or_used_again(engine, team, door):
    wall = team["boss"].join_code()["code"]
    team["boss"].remove_person("raju")
    got = []
    for name in ("Raju", "Raju Singh", "राजू", "Élodie", "42", "राजू"):
        new = door.ask(wall, name)
        got.append(team["boss"].let_in(team["boss"].joining()[0]["id"], new["number"])["user_id"])
    assert got == ["raju2", "raju3", "person", "elodie", "person2", "person3"]
    asks = [door.ask(wall, "Kiran") for _ in range(4)]
    ids = {j["id"]: None for j in team["boss"].joining()}
    numbers = {r["join_id"]: r["number"] for r in engine.store.all("SELECT join_id, number FROM joins")}
    with ThreadPoolExecutor(4) as pool:
        users = list(pool.map(lambda i: team["ravi"].let_in(i, numbers[i])["user_id"], ids))
    assert sorted(users) == ["kiran", "kiran2", "kiran3", "kiran4"]
    assert len({Users(engine).login(a["token"]).user.user_id for a in asks}) == 4


def test_names_can_be_in_any_script_but_not_pretend(engine, team, door):
    wall = team["boss"].join_code()["code"]
    for bad in (None, "", "  ", "...", 5, "x" * 61, "Boss\u202eevil", "a\u200bb", "a\x00b"):
        with pytest.raises(ValueError):
            door.ask(wall, bad)
    team["boss"].name_person("raju", "క్ష్మి \u200c", "కొనుగోలు")
    for who in ("raju", "ravi"):
        with pytest.raises(AccessDenied):
            team[who].name_person("raju", "The Boss")


# ---------------------------------------------------------------- roles and leaving

def test_a_new_role_keeps_the_phone_signed_in(engine, team):
    t, _ = phone(engine, team["raju"].sign_in_code()["code"])
    team["boss"].change_role("raju", "manager")
    assert Users(engine).login(t).user.role == "manager"
    for who, role in (("raju", "engineer"), ("boss", "viewer")):
        with pytest.raises(AccessDenied):
            team["boss"].change_role(who, role)
    with pytest.raises(ValueError):
        team["boss"].change_role("raju", "king")
    with pytest.raises(AccessDenied):
        team["ravi"].change_role("raju", "viewer")


def test_leaving_is_one_tap_and_their_work_goes_on(engine, team):
    zero(engine)
    engine.publish({"flow": "mend", "config": {"people": {}}, "steps": {"m": {"type": "human.task", "params": {"assignee": "ravi", "title": "Mend"}}}})
    t, _ = phone(engine, team["ravi"].sign_in_code()["code"])
    yes = ask(engine, team)
    task, _ = team["imran"].start_case("mend", {})
    engine.run_until_idle()
    for to, why in (("raju", "can't say yes"), ("ravi", "someone else"), ("nobody", "can't take")):
        with pytest.raises(ValueError, match=why):
            team["boss"].remove_person("ravi", to)
    assert Users(engine).login(t)
    assert team["boss"].remove_person("ravi", "asha")
    assert Users(engine).login(t) is None
    assert asked(engine, yes) == ["asha"] and engine.assignee(task, "m") == "asha"
    later = ask(engine, team)  # the flow still names ravi
    assert asked(engine, later) == ["asha"]
    assert "for ravi, who has left" in [m["body"]["text"] for m in engine.outbox() if m["recipient"] == "asha"][-1]
    again, _ = team["imran"].start_case("mend", {"n": 2})
    engine.run_until_idle()
    assert engine.assignee(again, "m") == "asha" and team["boss"].left_behind() == []
    assert asked(engine, ask(engine, team, who="asha")) != ["asha"]  # nobody answers their own request this way either
    # and when asha leaves as well, both names go to meena
    assert team["boss"].remove_person("asha", "meena")
    assert asked(engine, yes) == asked(engine, ask(engine, team, who="raju")) == ["meena"]
    assert team["boss"].left_behind() == [] and engine.verify_chain(yes)[0]


def test_what_nobody_took_over_is_shown_to_the_owner(engine, team):
    zero(engine)
    cid = ask(engine, team)
    assert team["boss"].remove_person("ravi") and not team["boss"].remove_person("ravi")
    (w,) = team["boss"].left_behind()
    assert (w["who"]["id"], w["case_id"], w["what"], w["title"]) == ("ravi", cid, "approval", "Buy a ladder?")
    with pytest.raises(AccessDenied):
        team["asha"].left_behind()
    with pytest.raises(ValueError, match="has not left"):
        team["boss"].take_over("asha", "meena")
    assert team["boss"].take_over("ravi", "meena") == {"moved": 1, "left": 0}
    assert team["boss"].left_behind() == [] and asked(engine, cid) == ["meena"]


def test_someone_we_removed_by_hand_can_still_be_taken_over(engine, team):
    zero(engine)
    cid = ask(engine, team)
    Users(engine).remove(A, "ravi")
    assert team["boss"].take_over("ravi", "asha") == {"moved": 1, "left": 0} and asked(engine, cid) == ["asha"]


def test_a_private_request_and_too_much_money_stay_for_the_owner(engine, team):
    engine.publish({"flow": "ask", "private": True, "config": {"people": {"ravi": {}}}, "steps": {
        "g": {"type": "approval.gate", "params": {"message": "Advance?", "policy": {"bands": [{"up_to": None, "approvers": ["ravi"]}]}}}}})
    private = ask(engine, team)
    publish(engine, amount=90000, policy={"bands": [{"up_to": None, "approvers": ["ravi"]}]})
    big = ask(engine, team, who="raju")
    team["boss"].remove_person("ravi", "asha")
    assert asked(engine, private) == asked(engine, big) == ["ravi"]
    assert {w["case_id"] for w in team["boss"].left_behind()} == {private, big}
    assert team["asha"].card(private)["sees"] == "none"


# ---------------------------------------------------------------- over the wire

def test_over_http(engine, team, base):
    def key(token):
        return {"Authorization": f"Bearer {token}"}
    zero(engine)
    boss = key(Users(engine).add(A, "boss", "owner"))
    code, made = call(base, "POST", "/sign-in/codes", {"user_id": "ravi", "page": base + "/home"}, boss)
    assert code == 201 and made["link"] == f"{base}/home#{made['code']}" and made["qr"] == qr.rows(made["link"])
    for page in ("http://evil.example/home", "https://a.in/?x=1", "javascript:alert(1)", 5, "https://" + "a" * 90):
        assert call(base, "POST", "/sign-in/codes", {"page": page}, boss)[0] == 400
    code, made = call(base, "POST", "/sign-in/codes", {"user_id": "ravi"}, boss)
    assert call(base, "POST", "/codes/look", {"code": made["code"]}) == (200, {"for": "sign_in", "company": A, "name": "ravi"})
    ravi = key(call(base, "POST", "/sign-in", {"code": made["code"], "device": "Ravi's phone"})[1]["token"])
    assert call(base, "POST", "/sign-in", {"code": made["code"]})[0] == 403
    assert call(base, "GET", "/sign-in")[0] == 401
    wall = call(base, "POST", "/join-code", {}, boss)[1]
    assert wall["qr"] is None and wall["expires_at"] is None
    new = call(base, "POST", "/join", {"code": wall["code"], "name": "सुनील", "job": "I drive"})[1]
    (j,) = call(base, "GET", "/joining", headers=ravi)[1]["joining"]
    assert call(base, "POST", f"/joining/{j['id']}/let-in", {"number": "1"}, ravi)[0] == 400
    assert call(base, "POST", f"/joining/{j['id']}/let-in", {"number": new["number"], "title": "Driver"}, ravi) == (200, {"user_id": "person"})
    assert call(base, "POST", "/join/check", {"token": new["token"]}) == (200, {"state": "in"})
    sunil = key(new["token"])
    assert call(base, "POST", "/people/ravi/name", {"name": "Ravi Teja", "title": "Purchases"}, boss)[0] == 200
    cid = ask(engine, {"x": Users(engine).login(new["token"])}, who="x")
    (w,) = call(base, "GET", f"/cases/{cid}/card", headers=sunil)[1]["with"]
    assert (w["id"], w["name"], w["title"]) == ("ravi", "Ravi Teja", "Purchases")
    names = {p["id"]: p["name"] for p in call(base, "GET", "/colleagues", headers=sunil)[1]["colleagues"]}
    assert names["person"] == "सुनील" and "vik" not in names
    assert call(base, "POST", "/people", {"name": "Lata", "role": "member"}, boss) == (201, {"user_id": "lata"})
    for path in ("/people/log", "/people/left-behind", "/devices"):
        assert call(base, "GET", path, headers=boss)[0] == 200
        assert call(base, "GET", path, headers=sunil)[0] == (200 if path == "/devices" else 403)
    assert call(base, "POST", "/people/ravi/remove", {"to": "asha"}, boss) == (200, {"removed": True})
    assert call(base, "GET", "/me", headers=ravi)[0] == 401
    (w,) = call(base, "GET", f"/cases/{cid}/card", headers=sunil)[1]["with"]
    assert (w["id"], w["for"], w["for_name"], w["away_until"]) == ("asha", "ravi", "Ravi Teja", None)
    assert call(base, "POST", "/sign-out", {}, sunil) == (200, {"signed_out": True})
    assert call(base, "GET", "/me", headers=sunil)[0] == 401
    for path in ("/codes/look", "/sign-in", "/join", "/join/check"):
        for body in ([], {}, {"code": {}, "token": []}, "x"):
            assert call(base, "POST", path, body)[0] in (400, 403)


def test_a_qr_code_has_its_fixed_parts_and_a_limit():
    """That phones can read them was checked with OpenCV's reader, for lengths from 1 to 106 bytes."""
    for text, size in (("A", 21), ("https://devil-flow.onrender.com/home#ABCD-EFGH-JKLM", 33), ("x" * qr.MOST, 41)):
        rows = qr.rows(text)
        assert len(rows) == size == len(rows[0]) and rows[0][:8] == rows[6][:8] == "11111110" and rows[0][-7:] == "1111111"
        assert rows[6][8:13] == "10101" and len(qr.in_terminal(text).split("\n")) == (size + 9) // 2
    with pytest.raises(ValueError):
        qr.rows("x" * (qr.MOST + 1))
