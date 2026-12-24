"""Attempts to do more than a role allows, to act for someone else, and to get round the approval gate."""
import json
import os
import time

import pytest

from devil_flow import AccessDenied, ApprovalError, FunctionStep, Users
from devil_flow.access import ROLES
from devil_flow.api import Api
from devil_flow.store import dumps
from test_api import call, serve

A, B = "kaveri", "lotus"
PAY = {"flow": "pay", "case_key": "=trigger.id",
       "config": {"people": {"asha": {"address": "1"}, "ravi": {"address": "2"}}},
       "steps": {"gate": {"type": "approval.gate", "params": {
                     "amount": "=trigger.amount", "message": "Pay?", "maker": "=case.started_by",
                     "policy": {"bands": [{"up_to": None, "approvers": ["asha", "ravi"]}]}}},
                 "pay": {"type": "payout.transfer", "params": {"payee": {"vpa": "v@upi"}, "amount": "=trigger.amount"}}},
       "edges": [{"from": "gate", "to": "pay", "when": "=gate.approved"}]}
TASK = {"flow": "task", "case_key": "=trigger.id", "steps": {
    "call": {"type": "human.task", "params": {"assignee": "x", "title": "Call the lead"}}}}


@pytest.fixture
def users(engine):
    engine.publish(PAY)
    engine.publish(TASK)
    return Users(engine)


def session(users, tenant, user_id, role):
    return users.login(users.add(tenant, user_id, role))


def waiting_payment(engine, s, id_="1"):
    cid, _ = s.start_case("pay", {"id": id_, "amount": 50})
    engine.run_until_idle()
    return cid


ATTEMPTS = {
    "look": lambda s: s.cases(), "start": lambda s: s.start_case("task", {"id": "9"}),
    "finish_task": lambda s: s.finish_task("case_0", "x", {}), "approve": lambda s: s.decide("apr_0", "approve"),
    "fix": lambda s: s.cancel("case_0", "r"), "secrets": lambda s: s.set_secret("k", "vvvv"),
    "people": lambda s: s.people(), "welcome": lambda s: s.joining(), "build": lambda s: s.publish(TASK),
    "savings": lambda s: s.engine_for("savings"),
    "pick": lambda s: s.engine_for("pick"), "interviews": lambda s: s.engine_for("interviews"),
}


@pytest.mark.parametrize("role", ROLES)
def test_each_role_can_do_exactly_what_the_table_says(users, role):
    s = session(users, A, "sam", role)
    assert set(ATTEMPTS) == set().union(*ROLES.values())
    for action, attempt in ATTEMPTS.items():
        refused = False
        try:
            attempt(s)
        except AccessDenied as e:
            refused = "the role" in str(e)
        except KeyError:
            pass  # allowed by the role; the made-up case does not exist
        assert refused is (action not in ROLES[role]), (role, action)


def test_tokens(users, engine, clock):
    token = users.add(A, "sam", "member")
    assert token not in dumps(engine.store.all("SELECT * FROM users"))
    assert users.login(token).user.tenant == A
    for bad in (None, "", "dfu_", token + "x", token[:-1], engine.store.one("SELECT token_hash FROM users")["token_hash"], "t0ken"):
        assert users.login(bad) is None
    new = users.add(A, "sam", "viewer")
    assert users.login(token) is None and users.login(new).user.role == "viewer"
    clock.advance(31 * 86400)
    assert users.login(new) is None
    again = users.add(A, "sam", "viewer")
    users.remove(A, "sam")
    assert users.login(again) is None


def test_only_the_named_approver_can_approve(users, engine):
    member = session(users, A, "mira", "member")
    cid = waiting_payment(engine, member)
    apr = {a["approver"]: a["approval_id"] for a in member.approvals(cid)}
    with pytest.raises(AccessDenied, match="not sent to you"):
        session(users, A, "ravi", "manager").decide(apr["asha"], "approve")
    with pytest.raises(AccessDenied, match="not sent to you"):  # same user id at another client
        session(users, B, "asha", "owner").decide(apr["asha"], "approve")
    with pytest.raises(AccessDenied):  # an approver demoted to viewer
        session(users, A, "asha", "viewer").decide(apr["asha"], "approve")
    assert session(users, A, "asha", "owner").decide(apr["asha"], "approve")["approved"]
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"
    assert [e["actor"] for e in engine.journal(cid) if e["kind"] == "approval_given"] == ["asha"]


