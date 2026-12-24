import base64
import hashlib
import json
import os

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from test_api import call
from test_away import DAY, ask, publish, say, team  # noqa: F401  team is a fixture
from test_client_separation import A
from test_signin import base, phone  # noqa: F401  base is a fixture

from devil_flow import AccessDenied, Users
from devil_flow.errors import ApprovalError
from devil_flow.lock import ASK_LASTS, MANY
from devil_flow.security import sign

HOME = "http://localhost:8080"


def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class Phone:
    """Does what a phone's lock does, with a few ways to do it wrong."""

    def __init__(self, kind="ec", site="localhost", counts=False):
        self.key = ec.generate_private_key(ec.SECP256R1()) if kind == "ec" else rsa.generate_private_key(65537, 2048)
        self.id, self.site, self.used, self.counts = os.urandom(32), site, 0, counts

    def _parts(self, kind, challenge, flags, origin, more=b"", **client):
        self.used += self.counts
        said = json.dumps({"type": kind, "challenge": challenge, "origin": origin, "crossOrigin": False, **client}).encode()
        return said, hashlib.sha256(self.site.encode()).digest() + bytes([flags]) + self.used.to_bytes(4, "big") + more

    def make(self, options, flags=0x45, origin=HOME, **client):
        said, auth = self._parts("webauthn.create", options["challenge"], flags, origin, b"\0" * 16 + len(self.id).to_bytes(2, "big") + self.id + b"cose", **client)
        return {"id": b64(self.id), "key": b64(self.key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)), "client": b64(said), "auth": b64(auth)}

    def answer(self, options, flags=0x05, origin=HOME, **client):
        said, auth = self._parts("webauthn.get", options["challenge"], flags, origin, **client)
        data = auth + hashlib.sha256(said).digest()
        sig = self.key.sign(data, ec.ECDSA(hashes.SHA256())) if isinstance(self.key, ec.EllipticCurvePrivateKey) else self.key.sign(data, padding.PKCS1v15(), hashes.SHA256())
        return {"id": b64(self.id), "client": b64(said), "auth": b64(auth), "signature": b64(sig)}


def with_lock(engine, who, days=1, **kw):
    p = Phone(**kw)
    who.add_lock(p.make(who.lock_to_add()))
    engine.clock.advance(days * DAY)
    return p


def one(engine, **gate):
    publish(engine, **{"amount": 0, "policy": {"bands": [{"up_to": None, "approvers": ["ravi"]}]}, "timeout_hours": 200, **gate})


def pending(engine, cid):
    return engine.approvals(cid, "pending")[0]["approval_id"]


@pytest.mark.parametrize("kind", ["ec", "rsa"])
def test_a_yes_needs_the_lock_and_the_record_says_so(engine, team, kind):  # noqa: F811
    one(engine, lock=True)
    cid = ask(engine, team)
    aid, ravi = pending(engine, cid), team["ravi"]
    assert ravi.approvals(cid)[0]["request"]["lock"] is True and team["boss"].approvals(cid)[0]["request"]["lock"] is False
    for lock in (None, {}, "x", {"id": "x", "client": "eA", "auth": "eA", "signature": "eA"}):
        with pytest.raises((ApprovalError, AccessDenied, ValueError)):
            ravi.decide(aid, "approve", lock=lock)
    with pytest.raises(AccessDenied, match="set up"):
        ravi.lock_question(aid)
    p = with_lock(engine, ravi, kind=kind)
    assert ravi.decide(aid, "approve", lock=p.answer(ravi.lock_question(aid)))["approved"]
    assert 'Approve with the lock of "a phone or computer"' in team["boss"].audit(cid)


def test_a_message_or_a_link_can_not_say_yes_but_can_say_no(engine, team):  # noqa: F811
    one(engine, lock=True)
    cid = ask(engine, team)
    (m,) = [m for m in engine.outbox() if m["recipient"] == "ravi" and m["body"]["kind"] == "approval_request"]
    assert "approve" not in m["body"] and "Open the app to answer" in m["body"]["text"]
    aid = pending(engine, cid)
    with pytest.raises(ApprovalError, match="phone's lock"):
        engine.decide(aid, "ravi", "approve", sign(aid, "approve"))
    assert engine.decide(aid, "ravi", "reject", sign(aid, "reject"))["approved"] is False


def test_a_new_lock_counts_after_a_day_and_the_person_hears_of_it(engine, team):  # noqa: F811
    one(engine.for_tenant(A), lock=True)
    ravi, p, new = team["ravi"], Phone(), Phone()
    made = ravi.add_lock(p.make(ravi.lock_to_add()))
    (m,) = [m for m in engine.outbox() if m["recipient"] == "ravi"]
    assert "say yes to money in your name" in m["body"]["text"] and "tomorrow" in m["body"]["text"]
    aid = pending(engine, ask(engine, team))
    with pytest.raises(AccessDenied, match="a day after"):
        ravi.lock_question(aid)
    engine.clock.advance(DAY)
    assert ravi.locks()["locks"][0]["counts"]
    ravi.add_lock(new.make(ravi.lock_to_add()), p.answer(ravi.lock_question(for_="older")))  # the older one vouches
    assert [k["counts"] for k in ravi.locks()["locks"]] == [True, True]
    assert ravi.decide(aid, "approve", lock=new.answer(ravi.lock_question(aid)))["approved"]
    assert ravi.remove_lock(made["id"]) and not ravi.remove_lock(made["id"]) and len(ravi.locks()["locks"]) == 1
    team["boss"].sign_out_person("ravi")  # a lost phone
    assert engine.store.all("SELECT * FROM locks") == []


