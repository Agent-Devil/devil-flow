"""What is missing before a flow can run for a client: it names every hole at once, and calls nobody."""
import json
import os
import urllib.request

import pytest

from devil_flow import Users, ready
from devil_flow.cli import main
from devil_flow.demo import config as demo_config
from devil_flow.practice import PracticeServer
from devil_flow.ready import LOOK, MISSING, check
from devil_flow.schedule import Timers

FLOWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows")
PEOPLE = {"brand_manager": {"address": "+919800000001", "channel": "whatsapp"}, "marketing_head": {"address": "+91 98000 00002", "channel": "whatsapp"}}
FULL = {"people": PEOPLE, "contacts": {"ops": "+919800000003"}, "channels": {"ops": "whatsapp"},
        "whatsapp": {"phone_number_id": "1", "approval_template": "ask"}, "instagram": {"api_base": "https://graph.instagram.com/v24.0", "account_id": "17"}}


@pytest.fixture(autouse=True)
def nobody_is_called(monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_WA_APP_SECRET", "x")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("it called somebody"))


@pytest.fixture
def acme(engine):
    for name in os.listdir(FLOWS):
        with open(os.path.join(FLOWS, name), encoding="utf-8") as fh:
            engine.publish(json.load(fh))
    for name in ("instagram_token", "whatsapp_token"):
        engine.secrets.put("acme", name, "real")
    return engine.for_tenant("acme")


def without(config, *path):
    out = json.loads(json.dumps(config))
    at = out
    for p in path[:-1]:
        at = at[p]
    del at[path[-1]]
    return out


def missing(engine, config, flow="instagram_post"):
    return [text for level, text in check(engine, flow, config) if level == MISSING]


def test_nothing_is_missing(acme):
    assert check(acme, "instagram_post", FULL) == []


@pytest.mark.parametrize("path,says", [
    (("instagram", "account_id"), "config.instagram.account_id is not filled in (step album: url, step container: url, step parts: url, step publish: url)"),
    (("people", "marketing_head"), "marketing_head is not in config.people"),  # only named inside an if()
    (("people", "brand_manager", "channel"), "nothing reaches brand_manager"),
    (("contacts",), "nobody hears when a case stops"),
    (("channels",), "config.channels.ops"),
    (("whatsapp", "phone_number_id"), "config.whatsapp.phone_number_id"),
])
def test_one_hole_is_one_line(acme, path, says):
    found = missing(acme, without(FULL, *path))
    assert len(found) == 1 and says in found[0]


def test_a_number_without_its_country(acme):
    assert "brand_manager has no phone number" in missing(acme, {**FULL, "people": {**PEOPLE, "brand_manager": {"address": "9800000001", "channel": "whatsapp"}}})[0]


def with_(config, path, value):
    out = json.loads(json.dumps(config))
    at = out
    for p in path[:-1]:
        at = at.setdefault(p, {})
    at[path[-1]] = value
    return out


@pytest.mark.parametrize("path,value,says", [
    (("contacts", "ops"), "xyz", "ops has no phone number"),
    (("channels", "ops"), "email", "no way to send by 'email'"),
    (("people", "marketing_head", "channel"), "telegram", "no way to send by 'telegram'"),
    (("instagram", "api_base"), "graph.instagram.com/v24.0", "must start with http:// or https://"),
    (("instagram", "api_base"), "https://graph.insta gram.com", "has a space"),
    (("instagram", "api_base"), 5, "can't be used"),
    (("instagram", "api_base"), "http://169.254.169.254/latest", "can't be used"),
])
def test_filled_in_but_no_use(acme, path, value, says):
    found = missing(acme, with_(FULL, path, value))
    assert found and all(says in f for f in found)


@pytest.mark.parametrize("url,config,lacks", [
    ("=coalesce(config.a, config.b)", {}, ["config.a", "config.b"]), ("=coalesce(config.a, null)", {}, ["config.a"]),
    ("=coalesce(config.a, config.b)", {"b": "https://x.in"}, []), ("=coalesce(config.a, trigger.url)", {}, []),
    ("=coalesce(config.a, 'https://x.in')", {}, []),
    ("=config['shop']['url']", {"shop": {}}, ["config.shop.url"]), ("=get(config, 'shop')", {}, ["config.shop"]),
    ("=get(get(config, 'shop'), 'url')", {"shop": {"url": "https://x.in"}}, []), ("=get(config, 'shop', 'https://x.in')", {}, []),
    ("https://{{ config.host }}/{{ trigger.id }}", {}, ["config.host", "the address"]), ("https://{{ config.host }}/{{ trigger.id }}", {"host": "x.in"}, []),
])
def test_other_ways_to_read_a_setting(engine, url, config, lacks):
    engine.publish({"flow": "f", "case_key": "=trigger.id", "steps": {"s": {"type": "http.get", "params": {"url": url}}}})
    found = missing(engine.for_tenant("acme"), {"contacts": {"ops": "x"}, "channels": {"ops": "file"}, **config}, "f")
    assert [f.split(" is not")[0].split(" https")[0] for f in found] == lacks


def test_working_hours_written_wrongly(acme):
    config = with_(FULL, ("work_hours",), {"from": "9.30", "to": "18:30"})
    assert missing(acme, config) == [] and any("work_hours" in text for _, text in check(acme, "instagram_post", config))


def test_keys_that_are_not_there_or_not_real(acme):
    acme.secrets.put("acme", "whatsapp_token", "practice-whatsapp_token")
    acme.secrets.delete("acme", "instagram_token")
    found = " ".join(missing(acme, FULL))
    assert "'instagram_token' is not stored: python -m devil_flow secret acme instagram_token (step album, step container, step parts, step publish)" in found
    assert "'whatsapp_token' is the one from the practice world" in found


def test_another_clients_keys_do_not_count(engine, acme):
    assert any("'instagram_token' is not stored" in m for m in missing(engine.for_tenant("other"), FULL))


def test_what_may_be_left_out_is_only_worth_a_look(acme):
    for name in ("shop_token", "aws_access_key", "aws_secret_key"):
        acme.secrets.put("acme", name, "real")
    settings = {**FULL, "people": {"ops": PEOPLE["brand_manager"]}, "shop": {"orders_url": "https://shop.example/orders"}, "lake": {"url": "s3://b/f"}}
    found = check(acme, "data_sync_files", settings)
    assert {level for level, _ in found} == {LOOK} and any("config.lake.region" in text for _, text in found)
    assert any("config.shop.next_page_as" in text for _, text in found)
    for name in ("aws_access_key", "aws_secret_key"):
        acme.secrets.delete("acme", name)
    assert len(missing(acme, settings, "data_sync_files")) == 2
    assert missing(acme, {**settings, "lake": {"url": "orders"}}, "data_sync_files") == []  # a folder needs no key


def test_something_to_fall_back_on(acme):
    settings = {**FULL, "crm": {"api_base": "https://crm.example"}, "triage": {"lead": "brand_manager", "teams": {"refund": "marketing_head", "other": "nobody_known"}}}
    acme.secrets.put("acme", "crm_token", "real")
    assert ["nobody_known" in m for m in missing(acme, settings, "support_triage")] == [True]
    settings["triage"]["teams"].pop("other")
    assert missing(acme, settings, "support_triage") == []
    settings["triage"]["engine"] = "claude"
    assert "anthropic_api_key" in missing(acme, settings, "support_triage")[0]


def test_people_who_only_use_the_app(engine, acme):
    Users(engine).add("acme", "brand_manager", "manager")
    found = check(acme, "instagram_post", {**FULL, "people": {**PEOPLE, "brand_manager": {"address": "x"}}})
    assert [(level, "only sees it in the app" in text) for level, text in found] == [(LOOK, True)]


def test_left_over_from_the_practice_world(acme):
    world = PracticeServer()
    try:
        found = check(acme, "instagram_post", demo_config(world))
    finally:
        world.httpd.server_close()
    assert any("practice world" in text for _, text in found)


def test_every_flow_can_be_checked(acme):
    for name in os.listdir(FLOWS):
        flow = json.load(open(os.path.join(FLOWS, name), encoding="utf-8"))["flow"]
        assert any(text.startswith("config.contacts.ops") for text in missing(acme, {}, flow))


def test_the_settings_are_those_of_the_timer(engine, acme):
    assert ready.starters(acme, "instagram_post") == []
    Timers(engine).add("acme", "instagram_post", 60, FULL)
    assert ready.starters(acme, "instagram_post") == [("timer instagram_post", FULL)]
    assert ready.starters(engine.for_tenant("other"), "instagram_post") == []


def test_the_command(tmp_path, capsys, monkeypatch):
    db = f"sqlite:///{tmp_path / 'a.db'}"
    main(["--db", db, "publish", os.path.join(FLOWS, "instagram_post.json")])
    settings = tmp_path / "acme.json"
    settings.write_text(json.dumps(without(FULL, "contacts")))
    with pytest.raises(SystemExit) as stop:
        main(["--db", db, "ready", "instagram_post", "--tenant", "acme", "--config", str(settings)])
    out = capsys.readouterr().out
    assert stop.value.code == 1 and "Nothing starts this flow by itself" in out and "MISSING  config.contacts.ops" in out
    with pytest.raises(SystemExit, match="no_such"):
        main(["--db", db, "ready", "no_such", "--tenant", "acme"])
