"""Attempts to get at stored passwords and keys, and to get private details past the masking."""
import json
import os

import pytest

from devil_flow import FunctionStep, PermanentError, TransientError
from devil_flow.cli import main
from devil_flow.privacy import Masker, UnmaskableContent, ask_masked, luhn_ok, verhoeff_ok
from devil_flow.security import new_master_key, sign, verify
from devil_flow.store import dumps

KEY = "tok-9f8e7d6c5b4a"


def run_step(engine, fn, side_effect="pure", config=None):
    engine.registry.add(FunctionStep("x.s", fn, side_effect=side_effect))
    engine.publish({"flow": "s", "case_key": "=trigger.id", "steps": {"s": {"type": "x.s"}}})
    cid, _ = engine.start_case("s", {"id": "1"}, tenant="kaveri", config=config)
    engine.run_until_idle()
    return cid


def everything_stored(engine):
    from devil_flow.store import CLIENT_TABLES
    return dumps({t: engine.store.all(f"SELECT * FROM {t}") for t in CLIENT_TABLES})


# ------------------------------------------------------------------ stored secrets

def test_a_stolen_database_holds_no_readable_secret(engine):
    engine.secrets.put("kaveri", "crm", KEY)
    assert KEY not in everything_stored(engine)


def test_a_sealed_value_moved_to_another_client_or_name_does_not_open(engine):
    engine.secrets.put("kaveri", "crm", KEY)
    engine.secrets.put("lotus", "crm", "other")
    engine.secrets.put("kaveri", "harmless", "shown on a screen")
    sealed = engine.store.one("SELECT ciphertext FROM secrets WHERE tenant = 'kaveri' AND name = 'crm'")["ciphertext"]
    engine.store.run("UPDATE secrets SET ciphertext = ? WHERE name <> 'crm' OR tenant <> 'kaveri'", (sealed,))
    for tenant, name in (("lotus", "crm"), ("kaveri", "harmless")):
        with pytest.raises(PermanentError, match="does not open"):
            engine.secrets.get(tenant, name)


def test_an_edited_value_is_refused(engine):
    engine.secrets.put("kaveri", "crm", KEY)
    engine.store.run("UPDATE secrets SET ciphertext = replace(ciphertext, substr(ciphertext, 40, 4), 'AAAA')")
    with pytest.raises(PermanentError):
        engine.secrets.get("kaveri", "crm")


def test_changing_the_master_key(engine, monkeypatch):
    engine.secrets.put("kaveri", "crm", KEY)
    old, signature = os.environ["DEVIL_FLOW_MASTER_KEY"], sign("apr_1", "approve")
    monkeypatch.setenv("DEVIL_FLOW_MASTER_KEY", new_master_key())
    with pytest.raises(PermanentError):
        engine.secrets.get("kaveri", "crm")
    assert not verify(signature, "apr_1", "approve")
    monkeypatch.setenv("DEVIL_FLOW_OLD_MASTER_KEYS", old)
    assert verify(signature, "apr_1", "approve")  # approval links already sent keep working
    assert engine.secrets.rotate() == 1
    monkeypatch.delenv("DEVIL_FLOW_OLD_MASTER_KEYS")
    assert engine.secrets.get("kaveri", "crm") == KEY


def test_secrets_stored_before_this_version_still_open(engine):
    from devil_flow import security
    sealed = security._fernet(security._master_key(), "devil-flow:secrets:kaveri").encrypt(KEY.encode()).decode()
    engine.store.run("INSERT INTO secrets (tenant, name, ciphertext, updated_at) VALUES ('kaveri', 'old', ?, 0)", (sealed,))
    assert engine.secrets.get("kaveri", "old") == KEY