def test_wrong_answers(engine, team):  # noqa: F811
    one(engine, lock=True)
    ravi, asha = team["ravi"], team["asha"]
    p, other = with_lock(engine, ravi, 0), with_lock(engine, asha)
    first, second = pending(engine, ask(engine, team)), pending(engine, ask(engine, team, who="raju"))

    def no(answer, aid=first, match=None):
        with pytest.raises((AccessDenied, ValueError), match=match):
            ravi.decide(aid, "approve", lock=answer)

    q = ravi.lock_question
    no(p.answer(q(first)), second, "something else")  # signed for another request
    no(p.answer(q(first), flags=0x01), match="did not check")
    no(p.answer(q(first), origin="https://evil.example"), match="another site")
    no(p.answer(q(first), crossOrigin=True))
    no(p.answer(q(first), type="webauthn.create"))
    no(p.answer({"challenge": "made-up"}))
    no(other.answer(q(first)), match="isn't one of yours")
    no({**other.answer(q(first)), "id": b64(p.id)}, match="signature")
    no({**p.answer(q(first)), "auth": b64(b"x" * 37)}, match="another site")
    no({**p.answer(q(first)), "client": "e30"})
    late = p.answer(q(first))
    engine.clock.advance(ASK_LASTS + 1)
    no(late, match="too long")
    wrong_site = Phone(site="evil.example")
    wrong_site.key, wrong_site.id = p.key, p.id
    no(wrong_site.answer(q(first)), match="another site")
    with pytest.raises(AccessDenied):
        asha.lock_question(first)
    good = p.answer(q(first))
    assert ravi.decide(first, "approve", lock=good)["approved"]
    no(good, second)  # and it is used up
    assert engine.approvals(status="pending")


def test_a_copied_lock_is_noticed(engine, team):  # noqa: F811
    one(engine, lock=True)
    ravi = team["ravi"]
    p = with_lock(engine, ravi, counts=True)
    aid = pending(engine, ask(engine, team))
    p.answer({"challenge": "x"})
    ravi.decide(aid, "approve", lock=p.answer(ravi.lock_question(aid)))
    aid = pending(engine, ask(engine, team))
    p.used -= 1
    with pytest.raises(AccessDenied, match="copy"):
        ravi.decide(aid, "approve", lock=p.answer(ravi.lock_question(aid)))


def test_setting_one_up_wrongly(engine, team):  # noqa: F811
    ravi = team["ravi"]
    for bad in ({"flags": 0x41}, {"flags": 0x05}, {"origin": "https://evil.example"}, {"type": "webauthn.get"}):
        with pytest.raises((AccessDenied, ValueError)):
            ravi.add_lock(Phone().make(ravi.lock_to_add(), **bad))
    p = Phone()
    for change in ({"id": "eA"}, {"key": "eA"}, {"key": None}, {"auth": "eA"}):
        with pytest.raises((AccessDenied, ValueError)):
            ravi.add_lock({**p.make(ravi.lock_to_add()), **change})
    weak = Phone()
    weak.key = ec.generate_private_key(ec.SECP192R1())
    with pytest.raises(ValueError):
        ravi.add_lock(weak.make(ravi.lock_to_add()))
    assert ravi.locks()["locks"] == []
    ravi.add_lock(p.make(ravi.lock_to_add()))
    with pytest.raises(ValueError, match="already"):
        team["asha"].add_lock(p.make(team["asha"].lock_to_add()))
    for _ in range(MANY - 1):
        ravi.add_lock(Phone().make(ravi.lock_to_add()))
    with pytest.raises(ValueError, match="enough"):
        ravi.add_lock(Phone().make(ravi.lock_to_add()))
    with pytest.raises(AccessDenied):
        team["imran"].lock_to_add()
    shared = phone(engine, team["asha"].sign_in_code()["code"], "The counter", shared=True)[1]
    with pytest.raises(AccessDenied, match="others use"):
        shared.lock_to_add()


