import pytest

from devil_flow import (ApprovalError, DataError, Engine, FlowInvalid, FunctionStep, PermanentError,
                        TransientError)
from devil_flow.security import sign

PEOPLE = {"owner": {"address": "+910000000001", "channel": "console"},
          "partner": {"address": "+910000000002", "channel": "console"},
          "accountant": {"address": "+910000000003", "channel": "console"}}


def flow(steps, edges=(), **kw):
    return {"flow": kw.pop("flow_id", "t"), "case_key": kw.pop("case_key", "=trigger.id"), "steps": steps,
            "edges": [dict(zip(("from", "to", "when"), e)) if len(e) == 3 else {"from": e[0], "to": e[1]} for e in edges],
            **kw}


def run(engine, doc, trigger=None, config=None):
    fid, _ = engine.publish(doc)
    case_id, created = engine.start_case(fid, trigger or {"id": "1"}, config=config)
    engine.run_until_idle()
    return case_id


def statuses(engine, case_id):
    return {t["step_id"]: t["status"] for t in engine.tasks(case_id)}


# ------------------------------------------------------------------ basics

def test_linear_flow_and_data_passing(engine):
    doc = flow({"a": {"type": "core.set", "params": {"x": 2}},
                "b": {"type": "core.set", "params": {"y": "=a.x * 10", "msg": "x is {{ a.x }}"}}},
               [("a", "b")])
    cid = run(engine, doc)
    assert engine.case(cid)["status"] == "completed"
    assert engine.state(cid).outputs["b"] == {"y": 20, "msg": "x is 2"}
    ok, problems = engine.verify_chain(cid)
    assert ok, problems


def test_same_case_key_does_not_start_twice(engine):
    doc = flow({"a": {"type": "core.set", "params": {}}})
    fid, _ = engine.publish(doc)
    c1, new1 = engine.start_case(fid, {"id": "bill-9"})
    c2, new2 = engine.start_case(fid, {"id": "bill-9"})
    assert (c1, new1, new2) == (c2, True, False)
    assert any(e["kind"] == "trigger_deduped" for e in engine.journal(c1))


def test_publish_is_versioned_and_immutable(engine):
    doc = flow({"a": {"type": "core.set", "params": {"v": 1}}})
    assert engine.publish(doc) == ("t", 1)
    assert engine.publish(doc) == ("t", 1)  # unchanged -> same version
    doc2 = flow({"a": {"type": "core.set", "params": {"v": 2}}})
    assert engine.publish(doc2) == ("t", 2)
    cid, _ = engine.start_case("t", {"id": "x"}, version=1)
    engine.run_until_idle()
    assert engine.state(cid).outputs["a"] == {"v": 1}


# ------------------------------------------------------------------ branches and joins

def test_branch_skips_untaken_path_and_join_any_merges(engine):
    doc = flow({"check": {"type": "core.set", "params": {"big": "=trigger.amount > 100"}},
                "small": {"type": "core.set", "params": {"path": "small"}},
                "big": {"type": "core.set", "params": {"path": "big"}},
                "done": {"type": "core.set", "params": {"via": "=coalesce(small.path, big.path)"}, "join": "any"}},
               [("check", "small", "=not check.big"), ("check", "big", "=check.big"),
                ("small", "done"), ("big", "done")])
    cid = run(engine, doc, {"id": "1", "amount": 500})
    assert statuses(engine, cid) == {"check": "done", "small": "skipped", "big": "done", "done": "done"}
    assert engine.state(cid).outputs["done"]["via"] == "big"


def test_join_all_skips_when_an_input_is_dead(engine):
    doc = flow({"a": {"type": "core.set", "params": {}}, "b": {"type": "core.set", "params": {}},
                "c": {"type": "core.set", "params": {}}},
               [("a", "c"), ("b", "c", "=false")])
    cid = run(engine, doc)
    assert statuses(engine, cid)["c"] == "skipped"
    assert engine.case(cid)["status"] == "completed"


