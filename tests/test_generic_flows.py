"""The same engine runs flows that have nothing to do with bills: a marketing post, a sales lead and a
data sync. A small local HTTP server stands in for Instagram, the CRM, the shop and the data warehouse."""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from devil_flow import ApprovalError

from devil_flow.security import sign

FLOWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows")
ORDERS = [{"id": "o1", "total": 499.0}, {"id": "o2", "total": 1250.5}, {"id": "o3", "total": 80.0}]


def load(name):
    with open(os.path.join(FLOWS, name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture
def fake_apis():
    calls = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _reply(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            calls.append(("GET", self.path, None, dict(self.headers)))
            self._reply(200, {"orders": ORDERS})

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(("POST", self.path, data, dict(self.headers)))
            self._reply(201, {"id": f"r{len(calls)}"})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", calls
    srv.shutdown()


PEOPLE = {"asha": {"address": "+910000000011", "channel": "console"},
          "brand_manager": {"address": "+910000000012", "channel": "console"},
          "marketing_head": {"address": "+910000000013", "channel": "console"},
          "ravi": {"address": "+910000000014", "channel": "console"},
          "ops": {"address": "+910000000015", "channel": "console"},
          "sales_group": {"address": "+910000000016", "channel": "console"}}


def approve_all(engine, case_id, approver):
    for a in engine.approvals(case_id, "pending"):
        engine.decide(a["approval_id"], approver, "approve", sign(a["approval_id"], "approve"))
    engine.run_until_idle()


def test_instagram_post_needs_approval_and_publishes_once(engine, fake_apis):
    base, calls = fake_apis
    engine.secrets.put("brand", "instagram_token", "ig-test-token")
    fid, _ = engine.publish(load("instagram_post"))
    cfg = {"people": PEOPLE, "instagram": {"publish_url": base + "/ig/media"}}
    cid, _ = engine.start_case(fid, {"post_id": "P-1", "caption": "Diwali offer: 20% off #festive",
                                     "image_url": "https://cdn.example.com/p1.jpg", "submitted_by": "asha"},
                               tenant="brand", config=cfg)
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "waiting"
    assert calls == []  # nothing goes out before approval
    a = engine.approvals(cid, "pending")[0]
    with pytest.raises(ApprovalError):  # the writer cannot approve their own post
        engine.decide(a["approval_id"], "asha", "approve", sign(a["approval_id"], "approve"))
    approve_all(engine, cid, "brand_manager")
    assert engine.case(cid)["status"] == "completed"
    posts = [c for c in calls if c[0] == "POST"]
    assert len(posts) == 1 and posts[0][2]["caption"].startswith("Diwali")
    assert posts[0][3]["Authorization"] == "Bearer ig-test-token"
    assert engine.verify_chain(cid)[0]


def test_instagram_bad_draft_goes_back_to_writer(engine, fake_apis):
    base, calls = fake_apis
    fid, _ = engine.publish(load("instagram_post"))
    cfg = {"people": PEOPLE, "instagram": {"publish_url": base + "/ig/media"}}
    cid, _ = engine.start_case(fid, {"post_id": "P-2", "caption": "", "image_url": "http://insecure/p.jpg",
                                     "submitted_by": "asha"}, tenant="brand", config=cfg)
    engine.run_until_idle()
    assert {t["step_id"]: t["status"] for t in engine.tasks(cid)}["fix"] == "waiting"
    engine.complete_human(cid, "fix", {"caption": "New launch", "image_url": "https://cdn.example.com/p2.jpg"},
                          actor="asha")
    engine.run_until_idle()
    a = engine.approvals(cid, "pending")[0]
    engine.decide(a["approval_id"], "brand_manager", "reject", sign(a["approval_id"], "reject"), note="off brand")
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"
    assert [c for c in calls if c[0] == "POST"] == []
    assert engine.state(cid).outputs["tell_rejected"]["to"] == PEOPLE["asha"]["address"]


def test_lead_added_to_crm_once_and_repeat_enquiry_stops(engine, fake_apis):
    base, calls = fake_apis
    engine.secrets.put("shop", "crm_token", "crm-test-token")
    fid, _ = engine.publish(load("lead_followup"))
    cfg = {"people": PEOPLE, "crm": {"contacts_url": base + "/crm/contacts"},
           "sales": {"owner": "ravi", "channel": "sales_group"}}
    c1, _ = engine.start_case(fid, {"lead_id": "L-1", "name": " Meera ", "email": "Meera@Example.com ",
                                    "phone": "+919800000001", "message": "Bulk order"}, tenant="shop", config=cfg)
    engine.run_until_idle()
    engine.complete_human(c1, "call", {"outcome": "called, quote sent"}, actor="ravi")
    engine.run_until_idle()
    assert engine.case(c1)["status"] == "completed"
    assert [c[2]["email"] for c in calls if c[0] == "POST"] == ["meera@example.com"]
    # the same person fills the form again: no second CRM record, a person decides
    c2, _ = engine.start_case(fid, {"lead_id": "L-2", "name": "Meera", "email": "meera@example.com",
                                    "phone": "+919800000001"}, tenant="shop", config=cfg)
    engine.run_until_idle()
    assert engine.case(c2)["status"] != "completed"
    assert len([c for c in calls if c[0] == "POST"]) == 1


def test_data_sync_sends_each_window_once(engine, fake_apis):
    base, calls = fake_apis
    for name in ("shop_token", "warehouse_token"):
        engine.secrets.put("acme", name, name + "-value")
    fid, _ = engine.publish(load("data_sync"))
    cfg = {"people": PEOPLE, "shop": {"orders_url": base + "/orders"},
           "warehouse": {"ingest_url": base + "/warehouse/ingest"}}
    trig = {"window": "2026-12-22T10", "since": "2026-12-22T10:00", "until": "2026-12-22T11:00"}
    cid, _ = engine.start_case(fid, trig, tenant="acme", config=cfg)
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"
    out = engine.state(cid).outputs
    assert out["batch"]["count"] == 3 and out["batch"]["total"] == pytest.approx(1829.5)
    _, created = engine.start_case(fid, trig, tenant="acme", config=cfg)  # same window again
    engine.run_until_idle()
    assert created is False
    loads = [c for c in calls if c[0] == "POST"]
    assert len(loads) == 1 and len(loads[0][2]["rows"]) == 3
