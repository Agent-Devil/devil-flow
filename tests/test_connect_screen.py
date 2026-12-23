"""Connecting a live flow to what starts it: only our engineer, only the fields the design has."""
import datetime as dt

import pytest

from devil_flow.connect_screen import _first, _kind, _ways
from devil_flow.discovery.when import IST
from devil_flow.intake import Doors, check_door, clean
from devil_flow.schedule import Timers

from test_api import call
from test_design_screen import site as designs  # noqa: F401 - fixture
from test_handover import engine, world  # noqa: F401 - fixtures

LEAD = {"name": "Meera", "email": "meera@example.com", "phone": "+910000000101", "message": "Bulk order"}


@pytest.fixture
def live(designs, monkeypatch):  # noqa: F811
    """A lead flow that farhan let go live, in a company the interviews know."""
    import test_design_screen as t
    from devil_flow.access import Users
    from devil_flow.api import Api
    from devil_flow.discovery import sample
    engine, h, _, press, draft = designs  # noqa: F811
    h.discovery.set_company(sample.COMPANY, [{k: v for k, v in p.items() if k != "script"} for p in sample.PEOPLE], sample.HOURLY_COST)
    d = {"proposal_id": draft()["proposal_id"]}
    d["seen"] = h.desk.get("kaveri", d["proposal_id"])["fingerprint"]
    assert press("farhan", "approve", d)[0] == 200
    users = Users(engine)
    key = {"dev": users.add("kaveri", "dev", "engineer"), "nandini": users.add("kaveri", "nandini", "owner"),
           "asha": users.add("kaveri", "asha", "member"), "far_dev": users.add("zenith", "dev", "engineer")}
    srv, base = t.serve(Api(engine, token="t0ken").handler())

    def go(who, method, path, body=None):
        return call(base, method, path, body, headers={"Authorization": f"Bearer {key.get(who, who)}"})
    yield engine, h, d["proposal_id"], go
    srv.shutdown()


def running(go):
    [r] = go("dev", "GET", "/app/data")[1]["company"]["running"]
    return r


def test_a_website_entry_runs_the_new_flow(live):
    engine, h, pid, go = live  # noqa: F811
    r = running(go)
    assert r["ways"] == ["web", "people"] and r["started_by"] == [] and "why" not in r
    assert [(f["name"], f["kind"]) for f in r["fields"]] == [("name", "text"), ("email", "email"), ("phone", "phone"), ("message", "long")]
    code, res = go("dev", "POST", "/app/connect/web", {"proposal_id": pid, "title": "Enquiry", "made_up_id": True, "optional": ["message"]})
    assert code == 200 and res["key"].startswith("dfi_")
    assert running(go)["started_by"] == ["The website"] and res["key"] not in str(go("dev", "GET", "/app/data"))
    assert go(res["key"], "POST", "/intake", {**LEAD, "email": ""})[0] == 400  # not marked as optional
    assert go(res["key"], "POST", "/intake", {k: v for k, v in LEAD.items() if k != "message"})[0] == 200
    engine.run_until_idle()
    [case] = engine.for_tenant("kaveri").cases()
    assert case["status"] == "waiting" and h.desk.get("kaveri", pid)["published"]["flow"] == case["flow_id"]
    # connecting it again changes the form and keeps the key
    assert go("dev", "POST", "/app/connect/web", {"proposal_id": pid, "title": "Enquiry", "made_up_id": True})[1]["key"] is None


def test_staff_get_a_form(live):
    engine, _, pid, go = live  # noqa: F811
    assert go("dev", "POST", "/app/connect/people", {"proposal_id": pid, "title": "New lead", "made_up_id": True})[0] == 200
    [form] = go("asha", "GET", "/app/data")[1]["forms"]
    assert form["title"] == "New lead"
    assert go("asha", "POST", "/app/submit", {"door": form["door"], "values": LEAD})[0] == 201


def test_only_our_engineer_and_only_what_fits(live):
    _, _, pid, go = live
    good = {"proposal_id": pid, "title": "Enquiry", "made_up_id": True}
    for who in ("nandini", "asha"):
        assert go(who, "POST", "/app/connect/web", good)[0] == 403
        assert "running" not in str(go(who, "GET", "/app/data")[1]["company"])
    assert go("far_dev", "POST", "/app/connect/web", good)[0] == 400
    for way, body in (("web", {**good, "title": " "}), ("web", {**good, "optional": ["config"]}), ("web", {**good, "optional": "x"}),
                      ("web", {**good, "made_up_id": None}),
                      ("timer", {**good, "every_minutes": 60}), ("fax", good), ("web", {"proposal_id": "prop_0", "title": "x"})):
        assert go("dev", "POST", f"/app/connect/{way}", body)[0] == 400, (way, body)


def test_a_real_number_is_asked_for_and_runs_once(live):
    engine, _, pid, go = live  # noqa: F811
    code, res = go("dev", "POST", "/app/connect/web", {"proposal_id": pid, "title": "Orders", "made_up_id": False})
    assert code == 200 and res["fields"][0] == "lead_id"
    assert go(res["key"], "POST", "/intake", LEAD)[0] == 400  # no number, so nothing is made up
    for _ in range(2):
        assert go(res["key"], "POST", "/intake", {**LEAD, "lead_id": "O-310"})[0] == 200
    [case] = engine.for_tenant("kaveri").cases()
    assert case["case_key"] == "O-310" and engine.case(case["case_id"])["trigger"]["lead_id"] == "O-310"


