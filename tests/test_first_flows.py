"""What happens when things go wrong in the three first flows: Instagram approvals, data syncing, lead follow-up.
The normal runs are in test_generic_flows.py. The practice world stands in for every outside system."""
import json

import pytest

from devil_flow import demo
from devil_flow.practice import PracticeServer
from devil_flow.security import sign

HOUR = {"window": "2026-12-23T10", "since": "2026-12-23T10:00", "until": "2026-12-23T11:00"}
LEAD = {"lead_id": "L-1", "name": "Meera", "email": "meera@example.com", "phone": "+910000000101", "message": "Bulk order"}


@pytest.fixture
def world():
    srv = PracticeServer().start()
    yield srv
    srv.stop()


class Runner:
    def __init__(self, engine, clock, world):
        self.engine, self.clock, self.server, self.world = engine, clock, world, world.world
        demo.prepare(engine)

    def start(self, flow, trigger):
        cid, _ = self.engine.start_case(flow, trigger, tenant=demo.TENANT, config=demo.config(self.server))
        self.run()
        return cid

    def run(self, hours=0, minutes=0):
        self.engine.run_until_idle()
        for _ in range(minutes):
            self.clock.advance(60)
            self.engine.run_until_idle()
        for _ in range(hours):
            self.clock.advance(3600)
            self.engine.run_until_idle()

    def fail(self, path, status=503, times=1):
        self.world.faults.append({"path": path, "status": status, "times": times})

    def steps(self, cid):
        return {t["step_id"]: t["status"] for t in self.engine.tasks(cid)}

    def status(self, cid):
        return self.engine.case(cid)["status"]

    def decide(self, cid, decision="approve", note=None):
        (a,) = self.engine.approvals(cid, "pending")
        self.engine.decide(a["approval_id"], a["approver"], decision, sign(a["approval_id"], decision), note=note)
        self.run()
        return a["approver"]

    def live(self):
        return [m for posts in self.world.ig_media.values() for m in posts]

    def texts(self, kind=None):
        return [m["body"]["text"] for m in self.engine.outbox() if kind in (None, m["body"]["kind"])]


@pytest.fixture
def r(engine, clock, world):
    return Runner(engine, clock, world)


def post(**kw):
    return {"post_id": "P-1", "caption": "New masala", "image_url": "https://cdn.example.com/a.jpg",
            "submitted_by": "asha", **kw}


# ---------------------------------------------------------------------- Instagram approvals

@pytest.mark.parametrize("fix", [{"caption": "x" * 2201}, {"image_url": "still-not-a-link.jpg"}, {}])
def test_a_fix_that_still_breaks_the_rules_never_reaches_the_approver(r, fix):
    cid = r.start("instagram_post", post(image_url="draft.jpg"))
    r.engine.complete_human(cid, "fix", fix, actor="asha")
    r.run()
    assert r.status(cid) == "completed"
    assert r.engine.approvals(cid) == [] and r.live() == []
    assert any("still breaks the rules" in t for t in r.texts("notice"))


def test_a_draft_with_missing_fields_goes_to_the_writer(r):
    cid = r.start("instagram_post", {"post_id": "P-1", "submitted_by": "asha"})
    assert r.steps(cid)["fix"] == "waiting"
    assert "P-1" in r.texts("human_task")[0]  # the message itself says which post


def test_the_brand_managers_own_post_goes_to_the_marketing_head(r):
    cid = r.start("instagram_post", post(submitted_by="brand_manager"))
    assert r.decide(cid) == "marketing_head"
    assert r.status(cid) == "completed" and len(r.live()) == 1


def test_no_answer_goes_to_the_marketing_head_then_to_a_person(r):
    cid = r.start("instagram_post", post())
    r.clock.advance(25 * 3600)
    r.engine.tick()
    assert [a["approver"] for a in r.engine.approvals(cid, "pending")] == ["marketing_head"]
    r.clock.advance(25 * 3600)
    r.engine.tick()
    assert r.status(cid) == "needs_human" and r.live() == []


def test_rejecting_without_a_reason_says_so(r):
    cid = r.start("instagram_post", post())
    r.decide(cid, "reject")
    assert r.live() == []
    assert any(t.endswith("no reason given") for t in r.texts("notice"))


