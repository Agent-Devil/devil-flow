"""Every figure in the owner's report comes from the journal and the baseline, and errs on the low side."""
import datetime as dt
import importlib.util
import json
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from devil_flow.api import Api
from devil_flow.cli import main
from devil_flow.savings import (IST, Savings, baseline_from_brief, check_baseline, check_wording, facts, month_bounds,
                                narrate, to_html, to_markdown)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLOW = {"flow": "work", "name": "Work", "case_key": "=trigger.id", "steps": {
    "ask": {"type": "human.task", "params": {"assignee": "p", "title": "t"}},
    "do": {"type": "core.set", "params": {"n": "=trigger.n", "ok": "=ask.ok"}}}, "edges": [{"from": "ask", "to": "do"}]}
BASE = {"department": "Support", "work": "Answering", "unit": "answer", "minutes_per_unit": 10, "basis": "measured",
        "source": "timed", "agreed_by": "Owner", "agreed_on": "1 Jan 2026", "hourly_cost": 300, "hourly_cost_source": "payroll",
        "people_minutes": {"approval": 1, "human_task": 2, "fix": 5}, "people_minutes_source": "timed"}


@pytest.fixture
def eng(engine, clock):
    clock.t = dt.datetime(2026, 1, 5, 10, tzinfo=IST).timestamp()
    engine.publish(FLOW)
    return engine


def finish(eng, i, tenant="a", n=1, ok=True, **kw):
    c, _ = eng.start_case("work", {"id": i, "n": n}, tenant=tenant, **kw)
    eng.run_until_idle()
    eng.complete_human(c, "ask", {"ok": ok}, actor="p")
    eng.run_until_idle()
    return c


def baseline(eng, tenant="a", **kw):
    doc = {**BASE, **kw}
    Savings(eng).set_baseline(tenant, "work", {k: v for k, v in doc.items() if v is not None}, "me", 0)


def report(eng, clock, month="2026-01", tenant="a"):
    clock.t = max(clock.t, dt.datetime(2026, 2, 1, tzinfo=IST).timestamp())
    return Savings(eng).report(tenant, month)


def test_the_sum(eng, clock):
    baseline(eng)
    Savings(eng).set_baseline("a", "*", {"company": "A", "devil_monthly_cost": 100, "devil_cost_source": "contract"}, "me", 0)
    for i in range(6):
        finish(eng, i)
    r = report(eng, clock)
    row = r["flows"][0]
    # 6 x 10 = 60 min by hand; 6 people answers x 2 = 12 min; 48 min freed = 0.8 h; x 300 = 240
    assert (row["minutes_by_hand"], row["minutes_by_people"], row["minutes_freed"], row["worth"]) == (60, 12, 48, 240)
    assert (r["hours_freed"], r["worth"], r["devil_cost"], r["after_cost"]) == (0.8, 240, 100, 140)
    assert row["breakeven_minutes"] == 2 and r["complete"]


def test_a_loss_is_shown_as_a_loss(eng, clock):
    baseline(eng, minutes_per_unit=1)
    finish(eng, 1)
    r = report(eng, clock)
    assert r["flows"][0]["minutes_freed"] == -1 and r["worth"] == -5
    assert "did not free" in narrate(r)["text"] and "-₹5" in to_markdown(r)


def test_what_earns_nothing(eng, clock):
    baseline(eng, counts_when="=do.ok")
    finish(eng, 1)
    finish(eng, 2, ok=False)                      # finished, but the work wasn't done
    finish(eng, 3, dry_run=True)                  # practice
    finish(eng, 4, tenant="b")                    # another client
    c5, _ = eng.start_case("work", {"id": 5, "n": 1}, tenant="a")  # still open
    c6, _ = eng.start_case("work", {"id": 6, "n": 1}, tenant="a")
    eng.run_until_idle()
    eng.cancel(c6, "p", "not needed")
    eng.start_case("work", {"id": 1, "n": 1}, tenant="a")  # a repeat
    r = report(eng, clock)
    row = r["flows"][0]
    assert (row["units"], row["not_counted"], row["still_open"], row["repeats"]) == (1, 1, 1, 1)
    assert row["touches"]["human_task"] == 2  # the person's time on the useless one is still taken off
    assert row["minutes_freed"] == 10 - 4


def test_a_tampered_record_earns_nothing(eng, clock):
    baseline(eng)
    c = finish(eng, 1)
    eng.store.run("UPDATE journal SET data = '{}' WHERE case_id = ? AND n = 1", (c,))
    r = report(eng, clock)
    assert r["broken_records"] == [c] and r["flows"][0]["units"] == 0 and r["flows"][0]["minutes_freed"] == -2


def test_no_baseline_or_no_agreement_means_no_headline(eng, clock):
    finish(eng, 1)
    r = report(eng, clock)
    assert r["hours_freed"] == 0 and r["worth"] is None and "No saving claimed yet" in to_html(r)
    baseline(eng, agreed_by=None, agreed_on=None, minutes_per_unit=62)
    r = report(eng, clock)
    assert (r["hours_freed"], r["hours_not_agreed"], r["worth"]) == (0, 1, None)
    assert "not agreed yet" in to_markdown(r)


def test_units_inside_a_case_and_month_edges(eng, clock):
    baseline(eng, units="=do.n")
    finish(eng, 1, n=30)
    finish(eng, 2, n="lots")  # not a number: not counted
    start, end = month_bounds("2026-02")
    clock.t = end - 60
    c, _ = eng.start_case("work", {"id": 3, "n": 7}, tenant="a")  # starts in Feb, ends in March
    eng.run_until_idle()
    clock.t = end + 60
    eng.complete_human(c, "ask", {"ok": True}, actor="p")
    eng.run_until_idle()
    s = Savings(eng)
    jan, feb, mar = (s.report("a", m)["flows"] for m in ("2026-01", "2026-02", "2026-03"))
    assert jan[0]["units"] == 30 and jan[0]["not_counted"] == 1
    assert (feb[0]["finished"], feb[0]["still_open"]) == (0, 1) and mar[0]["units"] == 7