def test_two_flows_never_share_a_door(live):
    engine, h, pid, go = live  # noqa: F811
    doc, start = h.desk.get("kaveri", pid), "send_customer_dispatch_updates_on_"
    keys = []
    for end in ("whatsapp", "email"):
        flow = {**doc["design"]["flow"], "flow": start + end}
        engine.for_tenant("kaveri").publish(flow, by="farhan")
        doc["published"] = {"flow": start + end, "version": 1}
        h.desk._save(doc, "test", "test")
        keys.append(go("dev", "POST", "/app/connect/web", {"proposal_id": pid, "title": end, "made_up_id": True})[1]["key"])
    assert all(keys) and len(Doors(engine).list("kaveri")) == 2
    assert Doors(engine).by_key(keys[0])["doc"]["flow"] == start + "whatsapp"


def design(example, key="=trigger.id"):
    return {"trigger_example": example, "trigger_fields": [{"name": k, "meaning": k} for k in example], "flow": {"case_key": key}}


def test_which_ways_fit_a_design():
    assert _ways(design({"since": "x", "until": "y"}))["ways"] == ["timer"]
    assert _ways(design({"id": "A-1", "years": 3}))["fields"] == [{"name": "years", "label": "years", "kind": "number"}]
    assert "items" in _ways(design({"id": "A-1", "items": [1]}))["why"]
    assert _ways(design({"id": "A-1", "x": "1"}, "=trigger.id + trigger.x"))["ways"] == []
    assert _ways(design({"id": "A-1"}))["ways"] == []


def test_a_daily_timer_runs_at_the_time_it_was_given():
    now = dt.datetime(2026, 12, 23, 22, 0, tzinfo=IST).timestamp()
    assert _first(now, 1440, "07:00") == "2026-12-23T07:00:00+05:30"  # so the first run is tomorrow at 7
    assert _first(now, 60, "23:30") == "2026-12-23T22:30:00+05:30"
    for wrong in (None, "7", "25:00", "seven"):
        with pytest.raises(ValueError):
            _first(now, 60, wrong)


def test_the_screen_sets_a_timer(live):
    """The lead flow again, dressed up as one that starts from a timer."""
    engine, h, pid, go = live  # noqa: F811
    p = h.desk.get("kaveri", pid)
    p["design"]["trigger_example"] = {"window": "2026-12-22T01:30Z"}
    h.desk._save(p, "test", "test")
    assert running(go)["ways"] == ["timer"]
    good = {"proposal_id": pid, "every_minutes": 1440, "at": "07:00"}
    for wrong in ({"every_minutes": 1}, {"every_minutes": "60"}, {"every_minutes": 7.5}, {"at": ""}):
        assert go("dev", "POST", "/app/connect/timer", {**good, **wrong})[0] == 400, wrong
    assert go("dev", "POST", "/app/connect/timer", good)[0] == 200
    [t] = Timers(engine).list("kaveri")
    assert dt.datetime.fromtimestamp(t["next_from"], IST).strftime("%H:%M") == "07:00"
    assert t["next_from"] + t["every_s"] > engine.clock.now() and running(go)["started_by"] == ["A timer, every 1440 minutes"]


def test_connecting_a_timer_again_skips_no_time(live):
    engine, h, pid, go = live  # noqa: F811
    p = h.desk.get("kaveri", pid)
    p["design"]["trigger_example"] = {"window": "2026-12-22T01:30Z"}
    h.desk._save(p, "test", "test")

    def connect(**body):
        code, res = go("dev", "POST", "/app/connect/timer", {"proposal_id": pid, **body})
        [t] = Timers(engine).list("kaveri")
        assert code == 200 and res["from"] == t["next_from"]
        return res, t
    assert go("dev", "POST", "/app/connect/timer", {"proposal_id": pid})[0] == 400  # there is no timer to update yet
    _, first = connect(every_minutes=60, at="10:30")
    engine.clock.advance(3 * 3600)  # three hours are owed
    profile = h.discovery._get("handover")["profile"]
    profile["people"]["farhan"]["address"] = "+910000000999"
    h.set_up(profile)
    for body in ({}, {"every_minutes": 60, "at": "10:30"}, {"every_minutes": 60, "at": "07:30"}):  # all the same times
        res, t = connect(**body)
        assert t["next_from"] == first["next_from"] and res["left_out_from"] is None and "+910000000999" in t["config"]
    Timers(engine).pause("kaveri", first["name"])
    assert not connect()[1]["active"]
    res, t = connect(every_minutes=1440, at="07:00")  # really different: what is left out is said
    assert (res["left_out_from"] == first["next_from"]) is (t["next_from"] > first["next_from"])
    res, t2 = connect(every_minutes=60, at="07:00")
    assert t2["next_from"] > t["next_from"] and res["left_out_from"] == t["next_from"]


def test_a_number_arrives_as_a_number():
    f = [{"name": "years", "label": "Years", "kind": "number", "required": False, "max": 30}]
    assert clean(f, {"years": "3"}) == {"years": 3} and clean(f, {"years": 2.5}) == {"years": 2.5} and clean(f, {}) == {"years": ""}
    with pytest.raises(ValueError):
        clean(f, {"years": "three"})
    assert _kind("ok", True) is None and _kind("order_id", "9100000000") == "text"


def test_a_door_that_takes_its_own_number_must_ask_for_it():
    door = {"kind": "web", "flow": "f", "title": "t", "id_field": "order_id", "own_id": True}
    for fields in ([{"name": "note"}], [{"name": "order_id"}]):
        with pytest.raises(ValueError):
            check_door({**door, "fields": fields})
    assert check_door({**door, "fields": [{"name": "order_id", "required": True}]})["own_id"]
