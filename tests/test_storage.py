"""One busy client can't fill the database for everybody, and we hear it before anyone else does."""
import base64

import pytest

from devil_flow import Engine
from devil_flow.access import Session, User, Users
from devil_flow.api import Api
from devil_flow.originals import MANY
from devil_flow.personal import Personal
from devil_flow.storage import DAY, FILES, FRESH, FULL, LIMIT, MB, OPS, OURS, NoRoom, Storage, limit_of
from test_api import call, serve

PHOTO = b"\xff\xd8\xff" + b"x" * 30_000
IMAGE = base64.b64encode(PHOTO).decode()
KEPT = len(PHOTO) * 4 // 3


@pytest.fixture
def owners(engine):
    engine.publish({"flow": "job", "steps": {"t": {"type": "human.task", "params": {"assignee": "boss", "title": "Look"}}}})
    out = {}
    for tenant in ("kaveri", "ganga"):
        Users(engine).add(tenant, "boss", "owner")
        out[tenant] = Session(engine, User(tenant, "boss", "owner"))
    return out


def case(s):
    return s.start_case("job", {})[0]


def size(engine, monkeypatch, **used):
    monkeypatch.setattr(Storage, "measure", lambda self: {"total": 0, "files": 0, **used})
    engine.clock.advance(FRESH)


def test_photos_of_all_clients_count_together(engine, owners):
    kaveri, ganga = owners.values()
    engine.storage.limit = 1000 * MB
    base = engine.storage.measure()
    first = kaveri.add_original(case(kaveri), content=IMAGE)
    engine.clock.advance(FRESH)
    assert abs(engine.storage.measure()["files"] - base["files"] - KEPT) < 3
    engine.storage._now()["files"] = int(FILES * 1000 * MB) - KEPT + 5  # as if others had filled it
    with pytest.raises(NoRoom, match="photos"):
        ganga.add_original(case(ganga), content=IMAGE)
    assert ganga.add_original(case(ganga), "only words")  # words, requests and answers go on
    engine.clock.advance(FRESH)  # measured again: there is room
    ganga.add_original(case(ganga), content=IMAGE)
    before = engine.storage.measure()["files"]
    kaveri.originals.erase(first)
    assert before - engine.storage.measure()["files"] >= KEPT - 3  # what is erased gives its place back


def test_a_burst_between_two_looks_is_counted_too(engine, owners, monkeypatch):
    size(engine, monkeypatch)
    engine.storage.limit = 5 * KEPT  # three fit in the part for files
    kaveri, ganga = owners.values()
    for s in (kaveri, ganga, kaveri):
        s.add_original(case(s), content=IMAGE)
    with pytest.raises(NoRoom):
        ganga.add_original(case(ganga), content=IMAGE)


def test_what_is_refused_uses_up_no_room(engine, owners, monkeypatch):
    kaveri, ganga = owners.values()
    cid = case(kaveri)
    for _ in range(MANY):
        kaveri.add_original(cid, "words")
    size(engine, monkeypatch)
    engine.storage.limit = 5 * KEPT
    for _ in range(9):
        with pytest.raises(ValueError, match="at most"):
            kaveri.add_original(cid, content=IMAGE)
    assert engine.storage._now() == {"total": 0, "files": 0}
    ganga.add_original(case(ganga), content=IMAGE)


def test_when_all_of_it_is_full_requests_still_go_on(engine, owners, monkeypatch):
    s = owners["kaveri"]
    server = s.servers.add_server("Shop")
    room = s.servers.add_room(server["id"], "All", [{"id": server["everyone"], "may_write": True}])["id"]
    me = Personal(engine)
    me = me.login(me.start("Asha", True, "kaveri")["key"])
    engine.storage.limit = MB
    size(engine, monkeypatch, total=int(FULL * MB))
    for write in (lambda: s.rooms.send(room, "hi", "abcdefgh"), lambda: me.add_item("milk"), lambda: me.post("hi", "all", False, "abcdefgh")):
        with pytest.raises(NoRoom, match="messages"):
            write()
    cid = case(s)
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "waiting"
    s.finish_task(cid, "t", {"ok": True})
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"


def test_we_hear_it_once_a_day(engine, monkeypatch, capsys):
    engine.storage.limit = 100 * MB
    size(engine, monkeypatch, total=74 * MB)
    engine.tick()
    assert engine.outbox() == []
    size(engine, monkeypatch, total=10 * MB, files=50 * MB)
    monkeypatch.setenv(OPS, "whatsapp +919800000000 12345")
    engine.tick(), engine.tick()
    m, = engine.outbox()
    assert (m["tenant"], m["channel"], m["recipient"], m["body"]["via"]) == (OURS, "whatsapp", "+919800000000", {"phone_number_id": "12345"})
    assert "83%" in m["body"]["text"] and m["body"]["text"] in capsys.readouterr().out
    Engine(engine.store, engine.registry, engine.clock).tick()  # after a restart it isn't said again the same day
    assert len(engine.outbox()) == 1
    engine.clock.advance(DAY)
    engine.tick()
    assert len(engine.outbox()) == 2
    monkeypatch.setenv(OPS, "nonsense")
    engine.clock.advance(DAY + 1), engine.tick()
    assert engine.outbox()[-1]["channel"] == "console"


def test_the_limit_comes_from_the_setting(monkeypatch):
    monkeypatch.delenv(LIMIT, raising=False)
    assert limit_of("postgres") == 1000 * MB and limit_of("sqlite") is None
    for bad in ("lots", "-5", "0", "inf", "nan", ""):
        monkeypatch.setenv(LIMIT, bad)
        assert limit_of("postgres") == 1000 * MB
    monkeypatch.setenv(LIMIT, "250")
    assert limit_of("postgres") == limit_of("sqlite") == 250 * MB


def test_only_our_team_sees_how_full_it_is(engine, owners):
    srv, base = serve(Api(engine, token="t0ken").handler())
    try:
        token = Users(engine).add("kaveri", "boss", "owner")
        code, r = call(base, "GET", "/storage", None, {"Authorization": "Bearer t0ken"})
        assert code == 200 and r["total"] > 0 and set(r) == {"total", "files", "limit", "files_limit", "nearly_full"}
        assert call(base, "GET", "/storage", None, {"Authorization": f"Bearer {token}"})[0] == 404
    finally:
        srv.shutdown()