def test_the_owner_sets_from_which_amount(engine, team):  # noqa: F811
    boss, ravi = team["boss"], team["ravi"]
    mine = with_lock(engine, boss)
    for amount in (-1, True, "5", float("nan")):
        with pytest.raises(ValueError):
            boss.set_money_lock(amount, mine.answer(boss.lock_question(for_="money")))
    with pytest.raises(AccessDenied):
        boss.set_money_lock(5000, None)
    with pytest.raises(AccessDenied):
        ravi.set_money_lock(5000, None)
    one(engine, amount="=trigger.amount")
    before = ask(engine, team, amount=9000)
    boss.set_money_lock(5000, mine.answer(boss.lock_question(for_="money")))
    small, large = ask(engine, team, amount=4999), ask(engine, team, amount=5000)
    assert say(engine, "ravi", small)["approved"]
    for cid in (before, large):  # also what was asked before the rule
        with pytest.raises(ApprovalError, match="phone's lock"):
            say(engine, "ravi", cid)
    assert ravi.locks()["from_amount"] == 5000
    boss.set_money_lock(None, mine.answer(boss.lock_question(for_="money")))
    assert say(engine, "ravi", large)["approved"]
    assert {r["detail"] for r in boss.people_log() if r["what"] == "money_lock"} == {"from 5000", "off"}


def test_our_own_address(engine, team, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEVIL_FLOW_ORIGIN", "https://app.example.in/")
    ravi = team["ravi"]
    assert ravi.lock_to_add()["rp"]["id"] == "app.example.in"
    for origin, site in ((HOME, "localhost"), ("https://app.example.in.evil.example", "app.example.in"), ("http://app.example.in", "app.example.in")):
        with pytest.raises(AccessDenied):
            ravi.add_lock(Phone(site=site).make(ravi.lock_to_add(), origin=origin))
    ravi.add_lock(Phone(site="app.example.in").make(ravi.lock_to_add(), origin="https://app.example.in"))


def test_over_http(engine, team, base):  # noqa: F811
    one(engine, lock=True)
    cid = ask(engine, team)
    aid, p = pending(engine, cid), Phone()
    ravi = {"Authorization": f"Bearer {Users(engine).add(A, 'ravi', 'manager')}"}
    options = call(base, "POST", "/locks/new", {}, ravi)[1]
    code, made = call(base, "POST", "/locks", p.make(options), ravi)
    assert code == 201 and call(base, "POST", "/locks/question", {"approval_id": aid}, ravi)[0] == 403
    engine.clock.advance(DAY)
    assert call(base, "GET", "/locks", headers=ravi)[1]["locks"][0]["id"] == made["id"]
    assert call(base, "GET", "/app/data", headers=ravi)[1]["mine"][0]["lock"] is True
    assert call(base, "POST", f"/approvals/{aid}/decide", {"decision": "approve"}, ravi)[0] in (400, 409)
    question = call(base, "POST", "/locks/question", {"approval_id": aid}, ravi)[1]
    assert call(base, "POST", f"/approvals/{aid}/decide", {"decision": "approve", "lock": p.answer(question)}, ravi)[0] == 200
    assert call(base, "POST", f"/locks/{made['id']}/remove", {}, ravi) == (200, {"removed": True})
    assert call(base, "POST", "/locks/money", {"from_amount": 5, "lock": {}}, ravi)[0] == 403


def test_dry_runs_go_on(engine, team):  # noqa: F811
    doc = {"flow": "x", "config": {"people": {"ravi": {}}}, "steps": {"g": {"type": "approval.gate", "params": {
        "message": "?", "lock": True, "policy": {"bands": [{"up_to": None, "approvers": ["ravi"]}]}}}}}
    assert engine.dry_run(doc, [{}])[0]["status"] == "completed"
    doc["steps"]["g"]["params"]["lock"] = "=trigger.lock"
    with pytest.raises(Exception, match="lock must be"):
        engine.publish(doc)


def test_what_is_not_a_number_is_refused(engine, team, base):  # noqa: F811
    boss = team["boss"]
    mine = with_lock(engine, boss)
    boss.set_money_lock(1000, mine.answer(boss.lock_question(for_="money")))
    one(engine, amount="=trigger.amount")
    for amount in (float("nan"), "nan", float("inf"), "-inf"):
        cid = ask(engine, team, amount=amount)
        assert engine.approvals(cid) == [] and engine.case(cid)["status"] == "needs_human"
    imran = {"Authorization": f"Bearer {Users(engine).add(A, 'imran', 'member')}"}
    for raw in (b'{"flow": "ask", "trigger": {"amount": NaN}}', b'{"flow": "ask", "trigger": {"amount": -Infinity}}'):
        assert call(base, "POST", "/cases", raw=raw, headers=imran)[0] == 400
    with pytest.raises(ApprovalError, match="phone's lock"):  # money that comes back is money too
        say(engine, "ravi", ask(engine, team, amount=-5000))


def test_every_device_shows_a_lock_that_was_set_up_or_removed(engine, team):  # noqa: F811
    one(engine.for_tenant(A))
    ravi = team["ravi"]
    made = ravi.add_lock(Phone().make(ravi.lock_to_add()))
    engine.clock.advance(1)
    ravi.remove_lock(made["id"])
    assert [n["removed"] for n in ravi.lock_news()] == [True, False] and team["asha"].lock_news() == []
    assert sum("was removed" in m["body"].get("text", "") for m in engine.outbox() if m["recipient"] == "ravi") == 1
    engine.clock.advance(8 * DAY)
    assert ravi.lock_news() == []
