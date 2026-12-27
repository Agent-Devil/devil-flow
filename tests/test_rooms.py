"""Rooms are read only through a role, a deleted message is gone, and a phone never misses a change."""
import base64
import json
import threading

import pytest

from devil_flow import AccessDenied, Users
from devil_flow.access import Session, User
from devil_flow.api import Api
from devil_flow.days import DAYS, gives_away
from devil_flow.rooms import FAST, PAGE
from devil_flow.store import CLIENT_TABLES
from test_api import call, serve
from test_questions import start

A = "kaveri"
PDF = base64.b64encode(b"%PDF-1.4 made up").decode()


@pytest.fixture
def keys(engine):
    users = Users(engine)
    return {who: users.add(A, who, role) for who, role in {"imran": "member", "ravi": "manager", "hr": "member", "raju": "member", "boss": "owner",
                                                           "vik": "viewer", "dev": "engineer"}.items()}


@pytest.fixture
def team(engine, keys):
    return {who: Users(engine).login(key) for who, key in keys.items()}


@pytest.fixture
def place(team, clock):
    """A server with a role Shop (ravi, imran), a room for everyone, one where everyone reads and Shop writes, and one for Shop."""
    s = team["boss"].servers
    made = s.add_server("Kaveri")
    shop = s.add_role(made["id"], "Shop")["id"]
    for who in ("ravi", "imran"):
        s.set_person(shop, who, True)
    every, write = {"id": made["everyone"], "may_write": True}, {"id": shop, "may_write": True}
    out = {"server": made["id"], "everyone": made["everyone"], "shop": shop}
    for name, roles in (("open", [every]), ("news", [{**every, "may_write": False}, write]), ("back", [write])):
        clock.advance(1)
        out[name] = s.add_room(made["id"], name.title(), roles)["id"]
    clock.advance(1)
    return out


_n = iter(range(10**6))


def say(session, room, words="hello", **kw):
    return session.rooms.send(room, words, f"send-{next(_n):06}", **kw)


def reads(session, room, **kw):
    return [m["words"] for m in session.rooms.messages(room, **kw)["messages"]]


def names(session):
    return [r["name"] for s in session.rooms.list() for r in s["rooms"]]


def test_a_room_is_read_and_written_only_through_a_role(team, place):
    assert {w: names(team[w]) for w in ("imran", "hr", "vik", "boss")} == {
        "imran": ["Open", "News", "Back"], "hr": ["Open", "News"], "vik": ["Open", "News"], "boss": ["Open", "News"]}
    mid = say(team["ravi"], place["back"], "only us")["id"]
    for who in ("hr", "vik", "boss"):  # the owner too
        rooms = team[who].rooms
        for attempt in (lambda: rooms.messages(place["back"]), lambda: rooms.people(place["back"]), lambda: rooms.read(place["back"], 1),
                        lambda: say(team[who], place["back"]), lambda: rooms.edit(mid, "x"), lambda: rooms.delete(mid), lambda: rooms.messages("room_00")):
            with pytest.raises(KeyError, match="no such"):
                attempt()
    for who, room in (("hr", "news"), ("vik", "open"), ("vik", "news")):
        with pytest.raises(AccessDenied):
            say(team[who], place[room])
    say(team["imran"], place["news"], "from the shop")
    assert reads(team["hr"], place["news"]) == ["from the shop"]
    assert [(p["person"]["id"], p["may_write"]) for p in team["hr"].rooms.people(place["news"])] == [
        ("boss", False), ("hr", False), ("imran", True), ("raju", False), ("ravi", True), ("vik", False)]


def test_our_engineer_reads_nothing_and_only_the_owner_sets_up(team, place):
    for what in ("rooms", "lessons", "days", "servers"):
        with pytest.raises(AccessDenied):
            getattr(team["dev"], what)
    for who in ("ravi", "imran", "vik"):
        with pytest.raises(AccessDenied):
            team[who].servers
    with pytest.raises(ValueError):
        team["boss"].servers.set_person(place["shop"], "dev", True)


def test_no_role_in_a_room_gives_any_other_right(engine, team, place):
    cid = start(engine, team)
    before = {a: team["raju"].can(a) for a in ("approve", "fix", "people")}
    team["boss"].servers.set_person(place["shop"], "raju", True)
    assert {a: team["raju"].can(a) for a in before} == before and team["raju"].card(cid)["sees"] == "none"


