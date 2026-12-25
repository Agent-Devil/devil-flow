"""Keys that are renewed with the key itself, and only while they are still good: an Instagram login (renewed.py, key_in)."""
import json
import types
from urllib.parse import parse_qs, urlsplit

import pytest
from test_outgoing import run, sites  # noqa: F401 - sites is a fixture

from devil_flow import Engine
from devil_flow.renewed import current
from devil_flow.storage import OURS

DAY = 86400
SIXTY = 5183944  # what Meta's page gives as an example


@pytest.fixture
def meta(sites, clock):  # noqa: F811
    """Renews a key for sixty days, but not in its first 24 hours and not after its end."""
    a, _ = sites
    a.key, a.made, a.asked = "IG-key-0", clock.now(), []

    def reply(path):
        q = {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
        if not path.startswith("/refresh"):
            ok = a.got[-1][2].get("authorization") == f"Bearer {a.key}"
            return (200, {}, b"{}") if ok else (401, {}, b'{"error": {"message": "expired"}}')
        a.asked.append(q)
        age = clock.now() - a.made
        if q != {"grant_type": "ig_refresh_token", "access_token": a.key} or not DAY <= age < 60 * DAY or a.down:
            return 400, {}, json.dumps({"error": {"message": "Error validating access token " + q.get("access_token", "")}}).encode()
        a.key, a.made = f"IG-key-{len(a.asked)}", clock.now()
        return 200, {}, json.dumps({"access_token": a.key, "token_type": "bearer", "expires_in": SIXTY}).encode()
    a.reply, a.down = reply, False
    a.recipe = json.dumps({"renew_at": a.url + "/refresh", "key_in": "access_token", "send": {"grant_type": "ig_refresh_token", "access_token": "IG-key-0"}})
    return a


def days(engine, clock, n, looks=4):
    for _ in range(int(n * looks)):
        clock.advance(DAY / looks)
        engine.tick()


def test_it_lives_on_for_a_year_without_a_single_case(engine, clock, meta):
    engine.secrets.put("c", "ig", meta.recipe)
    engine.tick()
    assert len(meta.asked) == 1 and current(engine.secrets, "c", "ig")[0] == "IG-key-0"  # too young, and still in use
    days(engine, clock, 365, looks=1)
    assert current(engine.secrets, "c", "ig")[0] == meta.key != "IG-key-0"
    assert 12 <= len(meta.asked) <= 15 and engine.outbox() == []  # about once a month, and nobody was bothered
    cid = run(engine, "http.get", {"url": meta.url + "/x", "auth_secret": "ig"})
    assert engine.case(cid)["status"] == "completed"


def test_ops_hears_it_weeks_before_the_end(engine, clock, meta):
    engine.publish({"flow": "f", "case_key": "=trigger.id", "steps": {"s": {"type": "core.set"}}})
    engine.start_case("f", {"id": "1"}, tenant="c", config={"contacts": {"ops": "ops"}})
    engine.run_until_idle()
    engine.secrets.put("c", "ig", meta.recipe)
    days(engine, clock, 2)
    meta.down = True
    days(engine, clock, 31)
    assert engine.outbox() == []  # it failed once or twice
    days(engine, clock, 2)
    (m,) = engine.outbox()
    text = m["body"]["text"]
    assert m["tenant"] == "c" and m["recipient"] == "ops" and "'ig'" in text and "It ends on" in text and "IG-key" not in text
    days(engine, clock, 7)
    assert len(engine.outbox()) == 2  # once a week, not every day
    meta.down = False
    days(engine, clock, 2)
    assert current(engine.secrets, "c", "ig")[0] == meta.key and len(engine.outbox()) == 2


def test_a_client_without_ops_and_two_servers(engine, store, registry, clock, meta):
    engine.secrets.put("c", "ig", meta.recipe)
    engine.secrets.put("d", "plain", "a-plain-key")
    meta.down = True
    other = Engine(store, registry, clock, worker_id="w2")
    for _ in range(3):
        engine.tick()
        other.tick()
        clock.advance(DAY)
    assert len(meta.asked) == 3  # one of them asks, once a day
    assert [m["tenant"] for m in engine.outbox()] == [OURS]


def test_a_new_key_put_in_meanwhile_stays(engine, clock, meta):
    engine.secrets.put("c", "ig", meta.recipe)
    clock.advance(2 * DAY)
    inner = meta.reply

    def reply(path):
        engine.secrets.put("c", "ig", meta.recipe.replace("IG-key-0", "typed-in-now"))
        return inner(path)
    meta.reply = reply
    engine.tick()
    assert meta.asked and current(engine.secrets, "c", "ig")[0] == "typed-in-now"


def test_a_recipe_that_cannot_work_is_refused(engine):
    with pytest.raises(ValueError, match="key_in"):
        engine.secrets.put("c", "ig", json.dumps({"renew_at": "https://graph.instagram.com/refresh_access_token", "key_in": "token",
                                                  "send": {"grant_type": "ig_refresh_token", "access_token": "x"}}))


def test_the_key_is_masked(engine, meta):
    engine.secrets.put("c", "ig", meta.recipe)
    assert "IG-key-0" in engine.secrets.values("c")


def test_a_system_that_is_away_does_not_stop_the_clock_for_long(engine, clock, meta, monkeypatch):
    from devil_flow import renewed
    from devil_flow.errors import TransientError
    tried, now = [], [0.0]

    def away(doc, name, secrets):
        tried.append(name)
        now[0] += 30
        raise TransientError("away")
    monkeypatch.setattr(renewed, "_fetch", away)
    monkeypatch.setattr(renewed, "time", types.SimpleNamespace(monotonic=lambda: now[0]))  # not the one all threads use
    for n in range(7):
        engine.secrets.put("c", f"ig{n}", meta.recipe)
    engine.tick()
    assert tried == ["ig0", "ig1", "ig2"]
    clock.advance(61)
    engine.tick()
    clock.advance(61)
    engine.tick()
    assert tried == [f"ig{n}" for n in range(7)]  # the others had their turn, and nobody a second one