def test_instagram_down_while_preparing_the_post_recovers_alone(r):
    cid = r.start("instagram_post", post())
    r.fail("/instagram/", times=2)
    r.decide(cid)
    r.run(hours=3)
    assert r.status(cid) == "completed" and len(r.live()) == 1


def unclear_publish(r, status_after):
    """The publish call gets no clear answer; afterwards Instagram gives the container this status."""
    cid = r.start("instagram_post", post())
    r.fail(f"/instagram/v1/{r.server.config()['instagram']['account_id']}/media_publish")
    r.decide(cid)
    container = r.world.ig_containers[r.engine.state(cid).outputs["container"]["json"]["id"]]
    if status_after == "PUBLISHED":  # it had gone out; only the answer was lost
        container["published_as"] = "igm_lost"
        r.world.ig_media["account"] = [{"id": "igm_lost"}]
    else:
        container["status"] = status_after
    return cid, container


def publish_calls(r):
    return sum(q["path"].endswith("/media_publish") for q in r.world.log)


def test_a_publish_whose_answer_was_lost_is_not_sent_again(r):
    cid, _ = unclear_publish(r, "PUBLISHED")
    r.run(hours=2)
    assert r.status(cid) == "completed" and publish_calls(r) == 1 and len(r.live()) == 1
    assert any(t.endswith("is live on Instagram.") for t in r.texts("notice"))


def test_a_publish_that_did_not_happen_is_sent_again(r):
    cid, _ = unclear_publish(r, "FINISHED")
    r.run(hours=2)
    assert r.status(cid) == "completed" and publish_calls(r) == 2 and len(r.live()) == 1


def test_a_publish_still_in_progress_is_waited_for(r):
    cid, container = unclear_publish(r, "IN_PROGRESS")
    r.run(hours=1)
    assert r.steps(cid)["publish"] == "ready" and publish_calls(r) == 1
    container["published_as"] = "igm_late"
    r.run(hours=2)
    assert r.status(cid) == "completed" and publish_calls(r) == 1


@pytest.mark.parametrize("status", ["ERROR", "EXPIRED", "SOMETHING_NEW"])
def test_a_publish_instagram_cannot_settle_goes_to_a_person(r, status):
    cid, container = unclear_publish(r, status)
    r.run(hours=3)
    assert r.steps(cid)["publish"] == "needs_human" and publish_calls(r) == 1 and r.live() == []
    assert r.texts("alert")


def test_a_post_is_published_only_when_instagram_is_ready(r):
    r.world.ig_new = "IN_PROGRESS"
    cid = r.start("instagram_post", post())
    r.decide(cid)
    r.run(minutes=3)
    assert r.steps(cid)["publish"] == "ready" and publish_calls(r) == 0
    r.world.ig_containers[r.engine.state(cid).outputs["container"]["json"]["id"]]["status"] = "FINISHED"
    r.run(minutes=5)
    assert r.status(cid) == "completed" and publish_calls(r) == 1 and len(r.live()) == 1


@pytest.mark.parametrize("status, says", [("ERROR", "must be a JPEG"), ("EXPIRED", "24 hours")])
@pytest.mark.parametrize("after_unclear_publish", [False, True])
def test_a_failed_post_counts_as_not_published_and_says_what_to_do(r, status, says, after_unclear_publish):
    if after_unclear_publish:
        cid, container = unclear_publish(r, status)
        container["about"] = "Error: 2207052, the picture could not be fetched"
        r.run(hours=1)
    else:
        r.world.ig_new = status
        cid = r.start("instagram_post", post())
        r.decide(cid)
    assert r.steps(cid)["publish"] == "needs_human" and r.live() == []
    assert publish_calls(r) == int(after_unclear_publish)
    said = r.texts("alert")[-1]
    assert says in said and "nothing was published" in said and "Cancel this case" in said
    assert ("could not be fetched" in said) == after_unclear_publish  # Instagram's own words
    assert r.engine.store.one("SELECT COUNT(*) AS n FROM effects WHERE status = 'intent' AND case_id = ?", (cid,))["n"] == 0


