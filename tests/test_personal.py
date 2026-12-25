"""The personal side belongs to the person: the company finds nothing, friends see only what was meant for them."""
import json
import threading

import pytest

from devil_flow import AccessDenied, TenantBreach, Users
from devil_flow.access import Session, User
from devil_flow.api import Api
from devil_flow.demo_login import DemoLogin
from devil_flow.personal import CODE_LASTS, DAY, FAST, NEW_A_DAY, VARIABLE, Personal, SignedOut, _TABLES
from devil_flow.store import CLIENT_TABLES, PERSONAL_SCHEMA, PERSONAL_TABLES
from test_api import call, serve

A = "kaveri"
_n = iter(range(10**6))


@pytest.fixture
def place(engine):
    return Personal(engine)


@pytest.fixture
def people(place):
    return {n: place.login(place.start(n.title(), True, A)["key"]) for n in ("asha", "ravi", "meena")}


def befriend(a, b):
    b.ask(a.code("friend")["code"])
    a.answer(b.pid, True)


def post(me, words, to="all", for_a_day=False):
    return me.post(words, to, for_a_day, f"send-{next(_n):06}")["id"]


def sees(me):
    return [p["words"] for p in me.posts()]


def raw(store):
    return json.dumps({t: store.all(f"SELECT * FROM {t}") for t in PERSONAL_TABLES}, default=str)


def test_friends_need_a_yes_from_both(people, clock):
    asha, ravi, meena = people.values()
    post(asha, "before we were friends")
    clock.advance(1)
    code = asha.code("friend")["code"]
    assert ravi.ask(code.lower().replace("-", " ")) == {"name": "Asha"}
    assert (asha.friends(), ravi.friends()) == ({"friends": [], "asking": [{"id": ravi.pid, "name": "Ravi"}]}, {"friends": [], "asking": []})
    post(asha, "not yet")
    assert sees(ravi) == []
    with pytest.raises(KeyError):
        ravi.answer(asha.pid, True)  # not the one who asks
    with pytest.raises(AccessDenied):
        meena.ask(code)  # used
    clock.advance(1)
    asha.answer(ravi.pid, True)
    clock.advance(1)
    post(asha, "hello friends")
    post(ravi, "hello asha")
    assert sees(ravi) == ["hello asha", "hello friends"] or sees(ravi) == ["hello friends", "hello asha"]
    assert "hello asha" in sees(asha) and "before we were friends" not in sees(ravi) and sees(meena) == []
    with pytest.raises(ValueError, match="already"):
        ravi.ask(asha.code("friend")["code"])
    with pytest.raises(ValueError, match="own"):
        asha.ask(asha.code("friend")["code"])
    ravi.unfriend(asha.pid)
    assert sees(ravi) == ["hello asha"] and "hello asha" not in sees(asha) and asha.friends()["friends"] == []


def test_a_no_leaves_nothing(people, engine):
    asha, ravi, _ = people.values()
    ravi.ask(asha.code("friend")["code"])
    asha.answer(ravi.pid, False)
    assert asha.friends()["asking"] == [] and engine.store.all("SELECT * FROM personal_friends") == []


def test_close_friends_is_a_list_nobody_hears_of(people, clock):
    asha, ravi, meena = people.values()
    befriend(asha, ravi), befriend(asha, meena)
    post(asha, "close, but nobody is", "close")
    clock.advance(1)
    asha.close(ravi.pid, True)
    clock.advance(1)
    post(asha, "for close friends", "close")
    assert sees(ravi) == ["for close friends"] and sees(meena) == []
    (p,) = ravi.posts()
    assert "to" not in p and "close" not in json.dumps({**p, "words": ""}) and [f["close"] for f in ravi.friends()["friends"]] == [False]
    assert {p["to"] for p in asha.posts()} == {"close"}
    clock.advance(1)
    asha.close(ravi.pid, True)  # again: they keep what they could see
    assert sees(ravi) == ["for close friends"]
    asha.close(ravi.pid, False)
    assert sees(ravi) == []
    with pytest.raises(KeyError):
        ravi.close("per_00", True)


