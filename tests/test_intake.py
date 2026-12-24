"""Doors: work coming in from a website or a form, and people finishing or unsticking it on the screen."""
import json
import os
import threading
import urllib.parse

import pytest

from devil_flow import Engine, FunctionStep, asks, expr
from devil_flow.access import Users
from devil_flow.api import Api
from devil_flow.errors import AccessDenied, DataError, TransientError
from devil_flow.flow import parse_flow
from devil_flow.intake import MAX_BYTES, Doors, TooMany, check_door, clean
from devil_flow.store import dumps

from test_api import call, serve

FLOWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows")
PEOPLE = {"people": {p: {"address": p, "channel": "console"} for p in ("ravi", "asha")}}
LEAD = {"flow": "lead", "case_key": "=trigger.lead_id", "steps": {
    "call": {"type": "human.task", "params": {"assignee": "=config.owner", "title": "Call {{ trigger.name }}", "data": "=trigger"}},
    "tell": {"type": "notify.message", "params": {"to": "ravi", "text": "{{ call.outcome }}"}}},
    "edges": [{"from": "call", "to": "tell"}]}
POST = {"flow": "post", "case_key": "=trigger.post_id", "steps": {"keep": {"type": "core.set", "params": {"by": "=trigger.submitted_by"}}}}
WEB = {"kind": "web", "flow": "lead", "title": "Website enquiry", "id_field": "lead_id", "id_prefix": "WEB",
       "fields": [{"name": "name", "required": True}, {"name": "email", "kind": "email"}, {"name": "message", "kind": "long"}],
       "config": {"owner": "ravi", **PEOPLE}}
FORM = {"kind": "people", "flow": "post", "title": "New post", "id_field": "post_id", "id_prefix": "POST", "person_field": "submitted_by",
        "fields": [{"name": "caption", "kind": "long", "required": True, "max": 2200}, {"name": "image_url", "kind": "url", "required": True}],
        "config": PEOPLE}


@pytest.fixture
def site(engine):
    for f in (LEAD, POST):
        engine.publish(f)
    key = Doors(engine).add("kaveri", "website", WEB)
    assert Doors(engine).add("kaveri", "post", FORM) is None
    users = Users(engine)
    as_ = {who: {"Authorization": "Bearer " + users.add(tenant, name, role)} for who, tenant, name, role in (
        ("ravi", "kaveri", "ravi", "manager"), ("asha", "kaveri", "asha", "member"), ("viewer", "kaveri", "vik", "viewer"),
        ("other", "zenith", "asha", "owner"))}
    srv, base = serve(Api(engine, token="t0ken").handler())
    yield engine, base, {"Authorization": f"Bearer {key}"}, as_
    srv.shutdown()


# ------------------------------------------------------------------ the website's door

def test_a_website_entry_starts_the_doors_flow_with_the_doors_settings(site):
    engine, base, key, _ = site
    code, answer = call(base, "POST", "/intake", {"name": " Meera ", "email": "m@example.com", "owner": "evil", "lead_id": "X",
                                                  "config": {"owner": "evil"}, "tenant": "zenith", "flow": "post"}, key)
    assert (code, answer) == (200, {"received": True})
    [c] = engine.cases()
    case = engine.case(c["case_id"])
    assert (case["tenant"], case["flow_id"], case["config"]["owner"]) == ("kaveri", "lead", "ravi")
    assert case["trigger"].pop("lead_id").startswith("WEB-")
    assert case["trigger"] == {"name": "Meera", "email": "m@example.com", "message": ""}
    assert engine.journal(c["case_id"])[0]["actor"] == "door:website"


def test_a_website_form_post_works_too(site):
    engine, base, key, _ = site
    raw = urllib.parse.urlencode({"name": "మీరా", "message": "hi"}).encode()
    assert call(base, "POST", "/intake", raw=raw, headers={**key, "Content-Type": "application/x-www-form-urlencoded"})[0] == 200
    assert engine.case(engine.cases()[0]["case_id"])["trigger"]["name"] == "మీరా"


def test_the_same_submission_starts_one_case(site):
    engine, base, key, _ = site
    for _ in range(3):
        assert call(base, "POST", "/intake", {"name": "Meera", "submission_id": "form-0001"}, key)[0] == 200
    assert call(base, "POST", "/intake", {"name": "Meera"}, {**key, "Idempotency-Key": "form-0001"})[0] == 200
    assert len(engine.cases()) == 1
    for _ in range(2):  # without an id these are two enquiries
        call(base, "POST", "/intake", {"name": "Meera"}, key)
    assert len(engine.cases()) == 3