def test_the_reason_of_a_refusal_reaches_the_person(r):
    cid = r.start("instagram_post", post())
    r.engine.secrets.put(demo.TENANT, "instagram_token", "bad")
    r.decide(cid)
    assert any("invalid or missing token" in t for t in r.texts("alert"))


def test_a_revoked_instagram_token_blocks_then_works_once_replaced(r):
    r.engine.secrets.put(demo.TENANT, "instagram_token", "bad")
    cid = r.start("instagram_post", post())
    r.decide(cid)
    assert r.status(cid) == "blocked" and r.live() == []
    r.engine.secrets.put(demo.TENANT, "instagram_token", "a-new-token")
    r.engine.resolve(cid, "container", "retry", "brand_manager", note="token renewed")
    r.run()
    assert r.status(cid) == "completed" and len(r.live()) == 1


# ---------------------------------------------------------------------- data syncing

def test_a_shop_outage_is_waited_out(r):
    r.fail("/shop/", times=5)
    cid = r.start("data_sync", HOUR)
    r.run(hours=8)
    assert r.status(cid) == "completed"
    assert len(r.world.tables["orders"]) == len(r.world.orders(HOUR["since"], HOUR["until"]))


def test_a_long_warehouse_outage_ends_with_a_person_and_can_be_retried(r):
    r.fail("/db/", times=8)
    cid = r.start("data_sync", HOUR)
    r.run(hours=12)
    assert r.steps(cid)["load"] == "needs_human" and r.texts("alert")
    r.engine.resolve(cid, "load", "retry", "ops", note="warehouse is back")
    r.run()
    assert r.status(cid) == "completed"
    assert len(r.world.tables["orders"]) == len(r.world.orders(HOUR["since"], HOUR["until"]))


