"""A request says what matters most, and a yes against a failed check needs a reason."""
import pytest

from devil_flow import ApprovalError, FlowInvalid, screen
from devil_flow.api import Api
from devil_flow.channels import Dispatcher, WhatsAppCloud
from devil_flow.security import sign
from test_api import call, serve
from test_away import DAY, ask, publish, say, team  # noqa: F401  team is a fixture

ONE = {"bands": [{"up_to": None, "approvers": ["ravi"]}]}
CHECKS = [{"name": "The shop is on our list", "ok": "=trigger.amount == 1"}, {"name": "It was not bought before", "ok": "=trigger.amount < 100"}]


def start(engine, team, **more):  # noqa: F811
    publish(engine, **{"amount": 0, "policy": ONE, "line": "Third ladder this month", "checks": CHECKS, **more})
    return ask(engine, team, amount=5)


def test_a_yes_needs_a_reason_and_a_no_does_not(engine, team):  # noqa: F811
    cid = start(engine, team)
    (mine,) = screen.data(team["ravi"])["mine"]
    assert (mine["line"], mine["failed"]) == ("Third ladder this month", ["The shop is on our list"])
    for nothing in (None, "", "   "):
        with pytest.raises(ApprovalError, match="on our list.*needs a reason"):
            team["ravi"].decide(mine["approval_id"], "approve", nothing)
    with pytest.raises(ApprovalError, match="needs a reason"):  # an old button, or one somebody made
        say(engine, "ravi", cid)
    assert team["ravi"].decide(mine["approval_id"], "approve", "I know the shop")["approved"]
    assert "Failed checks: The shop is on our list" in team["boss"].audit(cid)
    cid = start(engine, team)
    assert say(engine, "ravi", cid, "reject")["approved"] is False


def test_with_all_checks_passed_nothing_changes(engine, team):  # noqa: F811
    cid = start(engine, team, checks=[{"name": "ok", "ok": True}])
    assert "approve" in engine.outbox()[-1]["body"] and say(engine, "ravi", cid)["approved"]


@pytest.mark.parametrize("ok", ["=get(trigger, 'x')", "=1", "yes", None, 1])
def test_only_true_has_passed(engine, team, ok):  # noqa: F811
    cid = start(engine, team, checks=[{"name": "sure", "ok": ok}])
    assert engine.approvals(cid)[0]["request"]["failed"] == ["sure"]


def test_the_message_has_no_buttons_and_no_details(engine, team):  # noqa: F811
    start(engine, team)
    body = next(m["body"] for m in engine.outbox() if m["body"]["kind"] == "approval_request")
    assert "approve" not in body and "reject" not in body and "on our list" not in body["text"] and "Third" not in body["text"]
    sent = WhatsAppCloud("t", "1", "template").build("+91900", body)
    assert sent["type"] == "text" and "Open the app" in sent["text"]["body"]
    assert Dispatcher(engine, printer=lambda text: None).deliver()["failed"] == 0


def test_a_private_request_reaches_the_approver_as_a_text(engine, team):  # noqa: F811
    from devil_flow.answers import quiet
    cid = start(engine, team, private=True, checks=[])
    body = quiet(next(m["body"] for m in engine.outbox() if m["case_id"] == cid))
    assert WhatsAppCloud("t", "1", "template").build("+91900", body)["type"] == "text"
    assert Dispatcher(engine, printer=lambda text: None).deliver()["failed"] == 0


def test_who_reads_them(engine, team):  # noqa: F811
    cid = start(engine, team)
    for who in ("ravi", "boss"):
        assert team[who].card(cid)["failed"] == ["The shop is on our list"]
    assert "failed" not in team["imran"].card(cid) and "line" not in team["imran"].card(cid)
    (a,) = team["imran"].approvals(cid)
    assert not {"failed", "line", "facts"} & set(a["request"])
    assert team["raju"].card(cid) == {"case_id": cid, "sees": "none", "state": "waiting"}


def test_asking_someone_else_keeps_the_failed_check(engine, team):  # noqa: F811
    cid = start(engine, team, escalate=("meena",), policy={"bands": [{"up_to": None, "approvers": ["ravi"]}]}, amount=0)
    engine.clock.advance(DAY + 1)
    engine.tick()
    (a,) = engine.approvals(cid, "pending")
    assert (a["request"]["failed"], a["request"]["line"]) == (["The shop is on our list"], "Third ladder this month")
    with pytest.raises(ApprovalError, match="reason"):
        say(engine, a["approver"], cid)


def test_badly_written_checks_are_refused(engine, team):  # noqa: F811
    for bad in ("x", [1], [{"name": "a"}], [{"name": 5, "ok": True}], [{"name": "a", "ok": True, "x": 1}], {"a": True}):
        with pytest.raises(FlowInvalid):
            publish(engine, policy=ONE, checks=bad)


def test_the_confirm_page_says_it(engine, team):  # noqa: F811
    cid = start(engine, team)
    (a,) = engine.approvals(cid, "pending")
    srv, base = serve(Api(engine, "admin-token").handler())
    try:
        page = call(base, "GET", f"/approve?id={a['approval_id']}&d=approve&sig={sign(a['approval_id'], 'approve')}")[1]
        assert "Failed: The shop is on our list." in page and "Third ladder" in page
    finally:
        srv.shutdown()


def test_a_check_named_by_the_request_can_have_no_name(engine, team):  # noqa: F811
    publish(engine, amount=0, policy={"bands": [{"up_to": None, "approvers": ["ravi"]}]}, checks=[{"name": "=trigger.amount", "ok": False}])
    cid = ask(engine, team)
    (r,) = team["ravi"].approvals(cid)
    assert r["request"]["failed"] == ["a check without a name"] and "Failed checks: a check" in team["boss"].audit(cid)