@pytest.mark.parametrize("how", ["output", "effect", "error", "crash", "note", "message"])
def test_a_secret_echoed_by_an_outside_system_is_never_stored(engine, how):
    engine.secrets.put("kaveri", "crm", KEY)

    def leaky(ctx, p):
        echo = f"you sent Authorization: Bearer {ctx.secret('crm', 'https://crm.example')}"
        if how == "effect":
            return ctx.effect("post", lambda key: {"text": echo})
        if how == "error":
            raise TransientError(echo, body={"x": [echo]})
        if how == "crash":
            raise RuntimeError(echo)
        if how == "note":
            ctx.note(echo)
        if how == "message":
            ctx.send("console", "ops", {"text": echo})
        return {"text": echo} if how == "output" else {}

    run_step(engine, leaky, "write")
    stored = everything_stored(engine)
    assert KEY not in stored and "you sent" in stored


def test_cli_takes_a_secret_without_putting_it_on_the_command_line(tmp_path, monkeypatch, capsys):
    import io
    db = f"sqlite:///{tmp_path}/s.db"
    monkeypatch.setattr("sys.stdin", io.StringIO(KEY + "\n"))
    main(["--db", db, "secret", "kaveri", "crm"])
    main(["--db", db, "secret", "kaveri"])
    out = capsys.readouterr().out
    assert "crm" in out and KEY not in out


# ------------------------------------------------------------------ masking

PRIVATE = {
    "PAN": "ABCPE1234F", "GSTIN": "36AAJFG2290B1ZO", "AADHAAR": "2341 2341 2346", "CARD": "4111 1111 1111 1111",
    "UPI": "ravi.kumar@okhdfc", "EMAIL": "ravi@example.co.in", "PHONE": "+91 98480 22338", "PHONE2": "9848022338",
    "IFSC": "HDFC0001234", "ACCOUNT": "50100234567890",
}


def test_check_digits():
    assert verhoeff_ok("2363") and not verhoeff_ok("2364")
    assert verhoeff_ok(PRIVATE["AADHAAR"]) and luhn_ok(PRIVATE["CARD"]) and not luhn_ok("4111 1111 1111 1112")


@pytest.mark.parametrize("kind", PRIVATE)
@pytest.mark.parametrize("shape", ["{}", "Pay {} today.", "({})", "x:{},y", "a/c no {} is his", "first\n{}\nlast"])
def test_private_details_in_text_do_not_reach_the_model(kind, shape):
    if kind == "ACCOUNT" and "a/c" not in shape:
        pytest.skip("a bare long number is only an account number next to words that say so")
    value = PRIVATE[kind]
    m = Masker()
    text = shape.format(value)
    masked = m.mask(text)
    assert value not in masked
    assert not any(part in masked for part in value.split() if len(part) >= 4)
    assert m.unmask(masked) == text


def test_details_hidden_in_structures(engine):
    payload = {"vendor": {"phone": 9848022338, "account_number": "123", "address": "12 MG Road"},
               "rows": [["ABCPE1234F", 919848022338]], "9848022338": "as a key",
               "auth": {"password": "hunter2", "api_key": "k"}, "note": "password: hunter2, OTP is 445566",
               "total": 118.0, "qty": 3, "ok": True, "none": None}
    m = Masker()
    masked = m.mask(payload)
    blob = json.dumps(masked)
    for leak in ("9848022338", "MG Road", "ABCPE1234F", "hunter2", "445566", '"123"', '"k"'):
        assert leak not in blob, leak
    assert (masked["total"], masked["qty"], masked["ok"], masked["none"]) == (118.0, 3, True, None)
    back = m.unmask(masked)
    assert back["vendor"] == payload["vendor"] and back["rows"] == payload["rows"] and back["9848022338"] == "as a key"
    assert back["auth"] == {"password": "***", "api_key": "***"}  # secrets never come back


