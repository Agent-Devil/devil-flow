"""Points to tick and a photo: without them "Done" is refused, and whoever asked sees who ticked what."""
import base64
import copy
import datetime as dt
import json

import pytest

from devil_flow import AccessDenied, Users
from devil_flow.api import Api
from devil_flow.discovery.when import IST
from devil_flow.errors import ApprovalError
from devil_flow.jobs import Jobs
from devil_flow.points import split
from devil_flow.repeats import Repeats
from devil_flow.screen import data
from test_api import call, serve
from test_jobs import A, FLOW, keys, place, shop, team  # noqa: F401 - fixtures

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 40).decode()
PDF = base64.b64encode(b"%PDF-1.4 " + b"0" * 40).decode()
OPEN = ["Lights on", "Floor swept", "Sign turned"]


def give(session, engine, n=1, who="ravi", points=OPEN, photo=True, **kw):
    cid = Jobs(session).start(who, "Open the hall", f"send-points-{n}", points=points, photo=photo, **kw)["case_id"]
    engine.run_until_idle()
    return cid


def mine(session, cid):
    return next((t for t in data(session)["stuck"] if t["mine"] and t["case_id"] == cid), None)


def tick_all(session, cid, step="do"):
    for n in range(1, len(OPEN) + 1):
        session.tick(cid, step, n, True)


def test_done_is_refused_until_everything_is_there(shop, engine):  # noqa: F811
    cid, ravi, eng = give(shop["imran"], engine), shop["ravi"], engine.for_tenant(A)
    p = mine(ravi, cid)["proof"]
    assert [x["text"] for x in p["points"]] == OPEN and not any(x["done"] for x in p["points"]) and (p["photo"], p["photos"]) == (True, [])
    assert "(3 points to tick and a photo to add)" in mine(ravi, cid)["why"]
    with pytest.raises(ValueError, match="3 are left"):
        ravi.finish_task(cid, "do", {})
    tick_all(ravi, cid)
    ravi.tick(cid, "do", 2, False)
    with pytest.raises(ValueError, match="1 is left"):
        ravi.finish_task(cid, "do", {})
    ravi.tick(cid, "do", 2, True)
    with pytest.raises(ValueError, match="photo"):
        ravi.finish_task(cid, "do", {})
    ravi.add_original(cid, "the receipt", PDF)
    shop["imran"].add_original(cid, None, PNG)  # whoever asked can't show the work
    with pytest.raises(ValueError, match="photo"):
        ravi.finish_task(cid, "do", {})
    gone = ravi.add_original(cid, None, PNG)
    ravi.originals.erase(gone)
    with pytest.raises(ValueError, match="photo"):
        ravi.finish_task(cid, "do", {})
    kept = ravi.add_original(cid, None, PNG)
    ravi.finish_task(cid, "do", {"note": "all fine"})
    engine.run_until_idle()
    look = mine(shop["imran"], cid)
    assert "proof" not in look and len(look["proofs"]) == 1
    seen = look["proofs"][0]
    assert (seen["step"], seen["photos"]) == ("do", [kept]) and {x["by"]["id"] for x in seen["points"]} == {"ravi"} and all(x["at"] for x in seen["points"])
    assert "Unticked point 2" in shop["boss"].audit(cid)
    kinds = [e["data"] for e in eng.journal(cid) if e["kind"] == "point_ticked"]
    assert len(kinds) == 5


def test_a_job_that_came_back_needs_a_new_photo(shop, engine):  # noqa: F811
    cid, ravi = give(shop["imran"], engine), shop["ravi"]
    tick_all(ravi, cid)
    first = ravi.add_original(cid, None, PNG)
    ravi.finish_task(cid, "do", {})
    engine.run_until_idle()
    shop["imran"].finish_task(cid, "check", {"fine": False, "missing": "the sign"})
    engine.run_until_idle()
    p = mine(ravi, cid)["proof"]
    assert (p["step"], p["points"], p["photos"]) == ("again", [], [])
    with pytest.raises(ValueError, match="photo"):
        ravi.finish_task(cid, "again", {})
    second = ravi.add_original(cid, None, PNG)
    ravi.finish_task(cid, "again", {})
    engine.run_until_idle()
    assert [x["photos"] for x in mine(shop["imran"], cid)["proofs"]] == [[first], [second]]


