"""The same engine runs flows that have nothing to do with bills: a marketing post, a sales lead and a
data sync. The practice world (devil_flow/practice.py) stands in for Instagram, the CRM, the shop and the
data warehouse, so the flows run end to end with no real account."""
import json
import os

import pytest

from devil_flow import ApprovalError
from devil_flow.practice import PracticeServer
from devil_flow.security import sign

FLOWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows")

PEOPLE = {"asha": {"address": "+910000000011", "channel": "console"},
          "brand_manager": {"address": "+910000000012", "channel": "console"},
          "marketing_head": {"address": "+910000000013", "channel": "console"},
          "ravi": {"address": "+910000000014", "channel": "console"},
          "ops": {"address": "+910000000015", "channel": "console"},
          "sales_group": {"address": "+910000000016", "channel": "console"}}


def load(name):
    with open(os.path.join(FLOWS, name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture
def world():
    srv = PracticeServer().start()
    yield srv
    srv.stop()


def cfg(world, **extra):
    return {"people": PEOPLE, **world.config(), **extra}


def test_instagram_post_needs_approval_and_publishes_once(engine, world):
    engine.secrets.put("brand", "instagram_token", "ig-practice-token")
    fid, _ = engine.publish(load("instagram_post"))
    cid, _ = engine.start_case(fid, {"post_id": "P-1", "caption": "Diwali offer: 20% off #festive",
                                     "image_url": "https://cdn.example.com/p1.jpg", "submitted_by": "asha"},
                               tenant="brand", config=cfg(world))
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "waiting"
    assert world.world.ig_containers == {}  # nothing goes out before approval
    a = engine.approvals(cid, "pending")[0]
    with pytest.raises(ApprovalError):  # the writer cannot approve their own post
        engine.decide(a["approval_id"], "asha", "approve", sign(a["approval_id"], "approve"))
    engine.decide(a["approval_id"], "brand_manager", "approve", sign(a["approval_id"], "approve"))
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"
    media = world.world.ig_media[world.config()["instagram"]["account_id"]]
    assert len(media) == 1 and media[0]["caption"].startswith("Diwali")
    assert engine.state(cid).outputs["publish"]["json"]["id"] == media[0]["id"]
    assert engine.verify_chain(cid)[0]


def test_instagram_bad_draft_goes_back_to_writer_then_rejected(engine, world):
    fid, _ = engine.publish(load("instagram_post"))
    cid, _ = engine.start_case(fid, {"post_id": "P-2", "caption": "", "image_url": "http://insecure/p.jpg",
                                     "submitted_by": "asha"}, tenant="brand", config=cfg(world))
    engine.run_until_idle()
    assert {t["step_id"]: t["status"] for t in engine.tasks(cid)}["fix"] == "waiting"
    engine.complete_human(cid, "fix", {"caption": "New launch", "image_url": "https://cdn.example.com/p2.jpg"},
                          actor="asha")
    engine.run_until_idle()
    a = engine.approvals(cid, "pending")[0]
    engine.decide(a["approval_id"], "brand_manager", "reject", sign(a["approval_id"], "reject"), note="off brand")
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"
    assert world.world.ig_media == {}
    assert engine.state(cid).outputs["tell_rejected"]["to"] == PEOPLE["asha"]["address"]


def test_lead_added_to_crm_once_and_repeat_enquiry_stops(engine, world):
    engine.secrets.put("shop", "crm_token", "crm-practice-token")
    fid, _ = engine.publish(load("lead_followup"))
    c = cfg(world, sales={"owner": "ravi", "channel": "sales_group"})
    c1, _ = engine.start_case(fid, {"lead_id": "L-1", "name": " Meera ", "email": "Meera@Example.com ",
                                    "phone": "+919800000001", "message": "Bulk order"}, tenant="shop", config=c)
    engine.run_until_idle()
    engine.complete_human(c1, "call", {"outcome": "called, quote sent"}, actor="ravi")
    engine.run_until_idle()
    assert engine.case(c1)["status"] == "completed"
    assert [x["email"] for x in world.world.contacts.values()] == ["meera@example.com"]
    # the same person fills the form again: no second CRM record, a person decides
    c2, _ = engine.start_case(fid, {"lead_id": "L-2", "name": "Meera", "email": "meera@example.com",
                                    "phone": "+919800000001"}, tenant="shop", config=c)
    engine.run_until_idle()
    assert engine.case(c2)["status"] != "completed"
    assert len(world.world.contacts) == 1


def test_data_sync_sends_each_window_once_even_through_outages(engine, world, clock):
    for name in ("shop_token", "warehouse_token"):
        engine.secrets.put("acme", name, name + "-value")
    fid, _ = engine.publish(load("data_sync"))
    trig = {"window": "2026-12-22T10", "since": "2026-12-22T10:00", "until": "2026-12-22T11:00"}
    expected = world.world.orders(trig["since"], trig["until"])
    world.world.faults.append({"path": "/db/", "status": 503, "times": 2})  # the warehouse is down for a bit
    cid, _ = engine.start_case(fid, trig, tenant="acme", config=cfg(world))
    for _ in range(10):
        engine.run_until_idle()
        if engine.case(cid)["status"] == "completed":
            break
        clock.advance(3600)
    assert engine.case(cid)["status"] == "completed"
    out = engine.state(cid).outputs
    assert out["batch"]["count"] == len(expected)
    assert out["batch"]["total"] == pytest.approx(sum(o["total"] for o in expected))
    _, created = engine.start_case(fid, trig, tenant="acme", config=cfg(world))  # same window again
    engine.run_until_idle()
    assert created is False
    assert len(world.world.tables["orders"]) == len(expected)
