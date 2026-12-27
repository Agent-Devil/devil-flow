"""Letters no database takes: a zero, and half an emoji (a text cut in the middle of one). They must not stop anything."""
import json
from email.message import Message

import pytest

from devil_flow import outgoing
from devil_flow.store import dumps

HALF = json.loads('"Diwali offer \\ud83e"')
ZERO = "Diwali\x00offer"
FLOW = {"flow": "f", "case_key": "=trigger.i", "steps": {
    "get": {"type": "http.get", "params": {"url": "https://shop.example/x"}},
    "claim": {"type": "core.claim_keys", "params": {"namespace": "n", "keys": ["=get.json.name"]}},
    "tell": {"type": "notify.message", "params": {"to": "=trigger.i", "text": "{{ get.json.name }}"}}},
    "edges": [{"from": "get", "to": "claim"}, {"from": "claim", "to": "tell"}]}


@pytest.mark.parametrize("odd", [HALF, ZERO])
def test_from_a_trigger_and_from_another_system(engine, monkeypatch, odd):
    monkeypatch.setattr(outgoing, "fetch", lambda *a, **k: (200, Message(), json.dumps({"name": odd}).encode()))
    engine.publish(FLOW)
    case_id, new = engine.start_case("f", {"i": odd}, tenant="acme")
    engine.run_until_idle()
    assert new and engine.case(case_id)["status"] == "completed"
    assert engine.verify_chain(case_id)[0]
    assert engine.start_case("f", {"i": odd}, tenant="acme") == (case_id, False)  # still the same case
    json.dumps(engine.journal(case_id), ensure_ascii=False, default=str).encode()


def test_everything_else_stays_as_it_is(engine):
    text = "नमस्ते 🪔 ₹500 \t\n"
    assert json.loads(dumps({"a": text})) == {"a": text}
    engine.store.run("INSERT INTO business_keys (tenant, namespace, bkey, case_id, step_id, created_at) VALUES ('t', 'n', ?, 'c', 's', 1)", (text,))
    assert engine.store.one("SELECT bkey FROM business_keys")["bkey"] == text


def test_a_backup_from_sqlite_with_a_zero_fits_everywhere(engine):
    engine.store.run("INSERT INTO business_keys (tenant, namespace, bkey, case_id, step_id, created_at) VALUES ('t', 'n', ?, 'c', 's', 1)", (ZERO,))
    assert engine.store.one("SELECT bkey FROM business_keys WHERE bkey = ?", (ZERO,))["bkey"] == "Diwali\ufffdoffer"