def test_nobody_approves_what_they_started(users, engine):
    asha = session(users, A, "asha", "owner")
    cid = waiting_payment(engine, asha)
    assert {a["approver"] for a in asha.approvals(cid)} == {"ravi"}


@pytest.mark.parametrize("name", [{"asked_by": "mira"}, {"asked_by": "ASHA"}, {"asked_by": ""}, {"asked_by": None}, {}], ids=str)
def test_giving_another_name_or_none_does_not_let_you_approve_your_own_request(users, engine, name):
    """The requester's name came from what the person typed, not from their login."""
    gate = {**PAY["steps"]["gate"]["params"], "maker": "=trigger.asked_by", "timeout_hours": 1, "escalate_to": ["asha", "ravi"]}
    engine.publish({**PAY, "flow": "ask", "steps": {"gate": {"type": "approval.gate", "params": gate}}, "edges": []})
    asha = session(users, A, "asha", "manager")
    cid, _ = asha.start_case("ask", {"id": "1", "amount": 50, **name})
    engine.run_until_idle()
    assert [a["approver"] for a in asha.approvals(cid)] == ["ravi"]
    engine.clock.advance(2 * 3600)
    engine.tick()  # nobody answered, so it goes to the stand-ins: still not to asha
    assert {a["approver"] for a in asha.approvals(cid)} == {"ravi"}
    assert len(asha.approvals(cid)) == 2
    # and the answer itself is refused, should a request ever reach asha
    engine.store.run("UPDATE approvals SET approver = 'asha' WHERE case_id = ? AND status = 'pending'", (cid,))
    (mine,) = asha.approvals(cid, "pending")
    with pytest.raises(ApprovalError, match="cannot approve"):
        asha.decide(mine["approval_id"], "approve")


def test_a_step_without_a_maker_lets_the_person_who_started_it_approve(users, engine):
    gate = {k: v for k, v in PAY["steps"]["gate"]["params"].items() if k != "maker"}
    engine.publish({**PAY, "flow": "open", "steps": {"gate": {"type": "approval.gate", "params": gate}}, "edges": []})
    asha = session(users, A, "asha", "manager")
    cid, _ = asha.start_case("open", {"id": "1", "amount": 50})
    engine.run_until_idle()
    assert {a["approver"] for a in asha.approvals(cid)} == {"asha", "ravi"}


def test_only_the_person_with_the_task_finishes_it(users, engine):
    x, eve = session(users, A, "x", "member"), session(users, A, "eve", "member")
    for id_ in ("1", "2"):
        eve.start_case("task", {"id": id_})
    engine.run_until_idle()
    first, second = (c["case_id"] for c in eve.cases())
    with pytest.raises(AccessDenied, match="someone else"):
        eve.finish_task(first, "call", {"ok": True})
    assert engine.case(first)["status"] == "waiting"
    x.finish_task(first, "call", {"ok": True})
    ravi = session(users, A, "ravi", "manager")
    with pytest.raises(KeyError):  # nothing to do with ravi
        ravi.finish_task(second, "call", {"ok": True})
    users.open_flow(A, "task", "ravi", "owner")  # a lead may step in where the owner lets them see the work
    ravi.finish_task(second, "call", {"ok": True})
    engine.run_until_idle()
    assert [e["actor"] for c in (first, second) for e in engine.journal(c) if e["kind"] == "step_succeeded"] == ["x", "ravi"]


@pytest.mark.parametrize("trick", ["resolve_output", "resolve_confirm", "finish", "own_config", "pay_output", "pay_confirm"])
def test_the_approval_gate_cannot_be_talked_round(users, engine, trick):
    owner = session(users, A, "zed", "owner")
    cid = waiting_payment(engine, owner)
    yes = {"approved": True, "approvers": ["asha"]}
    with pytest.raises((ValueError, KeyError, AccessDenied, ApprovalError)):
        if trick == "resolve_output":
            owner.resolve(cid, "gate", "output", yes, "she said yes on the phone")
        elif trick == "resolve_confirm":
            owner.resolve(cid, "gate", "confirm_effect", yes, "trust me")
        elif trick == "finish":
            owner.finish_task(cid, "gate", yes)
        elif trick == "own_config":
            owner.start_case("pay", {"id": "2", "amount": 5}, config={"people": {"asha": {"address": "me"}}})
        else:
            owner.resolve(cid, "pay", trick[4:].replace("confirm", "confirm_effect"), {"status": "processed"}, "n")
    engine.run_until_idle()
    assert engine.store.all("SELECT * FROM sandbox_payouts") == []
    assert engine.case(cid)["status"] == "waiting"


