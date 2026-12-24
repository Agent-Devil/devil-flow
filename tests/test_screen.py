"""The approval screen: what each person sees, and that it gives nobody extra power."""
import base64
import hashlib
import importlib.util
import os
import re
import urllib.request

import pytest

from devil_flow import screen
from devil_flow.access import Users
from devil_flow.api import Api
from devil_flow.practice import PracticeServer

from test_api import call, serve

GATE = {"type": "approval.gate", "params": {
    "amount": "=trigger.amount", "message": "Pay {{ trigger.id }}?", "facts": {"vendor": "=trigger.vendor"},
    "policy": {"bands": [{"up_to": 100, "approvers": ["asha"]}, {"up_to": None, "approvers": ["asha", "ravi"], "quorum": 2}]}}}
PAY = {"flow": "pay", "case_key": "=trigger.id", "steps": {"gate": GATE}}
CHECK = {"flow": "check_bill", "case_key": "=trigger.id", "steps": {"look": {"type": "human.task", "params": {
    "assignee": "accountant", "title": "Check {{ trigger.id }}", "instructions": "GSTIN is not valid"}}}}
CONFIG = {"people": {p: {"address": p, "channel": "console"} for p in ("asha", "ravi", "accountant")}}


@pytest.fixture
def site(engine):
    engine.publish(PAY)
    engine.publish(CHECK)
    users = Users(engine)
    keys = {"asha": users.add("kaveri", "asha", "owner"), "ravi": users.add("kaveri", "ravi", "manager"),
            "viewer": users.add("kaveri", "viewer", "viewer"), "other": users.add("zenith", "asha", "owner")}
    for who in ("ravi", "viewer"):
        for flow in ("pay", "check_bill"):
            users.open_flow("kaveri", flow, who, "asha")
    srv, base = serve(Api(engine, token="t0ken").handler())
    as_ = {who: {"Authorization": f"Bearer {key}"} for who, key in keys.items()}

    def start(flow, id_, amount=50, tenant="kaveri"):
        cid, _ = engine.start_case(flow, {"id": id_, "amount": amount, "vendor": "<b>Nandi</b>"}, tenant=tenant, config=CONFIG)
        engine.run_until_idle()
        return cid

    yield engine, base, as_, start
    srv.shutdown()


def see(base, who):
    code, d = call(base, "GET", "/app/data", headers=who)
    assert code == 200
    return d


def test_the_page_is_public_but_the_data_is_not(site):
    _, base, _, start = site
    start("pay", "SECRET-1")
    with urllib.request.urlopen(base + "/app") as r:
        page, headers = r.read().decode(), r.headers
    assert "SECRET-1" not in page
    # the policy allows exactly the script and style on the page
    for tag in ("script", "style"):
        body = re.search(rf"<{tag}>(.*?)</{tag}>", page, re.S)[1]
        digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in headers["Content-Security-Policy"]
    assert "innerHTML" not in page
    assert call(base, "GET", "/app/data")[0] == 401
    assert call(base, "GET", "/app/data", headers={"Authorization": "Bearer dfu_wrong"})[0] == 401


def test_a_small_payment_goes_from_waiting_to_finished(site):
    engine, base, as_, start = site
    start("pay", "B1")
    d = see(base, as_["asha"])
    assert [a["message"] for a in d["mine"]] == ["Pay B1?"] and d["others"] == []
    assert d["mine"][0]["facts"]["vendor"] == "<b>Nandi</b>"
    assert see(base, as_["ravi"])["others"][0]["waiting_for"] == ["asha"]
    assert call(base, "POST", f"/approvals/{d['mine'][0]['approval_id']}/decide", {"decision": "approve"}, as_["asha"])[0] == 200
    engine.run_until_idle()
    d = see(base, as_["asha"])
    assert d["mine"] == [] and [(x["result"], x["by"]) for x in d["done"]] == [("approved", ["asha"])]


def test_a_big_payment_shows_who_is_still_missing(site):
    _, base, as_, start = site
    start("pay", "B2", amount=500)
    a = see(base, as_["asha"])["mine"][0]
    assert a["needed"] == 2 and a["waiting_for"] == ["ravi"]
    call(base, "POST", f"/approvals/{a['approval_id']}/decide", {"decision": "approve"}, as_["asha"])
    assert see(base, as_["asha"])["others"][0]["waiting_for"] == ["ravi"]
    assert see(base, as_["ravi"])["mine"][0]["approved_by"] == ["asha"]