def test_join_n_of(engine):
    steps = {s: {"type": "core.set", "params": {}} for s in ("a", "b", "c")}
    steps["q"] = {"type": "core.set", "params": {}, "join": {"n_of": 2}}
    doc = flow(steps, [("a", "q"), ("b", "q", "=false"), ("c", "q")])
    cid = run(engine, doc)
    assert statuses(engine, cid)["q"] == "done"
    doc2 = flow(steps, [("a", "q"), ("b", "q", "=false"), ("c", "q", "=false")], flow_id="t2")
    cid2 = run(engine, doc2)
    assert statuses(engine, cid2)["q"] == "skipped"


# ------------------------------------------------------------------ validation

def test_validator_catches_problems(engine):
    bad = flow({"a": {"type": "core.set", "params": {"x": "=b.y"}}, "b": {"type": "nope"},
                "case": {"type": "core.set"}}, [("a", "zzz")])
    with pytest.raises(FlowInvalid) as e:
        engine.publish(bad)
    text = str(e.value)
    assert "unknown type 'nope'" in text and "edge to unknown step 'zzz'" in text and "reserved" in text


def test_validator_rejects_cycles_and_reading_later_steps(engine):
    with pytest.raises(FlowInvalid, match="cycle"):
        engine.publish(flow({"a": {"type": "core.set"}, "b": {"type": "core.set"}}, [("a", "b"), ("b", "a")]))
    with pytest.raises(FlowInvalid, match="does not always run before"):
        engine.publish(flow({"a": {"type": "core.set", "params": {"x": "=b.v"}}, "b": {"type": "core.set"}}, [("a", "b")]))


def test_money_step_needs_a_gate_on_every_path(engine):
    pay = {"type": "payout.transfer", "params": {"payee": {"vpa": "v@upi"}, "amount": 10}}
    with pytest.raises(FlowInvalid, match="without an approval gate"):
        engine.publish(flow({"a": {"type": "core.set"}, "pay": pay}, [("a", "pay")]))
    gate = {"type": "approval.gate", "params": {"message": "ok?", "policy": {"bands": [{"up_to": None, "approvers": ["owner"]}]}}}
    with pytest.raises(FlowInvalid, match="needs when"):
        engine.publish(flow({"gate": gate, "pay": pay}, [("gate", "pay")]))
    engine.publish(flow({"gate": gate, "pay": pay}, [("gate", "pay", "=gate.approved")]))


# ------------------------------------------------------------------ errors and retries

def test_transient_errors_retry_with_backoff_then_succeed(engine, registry, clock):
    calls = []

    def flaky(ctx, p):
        calls.append(clock.now())
        if len(calls) < 3:
            raise TransientError("Tally busy")
        return {"ok": True}

    registry.add(FunctionStep("x.flaky", flaky, side_effect="read", connector="flaky"))
    doc = flow({"s": {"type": "x.flaky", "retry": {"max_attempts": 5, "backoff_s": 10}}})
    cid = run(engine, doc)
    assert len(calls) == 1 and statuses(engine, cid)["s"] == "ready"
    for _ in range(5):
        clock.advance(30)
        engine.run_until_idle()
    assert len(calls) == 3 and statuses(engine, cid)["s"] == "done"
    kinds = [e["kind"] for e in engine.journal(cid)]
    assert kinds.count("step_retry_scheduled") == 2
    delays = [e["data"]["delay_s"] for e in engine.journal(cid) if e["kind"] == "step_retry_scheduled"]
    assert 5 <= delays[0] <= 10 and 10 <= delays[1] <= 20  # equal jitter: between half and full backoff


def test_retries_exhausted_go_to_a_person(engine, registry, clock):
    registry.add(FunctionStep("x.down", lambda c, p: (_ for _ in ()).throw(TransientError("down")), side_effect="read"))
    cid = run(engine, flow({"s": {"type": "x.down", "retry": {"max_attempts": 2, "backoff_s": 1}}}))
    clock.advance(10)
    engine.run_until_idle()
    assert statuses(engine, cid)["s"] == "needs_human"
    assert engine.case(cid)["status"] == "needs_human"