def test_who_may_tick_and_what_is_kept_when_it_is_handed_on(shop, engine):  # noqa: F811
    cid = give(shop["imran"], engine)
    for who in ("imran", "hr"):
        with pytest.raises((AccessDenied, KeyError)):
            shop[who].tick(cid, "do", 1, True)
    for bad in ((0, True), (4, True), ("1", True), (True, True), (1, "yes"), (1, None)):
        with pytest.raises(ValueError):
            shop["ravi"].tick(cid, "do", *bad)
    shop["ravi"].tick(cid, "do", 1, True)
    shop["ravi"].tick(cid, "do", 1, True)  # sent twice
    shop["ravi"].hand_on(cid, "do", "hr")
    with pytest.raises(AccessDenied):
        shop["ravi"].tick(cid, "do", 2, True)
    p = mine(shop["hr"], cid)["proof"]
    assert [x["done"] for x in p["points"]] == [True, False, False] and p["points"][0]["by"]["id"] == "ravi"
    tick_all(shop["hr"], cid)
    shop["hr"].add_original(cid, None, PNG)
    shop["hr"].finish_task(cid, "do", {})
    with pytest.raises(ValueError):
        shop["hr"].tick(cid, "do", 1, False)  # it is over
    with pytest.raises(ApprovalError):
        shop["hr"].finish_task(cid, "do", {})
    ticks = [e for e in engine.for_tenant(A).journal(cid) if e["kind"] == "point_ticked"]
    assert [(e["actor"], e["data"]["n"]) for e in ticks] == [("ravi", 1), ("hr", 2), ("hr", 3)]


def test_somebody_who_only_does_a_step_of_a_private_request_can_add_the_photo(shop, engine, store):  # noqa: F811
    cid = give(shop["imran"], engine)
    store.run("INSERT INTO private_cases (tenant, case_id) VALUES (?, ?)", (A, cid))
    tick_all(shop["ravi"], cid)
    with pytest.raises(KeyError):
        shop["ravi"].add_original(cid, "words only")
    shop["ravi"].add_original(cid, None, PNG)
    shop["ravi"].finish_task(cid, "do", {})
    with pytest.raises(KeyError):
        shop["ravi"].add_original(cid, None, PNG)


def test_a_plain_job_is_as_before(shop, engine):  # noqa: F811
    cid = give(shop["imran"], engine, points=None, photo=None)
    t = mine(shop["ravi"], cid)
    assert "proof" not in t and t["proofs"] == [] and "to tick" not in t["why"]
    with pytest.raises(ValueError, match="no points"):
        shop["ravi"].tick(cid, "do", 1, True)
    shop["ravi"].finish_task(cid, "do", {})


def test_what_is_asked_is_checked(shop, engine):  # noqa: F811
    for wrong in ("Lights", [""], [5], ["x" * 201], ["a", "A "], [str(i) for i in range(21)]):
        with pytest.raises(ValueError):
            Jobs(shop["boss"]).start("ravi", "Open", "send-wrong-1", points=wrong)
    with pytest.raises(ValueError, match="photo"):
        Jobs(shop["boss"]).start("ravi", "Open", "send-wrong-1", photo="yes")
    with pytest.raises(ValueError, match="needs a yes"):
        Jobs(shop["boss"]).start("ravi", "Open", "send-wrong-1", points=["Pay the printer 5000"])
    with open(FLOW, encoding="utf-8") as fh:
        doc = json.load(fh)
    for name, wrong in (("points", ["a", "a"]), ("points", 5), ("photo", 1)):
        bad = copy.deepcopy(doc)
        bad["steps"]["do"]["params"][name] = wrong
        with pytest.raises(Exception, match="point|photo"):
            engine.for_tenant(A).publish(bad)
    for step in ("do", "again"):
        for name in ("points", "photo"):
            doc["steps"][step]["params"].pop(name, None)
    engine.publish(doc)  # a server where the older flow is still the published one
    with pytest.raises(ValueError, match="not set up"):
        give(shop["imran"], engine)
    give(shop["imran"], engine, points=[], photo=False)


@pytest.mark.parametrize("words, head, points", [
    ("Ravi, open the hall by 9 am:\n- lights on\n* floor swept\n3) sign", "Ravi, open the hall by 9 am", ["lights on", "floor swept", "sign"]),
    ("Ravi, open the hall\n1. lights\n\n2. floor", "Ravi, open the hall", ["lights", "floor"]),
    ("Ravi, open the hall - quickly", None, []), ("- lights\n- floor", None, []), ("Ravi, open\n- lights\nand thanks", None, []),
    ("Ravi, open\n- a\n- a", None, []), ("Ravi, bring\n12 boxes", None, [])])