def test_what_was_posted_for_a_day_is_erased_after_it(engine, people, clock):
    asha, ravi, _ = people.values()
    befriend(asha, ravi)
    post(asha, "only today", for_a_day=True)
    post(asha, "stays")
    assert sorted(sees(ravi)) == ["only today", "stays"]
    clock.advance(DAY)
    assert sees(ravi) == sees(asha) == ["stays"]
    engine.tick()
    assert len(engine.store.all("SELECT * FROM personal_posts")) == 1


def test_the_list_and_posts_are_only_changed_by_whose_they_are(people):
    asha, ravi, _ = people.values()
    befriend(asha, ravi)
    late, soon, never = (asha.add_item(w, d)["id"] for w, d in (("Pay the rent", "2026-12-30"), ("Call mother", "2026-12-25"), ("Learn to swim", None)))
    pid = post(asha, "mine")
    with pytest.raises(KeyError):
        ravi.item_done(soon, True)
    ravi.remove_item(soon), ravi.remove_post(pid)
    assert ravi.items() == [] and sees(asha) == ["mine"]
    asha.item_done(soon, True)
    assert [(i["words"], i["done"]) for i in asha.items()] == [("Pay the rent", False), ("Learn to swim", False), ("Call mother", True)]
    asha.remove_item(late), asha.remove_post(pid)
    assert len(asha.items()) == 2 and sees(asha) == []
    for bad in (("", None), ("x", "tomorrow"), ("x", "20261230"), ("x", 5), (None, None)):
        with pytest.raises(ValueError):
            asha.add_item(*bad)
    for bad in (("", "all", False, "12345678"), ("x", "everyone", False, "12345678"), ("x", "all", "yes", "12345678"), ("x", "all", False, "1")):
        with pytest.raises(ValueError):
            asha.post(*bad)
    assert asha.post("once", "all", False, "same-send-id") == asha.post("once", "all", False, "same-send-id") and sees(asha) == ["once"]


def test_getting_back_in(place, clock):
    made = place.start("Asha", True, A)
    old = place.login(made["key"])
    code = old.code("enter")["code"]
    second = place.enter(code)
    assert second["recovery"] is None and place.login(second["key"]).pid == old.pid
    unused, friend = old.code("enter")["code"], old.code("friend")["code"]
    for bad in (code, friend, "", None, 5, "x" * 200, "ABCD-EFGH-JKLM"):
        with pytest.raises(AccessDenied):
            place.enter(bad)
    back = place.enter(made["recovery"])
    assert place.login(back["key"]).pid == old.pid and place.login(made["key"]) is None and place.login(second["key"]) is None
    for used in (made["recovery"], unused):
        with pytest.raises(AccessDenied):
            place.enter(used)
    assert place.login(place.enter(back["recovery"])["key"]).pid == old.pid
    me = place.login(place.start("Ravi", True, A)["key"])
    late = me.code("enter")["code"]
    clock.advance(CODE_LASTS)
    with pytest.raises(AccessDenied):
        place.enter(late)
    me.sign_out()
    assert place.login(me._key) is None


def test_leaving_erases_everything(engine, people):
    asha, ravi, _ = people.values()
    befriend(asha, ravi)
    post(asha, "goodbye"), asha.add_item("pack"), asha.code("enter"), asha.save_look({"colour": "amber"})
    asha.leave()
    assert asha.pid not in raw(engine.store) and sees(ravi) == [] and ravi.friends()["friends"] == []


def everything_that_changes(me, friend, code, item, post_id):
    return [lambda: me.ask(code), lambda: me.post("still here", "all", False, "late-send"), lambda: me.add_item("still here"), lambda: me.code("enter"),
            lambda: me.code("friend"), lambda: me.answer(friend, True), lambda: me.answer(friend, False), lambda: me.close(friend, True), lambda: me.unfriend(friend),
            lambda: me.item_done(item, True), lambda: me.remove_item(item), lambda: me.remove_post(post_id),
            lambda: me.save_look({"style": "core"}), lambda: me.save_look({}), me.sign_out, me.leave]