@pytest.mark.parametrize("body, wrong", [
    ({}, "Name is missing"), ({"name": "  "}, "Name is missing"), ({"name": "x" * 301}, "too long"), ({"name": {"a": 1}}, "must be text"),
    ({"name": "a", "email": "nope"}, "not an email"), ([1], "named fields"), ({"name": "a", "submission_id": "../x"}, "submission_id"),
])
def test_bad_entries_are_refused_with_the_reason(site, body, wrong):
    engine, base, key, _ = site
    code, text = call(base, "POST", "/intake", body, key)
    assert code == 400 and wrong in text and engine.cases() == []


def test_a_huge_entry_is_refused(site):
    engine, base, key, _ = site
    code, _ = call(base, "POST", "/intake", raw=b" " * (MAX_BYTES + 1), headers=key)
    assert code == 400 and engine.cases() == []


def test_the_doors_key_opens_nothing_else(site):
    engine, base, key, as_ = site
    for method, path in (("GET", "/cases"), ("POST", "/cases"), ("GET", "/app/data"), ("POST", "/app/submit"), ("GET", "/secrets"), ("POST", "/flows")):
        assert call(base, method, path, {} if method == "POST" else None, key)[0] == 401
    for bad in ({}, {"Authorization": "Bearer dfi_wrong"}, {"Authorization": "Bearer t0ken"}, as_["ravi"]):
        assert call(base, "POST", "/intake", {"name": "a"}, bad)[0] == 401
    assert engine.cases() == []


def test_a_new_key_or_a_removed_door_stops_the_old_key(site):
    engine, base, key, _ = site
    doors = Doors(engine)
    assert key["Authorization"].removeprefix("Bearer ") not in dumps(engine.store.all("SELECT * FROM doors"))
    assert doors.add("kaveri", "website", {**WEB, "title": "Changed"}) is None  # new settings, same key
    assert call(base, "POST", "/intake", {"name": "a"}, key)[0] == 200
    new = {"Authorization": "Bearer " + doors.new_key("kaveri", "website")}
    assert call(base, "POST", "/intake", {"name": "a"}, key)[0] == 401
    assert call(base, "POST", "/intake", {"name": "a"}, new)[0] == 200
    with pytest.raises(KeyError):
        doors.new_key("kaveri", "post")
    assert doors.remove("kaveri", "website") and call(base, "POST", "/intake", {"name": "a"}, new)[0] == 401


def test_limits_per_minute_and_per_day(engine, clock):
    engine.publish(LEAD)
    doors = Doors(engine)
    door = doors.by_key(doors.add("kaveri", "website", {**WEB, "per_minute": 2, "per_day": 3}))
    other = doors.by_key(doors.add("zenith", "website", WEB))
    for _ in range(2):
        doors.receive(door, {"name": "a"})
    with pytest.raises(TooMany):
        doors.receive(door, {"name": "a"})
    doors.receive(other, {"name": "a"})  # another client's door is not affected
    clock.advance(60)
    doors.receive(door, {"name": "a"})
    clock.advance(60)
    with pytest.raises(TooMany):
        doors.receive(door, {"name": "a"})
    clock.advance(86400)
    doors.receive(door, {"name": "a"})


def test_the_website_hears_when_it_must_wait(site):
    engine, base, key, _ = site
    Doors(engine).add("kaveri", "website", {**WEB, "per_minute": 1})
    assert [call(base, "POST", "/intake", {"name": "a"}, key)[0] for _ in range(2)] == [200, 429]