def test_a_list_at_the_end_of_a_message(words, head, points):
    assert split(words) == (head or words, points)


def test_a_draft_has_the_points_only_for_a_page_that_knows_them(shop):  # noqa: F811
    words = "Ravi, open the hall by 5 pm:\n- lights on\n- floor swept"
    d = Jobs(shop["boss"]).read(words, points=True)["drafts"]
    assert len(d) == 1 and (d[0]["who"]["id"], d[0]["what"], d[0]["points"], d[0]["money"]) == ("ravi", "Open the hall by 5 pm", ["lights on", "floor swept"], False)
    old = Jobs(shop["boss"]).read(words)["drafts"][0]
    assert "points" not in old and "floor swept" in old["what"]
    assert Jobs(shop["boss"]).read("Ravi, go to Lotus\n- pay the printer 5000", points=True)["drafts"][0]["money"] is True
    many = Jobs(shop["boss"]).read("For today\n- Ravi, open the hall\n- Imran, count the chairs", points=True)["drafts"]
    assert [x["who"]["id"] for x in many if x["who"]] == ["ravi", "imran"] and all(x["points"] == [] for x in many)


def test_a_job_that_comes_back_brings_its_points(shop, engine, clock):  # noqa: F811
    every = {"week": [0, 1, 2, 3, 4, 5, 6]}
    Repeats(shop["boss"]).add("ravi", "Open the hall", every, "send-again-1", 660, OPEN, True)
    Repeats(shop["boss"]).add("ravi", "Lock up", every, "send-again-2", 660)
    with pytest.raises(ValueError):
        Repeats(shop["boss"]).add("ravi", "Open", every, "send-again-3", 660, "all")
    assert {r["what"]: (r["points"], r["photo"]) for r in Repeats(shop["ravi"]).list()} == {"Open the hall": (OPEN, True), "Lock up": ([], False)}
    clock.t = dt.datetime(2026, 12, 24, 9, 0, tzinfo=IST).timestamp()
    engine.tick()
    engine.run_until_idle()
    got = {t["title"]: t.get("proof") for t in data(shop["ravi"])["stuck"] if t["mine"]}
    assert [x["text"] for x in got["Open the hall"]["points"]] == OPEN and got["Open the hall"]["photo"] and got["Lock up"] is None


def test_whoever_may_fix_it_can_settle_it_with_a_note(shop, engine):  # noqa: F811
    cid = give(shop["imran"], engine)
    engine.for_tenant(A).resolve(cid, "do", "output", "boss", {}, "the phone's camera is broken; I looked at it myself")
    engine.run_until_idle()
    assert mine(shop["imran"], cid)["proofs"][0]["photos"] == []


def test_a_point_that_does_not_apply_is_settled_with_a_reason(shop, engine):  # noqa: F811
    cid, ravi = give(shop["imran"], engine), shop["ravi"]
    assert mine(ravi, cid)["proof"]["missing"] == {"points": [1, 2, 3], "photo": True}
    for bad in (dict(done=True, reason="both"), dict(done=False, reason=" "), dict(done=False, reason=5), dict(done=False, reason="x" * 201)):
        with pytest.raises(ValueError):
            ravi.tick(cid, "do", 1, **bad)
    ravi.tick(cid, "do", 1, True)
    ravi.tick(cid, "do", 2, False, "the floor is being\n painted")
    ravi.tick(cid, "do", 3, False, "no sign")
    ravi.add_original(cid, None, PNG)
    ravi.tick(cid, "do", 3, False)  # taken back
    with pytest.raises(ValueError) as e:
        ravi.finish_task(cid, "do", {})
    assert e.value.missing == {"points": [3], "photo": False}
    ravi.tick(cid, "do", 3, False, "no sign")
    ravi.tick(cid, "do", 3, True)  # it was found
    ravi.finish_task(cid, "do", {})
    engine.run_until_idle()
    seen = mine(shop["imran"], cid)["proofs"][0]
    assert [(p["done"], p["not_needed"], p["by"]["id"]) for p in seen["points"]] == [
        (True, None, "ravi"), (False, "the floor is being painted", "ravi"), (True, None, "ravi")]
    assert "point 2 does not apply: the floor is being painted" in shop["boss"].audit(cid)