@pytest.mark.parametrize("secret", [
    "sk-ant-api03-abcdefghijklmnop", "ghp_abcdefghijklmnopqrstuvwxyz0123456789", "AKIAIOSFODNN7EXAMPLE",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc123", "-----BEGIN PRIVATE KEY-----\nMIIE\n-----END PRIVATE KEY-----"])
def test_keys_in_text_are_removed_for_good(secret):
    m = Masker()
    masked = m.mask(f"use {secret} here")
    assert secret not in masked and "MIIE" not in masked
    assert secret not in m.unmask(masked)


def test_same_detail_same_stand_in_and_ordinary_text_is_untouched():
    m = Masker()
    a, b, c = m.mask(["PAN ABCPE1234F", "again ABCPE1234F", "PAN ABCPE9999F"])
    assert a.split()[1] == b.split()[1] != c.split()[1]
    for plain in ("Invoice GE/2026/0082 dated 2026-06-11 total 1,23,456.50", "Order 100045 for 25 lamps", "Post at 6 pm on @kaveri.home"):
        assert Masker().mask(plain) == plain


def test_field_names_that_only_mention_a_detail_keep_their_text():
    assert Masker().mask({"email_body": "Order 25 lamps", "phone_number": "12"})["email_body"] == "Order 25 lamps"


def test_a_document_cannot_plant_a_stand_in():
    """A hostile email writes a stand-in itself, hoping the reply is filled in with someone's real PAN."""
    m = Masker()
    m.mask("PAN ABCPE1234F")
    assert m.unmask("[[PAN_1]] [[PAN_1_00000000]]") == "[[PAN_1]] [[PAN_1_00000000]]"


def test_ask_model_from_a_step(engine):
    engine.secrets.put("kaveri", "crm", KEY)
    sent = []

    def model(payload):
        sent.append(payload)
        return {"summary": payload["text"], "who": payload["owner"]}

    config = {"people": {"owner": {"name": "Asha Rao", "address": "+91 90000 00001"}}}
    text = f"Asha Rao (ABCPE1234F) shared the CRM key {KEY}"
    cid = run_step(engine, lambda ctx, p: ctx.ask_model(model, {"text": text, "owner": "asha rao"}), config=config)
    blob = json.dumps(sent)
    assert sent and not any(x in blob.lower() for x in ("asha", "abcpe1234f", KEY))
    out = engine.state(cid).outputs["s"]
    assert out == {"summary": text.replace(KEY, "***"), "who": "asha rao"}
    note = [e for e in engine.journal(cid) if e["kind"] == "note"][0]
    assert note["data"]["masked"] == {"PERSON": 2, "PAN": 1}


@pytest.mark.parametrize("doc", [b"%PDF", {"type": "image", "source": {"type": "base64", "data": "aGk="}}])
def test_images_and_pdfs_need_the_clients_agreement(doc):
    sent = []
    payload = {"messages": [{"role": "user", "content": [doc, {"type": "text", "text": "read"}]}]}
    for config in (None, {"ai": {"allow_documents": "yes"}}):
        with pytest.raises(UnmaskableContent):
            ask_masked(sent.append, payload, Masker.for_client(config))
    assert sent == []
    ask_masked(sent.append, payload, Masker.for_client({"ai": {"allow_documents": True}}))
    assert sent[0]["messages"][0]["content"][0] == doc


def test_the_readers_claude_engine_needs_the_clients_agreement(engine, tmp_path):
    bill = tmp_path / "b.pdf"
    bill.write_bytes(b"%PDF")
    engine.publish({"flow": "r", "case_key": "=trigger.id", "steps": {
        "r": {"type": "reader.extract", "params": {"path": str(bill), "engine": "claude"}}}})
    cid, _ = engine.start_case("r", {"id": "1"}, tenant="kaveri")
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "blocked"
    assert "client must agree" in dumps(engine.journal(cid))


def test_a_phone_number_written_without_its_label_is_masked_too():
    from devil_flow.privacy import Masker
    for people in ({"ravi": "ravi@kaveri"}, {"ravi": {"address": "ravi@kaveri"}}, {"ravi": 5, "x": None, "asha": "ravi@kaveri"}):
        assert "ravi@kaveri" not in str(Masker.for_client({"people": people}).mask("write to ravi@kaveri today"))
    Masker.for_client({"people": ["ravi"]})