def test_whoever_comes_later_reads_from_then_on(engine, team, place, clock):
    old = say(team["ravi"], place["back"], "before")["id"]
    say(team["ravi"], place["open"], "for all")
    clock.advance(1)
    team["boss"].servers.set_person(place["shop"], "boss", True)
    assert reads(team["boss"], place["back"]) == [] and team["boss"].rooms.list()[0]["rooms"][2]["last"] is None
    assert "boss" in [p["person"]["id"] for p in team["imran"].rooms.people(place["back"])]  # and everybody there can see it
    with pytest.raises(KeyError):
        team["boss"].rooms.delete(old)
    team["ravi"].rooms.edit(old, "before, changed")
    assert team["boss"].rooms.messages(place["back"], after=0)["messages"] == []
    say(team["ravi"], place["back"], "after")
    assert reads(team["boss"], place["back"]) == ["after"] and reads(team["ravi"], place["back"]) == ["before, changed", "after"]
    # the same when a room is opened to everybody later
    clock.advance(1)
    s = team["boss"].servers
    s.set_roles(place["back"], [{"id": place["shop"], "may_write": True}, {"id": place["everyone"], "may_write": False}])
    assert reads(team["hr"], place["back"]) == [] and reads(team["ravi"], place["back"]) == ["before, changed", "after"]
    # new staff read the room for everyone from its start
    new = Users(engine).login(Users(engine).add(A, "nila", "member"))
    assert reads(new, place["open"]) == ["for all"]


def test_a_deleted_message_is_gone_from_the_database(engine, team, place):
    cid = start(engine, team)
    mid = say(team["ravi"], place["open"], "my secret number", case_id=cid)["id"]
    with pytest.raises(AccessDenied):
        team["imran"].rooms.delete(mid)
    for who in ("imran", "boss"):
        with pytest.raises(AccessDenied):
            team[who].rooms.edit(mid, "not what ravi said")
    team["ravi"].rooms.edit(mid, "my secret number, again")
    held = team["hr"].rooms.messages(place["open"])["last"]
    team["boss"].rooms.delete(mid)
    (m,) = team["hr"].rooms.messages(place["open"], after=held)["messages"]
    assert (m["id"], m["words"], m["deleted"], m["about"], m["by"]["id"]) == (mid, None, True, None, "ravi")
    assert team["hr"].rooms.list()[0]["rooms"][0]["last"] is None and team["hr"].rooms.list()[0]["rooms"][0]["unread"] == 0
    everything = json.dumps({t: engine.store.all(f"SELECT * FROM {t}") for t in CLIENT_TABLES}, default=str)
    assert "my secret number" not in everything
    with pytest.raises(ValueError, match="deleted"):
        team["ravi"].rooms.edit(mid, "back again")


def test_a_message_shows_of_a_request_only_what_the_reader_may_see(engine, team, place):
    for private in (False, True):
        cid = start(engine, team, private)
        say(team["imran"], place["open"], "about this", case_id=cid)
        seen = {who: team[who].rooms.messages(place["open"])["messages"][-1]["about"] for who in ("imran", "ravi", "raju")}
        assert seen["imran"]["title"] == seen["ravi"]["title"] == "Buy chairs?"
        assert seen["raju"] == {"case_id": cid, "sees": "none", "state": "waiting"}
        with pytest.raises(KeyError):
            say(team["raju"], place["open"], "about this", case_id=cid)
    assert not [m for m in engine.outbox() if "about this" in json.dumps(m, default=str)] and "about this" not in json.dumps(engine.journal(cid), default=str)