def test_a_failed_payment_cannot_be_marked_paid_when_nothing_was_tried(engine):
    from devil_flow import DataError

    def refuse(ctx, p):
        raise DataError("bad payee")
    engine.registry.add(FunctionStep("x.book", refuse, side_effect="write"))
    engine.publish({"flow": "b", "case_key": "=trigger.id", "steps": {"s": {"type": "x.book"}}})
    cid, _ = engine.start_case("b", {"id": "1"})
    engine.run_until_idle()
    with pytest.raises(ValueError, match="nothing to confirm"):
        engine.resolve(cid, "s", "confirm_effect", "x", {}, "n")


def test_an_owner_cannot_make_engineers_or_change_themselves(users):
    users.add(A, "dev", "engineer")
    owner = session(users, A, "asha", "owner")
    for args in (("eve", "engineer"), ("asha", "engineer"), ("asha", "viewer"), ("dev", "viewer")):
        with pytest.raises(AccessDenied):
            owner.add_person(*args)
    with pytest.raises(AccessDenied):
        owner.remove_person("asha")
    assert users.login(owner.add_person("mira", "member")).user.tenant == A
    assert users.list(B) == []


def test_a_step_cannot_add_people(users, engine):
    from devil_flow import TenantBreach

    def attempt(ctx, p):
        with pytest.raises(TenantBreach):
            Users(ctx.engine)
        return {"done": True}
    engine.registry.add(FunctionStep("x.u", attempt))
    engine.publish({"flow": "u", "case_key": "=trigger.id", "steps": {"s": {"type": "x.u"}}})
    cid, _ = engine.start_case("u", {"id": "1"}, tenant=A)
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"


def test_files_stay_in_the_clients_folder(users, engine, tmp_path, monkeypatch):
    member = session(users, A, "mira", "member")
    with pytest.raises(AccessDenied):  # no folder set up: people cannot name server files at all
        member.start_case("task", {"id": "f", "path": "/etc/hostname"})
    monkeypatch.setenv("DEVIL_FLOW_FILES_DIR", str(tmp_path))
    for t in (A, B, A + "2"):
        (tmp_path / t).mkdir()
        (tmp_path / t / "bill.pdf").write_bytes(b"%PDF")
    os.symlink(tmp_path / B / "bill.pdf", tmp_path / A / "link.pdf")
    for path in (f"../{B}/bill.pdf", str(tmp_path / B / "bill.pdf"), f"../{A}2/bill.pdf", "link.pdf", "/etc/hostname"):
        with pytest.raises(AccessDenied):
            member.start_case("task", {"id": path, "path": path})
        # and again at the step itself, for cases that were not started by a person
        engine.publish({"flow": "rd", "case_key": "=trigger.path", "steps": {
            "r": {"type": "reader.extract", "params": {"path": "=trigger.path"}}}})
        cid, _ = engine.start_case("rd", {"path": path}, tenant=A)
        engine.run_until_idle()
        assert engine.case(cid)["status"] == "blocked"
    assert member.start_case("task", {"id": "ok", "path": "bill.pdf"})[1]


# ------------------------------------------------------------------ over HTTP

@pytest.fixture
def http(users, engine):
    srv, base = serve(Api(engine, token="t0ken").handler())
    yield lambda token, method, path, body=None: call(base, method, path, body, {"Authorization": f"Bearer {token}"})
    srv.shutdown()