def test_the_last_place_is_given_once(store, registry, clock):
    if store.kind != "postgres":
        pytest.skip("needs Postgres")
    main = Engine(store, registry, clock)
    main.publish(LEAD)
    doors = Doors(main)
    door = doors.by_key(doors.add("kaveri", "website", {**WEB, "per_minute": 5}))
    got = []

    def send():
        try:  # each thread has its own connection
            got.append(doors.receive(door, {"name": "a"})[1])
        except TooMany:
            got.append(None)

    threads = [threading.Thread(target=send) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert got.count(True) == 5 and got.count(None) == 7


@pytest.mark.parametrize("change", [
    {"kind": "open"}, {"flow": None}, {"fields": []}, {"fields": [{"name": "lead_id"}]}, {"fields": [{"name": "path"}]},
    {"fields": [{"name": "a"}, {"name": "a"}]}, {"fields": [{"name": "A b"}]}, {"fields": [{"name": "a", "kind": "file"}]},
    {"fields": [{"name": "a", "max": 9999999}]}, {"per_minute": 0}, {"per_day": True}, {"person_field": "name"}, {"id_prefix": "a b"}, {"flwo": "x"},
])
def test_bad_door_settings_are_refused(change):
    with pytest.raises(ValueError):
        check_door({**WEB, **change})


def test_a_door_needs_a_flow_the_client_can_run(engine):
    engine.for_tenant("zenith").publish(LEAD)  # private to another client
    with pytest.raises(KeyError):
        Doors(engine).add("kaveri", "website", WEB)


# ------------------------------------------------------------------ the staff's form

def test_staff_send_in_a_post_under_their_own_name(site):
    engine, base, _, as_ = site
    d = call(base, "GET", "/app/data", headers=as_["asha"])[1]
    assert [(f["door"], f["title"]) for f in d["forms"]] == [("post", "New post")]
    assert "address" not in json.dumps(d["forms"])  # none of the door's settings
    entry = {"door": "post", "submission_id": "abcdefgh", "values": {
        "caption": "Hello", "image_url": "https://x.example/a.jpg", "submitted_by": "ravi"}}
    code, first = call(base, "POST", "/app/submit", entry, as_["asha"])
    assert code == 201 and engine.case(first["case_id"])["trigger"]["submitted_by"] == "asha"
    assert call(base, "POST", "/app/submit", entry, as_["asha"]) == (200, {"case_id": first["case_id"], "created": False})
    assert call(base, "POST", "/app/submit", entry, as_["ravi"])[0] == 201  # the same id from someone else is another post
    code, text = call(base, "POST", "/app/submit", {**entry, "values": {"caption": "x", "image_url": "final.jpg"}}, as_["asha"])
    assert code == 400 and "https://" in text


def test_who_may_not_send_in(site):
    engine, base, _, as_ = site
    entry = {"door": "post", "values": {"caption": "x", "image_url": "https://x.example/a.jpg"}}
    assert call(base, "GET", "/app/data", headers=as_["viewer"])[1]["forms"] == []
    assert call(base, "GET", "/app/data", headers=as_["other"])[1]["forms"] == []
    assert call(base, "POST", "/app/submit", entry, as_["viewer"])[0] == 403
    assert call(base, "POST", "/app/submit", entry, as_["other"])[0] == 403
    assert call(base, "POST", "/app/submit", {**entry, "door": "website"}, as_["asha"])[0] == 403
    assert engine.cases() == []


# ------------------------------------------------------------------ finishing and unsticking on the screen

def test_a_call_is_recorded_on_the_screen(site):
    engine, base, key, as_ = site
    call(base, "POST", "/intake", {"name": "Meera"}, key)
    engine.run_until_idle()
    [t] = call(base, "GET", "/app/data", headers=as_["ravi"])[1]["stuck"]
    assert t["mine"] and t["finish"] == {"simple": True, "fields": [{"name": "outcome", "kind": "text", "required": True, "value": None}]}
    for who, user_id in (("asha", "asha"), ("viewer", "vik")):
        assert call(base, "GET", "/app/data", headers=as_[who])[1]["stuck"] == []
        Users(engine).open_flow("kaveri", WEB["flow"], user_id, "owner")
    assert not call(base, "GET", "/app/data", headers=as_["asha"])[1]["stuck"][0]["mine"]
    assert "finish" not in call(base, "GET", "/app/data", headers=as_["viewer"])[1]["stuck"][0]
    assert call(base, "POST", f"/cases/{t['case_id']}/steps/{t['step']}/finish", {"output": {"outcome": "quote sent"}}, as_["ravi"])[0] == 200
    engine.run_until_idle()
    assert engine.case(t["case_id"])["status"] == "completed"
    assert "quote sent" in dumps(engine.outbox())


def test_a_stuck_step_says_which_ways_out_are_safe(engine, registry, clock):
    def no_answer(key):
        raise TransientError("no answer")

    registry.add(FunctionStep("t.send", lambda ctx, p: ctx.effect("send", no_answer), side_effect="write"))
    registry.add(FunctionStep("t.wrong", lambda ctx, p: (_ for _ in ()).throw(DataError("vendor not found")), side_effect="pure"))
    engine.publish({"flow": "s", "case_key": "=trigger.id", "steps": {"send": {"type": "t.send", "retry": {"max_attempts": 1}}}})
    engine.publish({"flow": "w", "case_key": "=trigger.id", "steps": {"look": {"type": "t.wrong"}}})
    users = Users(engine)
    boss = users.login(users.add("kaveri", "ravi", "manager"))
    member = users.login(users.add("kaveri", "asha", "member"))
    from devil_flow import screen
    for f in ("s", "w"):
        users.open_flow("kaveri", f, "ravi", "owner")
        users.open_flow("kaveri", f, "asha", "owner")
        engine.start_case(f, {"id": "1"}, tenant="kaveri")
    engine.run_until_idle()
    ways = {s["step"]: s["fix"] for s in screen.data(boss)["stuck"]}
    assert ways["send"] == {"unsure": True, "can_confirm": True, "approval": False}
    assert ways["look"]["unsure"] is False
    seen = screen.data(member)["stuck"]
    assert len(seen) == 2 and all("fix" not in s for s in seen)


# ------------------------------------------------------------------ which answers a task needs

def flow_with(params, when=None):
    return parse_flow({"flow": "f", "version": 1, "steps": {"t": {"type": "human.task"}, "next": {"type": "core.set", "params": params}},
                       "edges": [{"from": "t", "to": "next", **({"when": when} if when else {})}]})


@pytest.mark.parametrize("params, when, data, want", [
    ({}, None, None, []),
    ({"a": "Said {{ t.outcome }}"}, None, None, [("outcome", "text", True, None)]),
    ({"a": "=coalesce(t.caption, trigger.caption)"}, None, {"caption": "old", "x": 1}, [("caption", "text", False, "old")]),
    ({}, "=t.ok", None, [("ok", "yesno", True, None)]),
    ({}, "=not t.ok and t.n > 5", None, [("ok", "yesno", True, None), ("n", "number", True, None)]),
    ({"a": "=t.total"}, None, {"total": 12.5}, [("total", "number", True, 12.5)]),
    ({"a": "=t"}, None, None, None), ({"a": "=t.a.b"}, None, None, None), ({"a": "=t.lines[0]"}, None, None, None),
    ({"a": "=t.vendor"}, None, {"vendor": {"name": "x"}}, None),
])
def test_the_questions_come_from_the_flow(params, when, data, want):
    got = asks.fields(flow_with(params, when), "t", data)
    assert (got if got is None else [(f["name"], f["kind"], f["required"], f["value"]) for f in got]) == want


def test_every_task_in_the_library_can_be_asked_or_says_it_cannot():
    for name in sorted(os.listdir(FLOWS)):
        with open(os.path.join(FLOWS, name), encoding="utf-8") as fh:
            flow = parse_flow({**json.load(fh), "version": 1})
        for step in flow.steps.values():
            if step.type == "human.task":
                got = asks.fields(flow, step.id)
                print(name, step.id, got and [(f["name"], f["kind"]) for f in got])
                assert got is None or all(f["name"] for f in got)


# ------------------------------------------------------------------ dates, amounts and choices

DAYS = [{"name": "first_day", "kind": "date", "required": True}, {"name": "last_day", "kind": "date", "not_before": "first_day"}]


def tidy(fields, values):
    return clean(check_door({**FORM, "fields": fields})["fields"], values)


def test_a_date_must_be_a_real_day():
    assert tidy(DAYS, {"first_day": "2028-02-29"}) == {"first_day": "2028-02-29", "last_day": ""}
    for bad in ("whenever", "2026-02-29", "20261224", "24-12-2026", "2026-W52-4", "2026-12-24T10:00"):
        with pytest.raises(ValueError):
            tidy(DAYS, {"first_day": bad})


def test_the_last_day_cannot_come_before_the_first():
    assert tidy(DAYS, {"first_day": "2026-12-24", "last_day": "2026-12-24"})["last_day"] == "2026-12-24"
    with pytest.raises(ValueError, match="Last day cannot be before First day"):
        tidy(DAYS, {"first_day": "2026-12-24", "last_day": "2026-12-23"})


@pytest.mark.parametrize("typed, amount", [("1500", 1500), ("1,500.50", 1500.5), ("₹1,50,000", 150000), ("Rs. 2,000/-", 2000), ("150,000", 150000), (84480, 84480)])
def test_an_amount_is_read_as_it_was_meant(typed, amount):
    assert tidy([{"name": "amount", "kind": "money"}], {"amount": typed}) == {"amount": amount}


@pytest.mark.parametrize("typed", ["1.5 lakh", "2k", "-500", "1e5", "1.500,50", "1,50", "1,5000", "1 500", "0", "1500.505", "about 200"])
def test_an_unclear_amount_is_refused_and_never_guessed(typed):
    with pytest.raises(ValueError, match="not an amount we can read"):
        tidy([{"name": "amount", "kind": "money"}], {"amount": typed})


def test_a_choice_takes_only_its_own_options():
    size = [{"name": "size", "kind": "choice", "options": ["Small", "Large"]}]
    assert tidy(size, {"size": "Large"}) == {"size": "Large"}
    with pytest.raises(ValueError, match="must be one of: Small, Large"):
        tidy(size, {"size": "Huge"})


@pytest.mark.parametrize("fields", [
    [{"name": "a", "kind": "choice"}], [{"name": "a", "options": ["x", "y"]}], [{"name": "a", "kind": "choice", "options": ["x"]}],
    [{"name": "a", "kind": "choice", "options": ["x", "x"]}], [{"name": "a", "kind": "choice", "options": ["x", 1]}],
    [{"name": "a", "kind": "date", "not_before": "b"}], [{"name": "b"}, {"name": "a", "kind": "date", "not_before": "b"}],
    [{"name": "b", "kind": "date"}, {"name": "a", "not_before": "b"}]])
def test_a_door_with_a_muddled_field_is_refused(fields):
    with pytest.raises(ValueError):
        check_door({**FORM, "fields": fields})