def test_data_error_waits_for_person_then_resolve_with_output(engine, registry):
    registry.add(FunctionStep("x.bad", lambda c, p: (_ for _ in ()).throw(DataError("GSTIN unreadable")), side_effect="read"))
    doc = flow({"r": {"type": "x.bad"}, "next": {"type": "core.set", "params": {"g": "=r.gstin"}}}, [("r", "next")])
    cid = run(engine, doc)
    assert statuses(engine, cid) == {"r": "needs_human"}
    with pytest.raises(ValueError, match="note"):
        engine.resolve(cid, "r", "output", actor="ravi", output={"gstin": "X"})
    engine.resolve(cid, "r", "output", actor="ravi", output={"gstin": "36AAKCK4821M1Z5"}, note="read from paper copy")
    engine.run_until_idle()
    assert engine.state(cid).outputs["next"] == {"g": "36AAKCK4821M1Z5"}
    assert engine.case(cid)["status"] == "completed"


def test_permanent_error_blocks_and_alerts_ops(engine, registry):
    registry.add(FunctionStep("x.auth", lambda c, p: (_ for _ in ()).throw(PermanentError("bad token")), side_effect="write"))
    cid = run(engine, flow({"s": {"type": "x.auth"}}), config={"contacts": {"ops": "ops-desk"}})
    assert engine.case(cid)["status"] == "blocked"
    assert any(m["recipient"] == "ops-desk" and m["body"]["kind"] == "alert" for m in engine.outbox())


def test_a_bug_in_a_pure_step_is_not_retried(engine, registry):
    registry.add(FunctionStep("x.bug", lambda c, p: 1 / 0))
    cid = run(engine, flow({"s": {"type": "x.bug"}}))
    assert statuses(engine, cid)["s"] == "blocked"


def test_circuit_breaker_holds_steps_while_open(store, registry, clock):
    eng = Engine(store, registry, clock, worker_id="w", seed=1, breaker_threshold=2, breaker_open_s=100)
    registry.add(FunctionStep("x.tally", lambda c, p: (_ for _ in ()).throw(TransientError("down")),
                              side_effect="write", connector="tally"))
    fid, _ = eng.publish(flow({"s": {"type": "x.tally", "retry": {"max_attempts": 10, "backoff_s": 1}}}))
    c1, _ = eng.start_case(fid, {"id": "1"})
    c2, _ = eng.start_case(fid, {"id": "2"})
    eng.run_until_idle()
    br = {b["connector"]: b for b in eng.breakers()}
    assert br["tally"]["open_until"] > clock.now()
    clock.advance(5)
    assert eng.run_until_idle() == 0  # both retries are held until the breaker closes
    clock.advance(100)
    assert eng.run_until_idle() == 1  # one tries whether it is back; it isn't, so the other waits on


# ------------------------------------------------------------------ exactly-once side effects and crashes

def _counting_effect(registry, calls, reconcile=None, name="x.post"):
    def run_(ctx, p):
        return ctx.effect("post", lambda key: (calls.append(key), {"posted": key})[1])
    registry.add(FunctionStep(name, run_, side_effect="write", connector="tally", reconcile=reconcile))


def test_crash_after_effect_resumes_without_repeating_it(store, registry, clock):
    calls = []
    _counting_effect(registry, calls)
    a = Engine(store, registry, clock, worker_id="A", lease_s=60, seed=1)
    fid, _ = a.publish(flow({"p": {"type": "x.post"}, "n": {"type": "core.set", "params": {"r": "=p.posted"}}}, [("p", "n")]))
    cid, _ = a.start_case(fid, {"id": "1"})
    # worker A claims and does the effect, then "dies" before recording the step result
    task = a.claim()
    from devil_flow.engine import Ctx
    case = a.case(cid)
    ctx = Ctx(a, case, a.flow(fid), "p", task["attempt"], a._env(case, a.state(cid)))
    registry.get("x.post").run(ctx, {})
    assert len(calls) == 1
    # lease runs out; worker B takes over
    clock.advance(61)
    b = Engine(store, registry, clock, worker_id="B", seed=1)
    b.run_until_idle()
    assert len(calls) == 1, "the effect must not run twice"
    kinds = [e["kind"] for e in b.journal(cid)]
    assert "lease_expired" in kinds and "effect_reused" in kinds
    assert b.case(cid)["status"] == "completed"
    # A wakes up and tries to finish: its result is dropped because it lost the lease
    a._succeed(task, a.flow(fid), {"late": True}, {"n": True})
    assert b.state(cid).outputs["p"] == {"posted": calls[0]}


