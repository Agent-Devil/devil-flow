"""Leads for CRMs with their own words, and answers that say "fine" about a lead that was refused (http.post, lead_followup)."""
import json

import pytest
from test_first_flows import LEAD, Runner, world  # noqa: F401 - world is a fixture
from test_outgoing import last_error, run

from devil_flow import demo

ZOHO = {"auth_as": "Authorization: Zoho-oauthtoken {key}",
        "names": {"name": "Last_Name", "email": "Email", "phone": "Phone", "source": "Lead_Source", "note": "Description"},
        "always": {"Company": "Website"}, "shape": {"data": ["{fields}"], "duplicate_check_fields": ["Email"]},
        "accepted": {"field": "data.0.status", "values": ["success"], "refused": ["error"], "why": "data.0.message"}}
HUBSPOT = {"names": {"name": "firstname", "source": None, "note": "message"}, "shape": {"properties": "{fields}"}, "accepted": {"field": "id"}}


@pytest.fixture
def crm(monkeypatch):
    """A CRM that notes what it is sent and gives the answers in `says`."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading

    class H(BaseHTTPRequestHandler):
        got, says = [], (200, {})

        def do_POST(self):
            H.got.append((self.headers["Authorization"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(H.says[0])
            self.end_headers()
            self.wfile.write(H.says[1] if isinstance(H.says[1], bytes) else json.dumps(H.says[1]).encode())

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    H.url = f"http://127.0.0.1:{srv.server_port}/leads"
    yield H
    srv.shutdown()
    srv.server_close()


def lead(engine, clock, world, crm, settings, **trigger):
    r = Runner(engine, clock, world)
    config = demo.config(world)
    config["crm"] = {"contacts_url": crm.url, **settings}
    cid, _ = engine.start_case("lead_followup", {**LEAD, **trigger}, tenant=demo.TENANT, config=config)
    r.run()
    return r, cid


def test_a_lead_for_zoho(engine, clock, world, crm):
    crm.says = (200, {"data": [{"code": "SUCCESS", "status": "success", "message": "record added", "details": {"id": "1"}}]})
    r, cid = lead(engine, clock, world, crm, ZOHO, phone="")
    assert r.steps(cid)["crm"] == "done"
    (key, sent), = crm.got
    assert key == "Zoho-oauthtoken practice-crm_token"
    assert sent == {"data": [{"Company": "Website", "Last_Name": "Meera", "Email": "meera@example.com", "Lead_Source": "website",
                              "Description": "Bulk order"}], "duplicate_check_fields": ["Email"]}  # no empty Phone


def test_a_lead_for_hubspot(engine, clock, world, crm):
    crm.says = (201, {"id": "77", "properties": {}})
    r, cid = lead(engine, clock, world, crm, HUBSPOT)
    assert r.steps(cid)["crm"] == "done"
    assert crm.got[0][1] == {"properties": {"firstname": "Meera", "email": "meera@example.com", "phone": "+910000000101", "message": "Bulk order"}}


def test_a_lead_refused_inside_a_good_answer_goes_to_a_person(engine, clock, world, crm):
    crm.says = (207, {"data": [{"code": "INVALID_DATA", "status": "error", "message": "invalid data for meera@example.com", "details": {}}]})
    r, cid = lead(engine, clock, world, crm, ZOHO)
    assert r.steps(cid)["crm"] == "needs_human" and len(crm.got) == 1
    e = last_error(engine, cid)
    assert "refused" in e["error"] and "invalid data" in e["error"] and "meera@" not in e["error"] and e["not_applied"] is True


@pytest.mark.parametrize("answer", [{"queued": True}, b"<html>Sign in</html>", {"data": []}])
def test_an_answer_without_the_word_is_not_taken_for_a_yes(engine, clock, world, crm, answer):
    crm.says = (200, answer)
    r, cid = lead(engine, clock, world, crm, ZOHO)
    assert r.steps(cid)["crm"] == "needs_human" and len(crm.got) == 1
    assert "nobody knows" in last_error(engine, cid)["error"] and not last_error(engine, cid).get("not_applied")


def test_one_field_in_its_own_place(engine, crm):
    cid = run(engine, "http.post", {"url": crm.url, "json": {"email": "a@example.com", "name": "A", "age": 0},
                                    "json_shape": {"inputs": [{"id": "{email}", "idProperty": "email", "properties": "{fields}"}]}})
    assert engine.case(cid)["status"] == "completed"
    assert crm.got[0][1] == {"inputs": [{"id": "a@example.com", "idProperty": "email", "properties": {"email": "a@example.com", "name": "A", "age": 0}}]}


def test_a_wrong_shape_is_said_before_anything_is_sent(engine, crm):
    cid = run(engine, "http.post", {"url": crm.url, "json": {"name": "A"}, "json_shape": {"id": "{mail}"}})
    assert engine.case(cid)["status"] == "blocked" and crm.got == [] and "{mail}" in last_error(engine, cid)["error"]
    with pytest.raises(Exception, match="accepted needs field"):
        engine.publish({"flow": "f", "steps": {"s": {"type": "http.post", "params": {"url": "https://x.example", "accepted": {"values": [1]}}}}})


@pytest.mark.parametrize("accepted, said, ends", [
    ({}, False, "sure"), ({}, 0, "unsure"), ({}, 7, "done"), ({"values": ["success"]}, "SUCCESS", "done"), ({"values": [True]}, "true", "done"),
    ({"values": ["success"]}, "queued", "unsure"), ({"values": ["success"], "refused": ["Error"]}, "error", "sure"),
    ({"values": [False]}, False, "done"), ({"values": [0]}, 0, "done")])
def test_what_counts_as_a_yes_a_sure_no_and_neither(engine, crm, accepted, said, ends):
    crm.says = (200, {"ok": said, "error": "bad"})
    cid = run(engine, "http.post", {"url": crm.url, "json": {"name": "A"}, "accepted": {"field": "ok", **accepted}})
    assert engine.case(cid)["status"] == ("completed" if ends == "done" else "needs_human") and len(crm.got) == 1
    if ends != "done":
        assert bool(last_error(engine, cid).get("not_applied")) == (ends == "sure")