def test_a_reply_with_no_order_list_is_not_taken_for_a_quiet_hour(r, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(r.world, "orders", lambda since, until: None)
        cid = r.start("data_sync", HOUR)
    assert r.status(cid) == "needs_human" and "orders" not in r.world.tables
    assert any("without an order list" in t for t in r.texts("alert"))
    # the way out named in the message
    r.engine.cancel(cid, "ops", "shop API fixed")
    again = r.start("data_sync", {**HOUR, "window": HOUR["window"] + "-again"})
    assert r.status(again) == "completed" and r.world.tables["orders"]


def test_a_busy_hour_is_read_to_the_last_page(r, monkeypatch):
    many = [{"id": f"ORD-{i:06d}", "total": 10.0} for i in range(130)]  # the shop gives 50 at a time
    monkeypatch.setattr(r.world, "orders", lambda since, until: many)
    cid = r.start("data_sync", HOUR)
    assert r.status(cid) == "completed" and len(r.world.tables["orders"]) == 130
    assert any("Synced 130 orders" in t for t in r.texts())


def test_a_quiet_hour_sends_nothing_and_finishes(r, monkeypatch):
    monkeypatch.setattr(r.world, "orders", lambda since, until: [])
    cid = r.start("data_sync", HOUR)
    assert r.status(cid) == "completed" and "orders" not in r.world.tables


def test_overlapping_windows_do_not_double_an_order(r):
    r.start("data_sync", HOUR)
    r.start("data_sync", {**HOUR, "window": "the same hours under another name"})
    assert len(r.world.tables["orders"]) == len(r.world.orders(HOUR["since"], HOUR["until"]))


# ---------------------------------------------------------------------- sales lead follow-up

def test_a_lead_nobody_calls_is_chased_the_same_day(r):
    r.start("lead_followup", LEAD)
    before = len(r.texts("alert"))
    for _ in range(4):
        r.clock.advance(3600)
        r.engine.tick()
    assert sum("Still open: Call" in t for t in r.texts("human_task")) == 1
    assert [t for t in r.texts("alert")[before:] if "No answer from" in t]


def test_a_crm_outage_delays_the_lead_but_does_not_double_it(r):
    r.fail("/crm/", times=2)
    cid = r.start("lead_followup", LEAD)
    r.run(hours=2)
    assert r.steps(cid)["call"] == "waiting" and len(r.world.contacts) == 1
    assert LEAD["phone"] in r.texts("human_task")[0]  # the message itself says who to call


def test_a_phone_only_lead_is_not_sent_twice_when_unclear(r):
    r.fail("/crm/")
    cid = r.start("lead_followup", {**LEAD, "email": None})
    r.run(hours=2)
    assert r.steps(cid)["crm"] == "needs_human" and r.world.contacts == {}


def test_a_repeat_enquiry_with_the_phone_typed_differently_is_caught(r):
    r.start("lead_followup", {**LEAD, "phone": "+91 98480-00101"})
    cid = r.start("lead_followup", {**LEAD, "lead_id": "L-2", "email": "other@example.com", "phone": "098480 00101"})
    assert r.steps(cid)["dedupe"] == "needs_human"
    assert [c["phone"] for c in r.world.contacts.values()] == ["+919848000101"]


def test_a_phone_only_lead_refused_for_being_too_fast_is_sent_again_alone(r):
    r.fail("/crm/", status=429)
    cid = r.start("lead_followup", {**LEAD, "email": None})
    r.run(hours=1)
    assert r.steps(cid)["call"] == "waiting" and len(r.world.contacts) == 1


def test_a_revoked_crm_key_needs_only_a_retry_once_replaced(r):
    r.engine.secrets.put(demo.TENANT, "crm_token", "bad")
    cid = r.start("lead_followup", {**LEAD, "email": None})
    assert r.steps(cid)["crm"] == "blocked"
    r.engine.secrets.put(demo.TENANT, "crm_token", "a-new-token")
    r.engine.resolve(cid, "crm", "retry", "ravi", note="key renewed")
    r.run()
    assert r.steps(cid)["call"] == "waiting" and len(r.world.contacts) == 1


def test_a_lead_with_no_email_or_phone_goes_to_sales_not_the_crm(r):
    cid = r.start("lead_followup", {"lead_id": "L-9", "name": "Someone", "email": "  "})
    assert r.steps(cid)["no_contact"] == "waiting" and r.world.contacts == {}
    r.engine.complete_human(cid, "no_contact", {}, actor="ravi")
    assert r.status(cid) == "completed"


def test_a_contact_already_in_the_crm_can_be_linked_so_the_call_still_happens(r):
    r.world.contacts["ct_old"] = {"id": "ct_old", "email": LEAD["email"]}
    cid = r.start("lead_followup", LEAD)
    assert r.steps(cid)["crm"] == "needs_human"
    r.engine.resolve(cid, "crm", "confirm_effect", "ravi", output={"json": {"id": "ct_old"}}, note="already a contact")
    r.run()
    assert r.steps(cid)["call"] == "waiting" and list(r.world.contacts) == ["ct_old"]


def test_a_repeat_enquiry_can_be_closed_without_a_second_record(r):
    r.start("lead_followup", LEAD)
    cid = r.start("lead_followup", {**LEAD, "lead_id": "L-2", "email": "other@example.com"})  # same phone
    assert r.steps(cid)["dedupe"] == "needs_human"
    r.engine.resolve(cid, "dedupe", "skip", "ravi", note="same person")
    assert r.status(cid) == "completed" and len(r.world.contacts) == 1


# ---------------------------------------------------------------------- the demo itself

def test_the_demo_plays_through_and_every_record_checks_out(capsys):
    result = demo.main(["--auto"])
    assert result == {"posts_live": 3, "orders_missing": 0, "contacts": 2, "open_cases": 0, "broken_records": 0}
    out = capsys.readouterr().out
    assert "pretend" in out and "Traceback" not in out


def test_the_demo_leaves_approvals_and_tasks_waiting_for_the_screen(world):
    d = demo.Demo(world)
    try:
        d.play()
        assert sorted(a["approver"] for a in d.engine.approvals(status="pending")) == [
            "brand_manager", "brand_manager", "marketing_head"]
        for a in d.engine.approvals(status="pending"):  # what the approver needs is in the request itself
            assert a["request"]["message"].startswith("Publish this post") and a["request"]["facts"]["image"]
        assert set(d.keys()) == set(demo.PEOPLE)
        json.dumps(d.engine.cases())
    finally:
        d.close()