def test_unknown_effect_outcome_goes_to_a_person_unless_reconciled(store, registry, clock):
    calls = []
    _counting_effect(registry, calls, name="x.post_noreconcile")
    eng = Engine(store, registry, clock, worker_id="w", seed=1)
    fid, _ = eng.publish(flow({"p": {"type": "x.post_noreconcile"}}))
    cid, _ = eng.start_case(fid, {"id": "1"})
    # simulate: intent written, then crash before the call returned
    with store.tx():
        store.run("INSERT INTO effects (tenant, idem_key, case_id, step_id, name, status, created_at, updated_at) "
                  "SELECT 'default', ?, ?, 'p', 'post', 'intent', 0, 0", (_key(eng, cid, "p", "post"), cid))
    eng.run_until_idle()
    assert statuses(eng, cid)["p"] == "needs_human" and calls == []
    eng.resolve(cid, "p", "clear_effect", actor="ravi", note="checked Tally: voucher not there")
    eng.run_until_idle()
    assert len(calls) == 1 and statuses(eng, cid)["p"] == "done"


def _key(eng, cid, step, name):
    import hashlib
    c = eng.case(cid)
    return hashlib.sha256(f"{c['tenant']}|{c['flow_id']}|{c['case_key']}|{step}|{name}".encode()).hexdigest()[:40]


# ------------------------------------------------------------------ approvals

GATE = {"type": "approval.gate", "params": {
    "amount": "=trigger.amount", "message": "Pay {{ trigger.vendor }} {{ format_inr(trigger.amount) }}?",
    "facts": {"vendor": "=trigger.vendor"}, "maker": "=trigger.uploaded_by", "timeout_hours": 24,
    "escalate_to": ["partner"],
    "policy": {"bands": [{"up_to": 50000, "approvers": ["owner"], "quorum": 1},
                         {"up_to": None, "approvers": ["owner", "partner"], "quorum": 2}]}}}
PAY = {"type": "payout.transfer", "params": {"payee": {"vpa": "vendor@upi"}, "amount": "=trigger.amount"}}


def gated(engine, amount, maker="accountant"):
    doc = flow({"gate": GATE, "pay": PAY, "tell": {"type": "core.set", "params": {"rejected": True}}},
               [("gate", "pay", "=gate.approved"), ("gate", "tell", "=not gate.approved")])
    return run(engine, doc, {"id": str(amount), "amount": amount, "vendor": "Golconda", "uploaded_by": maker},
               config={"people": PEOPLE})


def decide(engine, a, who=None, d="approve", note=None):
    return engine.decide(a["approval_id"], who or a["approver"], d, sign(a["approval_id"], d), note)


def test_small_amount_needs_one_approval_then_pays_once(engine):
    cid = gated(engine, 12000)
    pending = engine.approvals(cid, "pending")
    assert [a["approver"] for a in pending] == ["owner"]
    assert engine.case(cid)["status"] == "waiting"
    req = [m for m in engine.outbox() if m["body"]["kind"] == "approval_request"][0]
    assert "₹12,000.00" in req["body"]["text"]
    out = decide(engine, pending[0])
    assert out["approved"] is True
    engine.run_until_idle()
    assert statuses(engine, cid) == {"gate": "done", "pay": "done", "tell": "skipped"}
    assert engine.state(cid).outputs["pay"]["provider"] == "sandbox"
    assert len(engine.store.all("SELECT * FROM sandbox_payouts")) == 1


def test_large_amount_needs_two_and_maker_cannot_approve(engine):
    cid = gated(engine, 90000, maker="partner")  # partner made it, so only owner is eligible -> quorum 2 impossible
    assert statuses(engine, cid)["gate"] == "needs_human"
    cid2 = gated(engine, 90001, maker="accountant")
    pending = engine.approvals(cid2, "pending")
    assert sorted(a["approver"] for a in pending) == ["owner", "partner"]
    assert decide(engine, pending[0]).get("pending") is True
    decide(engine, pending[1])
    engine.run_until_idle()
    assert statuses(engine, cid2)["pay"] == "done"