def test_what_is_new_and_what_is_unread(team, place):
    first = [say(team["ravi"], place["open"], str(i))["id"] for i in range(3)]
    got = team["hr"].rooms.messages(place["open"])
    assert (got["last"], got["read"], got["more"], got["may_write"]) == (3, 0, False, True)
    assert team["hr"].rooms.list()[0]["rooms"][0]["unread"] == 3 and team["ravi"].rooms.list()[0]["rooms"][0]["unread"] == 0
    team["hr"].rooms.read(place["open"], 3)
    team["hr"].rooms.read(place["open"], 1)  # an older tab doesn't bring them back
    team["ravi"].rooms.edit(first[0], "zero")
    assert team["hr"].rooms.list()[0]["rooms"][0]["unread"] == 0
    new = team["hr"].rooms.messages(place["open"], after=got["last"])
    assert [(m["n"], m["words"], m["edited"]) for m in new["messages"]] == [(1, "zero", True)] and new["last"] == 4
    assert team["hr"].rooms.messages(place["open"], after=4)["messages"] == []
    team["hr"].rooms.read(place["open"], 999)  # not further than there is
    say(team["ravi"], place["open"], "next")
    assert team["hr"].rooms.list()[0]["rooms"][0]["unread"] == 1


def test_long_rooms_come_in_pages_without_a_gap(team, place, clock):
    for i in range(2 * PAGE + 5):
        say(team["ravi"], place["open"], str(i))
        clock.advance(5)
    page = team["hr"].rooms.messages(place["open"])
    got = page["messages"]
    while page["more"]:
        page = team["hr"].rooms.messages(place["open"], before=got[0]["n"])
        got = page["messages"] + got
    assert [m["words"] for m in got] == [str(i) for i in range(2 * PAGE + 5)]
    held, new = 0, []
    while True:
        page = team["hr"].rooms.messages(place["open"], after=held)
        held, new = page["last"], new + page["messages"]
        if not page["more"]:
            break
    assert new == got


def test_sent_twice_arrives_once_and_nobody_floods(team, place, clock):
    a = team["ravi"].rooms.send(place["open"], "hi", "same-send-id")
    assert team["ravi"].rooms.send(place["open"], "hi", "same-send-id") == a and reads(team["hr"], place["open"]) == ["hi"]
    team["imran"].rooms.send(place["open"], "mine", "same-send-id")  # someone else's number is another one
    assert reads(team["hr"], place["open"]) == ["hi", "mine"]
    for _ in range(FAST - 1):
        say(team["ravi"], place["open"])
    with pytest.raises(ValueError, match="wait"):
        say(team["ravi"], place["back"])
    clock.advance(61)
    say(team["ravi"], place["back"])


def test_every_script_and_emoji_can_be_sent(team, place):
    for words in ("नमस्ते", "క్\u200cష", "👨\u200d👩\u200d👧", "👍", "?", "a\nb"):
        say(team["ravi"], place["open"], words)
    assert len(reads(team["hr"], place["open"])) == 6


@pytest.mark.parametrize("words", ["\u200b", "\u200d \ufe0f", "\u3164", "a\u202efdp.exe", None, "", "  \n", 5, "x" * 2001, "a\x00b", "\ud800", ["x"]])
def test_bad_words_are_refused(team, place, words):
    with pytest.raises(ValueError):
        say(team["ravi"], place["open"], words)