def test_a_rejection_shows_the_reason(site):
    engine, base, as_, start = site
    start("pay", "B3")
    a = see(base, as_["asha"])["mine"][0]
    call(base, "POST", f"/approvals/{a['approval_id']}/decide", {"decision": "reject", "note": "wrong price"}, as_["asha"])
    engine.run_until_idle()
    done = see(base, as_["asha"])["done"][0]
    assert (done["result"], done["note"], done["by"]) == ("rejected", "wrong price", ["asha"])


def test_a_task_for_a_person_says_who_has_it_and_why(site):
    _, base, as_, start = site
    start("check_bill", "B4")
    s = see(base, as_["asha"])["stuck"]
    assert [(x["title"], x["with"], x["why"]) for x in s] == [("Check B4", "accountant", "GSTIN is not valid")]


def test_the_button_to_finish_a_task_is_only_for_the_person_who_has_it(site):
    engine, base, as_, start = site
    start("check_bill", "B-7")
    for who, may in (("accountant", True), ("eve", False)):
        key = {"Authorization": "Bearer " + Users(engine).add("kaveri", who, "member")}
        Users(engine).open_flow("kaveri", "check_bill", who, "asha")
        (task,) = see(base, key)["stuck"]
        assert ("finish" in task) == may, who
        assert call(base, "POST", f"/cases/{task['case_id']}/steps/look/finish", {"output": {}}, key)[0] == (200 if may else 403)
        if may:
            engine.run_until_idle()
            start("check_bill", "B-8")


def test_a_viewer_can_look_but_gets_no_buttons(site):
    _, base, as_, start = site
    start("pay", "B5")
    d = see(base, as_["viewer"])
    assert d["mine"] == [] and len(d["others"]) == 1 and d["me"]["can_approve"] is False


def test_another_client_sees_nothing(site):
    _, base, as_, start = site
    start("pay", "B6")
    start("check_bill", "B7")
    d = see(base, as_["other"])
    assert [d[k] for k in ("mine", "others", "stuck", "done", "working")] == [[], [], [], [], 0]


def test_the_demo_publishes_an_approved_post_to_the_practice_instagram(tmp_path):
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "screen_demo.py")
    spec = importlib.util.spec_from_file_location("screen_demo", path)
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    world = PracticeServer().start()
    try:
        engine, keys, _ = demo.build(str(tmp_path), world)
        manager = Users(engine).login(keys["brand_manager"])
        d = screen.data(manager)
        assert len(d["mine"]) == len(demo.POSTS) - 1 and [s["with"] for s in d["stuck"]] == ["asha"]
        assert world.world.ig_containers == {}
        manager.decide(d["mine"][0]["approval_id"], "approve")
        engine.run_until_idle()
        assert sum(len(m) for m in world.world.ig_media.values()) == 1
        assert [x["result"] for x in screen.data(manager)["done"]] == ["approved"]
    finally:
        world.stop()


def test_steps_stopped_for_the_same_reason_are_one_card(engine, site, registry):
    from devil_flow import FunctionStep
    from devil_flow.errors import PermanentError
    _, base, as_, start = site
    key = {"right": False}

    def book(ctx, p):
        if not key["right"]:
            raise PermanentError(f"HTTP 401: not allowed for {p['n']}" if p["n"] != "odd" else "no such price list")
        return {}
    registry.add(FunctionStep("x.book", book, side_effect="write", connector="x", params={"n": {"type": "string"}}))
    engine.publish({"flow": "orders", "case_key": "=trigger.id", "steps": {"book": {"type": "x.book", "params": {"n": "=trigger.id"}}}})
    for n in ("a1", "a2", "a3", "odd"):
        start("orders", n)
    d = see(base, as_["asha"])
    g, = d["together"]
    assert (g["flow"], g["step"], g["count"]) == ("orders", "book", 3) and "steps" not in g
    assert sorted(s["group"] or "" for s in d["stuck"]) == ["", g["group"], g["group"], g["group"]]
    assert see(base, as_["viewer"])["together"] == [] and see(base, as_["other"])["together"] == []
    key["right"] = True
    assert call(base, "POST", f"/stopped/{g['group']}/retry", {"note": "new key"}, as_["asha"])[1] == {"sent": 3, "left": 0}
    engine.run_until_idle()
    d = see(base, as_["asha"])
    assert d["together"] == [] and [s["why"] for s in d["stuck"]] == ["no such price list"]