def test_rejection_routes_to_other_branch_and_never_pays(engine):
    cid = gated(engine, 5000)
    decide(engine, engine.approvals(cid, "pending")[0], d="reject", note="wrong rate")
    engine.run_until_idle()
    assert statuses(engine, cid) == {"gate": "done", "pay": "skipped", "tell": "done"}
    assert engine.state(cid).outputs["gate"]["note"] == "wrong rate"
    assert engine.store.all("SELECT * FROM sandbox_payouts") == []


def test_forged_or_misdirected_decisions_are_refused(engine):
    cid = gated(engine, 5000)
    a = engine.approvals(cid, "pending")[0]
    with pytest.raises(ApprovalError, match="signature"):
        engine.decide(a["approval_id"], "owner", "approve", "deadbeef")
    with pytest.raises(ApprovalError, match="signature"):
        engine.decide(a["approval_id"], "owner", "approve", sign(a["approval_id"], "reject"))
    with pytest.raises(ApprovalError, match="someone else"):
        engine.decide(a["approval_id"], "partner", "approve", sign(a["approval_id"], "approve"))
    decide(engine, a)
    with pytest.raises(ApprovalError, match="already"):
        decide(engine, a)


def test_timeout_escalates_once_then_hands_to_person(engine, clock):
    cid = gated(engine, 5000)
    clock.advance(25 * 3600)
    assert engine.tick() == [{"case_id": cid, "step": "gate", "action": "escalated"}]
    pending = engine.approvals(cid, "pending")
    assert [a["approver"] for a in pending] == ["partner"]
    clock.advance(25 * 3600)
    assert engine.tick()[0]["action"] == "needs_human"
    assert engine.case(cid)["status"] == "needs_human"


def paid(engine):
    return engine.store.all("SELECT * FROM sandbox_payouts")


def test_waiting_does_not_make_a_payment_easier(engine, clock):
    """Rs 60,000 needs two people. The owner says yes, the time runs out, and it still needs the second one."""
    cid = gated(engine, 60000)
    owner, partner = engine.approvals(cid, "pending")
    assert decide(engine, owner if owner["approver"] == "owner" else partner)["pending"]
    clock.advance(25 * 3600)
    assert engine.tick() == [{"case_id": cid, "step": "gate", "action": "reminded"}]
    (a,) = engine.approvals(cid, "pending")
    assert a["approver"] == "partner"  # the owner's yes stands, so only the missing one is asked for
    texts = [(m["recipient"], m["body"]["text"]) for m in engine.outbox()]
    assert [t for r, t in texts if t.startswith("[Reminder]")] == ["[Reminder] Pay Golconda ₹60,000.00?"]
    engine.run_until_idle()
    assert paid(engine) == [] and engine.case(cid)["status"] == "waiting"
    assert sorted(decide(engine, a)["approvers"]) == ["owner", "partner"]
    engine.run_until_idle()
    assert len(paid(engine)) == 1


def test_nobody_answered_a_payment_for_two(engine, clock):
    cid = gated(engine, 60000)
    clock.advance(25 * 3600)
    engine.tick()
    pending = engine.approvals(cid, "pending")
    assert sorted(a["approver"] for a in pending) == ["owner", "partner"]
    assert decide(engine, pending[0])["pending"]
    clock.advance(25 * 3600)
    assert engine.tick()[0]["action"] == "needs_human"
    assert paid(engine) == []


def test_asked_again_one_person_does_not_count_twice(engine, clock):
    cid = gated(engine, 60000)
    decide(engine, next(a for a in engine.approvals(cid, "pending") if a["approver"] == "owner"))
    for _ in range(2):
        clock.advance(25 * 3600)
        engine.tick()
    engine.resolve(cid, "gate", "retry", "asha", note="ask both again")
    engine.run_until_idle()
    again = next(a for a in engine.approvals(cid, "pending") if a["approver"] == "owner")
    assert decide(engine, again)["pending"]
    engine.run_until_idle()
    assert paid(engine) == []