def test_api_keeps_people_inside_their_client(users, engine, http):
    a, b = users.add(A, "asha", "owner"), users.add(B, "bala", "owner")
    code, res = http(b, "POST", "/cases", {"flow": "task", "trigger": {"id": "1", "note": "lotus only"}})
    assert code == 201
    cid = res["case_id"]
    engine.run_until_idle()
    for method, path, body in (("GET", f"/cases/{cid}", None), ("GET", f"/cases/{cid}/journal", None), ("GET", f"/cases/{cid}/audit", None),
                               ("POST", f"/cases/{cid}/cancel", {"reason": "x"}),
                               ("POST", f"/cases/{cid}/steps/call/finish", {"output": {}}),
                               ("POST", f"/cases/{cid}/steps/call/resolve", {"action": "skip", "note": "x"})):
        code, res = http(a, method, path, body)
        assert code == 400 and "lotus only" not in dumps(res), path
    assert http(a, "GET", "/cases")[1] == {"cases": []}
    assert http(a, "POST", "/cases", {"flow": "task", "trigger": {"id": "2"}, "tenant": B})[0] == 403
    assert http("t0ken", "GET", f"/cases/{cid}")[0] == 200  # Devil.ai's own admin token still sees all
    assert http(b, "POST", f"/cases/{cid}/steps/call/finish", {"output": {"ok": True}, "actor": "someone else"})[0] == 200
    assert "someone else" not in dumps(engine.journal(cid))
    assert [e["actor"] for e in engine.journal(cid)][0] == "bala"


def test_api_corrections_and_savings_follow_the_role_and_the_client(users, engine, http):
    tok = {r: users.add(A, r + "1", r) for r in ("member", "manager", "owner", "engineer")}
    fix = {"case_id": "case_0", "skill": "s", "answer": {"team": "x"}, "why": "w", "actor": "someone else"}
    assert http(tok["member"], "GET", "/corrections")[0] == 403  # they quote other people's cases
    assert http(tok["member"], "POST", "/corrections", fix)[0] == 403
    assert http(tok["manager"], "POST", "/corrections", fix)[0] == 400  # allowed, but there is no such case
    assert http(tok["manager"], "GET", "/corrections?tenant=" + B)[1] == {"corrections": []}
    assert http(tok["manager"], "POST", "/corrections", {**fix, "tenant": B})[0] == 403
    month = time.strftime("%Y-%m", time.gmtime(engine.clock.now()))
    assert http(tok["manager"], "GET", f"/savings?month={month}")[0] == 403
    code, rep = http(tok["owner"], "GET", f"/savings?month={month}&tenant={B}")
    assert code == 200 and rep["tenant"] == A
    base = {"flow": "task", "baseline": {}, "by": "someone else"}
    assert http(tok["owner"], "POST", "/savings/baselines", base)[0] == 403
    assert http(tok["engineer"], "POST", "/flows/check", TASK)[1]["ok"]


def test_api_roles_and_secrets(users, engine, http):
    viewer, owner = users.add(A, "vik", "viewer"), users.add(A, "asha", "owner")
    assert http(viewer, "POST", "/cases", {"flow": "task", "trigger": {"id": "1"}})[0] == 403
    assert http(viewer, "GET", "/secrets")[0] == 403
    assert http(owner, "POST", "/secrets", {"name": "crm", "value": "tok-123456"})[0] == 200
    code, res = http(owner, "GET", "/secrets")
    assert res == {"names": ["crm"]}
    assert engine.secrets.get(A, "crm") == "tok-123456" and engine.secrets.get(B, "crm") is None
    assert http(owner, "POST", "/flows", TASK)[0] == 403
    assert http(viewer, "GET", "/me")[1] == {"tenant": A, "user_id": "vik", "role": "viewer", "name": None, "title": None, "new_devices": [], "new_locks": []}
    assert http(owner, "POST", "/people/vik/remove")[1] == {"removed": True}
    assert http(viewer, "GET", "/cases")[0] == 401
    assert http("caf\u00e9", "GET", "/cases")[0] == 401


def test_settings_and_signatures_are_not_shown_to_staff(users, engine, http):
    member = users.add(A, "mira", "member")
    cid = http(member, "POST", "/cases", {"flow": "pay", "trigger": {"id": "1", "amount": 5}})[1]["case_id"]
    engine.run_until_idle()
    seen = json.dumps([http(member, "GET", p)[1] for p in (f"/cases/{cid}", f"/cases/{cid}/journal", f"/cases/{cid}/audit", "/approvals")])
    from devil_flow.security import sign
    for a in engine.approvals(cid):
        assert sign(a["approval_id"], "approve") not in seen
    assert '"people"' not in seen