def test_a_request_on_its_way_changes_nothing_after_leaving(engine, people):
    asha, ravi, meena = people.values()
    befriend(asha, ravi)
    late = everything_that_changes(asha, ravi.pid, meena.code("friend")["code"], asha.add_item("pack")["id"], post(asha, "hi"))
    asha.leave()
    before = raw(engine.store)
    for change in [*late, asha.me]:
        with pytest.raises(SignedOut):
            change()
    assert raw(engine.store) == before and asha.pid not in before
    assert ravi.friends() == {"friends": [], "asking": []} and meena.friends()["asking"] == []


def test_a_stolen_phone_changes_nothing_after_recovery(engine, place, people):
    _, ravi, meena = people.values()
    made = place.start("Asha", True, A)
    thief = place.login(made["key"])
    befriend(thief, ravi)
    late = everything_that_changes(thief, ravi.pid, meena.code("friend")["code"], thief.add_item("pack")["id"], post(thief, "hi"))
    owner = place.login(place.enter(made["recovery"])["key"])
    before = raw(engine.store)
    for change in late:
        with pytest.raises(SignedOut):
            change()
    assert raw(engine.store) == before and [i["words"] for i in owner.items()] == ["pack"] and sees(owner) == ["hi"]


def test_leaving_at_the_same_moment_as_everything_else(engine, place):
    for n in range(12):
        asha, ravi = (place.login(place.start(name, True, A)["key"]) for name in ("Asha", "Ravi"))
        asha.ask(ravi.code("friend")["code"])
        code, gate, wrong = ravi.code("friend")["code"], threading.Barrier(6), []

        def go(what):
            gate.wait()
            try:
                what()
            except (AccessDenied, KeyError, ValueError):
                pass
            except Exception as e:  # a deadlock, or a name that is gone
                wrong.append(repr(e))

        jobs = [asha.leave, lambda: asha.ask(code), lambda: post(asha, "late"), lambda: asha.code("enter"), lambda: ravi.answer(asha.pid, True), ravi.friends]
        threads = [threading.Thread(target=go, args=(j,)) for j in jobs]
        [t.start() for t in threads], [t.join(30) for t in threads]
        assert wrong == [] and asha.pid not in raw(engine.store)
        assert ravi.friends() == {"friends": [], "asking": []} and sees(ravi) == []


def test_a_friend_who_is_gone_is_passed_over(engine, people):
    asha, ravi, _ = people.values()
    befriend(asha, ravi)
    post(asha, "hello"), post(ravi, "mine")
    engine.store.run("DELETE FROM personal_people WHERE person_id = ?", (asha.pid,))
    assert ravi.friends()["friends"] == [] and sees(ravi) == ["mine"]


def test_sending_again_is_not_counted_as_too_fast(people):
    asha = people["asha"]
    ids = [asha.post("hi", "all", False, f"again-{n:04}")["id"] for n in range(FAST)]
    assert asha.post("hi", "all", False, "again-0003") == {"id": ids[3]} and len(sees(asha)) == FAST
    with pytest.raises(ValueError, match="wait a minute"):
        asha.post("hi", "all", False, "one-more-now")


def test_only_adults_with_a_name_and_not_too_many(place, clock):
    for name, adult in (("Asha", False), ("Asha", "yes"), ("Asha", None), ("", True), (None, True), ("A\u202eb", True)):
        with pytest.raises(ValueError):
            place.start(name, adult, A)
    for _ in range(NEW_A_DAY):
        place.start("Someone", True, A)
    with pytest.raises(ValueError, match="tomorrow"):
        place.start("Someone", True, A)
    place.start("Someone", True, "ganga")  # another company has places of its own
    for _ in range(3):
        place.start("Someone", True, A, people=40)  # and a big one has more
    kept = json.dumps(place.store.all("SELECT * FROM personal_starts"))
    assert A not in kept and "ganga" not in kept and len(json.loads(kept)) == 2
    clock.advance(DAY)
    place.start("Someone", True, A)
    place.engine.tick()
    assert [r["n"] for r in place.store.all("SELECT n FROM personal_starts")] == [1]