def test_the_next_person_is_only_asked_within_their_own_limit(engine, clock):
    gate = {**GATE, "params": {**GATE["params"], "escalate_to": ["accountant"], "maker": "partner",
                               "policy": {"bands": [{"up_to": 1000, "approvers": ["accountant"]}, {"up_to": None, "approvers": ["owner"]}]}}}
    for amount, who, action in ((5000, "owner", "reminded"), (0, "accountant", "escalated")):
        gate["params"]["amount"] = amount
        doc = flow({"gate": gate, "pay": PAY}, [("gate", "pay", "=gate.approved")])
        if not amount:
            gate["params"]["policy"] = {"bands": [{"up_to": None, "approvers": ["owner"]}]}
        cid = run(engine, doc, {"id": str(amount), "amount": amount, "vendor": "Golconda"}, config={"people": PEOPLE})
        clock.advance(25 * 3600)
        assert [h["action"] for h in engine.tick() if h["case_id"] == cid] == [action]
        assert [a["approver"] for a in engine.approvals(cid, "pending")] == [who]


def test_money_step_refuses_to_run_without_approval_at_runtime(engine, registry):
    # even if someone bypasses the validator, the engine checks before paying
    fid, _ = engine.publish(flow({"gate": GATE, "pay": PAY}, [("gate", "pay", "=gate.approved")]))
    cid, _ = engine.start_case(fid, {"id": "9", "amount": 100, "vendor": "V", "uploaded_by": "accountant"},
                               config={"people": PEOPLE})
    engine.run_until_idle()
    with engine.store.tx():
        engine.store.run("INSERT INTO tasks (tenant, case_id, step_id, status, attempt, available_at) VALUES ('default', ?, 'pay', 'ready', 0, 0)", (cid,))
    engine.run_until_idle()
    assert statuses(engine, cid)["pay"] == "blocked"
    assert engine.store.all("SELECT * FROM sandbox_payouts") == []


# ------------------------------------------------------------------ audit

def test_tampering_breaks_the_chain(engine):
    cid = gated(engine, 5000)
    decide(engine, engine.approvals(cid, "pending")[0])
    engine.run_until_idle()
    assert engine.verify_chain(cid)[0]
    with engine.store.tx():
        engine.store.run("UPDATE journal SET data = replace(data, 'approve', 'reject') WHERE case_id = ? AND kind = 'approval_given'", (cid,))
    ok, problems = engine.verify_chain(cid)
    assert not ok and "does not match its hash" in problems[0]


def test_deleting_the_last_event_is_detected(engine):
    cid = run(engine, flow({"a": {"type": "core.set"}}))
    with engine.store.tx():
        n = engine.store.one("SELECT MAX(n) AS n FROM journal WHERE case_id = ?", (cid,))["n"]
        engine.store.run("DELETE FROM journal WHERE case_id = ? AND n = ?", (cid, n))
    assert not engine.verify_chain(cid)[0]


def test_secrets_are_masked_in_the_journal(engine, registry):
    registry.add(FunctionStep("x.leaky", lambda c, p: {"api_key": "sk-123", "ok": 1}))
    cid = run(engine, flow({"s": {"type": "x.leaky"}}))
    out = engine.state(cid).outputs["s"]
    assert out == {"api_key": "***", "ok": 1}


def test_encrypted_secret_store(engine):
    engine.secrets.put("kaveri", "wa_token", "EAAB-secret")
    assert engine.secrets.get("kaveri", "wa_token") == "EAAB-secret"
    raw = engine.store.one("SELECT ciphertext FROM secrets WHERE tenant = 'kaveri'")["ciphertext"]
    assert "EAAB" not in raw
    assert engine.secrets.get("other", "wa_token") is None


def test_cancel(engine):
    cid = gated(engine, 5000)
    engine.cancel(cid, actor="ravi", reason="vendor withdrew bill")
    assert engine.case(cid)["status"] == "cancelled"
    assert engine.approvals(cid, "pending") == []


def test_dry_run_simulates_writes_and_money(engine):
    doc = flow({"gate": GATE, "pay": PAY}, [("gate", "pay", "=gate.approved")], flow_id="dry")
    res = engine.dry_run(doc, [{"id": "1", "amount": 100, "vendor": "V", "uploaded_by": "accountant"}],
                         config={"people": PEOPLE})
    assert res[0]["status"] == "completed"
    assert res[0]["outputs"]["pay"]["simulated"] is True
    assert engine.store.all("SELECT * FROM flows WHERE flow_id = 'dry'") == []
