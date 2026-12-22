"""Classify, Match and Report: the general step skills, alone and inside whole flows on the practice world."""
import json
import os

import pytest

from devil_flow import FlowInvalid
from devil_flow.practice import PracticeServer
from devil_flow.steps.skills import ClassifyStep, MatchStep, ReportStep

FLOWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows")
LABELS = [{"label": "delivery", "keywords": ["late", "courier", "where", "tracking"]},
          {"label": "complaint", "keywords": ["damaged", "broken", "wrong"]},
          {"label": "partnership", "keywords": ["collab", "bulk", "reseller"]}]


@pytest.fixture
def world():
    srv = PracticeServer().start()
    yield srv
    srv.stop()


class Ctx:  # enough of a step context for the pure parts
    config: dict = {}


def load(name):
    with open(os.path.join(FLOWS, name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


# ------------------------------------------------------------------ classify

def test_classify_rules_picks_a_label_and_flags_unsure():
    st = ClassifyStep()
    out = st.run(Ctx(), {"item": "My parcel is late, where is the courier tracking?", "labels": LABELS})
    assert out["label"] == "delivery" and out["confidence"] == 1.0 and not out["needs_human"]
    mixed = st.run(Ctx(), {"item": "the courier left the jar damaged", "labels": LABELS})
    assert mixed["needs_human"]  # two topics: a person decides
    none = st.run(Ctx(), {"item": "hello", "labels": LABELS})
    assert none["label"] is None and none["needs_human"]


def test_classify_with_claude_stand_in(engine, world):
    engine.secrets.put("t", "anthropic_api_key", "practice-key")
    doc = {"flow": "c", "case_key": "=trigger.id", "steps": {"sort": {"type": "classify.item", "params": {
        "item": "=trigger.text", "engine": "claude", "labels": LABELS}}}, "edges": []}
    fid, _ = engine.publish(doc)
    cid, _ = engine.start_case(fid, {"id": "1", "text": "Want to do a collab for bulk orders"}, tenant="t",
                               config=world.config())
    engine.run_until_idle()
    out = engine.state(cid).outputs["sort"]
    assert out["engine"] == "claude" and out["label"] == "partnership" and "not a real model" in out["model"]
    sent = [r for r in world.world.log if r["path"] == "/anthropic/v1/messages"]
    assert len(sent) == 1


def test_classify_masks_what_claude_sees_and_restores_its_answer(engine, monkeypatch):
    sent = []

    def fake_claude(ctx, model, system, user, max_tokens=300):
        sent.append(system + user)
        item = json.loads(user.split("<item>")[1].split("</item>")[0])
        return {"model": "fake", "content": [{"type": "text", "text": json.dumps(
            {"label": "delivery", "confidence": 0.9, "reason": f"{item['from']} at {item['phone']} asks about a parcel"})}]}

    monkeypatch.setattr("devil_flow.steps.skills.call_claude", fake_claude)
    doc = {"flow": "c3", "case_key": "=trigger.id", "steps": {"sort": {"type": "classify.item", "params": {
        "item": "=trigger.item", "engine": "claude", "labels": LABELS}}}, "edges": []}
    engine.publish(doc)
    item = {"from": "Asha Rao", "phone": "98480 22338", "address": "12 MG Road", "text": "Asha here, PAN ABCPE1234F, where is it?"}
    cid, _ = engine.start_case("c3", {"id": "1", "item": item}, tenant="t",
                               config={"people": {"asha": {"name": "Asha Rao", "address": "x"}}})
    engine.run_until_idle()
    assert len(sent) == 1 and not any(v in sent[0] for v in ("Asha Rao", "22338", "MG Road", "ABCPE1234F"))
    out = engine.state(cid).outputs["sort"]
    assert out["label"] == "delivery" and out["reason"] == "Asha Rao at 98480 22338 asks about a parcel"


def test_classify_claude_bad_key_stops_for_a_person(engine, world):
    engine.secrets.put("t", "anthropic_api_key", "bad")
    doc = {"flow": "c2", "case_key": "=trigger.id", "steps": {"sort": {"type": "classify.item", "params": {
        "item": "x", "engine": "claude", "labels": LABELS}}}, "edges": []}
    fid, _ = engine.publish(doc)
    cid, _ = engine.start_case(fid, {"id": "1"}, tenant="t", config=world.config())
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "blocked"  # a refused key is permanent: a person must fix the key


def test_classify_validation():
    doc = {"flow": "c3", "case_key": "=trigger.id", "steps": {"sort": {"type": "classify.item", "params": {
        "item": "x", "labels": ["only_one"]}}}, "edges": []}
    from devil_flow.flow import validate
    from devil_flow.steps import default_registry
    with pytest.raises(FlowInvalid):
        validate(doc, default_registry())


# ------------------------------------------------------------------ match

def test_match_pairs_leftovers_and_ties():
    left = [{"id": "ORD-1", "city": "Pune", "amt": 100}, {"id": "ORD-2", "city": "Goa", "amt": 50},
            {"id": "ORD-3", "city": "Kochi", "amt": 70}]
    right = [{"ref": "ord 1", "city": "PUNE", "amt": 100.4}, {"ref": "ORD-3", "city": "kochi", "amt": 90},
             {"ref": "ORD-9", "city": "Surat", "amt": 1}]
    out = MatchStep().run(Ctx(), {"left": left, "right": right, "min_score": 0.6, "rules": [
        {"left": "id", "right": "ref", "how": "text", "weight": 2},
        {"left": "amt", "right": "amt", "how": "number", "tolerance": 1}]})
    assert [(p["left_index"], p["right_index"]) for p in out["pairs"]] == [(0, 0), (2, 1)]
    assert out["pairs"][1]["failed_rules"] == ["amt~amt"]
    assert out["unmatched_left"] == [left[1]] and out["unmatched_right"] == [right[2]]
    assert not out["all_matched"]
    tie = MatchStep().run(Ctx(), {"left": [{"c": "Pune"}], "right": [{"c": "pune"}, {"c": "PUNE"}],
                                  "rules": [{"left": "c", "right": "c", "how": "text"}]})
    assert tie["pairs"] == [] and tie["counts"]["ambiguous"] == 1 and tie["unmatched_right"] == []


def test_match_dates_and_contains():
    out = MatchStep().run(Ctx(), {
        "left": [{"name": "Meera Iyer", "d": "2026-12-20"}], "right": [{"who": "meera", "d": "21/12/2026"}],
        "rules": [{"left": "name", "right": "who", "how": "contains"}, {"left": "d", "right": "d", "how": "date",
                                                                       "tolerance": 1}]})
    assert out["counts"]["paired"] == 1 and out["pairs"][0]["score"] == 1.0


# ------------------------------------------------------------------ report

def test_report_groups_totals_markdown_csv():
    rows = [{"city": "Pune", "qty": 2, "total": 500}, {"city": "Pune", "qty": 1, "total": 150.5},
            {"city": "Goa", "qty": 4, "total": 1000}]
    out = ReportStep().run(Ctx(), {"title": "Orders", "rows": rows, "group_by": "city", "sum": ["qty", "total"],
                                   "columns": ["city", "qty", {"field": "total", "label": "Total", "format": "inr"}],
                                   "sort_by": "total", "descending": True, "limit": 2})
    assert out["totals"] == {"qty": 7, "total": 1650.5}
    assert out["groups"][0] == {"key": "Pune", "count": 2, "sums": {"qty": 3, "total": 650.5}}
    assert "| Goa | 4 | ₹1,000.00 |" in out["markdown"] or "1,000" in out["markdown"]
    assert "(1 more rows not shown)" in out["markdown"]
    assert out["csv"].splitlines()[0] == "city,qty,Total" and len(out["csv"].splitlines()) == 4


# ------------------------------------------------------------------ whole flows on the practice world

PEOPLE = {"lead": {"address": "+919800000021", "channel": "console"},
          "dispatch": {"address": "+919800000022", "channel": "console"},
          "ops": {"address": "+919800000023", "channel": "console"},
          "biz": {"address": "+919800000024", "channel": "console"}}
TRIAGE = {"lead": "lead", "teams": {"delivery": "dispatch", "complaint": "ops", "product_question": "ops",
                                   "partnership": "biz"}}


@pytest.mark.parametrize("engine_name", ["rules", "claude"])
def test_support_triage_routes_and_logs_once(engine, world, engine_name):
    for k in ("crm_token", "anthropic_api_key"):
        engine.secrets.put("brand", k, "practice")
    world.world.contacts["ct_1"] = {"id": "ct_1", "email": "meera@example.com", "name": "Meera"}
    fid, _ = engine.publish(load("support_triage"))
    cfg = {"people": PEOPLE, **world.config(), "triage": {**TRIAGE, "engine": engine_name}}
    cid, _ = engine.start_case(fid, {"message_id": "m1", "from": "Meera@example.com", "subject": "Order late",
                                     "text": "Where is my parcel? The courier tracking has not moved."},
                               tenant="brand", config=cfg)
    engine.run_until_idle()
    out = engine.state(cid).outputs
    assert engine.case(cid)["status"] == "completed"
    assert out["topic"] == {"topic": "delivery", "sorted_by": engine_name}
    assert out["tell_team"]["to"] == PEOPLE["dispatch"]["address"]
    assert [d["contact_id"] for d in world.world.deals.values()] == ["ct_1"]


def test_support_triage_unsure_goes_to_a_person(engine, world):
    engine.secrets.put("brand", "crm_token", "practice")
    fid, _ = engine.publish(load("support_triage"))
    cfg = {"people": PEOPLE, **world.config(), "triage": TRIAGE}
    cid, _ = engine.start_case(fid, {"message_id": "m2", "from": "new@example.com", "subject": "Hi",
                                     "text": "Hello there"}, tenant="brand", config=cfg)
    engine.run_until_idle()
    assert {t["step_id"]: t["status"] for t in engine.tasks(cid)}["pick"] == "waiting"
    engine.complete_human(cid, "pick", {"topic": "partnership"}, actor="lead")
    engine.run_until_idle()
    out = engine.state(cid).outputs
    assert out["topic"] == {"topic": "partnership", "sorted_by": "person"}
    assert engine.case(cid)["status"] == "completed" and world.world.deals == {}  # unknown customer: no CRM note


def test_delivery_check_finds_unshipped_orders_and_stray_parcels(engine, world):
    for k in ("shop_token", "courier_token", "storage_token"):
        engine.secrets.put("shop", k, "practice")
    fid, _ = engine.publish(load("delivery_check"))
    trig = {"day": "2026-12-21", "since": "2026-12-21", "until": "2026-12-22"}
    cfg = {"people": PEOPLE, **world.config()}
    cid, _ = engine.start_case(fid, trig, tenant="shop", config=cfg)
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"
    out = engine.state(cid).outputs
    orders = world.world.orders(trig["since"], trig["until"])
    assert out["pair"]["counts"] == {"left": len(orders), "right": len(orders), "paired": len(orders) - 1,
                                     "unmatched_left": 1, "unmatched_right": 1, "ambiguous": 0}
    assert out["pair"]["unmatched_right"][0]["ref"] == "ORD-999999"
    saved = world.world.objects["ops-reports/delivery/2026-12-21.json"]
    assert json.loads(saved["body"])["counts"]["unmatched_left"] == 1
    assert out["tell_ops"]["to"] == PEOPLE["ops"]["address"]
    texts = [m["body"]["text"] for m in engine.outbox("pending") if m["recipient"] == PEOPLE["ops"]["address"]]
    assert len(texts) == 1 and "Orders not shipped on 2026-12-21" in texts[0]
    _, created = engine.start_case(fid, trig, tenant="shop", config=cfg)
    assert created is False