def test_many_write_at_once_and_no_number_is_missing(engine, team, place):
    def write(who):
        for i in range(8):
            say(team[who], place["open"], f"{who} {i}")
    threads = [threading.Thread(target=write, args=(w,)) for w in ("ravi", "imran", "hr", "raju")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [m["n"] for m in team["boss"].rooms.messages(place["open"])["messages"]] == list(range(1, 33))


def test_removing(engine, team, place):
    say(team["ravi"], place["back"], "in the back")
    say(team["ravi"], place["open"], "in the open")
    s = team["boss"].servers
    with pytest.raises(ValueError):
        s.remove("role", place["everyone"])
    s.set_person(place["shop"], "imran", False)
    assert "Back" not in names(team["imran"])
    s.remove("room", place["back"])
    assert "in the back" not in json.dumps(engine.store.all("SELECT * FROM chat_messages")) and names(team["ravi"]) == ["Open", "News"]
    team["boss"].remove_person("ravi")
    assert engine.store.all("SELECT * FROM chat_role_people") == []
    assert [m["by"]["id"] for m in team["hr"].rooms.messages(place["open"])["messages"]] == ["ravi"]
    s.remove("server", place["server"])
    assert all(engine.store.all(f"SELECT * FROM {t}") == [] for t in CLIENT_TABLES if t.startswith("chat_"))


def test_another_company_sees_none_of_it(engine, team, place):
    mid = say(team["ravi"], place["open"], "ours")["id"]
    lid = team["ravi"].lessons.add("Ours", "practice", words="do it")["id"]
    other = Users(engine).login(Users(engine).add("lotus", "ravi", "owner"))
    assert other.rooms.list() == [] and other.servers.show() == [] and other.lessons.list()["items"] == [] and other.days.show()["teams"] == []
    for attempt in (lambda: other.rooms.messages(place["open"]), lambda: other.rooms.delete(mid), lambda: other.lessons.done(lid, True), lambda: other.lessons.remove(lid),
                    lambda: other.servers.remove("room", place["open"]), lambda: other.servers.set_person(place["shop"], "ravi", True),
                    lambda: other.servers.rename("server", place["server"], "Theirs"), lambda: other.servers.add_role(place["server"], "Theirs")):
        with pytest.raises(KeyError):
            attempt()
    mine = other.servers.add_server("Lotus")
    with pytest.raises(KeyError):
        other.servers.add_room(mine["id"], "Theirs", [{"id": place["everyone"], "may_write": True}])


# ------------------------------------------------------------------ learning

def test_lessons_are_seen_by_those_they_were_given_to(team, place):
    lid = team["ravi"].lessons.add("Packing glass", "video", link="https://videos.example.com/1")["id"]
    assert [bool(team[w].lessons.list()["items"]) for w in ("ravi", "boss", "imran", "hr")] == [True, True, False, False]
    assert [(t["name"], t["server"]) for t in team["ravi"].lessons.list()["teams"]] == [("Everyone", "Kaveri"), ("Shop", "Kaveri")]
    assert team["imran"].lessons.list()["teams"] == []
    team["ravi"].lessons.give(lid, role=place["shop"])
    team["boss"].lessons.give(lid, user_id="hr")
    assert [team[w].lessons.list()["items"][0]["given_to_me"] for w in ("imran", "hr", "ravi", "boss")] == [True, True, True, False]
    for attempt in (lambda: team["raju"].lessons.done(lid, True), lambda: team["raju"].lessons.file(lid)):
        with pytest.raises(KeyError):
            attempt()
    with pytest.raises(ValueError):
        team["boss"].lessons.done(lid, True)
    team["imran"].lessons.done(lid, True)
    assert team["imran"].lessons.list()["items"][0]["done_at"] and not team["hr"].lessons.list()["items"][0]["done_at"]
    assert [(p["person"]["id"], bool(p["done_at"])) for p in team["ravi"].lessons.people(lid)["people"]] == [("hr", False), ("imran", True), ("ravi", False)]
    for attempt in (lambda: team["imran"].lessons.people(lid), lambda: team["imran"].lessons.remove(lid), lambda: team["imran"].lessons.give(lid, user_id="raju"),
                    lambda: team["imran"].lessons.add("Mine", "practice", words="x")):
        with pytest.raises(AccessDenied):
            attempt()
    team["imran"].lessons.done(lid, False)
    team["ravi"].lessons.give(lid, role=place["shop"], given=False)
    assert team["imran"].lessons.list()["items"] == []
    team["boss"].lessons.remove(lid)
    assert team["hr"].lessons.list()["items"] == []


@pytest.mark.parametrize("kind, more", [
    ("video", {}), ("video", {"words": "x"}), ("video", {"link": "http://a.example"}), ("video", {"link": "javascript:alert(1)"}),
    ("video", {"link": "https://a.example/ x"}), ("video", {"link": "https://bank.example@bad.example"}), ("video", {"link": "https://a.example", "words": "x"}),
    ("video", {"file": {"name": "a.pdf", "content": PDF}}), ("practice", {"link": "https://a.example"}), ("song", {"link": "https://a.example"}),
    ("pdf", {"file": {"name": "a.pdf", "content": base64.b64encode(b"<html>").decode()}}), ("pdf", {"file": "x"}), ("video", {"link": "https://[bad"})])
def test_bad_lessons_are_refused(team, kind, more):
    with pytest.raises(ValueError):
        team["ravi"].lessons.add("A title", kind, **more)


# ------------------------------------------------------------------ days

def _task(engine, team, who, due=None, done=False):
    engine.publish({"flow": "job", "steps": {"t": {"type": "human.task", "params": {"assignee": who, "title": "Do it", **({"due": due} if due else {})}}}})
    cid, _ = team["boss"].start_case("job", {"id": next(_n)})
    engine.run_until_idle()
    if done:
        team[who].finish_task(cid, "t", {})
    return cid


def test_due_and_done_are_counted_on_their_day(engine, team, place, clock):
    from devil_flow.days import _day
    today, tomorrow, later = _day(clock.now()), _day(clock.now() + 86400), _day(clock.now() + 2 * 86400)
    _task(engine, team, "imran", today, done=True)
    _task(engine, team, "imran")  # no time given: nothing was due
    moved = _task(engine, team, "imran", today)
    team["imran"].new_date(moved, "t", later, "the van")
    handed = _task(engine, team, "imran", tomorrow)
    team["imran"].hand_on(handed, "t", "hr")
    gone = _task(engine, team, "imran", today)
    team["boss"].cancel(gone, "not needed")
    cid = start(engine, team)
    (a,) = team["ravi"].approvals(cid)
    team["ravi"].decide(a["approval_id"], "approve")
    clock.advance(2 * 86400)

    def of(who):
        d = team[who].days.show()
        assert len(d["days"]) == DAYS and d["days"][-3:] == [today, tomorrow, later]
        return d["me"]["due"][-3:], d["me"]["done"][-3:]
    assert of("imran") == ([1, 0, 1], [1, 0, 0]) and of("hr") == ([0, 1, 0], [0, 0, 0]) and of("ravi") == ([0, 0, 0], [1, 0, 0])
    everyone, shop = team["boss"].days.show()["teams"]
    assert (everyone["name"], everyone["people"], everyone["due"][-3:], everyone["done"][-3:]) == ("Everyone", 6, [1, 1, 1], [2, 0, 0])
    assert (shop["people"], shop["due"], shop["done"]) == (2, None, None)


def test_a_team_never_gives_away_one_persons_numbers(team, place):
    s = team["boss"].servers
    for who in ("hr", "raju"):  # now four of six: Everyone minus Shop would be two people
        s.set_person(place["shop"], who, True)
    assert [t["due"] is None for t in team["boss"].days.show()["teams"]] == [False, True]
    assert [t["name"] for t in team["vik"].days.show()["teams"]] == ["Everyone"]


def test_what_adding_and_subtracting_teams_would_tell():
    a, b, everyone = set("abcd"), set("efgh"), set("abcdefghi")
    assert not gives_away([everyone, a], "a") and gives_away([everyone, a, b], "a")  # all minus both is i
    assert not gives_away([everyone, a, b], "i")  # my own numbers I know anyway
    assert gives_away([set("abcdefgh"), set("cdefgh")], "x") and not gives_away([set("abcdefgh"), set("defgh")], "x")
    assert gives_away([set("abcd"), set("cdef"), set("abefg")], "x") is False
    # half of (ab.. + bc.. + ca.. - all) finds one person, though no two teams do
    x, y, z = set("pqr"), set("stu"), set("vwo")
    assert not gives_away([x | y | {"1"}, y | z | {"1"}, z | x | {"1"}], "me")
    assert gives_away([x | y | {"1"}, y | z | {"1"}, z | x | {"1"}, x | y | z], "me")


def test_two_teams_and_everyone_do_not_give_away_the_one_left_out(engine, team, place):
    users, s = Users(engine), team["boss"].servers
    for who in ("p1", "p2", "p3"):
        users.add(A, who, "member")
    second = s.add_role(place["server"], "Second")["id"]
    for who, role in (("raju", "shop"), ("vik", "shop"), ("p1", None), ("p2", None), ("p3", None), ("boss", None)):
        s.set_person(place["shop"] if role else second, who, True)
    assert sorted((t["people"], t["due"] is None) for t in team["boss"].days.show()["teams"]) == [(4, False), (4, True), (9, False)]


# ------------------------------------------------------------------ over HTTP

def test_the_routes(engine, keys, team, place):
    srv, base = serve(Api(engine, token="t0ken").handler())
    try:
        def do(who, method, path, body=None):
            return call(base, method, path, body, {"Authorization": f"Bearer {keys[who]}"})
        code, made = do("ravi", "POST", f"/rooms/{place['open']}/messages", {"words": "Van is late", "send_id": "abcdefgh"})
        assert code == 201 and made["n"] == 1
        code, got = do("hr", "GET", f"/rooms/{place['open']}/messages?after=0")
        assert code == 200 and got["messages"][0]["by"]["id"] == "ravi" and got["messages"][0]["mine"] is False
        assert do("hr", "GET", "/rooms")[1]["servers"][0]["rooms"][0]["last"]["words"] == "Van is late"
        assert do("hr", "POST", f"/rooms/{place['open']}/read", {"n": 1}) == (200, {"ok": True})
        assert do("hr", "GET", f"/rooms/{place['open']}/people")[0] == 200
        assert do("ravi", "POST", f"/messages/{made['id']}/edit", {"words": "Van is here"})[0] == 200
        assert do("hr", "POST", f"/messages/{made['id']}/delete", {})[0] == 403
        assert do("ravi", "POST", f"/messages/{made['id']}/delete", {})[0] == 200
        assert do("hr", "GET", f"/rooms/{place['open']}/messages?after=x")[0] == 400
        assert do("hr", "GET", f"/rooms/{place['back']}/messages")[0] == 400
        assert [do(w, "GET", "/servers")[0] for w in ("boss", "ravi", "dev")] == [200, 403, 403]
        code, server = do("boss", "POST", "/servers", {"name": "Second"})
        role = do("boss", "POST", f"/servers/{server['id']}/roles", {"name": "Drivers"})[1]["id"]
        code, room = do("boss", "POST", f"/servers/{server['id']}/rooms", {"name": "Vans", "roles": [{"id": role, "may_write": True}]})
        assert code == 201
        assert do("boss", "POST", f"/chat-roles/{role}/people", {"user_id": "hr", "in": True})[0] == 200
        assert do("boss", "POST", f"/rooms/{room['id']}/roles", {"roles": [{"id": role, "may_write": False}]})[0] == 200
        for path in (f"/servers/{server['id']}", f"/chat-roles/{role}", f"/rooms/{room['id']}"):
            assert do("boss", "POST", path + "/name", {"name": "New name"})[0] == 200
        assert [s["name"] for s in do("hr", "GET", "/rooms")[1]["servers"]] == ["Kaveri", "New name"]
        for path in (f"/rooms/{room['id']}", f"/chat-roles/{role}", f"/servers/{server['id']}"):
            assert do("boss", "POST", path + "/remove", {})[0] == 200
        code, lesson = do("ravi", "POST", "/learning", {"title": "Read this", "kind": "pdf", "file": {"name": "a.pdf", "content": PDF}})
        assert code == 201 and do("ravi", "POST", f"/learning/{lesson['id']}/give", {"user_id": "hr"})[0] == 200
        assert do("hr", "GET", "/learning")[1]["items"][0]["file"]["name"] == "a.pdf"
        assert do("hr", "GET", f"/learning/{lesson['id']}/file") == (200, "%PDF-1.4 made up")
        assert do("hr", "POST", f"/learning/{lesson['id']}/done", {"done": True})[0] == 200
        assert do("ravi", "GET", f"/learning/{lesson['id']}/people")[1]["people"][0]["person"]["id"] == "hr"
        assert do("ravi", "POST", f"/learning/{lesson['id']}/remove", {})[0] == 200
        assert len(do("hr", "GET", "/days")[1]["days"]) == DAYS
        assert do("hr", "GET", "/days/more")[0] == 404 and do("hr", "POST", "/messages/msg_0/shout", {})[0] == 404
        assert call(base, "GET", "/rooms")[0] == 401
    finally:
        srv.shutdown()


def test_the_made_up_company_has_something_in_every_room():
    from devil_flow.demo import PEOPLE, TENANT, Demo
    from devil_flow.practice import PracticeServer
    world = PracticeServer().start()
    demo = Demo(world, say=lambda text: None)
    try:
        demo.play()
        demo.open_flows()
        demo.fill_rooms()
        asha = Session(demo.engine, User(TENANT, "asha", PEOPLE["asha"]))
        assert [(r["name"], r["may_write"], bool(r["last"])) for r in asha.rooms.list()[0]["rooms"]] == [("Notices", False, True), ("Shop floor", True, True), ("Marketing", True, True)]
        assert len(asha.lessons.list()["items"]) == 2 and asha.days.show()["teams"]
    finally:
        demo.close()
        world.stop()