def test_when_no_photo_can_be_added_whoever_asked_lets_it_go(shop, engine, monkeypatch):  # noqa: F811
    from devil_flow.storage import NoRoom
    cid, imran, ravi = give(shop["imran"], engine), shop["imran"], shop["ravi"]
    tick_all(ravi, cid)
    assert [x["done"] for x in imran.card(cid)["proof"][0]["points"]] == [True] * 3 and "proof" not in ravi.card(cid)

    def full(*a, **kw):
        raise NoRoom("there is no room")
    monkeypatch.setattr(type(engine.storage), "need", full)
    with pytest.raises(NoRoom):
        ravi.add_original(cid, None, PNG)
    with pytest.raises(ValueError, match="whoever asked"):
        ravi.finish_task(cid, "do", {})
    for who in ("ravi", "hr"):
        with pytest.raises((AccessDenied, KeyError)):
            shop[who].no_photo(cid, "do")
    imran.no_photo(cid, "do")
    imran.no_photo(cid, "do")
    ravi.finish_task(cid, "do", {})
    engine.run_until_idle()
    assert mine(imran, cid)["proofs"][0]["without"]["id"] == "imran" and imran.card(cid)["proof"] == []
    with pytest.raises(ValueError, match="no photo now"):
        imran.no_photo(cid, "do")
    own = give(imran, engine, 2, who="imran", points=[])
    with pytest.raises(AccessDenied, match="someone else"):
        imran.no_photo(own, "do")
    shop["boss"].no_photo(own, "do")
    imran.finish_task(own, "do", {})


def test_erasing_the_photo_later_reopens_nothing(shop, engine):  # noqa: F811
    cid, eng = give(shop["imran"], engine, points=[]), engine.for_tenant(A)
    photo = shop["ravi"].add_original(cid, None, PNG)
    shop["ravi"].finish_task(cid, "do", {})
    engine.run_until_idle()
    shop["boss"].originals.erase(photo)
    assert mine(shop["imran"], cid)["proofs"][0]["photos"] == []
    shop["imran"].finish_task(cid, "check", {"fine": True})
    engine.run_until_idle()
    assert eng.case(cid)["status"] == "completed"


def test_a_practice_run_needs_no_photo(engine):
    fid, _ = engine.publish({"flow": "round", "steps": {"walk": {"type": "human.task", "params": {
        "assignee": "ravi", "title": "Walk", "points": ["one"], "photo": True}}}})
    cid, _ = engine.start_case(fid, {})
    engine.run_until_idle()
    with pytest.raises(ValueError, match="tick"):
        engine.complete_human(cid, "walk", {}, actor="ravi")
    engine.complete_human(cid, "walk", {}, actor="practice", practice=True)


def test_the_owner_can_finish_it_with_a_photo_of_their_own(shop, engine):  # noqa: F811
    cid = give(shop["imran"], engine, points=[])
    photo = shop["boss"].add_original(cid, None, PNG)
    shop["boss"].finish_task(cid, "do", {})
    engine.run_until_idle()
    assert mine(shop["imran"], cid)["proofs"][0]["photos"] == [photo]


def test_over_http(engine, shop):  # noqa: F811
    boss, ravi = ({"Authorization": "Bearer " + Users(engine).add(A, who, role)} for who, role in (("boss", "owner"), ("ravi", "member")))
    srv, base = serve(Api(engine, token="t0ken").handler())
    try:
        code, made = call(base, "POST", "/jobs", {"who": "ravi", "what": "Open the hall", "points": ["Lights on"], "photo": True, "send_id": "send-http-1"}, boss)
        assert code == 201
        engine.run_until_idle()
        case = f"/cases/{made['case_id']}"
        code, why = call(base, "POST", case + "/steps/do/finish", {}, ravi)
        assert code == 400 and "tick every point" in why and json.loads(why)["missing"] == {"points": [1], "photo": True}
        assert call(base, "POST", case + "/steps/do/tick", {"n": 1, "done": True}, ravi)[0] == 200
        code, page = call(base, "GET", "/app/data", None, ravi)
        assert page["stuck"][0]["proof"]["points"][0]["by"]["name"] == "Ravi Kumar"
        assert call(base, "POST", case + "/originals", {"content": PNG}, ravi)[0] in (200, 201)
        assert call(base, "POST", case + "/steps/do/finish", {}, ravi)[0] == 200
    finally:
        srv.shutdown()