def test_each_makes_their_own_side_look_as_they_like(engine, place, people):
    asha, ravi, _ = people.values()
    look = {"style": "signal", "colour": "#1F66E0", "tabs": ["friends", "talk", "share", "status"], "first": "mine", "hide": ["picture"]}
    assert asha.look() == {"look": {}} and asha.save_look(look) == asha.look() == {"look": {**look, "colour": "#1f66e0"}}
    assert ravi.look() == {"look": {}}
    asha.save_look({"style": "core"})  # the whole of it, not on top of the one before
    assert asha.look() == {"look": {"style": "core"}} and place.login(place.enter(asha.code("enter")["code"])["key"]).look() == asha.look()  # on the other phone too
    for wrong in (None, [], {"tabs": ["chats", "analytics", "news", "organisation"]}, {"first": "work"}, {"name": "Mine"}, {"logo": None}, {"own_colours": True}, {"style": "x"}):
        with pytest.raises(ValueError):
            asha.save_look(wrong)
    engine.store.run("UPDATE personal_looks SET look = ? WHERE person_id = ?", ('{"style": "gone", "light": "dark"}', asha.pid))
    assert asha.look() == {"look": {"light": "dark"}}
    asha.save_look({})
    assert asha.look() == {"look": {}} and engine.store.all("SELECT * FROM personal_looks") == []


def test_nothing_that_works_for_a_company_reaches_it(engine, people):
    assert {*_TABLES, "personal_starts"} == set(PERSONAL_TABLES) and "tenant" not in PERSONAL_SCHEMA and not set(PERSONAL_TABLES) & set(CLIENT_TABLES)
    post(people["asha"], "a secret of mine")
    assert "a secret of mine" not in raw(engine.store) and "Asha" not in raw(engine.store)  # stored encrypted
    company = engine.for_tenant(A).store
    for sql in ("SELECT * FROM personal_posts", "SELECT COUNT(*) AS n FROM personal_people"):
        with pytest.raises(TenantBreach):
            company.all(sql)
    with pytest.raises(TenantBreach):
        company.run("DELETE FROM personal_posts")


def test_the_database_itself_refuses_a_company(store, engine, people):
    if store.kind != "postgres":
        pytest.skip("row-level security needs Postgres")
    import psycopg
    for table in PERSONAL_TABLES:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with store._as_tenant(A):
                store.all(f"SELECT * FROM {table}")


def test_a_new_master_key_keeps_it_readable(engine, people, monkeypatch):
    import os
    asha = people["asha"]
    post(asha, "still here"), asha.add_item("and this")
    monkeypatch.setenv("DEVIL_FLOW_OLD_MASTER_KEYS", os.environ["DEVIL_FLOW_MASTER_KEY"])
    monkeypatch.setenv("DEVIL_FLOW_MASTER_KEY", "YW5vdGhlci1tYXN0ZXIta2V5LW9ubHktZm9yLXRlc3RzLTAwMDAwMDA")
    engine.secrets.rotate()
    monkeypatch.delenv("DEVIL_FLOW_OLD_MASTER_KEYS")
    assert sees(asha) == ["still here"] and asha.items()[0]["words"] == "and this" and asha.me()["name"] == "Asha"


# ------------------------------------------------------------------ over HTTP

KEY = "k" * 30


@pytest.fixture
def web(engine, monkeypatch):
    monkeypatch.delenv(VARIABLE, raising=False)
    demo = DemoLogin(KEY)
    srv, base = serve(Api(engine, token="t0ken", demo=demo).handler())
    yield lambda key, method, path, body=None: call(base, method, path, body, {"Authorization": f"Bearer {key}"})
    srv.shutdown()
    demo.close()