def test_part_month_takes_part_of_the_cost(eng, clock):
    Savings(eng).set_baseline("a", "*", {"devil_monthly_cost": 3100, "devil_cost_source": "x"}, "me", 0)
    clock.t = dt.datetime(2026, 1, 11, tzinfo=IST).timestamp()
    r = Savings(eng).report("a", "2026-01")
    assert r["devil_cost"] == 1000 and not r["complete"]
    with pytest.raises(ValueError):
        Savings(eng).report("a", "2026-02")


def test_people_unsticking_a_step_is_counted_once(eng, clock):
    baseline(eng)
    c, _ = eng.start_case("work", {"id": 1, "n": 1}, tenant="a")
    eng.run_until_idle()
    eng.resolve(c, "ask", "output", "p", {"ok": True}, note="n")
    eng.run_until_idle()
    assert report(eng, clock)["flows"][0]["touches"] == {"approval": 0, "human_task": 0, "fix": 1}


@pytest.mark.parametrize("change", [{"source": ""}, {"basis": "sure"}, {"minutes_per_unit": 0}, {"minutes_per_unit": -3},
                                    {"minutes_per_unit": True}, {"hourly_cost_source": None}, {"agreed_on": None},
                                    {"people_minutes": {"approval": 1}}, {"units": "=("}, {"extra": 1}])
def test_a_baseline_without_its_source_is_refused(change):
    with pytest.raises(ValueError):
        check_baseline("work", {**BASE, **change})


def test_baseline_from_interviews_is_never_marked_agreed():
    b = baseline_from_brief({"baseline": {"runs_per_month": 100, "hours_per_month": 25, "waiting_hours_each": 4}}, **BASE)
    assert b["minutes_per_unit"] == 15 and b["basis"] == "told_us" and "agreed_by" not in b
    check_baseline("work", b)
    with pytest.raises(ValueError):
        baseline_from_brief({"runs_per_month": None, "hours_per_month": 25})


def test_ai_may_write_words_but_not_numbers(eng, clock):
    baseline(eng)
    finish(eng, 1)
    r = report(eng, clock)
    ok = narrate(r, lambda f: "Good month: {hours_freed} back for {company}.")
    assert ok["by"] == "ai" and facts(r)["hours_freed"] in ok["text"]
    for bad in ("You saved 40 hours.", "You saved forty hours.", "Costs halved.", "A ₹ saving.", "{made_up} hours", "", "Up ५ hours", "{hours_freed"):
        out = narrate(r, lambda f, bad=bad: bad)
        assert out["by"] == "template" and out["problems"] and check_wording(bad, facts(r))
    assert narrate(r, lambda f: 1 / 0)["by"] == "template"


def test_html_escapes_client_text(eng, clock):
    baseline(eng, work="<script>x</script>")
    finish(eng, 1)
    assert "<script>x" not in to_html(report(eng, clock))


def test_sample_month_adds_up_and_is_marked(tmp_path):
    spec = importlib.util.spec_from_file_location("savings_demo", os.path.join(ROOT, "examples", "savings_demo.py"))
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    eng = demo.run_month()
    r = Savings(eng).report(demo.TENANT, demo.MONTH)
    agreed = [x for x in r["flows"] if x["agreed"]]
    assert r["sample"] and "made up" in to_html(r) and "made up" in to_markdown(r)
    assert r["worth"] == sum(x["worth"] for x in agreed) and r["hours_freed"] == pytest.approx(sum(x["hours_freed"] for x in agreed))
    assert len({x["baseline"]["department"] for x in r["flows"]}) == 5
    assert r["lessons"]["used"] > 0 and r["broken_records"] == []


def test_api_and_commands(eng, clock, tmp_path, capsys):
    clock.t = dt.datetime(2026, 2, 2, tzinfo=IST).timestamp()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Api(eng, "tok").handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def call(path, body=None, token="tok"):
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", json.dumps(body).encode() if body else None,
                                     {"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    assert call("/savings/baselines", {"tenant": "a", "flow": "work", "by": "me", "baseline": BASE, "effective_from": 0})[0] == 201
    code, text = call("/savings?tenant=a&month=2026-01")
    assert code == 200 and json.loads(text)["tenant"] == "a"
    assert "<!doctype html>" in call("/savings?tenant=a&month=2026-01&format=html")[1]
    assert call("/savings?month=2026-01")[0] == 400 and call("/corrections")[0] == 400
    assert call("/savings?tenant=a&month=2026-01", token="no")[0] == 401
    assert json.loads(call("/flows/check", FLOW)[1])["ok"] is True
    srv.shutdown()

    db = ["--db", f"sqlite:///{tmp_path}/x.db"]
    (tmp_path / "b.json").write_text(json.dumps({"work": BASE}))
    (tmp_path / "f.json").write_text(json.dumps(FLOW))
    main([*db, "publish", str(tmp_path / "f.json")])
    main([*db, "baseline", str(tmp_path / "b.json"), "--tenant", "a", "--by", "me"])
    main([*db, "savings", "--tenant", "a", "--month", dt.datetime.now(IST).strftime("%Y-%m")])
    main([*db, "check", str(tmp_path / "f.json")])
    assert "No saving claimed yet" in capsys.readouterr().out