def test_the_made_up_company_has_a_personal_side_and_real_ones_do_not(engine, web, capsys, monkeypatch):
    users = Users(engine)
    real, ours = users.add(A, "asha", "member"), users.add(A, "dev", "engineer")
    assert web(real, "GET", "/personal") == (200, {"open": False, "made_up": False})
    assert web(real, "POST", "/personal/start", {"name": "Asha", "adult": True})[0] == 403
    assert web("wrong", "GET", "/personal")[0] == 401 and web("t0ken", "POST", "/personal/start", {"name": "A", "adult": True})[0] == 401
    demo = f"{KEY}-asha"
    assert web(demo, "GET", "/personal") == (200, {"open": True, "made_up": True})
    code, asha = web(demo, "POST", "/personal/start", {"name": "Asha", "adult": True})
    assert code == 201
    ravi = web(f"{KEY}-ravi", "POST", "/personal/start", {"name": "Ravi", "adult": True})[1]
    # a company key opens nothing personal, a personal key nothing of the company
    for path in ("/personal/me", "/personal/list", "/personal/posts", "/personal/friends", "/personal/look"):
        assert web(demo, "GET", path)[0] == 401 and web(real, "GET", path)[0] == 401 and web("t0ken", "GET", path)[0] == 401
        assert web(asha["key"], "GET", path)[0] == 200
    for path in ("/me", "/cases", "/rooms", "/people"):
        assert web(asha["key"], "GET", path)[0] == 401
    made = web(asha["key"], "POST", "/personal/friends/code", {"page": "https://example.com/home"})[1]
    assert made["link"] == f"https://example.com/home#friend-{made['code']}" and made["qr"]
    assert web(ravi["key"], "POST", "/personal/friends/add", {"code": made["code"]}) == (200, {"name": "Asha"})
    who = web(asha["key"], "GET", "/personal/friends")[1]["asking"][0]["id"]
    assert web(asha["key"], "POST", f"/personal/friends/{who}/yes", {})[0] == 200 and web(asha["key"], "POST", f"/personal/friends/{who}/close", {})[0] == 200
    post_id = web(asha["key"], "POST", "/personal/posts", {"words": "Hi", "to": "close", "for_a_day": True, "send_id": "abcdefgh"})[1]["id"]
    assert [p["words"] for p in web(ravi["key"], "GET", "/personal/posts")[1]["posts"]] == ["Hi"]
    assert web(asha["key"], "POST", f"/personal/posts/{post_id}/remove", {})[0] == 200
    item = web(asha["key"], "POST", "/personal/list", {"words": "Swim"})[1]["id"]
    assert web(asha["key"], "POST", f"/personal/list/{item}/done", {"done": True})[0] == 200
    assert web(asha["key"], "POST", "/personal/look", {"look": {"light": "dark"}}) == web(asha["key"], "GET", "/personal/look") == (200, {"look": {"light": "dark"}})
    assert web(demo, "POST", "/personal/look", {"look": {}})[0] == 401 and web(asha["key"], "POST", "/personal/look", {"look": {"light": 1}})[0] == 400
    assert web(asha["key"], "GET", "/look")[0] == 401
    entered = web("", "POST", "/personal/enter", {"code": asha["recovery"]})[1]
    assert entered["recovery"] and web(asha["key"], "GET", "/personal/me")[0] == 401
    assert web("", "POST", "/personal/enter", {"code": "ABCD"})[0] == 403 and web(entered["key"], "GET", "/personal/other")[0] == 404
    assert web(entered["key"], "POST", "/personal/leave", {})[0] == 200 and web(entered["key"], "GET", "/personal/me")[0] == 401
    assert all(engine.store.all(f"SELECT * FROM {t}") == [] for t in PERSONAL_TABLES)
    assert who not in capsys.readouterr().out and item not in capsys.readouterr().out
    monkeypatch.setenv(VARIABLE, "on")
    assert web(real, "GET", "/personal") == (200, {"open": True, "made_up": False}) and web(ours, "GET", "/personal")[1]["open"] is False
    started = web(real, "POST", "/personal/start", {"name": "Asha", "adult": True})[1]
    assert web(started["key"], "GET", "/personal/me")[1]["name"] == "Asha"
    everything = json.dumps({t: engine.store.all(f"SELECT * FROM {t}") for t in CLIENT_TABLES}, default=str)
    assert engine.store.one("SELECT person_id FROM personal_people")["person_id"] not in everything


def test_leaving_the_job_does_not_touch_it(engine, place):
    users = Users(engine)
    users.add(A, "asha", "member")
    me = place.login(place.start("Asha", True, A)["key"])
    me.add_item("mine")
    owner = Session(engine, User(A, "boss", "owner"))
    users.add(A, "boss", "owner")
    owner.remove_person("asha")
    assert me.items()[0]["words"] == "mine"
