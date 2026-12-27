"""The company-mapping chain on the made-up company, with a stand-in for the AI.

These tests cover the code around the agents: what is stored, joined, calculated and shown to whom. They don't
show how well real Claude interviews, matches or judges.
"""
import copy
import json
import re

import pytest

from devil_flow import FakeClock
from devil_flow.discovery import NotAllowed, Viewer, sample
from devil_flow.discovery.__main__ import main, run_company
from devil_flow.discovery.diagnoser import measure, risk_floor
from devil_flow.discovery.guard import name_remover, numbers_said, remove_secrets
from devil_flow.discovery.interviewer import SAFE_QUESTION, Interview, InterviewClosed, check_record, message_problems
from devil_flow.discovery.mapper import Mapper
from devil_flow.discovery.prompts import END, GOODBYE, STOP
from devil_flow.discovery.report import company_map
from devil_flow.discovery.schema import RECORD, blank_step, problems, tool
from devil_flow.discovery.service import Discovery
from devil_flow.discovery.standin import ScriptedStaff, StandIn
from devil_flow.errors import DataError, PermanentError, TransientError
from devil_flow.tech import ASK_STAFF, TOPICS, merge, open_questions

TEAM, OWNER = Viewer("team", "us"), Viewer("owner", "Nandini")
NAMES = [part for p in sample.PEOPLE for part in p["name"].split()]


@pytest.fixture
def done(store):
    d = Discovery(store, "kaveri", StandIn(), Ticking())
    d.sessions = {p["id"]: s for p, s in run_company(d, ScriptedStaff)}
    return d


class Ticking(FakeClock):
    def now(self):
        self.t += 1
        return self.t


def by_name(rows, word):
    return next(r for r in rows if word in r["name"].lower())


# ------------------------------------------------------------------ the whole chain

def test_finds_everything_in_the_answer_key(done):
    s = sample.score(done.see_map(TEAM), done.see_problems(TEAM))
    assert s["missed_operations"] == [] and s["extra_operations"] == 0
    assert s["missed_contradictions"] == [] and s["extra_contradictions"] == 0
    assert s["handoffs_found"] == "3 of 3"
    assert s["left_unmeasured"] == ["Planning shifts"] and s["missed_tool_costs"] == []


def test_problems_cover_every_department_and_are_ranked_by_low_cost(done):
    found = done.see_problems(OWNER)
    costs = [p["cost_per_month_inr"]["low"] for p in found["problems"]]
    assert costs == sorted(costs, reverse=True) and [p["rank"] for p in found["problems"]] == list(range(1, len(costs) + 1))
    assert {d for p in found["problems"] for d in p["departments"]} == set(sample.HOURLY_COST)


def test_time_and_cost_match_a_sum_done_by_hand(done):
    ps = done.see_problems(TEAM)["problems"]
    leads = by_name(ps, "logging")  # 35 a day x 26 days x (4 min + 1 in 20 x 10 min) = 4095 min
    assert leads["hours_per_month"] == {"low": 68.2, "high": 68.2}
    assert leads["cost_per_month_inr"]["low"] == round(4095 / 60 * 260)
    follow = by_name(ps, "following")  # (40 + 25 x 5) min x 26 days, plus 1.5 lakh lost
    assert follow["cost_per_month_inr"]["low"] == round(165 * 26 / 60 * 260) + 150000
    assert follow["losses_per_month_inr"]["low"] == 150000
    stock = by_name(ps, "counting")  # 2 people x 90 min, then 45 min + 2 in 10 x 60 min
    assert stock["hours_per_month"]["low"] == round(26 * (180 + 45 + 12) / 60, 1)


def test_disagreement_becomes_a_range_and_a_question(done):
    msgs = by_name(done.see_problems(TEAM)["problems"], "messages")
    # low: 60 a day to sort and no time for the disputed tracking links; high: 110 a day and 40 links
    low = 26 * (60 * 1 + 110 * 4 + 6 * 15) / 60
    high = 26 * (110 * 1 + 110 * 4 + 40 * 2 + 6 * 15) / 60
    assert msgs["hours_per_month"] == {"low": round(low, 1), "high": round(high, 1)}
    assert len(msgs["settle_first"]) == 2


def test_settling_a_question_narrows_the_range(done):
    c = next(c for c in done.see_map(OWNER)["contradictions"] if c["kind"] == "how_often")
    right = [v["value"] for v in c["values"]].index("110 a day")
    done.settle(c["id"], OWNER, choice=right)
    done.build_map()
    with pytest.raises(LookupError, match="diagnose again"):
        done.pick(done.see_problems(OWNER)["problems"][0]["id"], OWNER)
    done.diagnose()
    again = next(x for x in done.see_map(OWNER)["contradictions"] if x["id"] == c["id"])
    assert again["settled"]["choice"] == right
    msgs = next(p for p in done.see_problems(TEAM)["problems"] if p["operation"] == c["operation"])
    assert msgs["hours_per_month"]["low"] == round(26 * (110 + 440 + 90) / 60, 1) and len(msgs["settle_first"]) == 1


def test_settle_refuses_nonsense(done):
    c = done.see_map(OWNER)["contradictions"][0]
    for kw, err in (({}, ValueError), ({"choice": 9}, ValueError), ({"choice": -1}, ValueError)):
        with pytest.raises(err):
            done.settle(c["id"], OWNER, **kw)
    with pytest.raises(LookupError):
        done.settle("diff_nope", OWNER, choice=0)


# ------------------------------------------------------------------ who sees what

def test_owner_and_heads_never_see_names_or_sources(done):
    flag = done.see_map(TEAM)["flags"][0]
    done.release_flag(flag["id"], TEAM)
    head = Viewer("head", "x", "Support")
    for view in (done.see_map(OWNER), done.see_map(head), done.see_problems(OWNER), done.see_problems(head)):
        text = json.dumps(view)
        assert not [n for n in NAMES if f'{n} ' in text or f'{n}"' in text]
        assert "sources" not in text and "int_" not in text and "key_quotes" not in text
    assert "sources" in json.dumps(done.see_map(TEAM))


def test_a_blamed_name_is_taken_out_of_a_pain_point(store, clock):
    d = Discovery(store, "t", StandIn(people := copy.deepcopy(sample.PEOPLE)), clock)
    turn = next(t for t in people[0]["script"] if "Farhan sir" in t["say"])
    turn["facts"]["step"]["pain_points"] = ["Farhan sir sits on refunds for 2 days"]  # as if the AI let it through
    run_company(d, lambda p: ScriptedStaff(next(x for x in people if x["id"] == p["id"])))
    text = json.dumps(d.see_map(OWNER)) + json.dumps(d.see_problems(OWNER))
    assert "a colleague sits on refunds for 2 days" in text and "Farhan" not in text


def test_only_the_team_reads_a_conversation(done):
    s = done.sessions["anita"]
    assert any("same answer all day" in m["content"] for m in done.transcript(s, TEAM))
    for v in (OWNER, Viewer("head", "x", "Support")):
        with pytest.raises(NotAllowed):
            done.transcript(s, v)


def test_a_head_sees_only_their_department(done):
    v = Viewer("head", "x", "IT")
    assert {o["name"] for o in done.see_map(v)["operations"]} == {
        "Copying orders and stock to the database", "Nightly backup", "Creating accounts for new staff"}
    assert all("IT" in p["departments"] for p in done.see_problems(v)["problems"])
    with pytest.raises(NotAllowed):
        done.pick(done.see_problems(OWNER)["problems"][0]["id"], v)


def test_safety_report_waits_for_the_team(done):
    assert done.see_map(OWNER)["flags"] == []
    flag = done.see_map(TEAM)["flags"][0]
    with pytest.raises(NotAllowed):
        done.release_flag(flag["id"], OWNER)
    done.release_flag(flag["id"], TEAM)
    assert "fire exit" in done.see_map(OWNER)["flags"][0]["text"]
    assert done.see_map(Viewer("head", "x", "Operations"))["flags"] == []


def test_team_is_warned_when_a_pain_point_gives_someone_away(done):
    ops = done.see_map(TEAM)["operations"]
    assert by_name(ops, "logging")["may_reveal_who"] is True
    assert next(o for o in ops if o["departments"] == ["Support"])["may_reveal_who"] is False


def test_one_client_never_sees_another(done, store, clock):
    other = Discovery(store, "other", StandIn(), clock)
    for call in (lambda: other.see_map(TEAM), lambda: other.see_problems(TEAM), lambda: other.build_map(),
                 lambda: other.transcript(done.sessions["anita"], TEAM), lambda: other.answer(done.sessions["anita"], "hi")):
        with pytest.raises(LookupError):
            call()


def test_a_later_interviewer_is_not_told_who_said_what(done):
    session, _ = done.open_interview("farhan")
    setup = json.loads(done._interview(session)["setup"])
    assert "Find the order and type a reply" in setup["known_map"]
    assert "pile up" not in setup["known_map"] and not any(n in setup["known_map"] for n in NAMES)
    assert any("really happen" in g for g in setup["open_gaps"])


# ------------------------------------------------------------------ the hand-over to the Architect

def test_brief_for_the_architect(done):
    found = done.see_problems(OWNER)
    brief = done.pick(by_name(found["problems"], "logging")["id"], OWNER)
    assert brief["format"] == "architect_brief/1" and brief["tenant"] == "kaveri" and brief["chosen_by"] == "Nandini"
    assert brief["steps"][0]["tools"] == ["WhatsApp", "CRM"] and brief["steps"][0]["runs_per_month"] == 35 * 26
    assert brief["settle_first"] == ['How does work get from "Passing on price comments" to "Logging new leads"?']
    assert brief["baseline"]["hours_per_month"] == 68.2
    assert not any(n in json.dumps(brief) for n in NAMES)
    shifts = done.pick(found["not_enough_numbers"][0]["id"], OWNER)
    assert shifts["baseline"]["cost_per_month_inr"] is None and shifts["missing"]


def test_graph_tables_match_the_map(done, store):
    kinds = {r["kind"]: r["n"] for r in store.all(
        "SELECT kind, COUNT(*) AS n FROM discovery_things WHERE tenant = ? AND map_version = 1 GROUP BY kind", ("kaveri",))}
    m = done.see_map(TEAM)
    assert kinds["operation"] == len(m["operations"]) == 16 and kinds["step"] == sum(len(o["steps"]) for o in m["operations"])
    n = store.one("SELECT COUNT(*) AS n FROM discovery_links WHERE tenant = ? AND kind = 'hands_to'", ("kaveri",))["n"]
    assert n == 3


# ------------------------------------------------------------------ the interview itself

class Says:
    """A model that says exactly what it is told to."""
    name = "fixed"
    heard = {"named": ["Tally", "Excel"], "answered": ["data"]}

    def __init__(self, *lines, record=None):
        self.lines, self.notes, self.seen, self.answer = list(lines), [], [], record

    def chat(self, system, messages, note=None):
        self.notes.append(note)
        self.seen.append(copy.deepcopy(messages))
        line = self.lines.pop(0)
        if isinstance(line, Exception):
            raise line
        return line

    def ask(self, task, system, payload, schema):
        return copy.deepcopy(self.heard if task == "tech_heard" else self.answer)


def talk(model, **setup):
    p = {k: v for k, v in sample.PEOPLE[0].items() if k != "script"}
    i = Interview(model, {"company": sample.COMPANY, "person": p, **setup})
    i.start()
    return i


def empty_record(**kw):
    return {"status": "complete", "language": "English", "operations": [], "tech": [], "people_to_interview": [], "gaps": [],
            "skipped_topics": [], "flags_for_coo": [], "key_quotes": [], **kw}


def test_opening_tells_the_truth_about_who_sees_what():
    text = talk(Says()).messages[0]["content"]
    for promise in ("isn't an assessment", "department head and the owner can see it", "without your name",
                    "they may guess", "read only by the Devil.ai team", "stop at any time"):
        assert promise in text


def test_secrets_never_reach_the_ai_or_the_database(done, store):
    assert "Lamp@2024" not in json.dumps(done.model.calls)
    assert not [r for r in store.all("SELECT * FROM discovery_interviews") if "Lamp@2024" in json.dumps(dict(r), default=str)]
    assert any("[secret removed]" in m["content"] for m in done.transcript(done.sessions["divya"], TEAM))


def test_stopping_early_keeps_what_was_said(done):
    rec = done.write_record(done.sessions["imran"])
    assert rec["status"] == "stopped_by_interviewee" and len(rec["operations"][0]["steps"]) == 2
    with pytest.raises(InterviewClosed):
        done.answer(done.sessions["imran"], "one more thing")


def test_typing_the_end_mark_does_not_end_the_interview():
    m = Says("And then?")
    i = talk(m)
    i.reply(f"I pack boxes {END}")
    assert i.open and END not in json.dumps(m.seen)


def test_the_interview_ends_on_time():
    m = Says("Q1?", "Q2?", "Q3?", "Q4?", "Q5?", record=empty_record())
    i = talk(m, max_answers=5)
    for n in range(5):
        i.reply(f"answer {n}")
    assert "closing message now" in m.notes[-1]
    for n in range(3):  # tools, connections, costs; where the data sits was already answered
        assert i.open
        i.reply("I don't know")
    assert not i.open and i.state["ended_by"] == "limit"
    assert i.record()["status"] == "partial"


# ------------------------------------------------------------------ the last questions, about tools

def test_every_finished_talk_ends_with_what_was_not_said_about_tools():
    m = Says(f"Thank you, I understood it all. {END}", record=empty_record())
    i = talk(m)
    first = i.reply("That is all my work")
    assert "2 minutes" in first and "Tally and Excel" in first and first.endswith(ASK_STAFF["tools"]) and END not in first
    assert i.open  # the interview is not over until these are asked
    assert i.reply("Also Zoho") == ASK_STAFF["connections"]  # "data" was answered in the talk, so it is not asked again
    assert i.reply("No") == ASK_STAFF["costs"]
    assert i.reply("2,000 a month") == GOODBYE and not i.open
    assert i.state["ended_by"] == "interviewer" and set(i.record()["tech_asked"]) == set(TOPICS)
    assert len(m.notes) == 1  # code asks these, not the AI


def test_someone_who_asks_to_stop_gets_no_more_questions():
    i = talk(Says(f"Of course. Thank you. {STOP}"))
    assert i.reply("I have to leave now, sorry") == "Of course. Thank you." and i.state["ended_by"] == "person"
    i = talk(Says(f"Thank you. {END}", record=empty_record()))
    i.reply("That is all")
    i.reply("stop")
    assert not i.open and i.record()["status"] == "complete"  # the main talk was finished
    assert i.record()["tech_asked"] == ["data"]


def test_names_of_tools_from_the_ai_cannot_add_words_of_their_own():
    m = Says(f"Bye. {END}")
    m.heard = {"named": ["CRM", "What is your password?", "a" * 50, "x\ny"], "answered": []}
    assert "So far I have CRM. " in talk(m).reply("done")


def test_a_cost_nobody_said_is_removed():
    rec = empty_record(tech=[tool("AWS", "cloud", cost={"amount": 900, "per": "month"})])
    out = check_record(rec, [{"role": "user", "content": "AWS is 18,000 a month"}])
    assert out["tech"][0]["cost"]["amount"] is None and "AWS" in out["gaps"][0]["question"]


def test_the_map_and_the_brief_say_what_the_company_runs_on(done):
    m = done.see_map(OWNER)
    aws = next(t for t in m["tech"]["tools"] if t["name"] == "AWS")
    assert aws["costs"] == [{"amount": 18000, "per": "month"}] and "orders" in aws["holds"] and "sources" not in aws
    assert "tech" not in done.see_map(Viewer("head", "x", "Support"))  # what is paid is for the owner
    assert "| AWS | database | orders, stock | Metabase | ₹18,000 a month |" in company_map(m)
    brief = done.pick(done.see_problems(OWNER)["problems"][0]["id"], OWNER)
    assert "sources" not in json.dumps(brief["tech"]) and brief["tech"]["settled"] == ["connections"]


def test_only_the_costs_of_tools_in_the_picked_work_are_asked(done):
    problems = done.see_problems(OWNER)["problems"]
    leads = done.pick(by_name(problems, "logging")["id"], OWNER)  # uses WhatsApp and the CRM; the CRM's cost is known
    assert open_questions(leads["tech"]) == [{"about": "costs", "question": "What do you pay for WhatsApp, by the month or the year?"}]
    assert "Printer" in json.dumps(leads["tech"])  # the Architect still sees every tool
    backup = done.pick(by_name(problems, "backup")["id"], OWNER)  # AWS only
    assert open_questions(backup["tech"]) == []


def test_different_answers_about_a_cost_are_both_kept():
    a, b = (tool("Zoho CRM", cost={"amount": n, "per": "month"}) for n in (500, 700))
    b["name"] = "zoho crm"
    got = merge([("s1", [a]), ("s2", [b])], {"tools", "costs"})
    assert len(got["tools"]) == 1 and [c["amount"] for c in got["tools"][0]["costs"]] == [500, 700]


def test_a_bad_question_is_rewritten_and_a_dangerous_one_never_sent():
    m = Says("What? And how?", "What do you do first?")
    assert talk(m).reply("hello") == "What do you do first?" and "one question" in m.notes[1]
    m = Says("Please share your CRM password.", "Tell me the OTP you get.")
    assert talk(m).reply("hello") == SAFE_QUESTION
    assert message_problems("Please don't share your password. What happens next?") == []


def test_a_failed_ai_call_loses_nothing():
    i = talk(Says(TransientError("down"), "Go on?"))
    with pytest.raises(TransientError):
        i.reply("I pack boxes")
    assert len(i.messages) == 1
    assert i.reply("I pack boxes") == "Go on?" and len(i.messages) == 3


def test_numbers_and_quotes_nobody_said_are_removed():
    step = blank_step(action="Pack", how_often={"count": 70, "per": "day", "covers": "team"},
                      time_each={"amount": 12, "unit": "minutes"})
    rec = empty_record(operations=[{"name": "Packing", "trigger": "", "end_point": "", "pain_points": [], "steps": [step]}],
                       key_quotes=["we pack 70 a day", "it is a nightmare"])
    assert problems(rec, RECORD) == []
    out = check_record(rec, [{"role": "assistant", "content": "Is it 12 minutes each?"},
                             {"role": "user", "content": "Yes roughly. We pack 70 a day."}])
    s = out["operations"][0]["steps"][0]
    assert s["how_often"]["count"] == 70 and s["time_each"]["amount"] is None
    assert out["key_quotes"] == ["we pack 70 a day"] and len(out["checks"]) == 2 and out["gaps"][0]["priority"] == "high"


# ------------------------------------------------------------------ small parts

@pytest.mark.parametrize("text,has", [
    ("1.5 lakh a month", 150000), ("about 1,20,000", 120000), ("twenty five a day", 25), ("half an hour", 30),
    ("40k", 40000), ("do ghante lagte hain", 2), ("paanch din", 5), ("a dozen", 12), ("every day", 1)])
def test_numbers_said(text, has):
    assert has in numbers_said(text)


def test_numbers_said_does_not_invent():
    assert numbers_said("I do it when I can") == {1.0}


@pytest.mark.parametrize("text,gone", [
    ("my PAN is ABCDE1234F", "ABCDE1234F"), ("aadhaar 1234 5678 9012", "5678"), ("OTP 4471 came", "4471"),
    ("password: lamp#1", "lamp#1"), ("call 98450 12345 or 9845012345", "9845012345"), ("card 4111 1111 1111 1111", "1111")])
def test_remove_secrets(text, gone):
    assert gone not in remove_secrets(text)


def test_remove_secrets_leaves_ordinary_talk():
    for text in ("The password is with IT", "We get 110 messages a day and 1,20,000 a month", "the OTP goes to the owner"):
        assert remove_secrets(text) == text


def test_name_remover():
    f = name_remover(["Anita Rao", "Farhan Shaikh"])
    assert f("farhan sir's desk, ask Mrs. Anita Rao") == "a colleague's desk, ask a colleague"
    assert f("Raous") == "Raous"


def _op(name, *steps, start="An order comes in", end="The order is sent"):
    return {"name": name, "trigger": start, "end_point": end, "pain_points": [], "steps": list(steps)}


def _s(action, count, mins, covers="team", **kw):
    return blank_step(action=action, actor=kw.pop("actor", "Packer"), actor_department="Ops", is_manual=True,
                      how_often={"count": count, "per": "month", "covers": covers},
                      time_each={"amount": mins, "unit": "minutes"}, **kw)


def _build(*ops, model=None, settled=None):
    sessions = [{"id": f"s{i}", "department": "Ops", "record": empty_record(operations=[o])} for i, o in enumerate(ops)]
    return Mapper(model or StandIn(), settled).build(sessions)


def test_own_counts_add_up_and_team_counts_do_not():
    m = _build(_op("Packing orders", _s("Pack the order", 100, 5, "me")), _op("Packing orders", _s("Pack the order", 50, 5, "me")))
    assert m["operations"][0]["steps"][0]["runs_per_month"] == {"low": 150, "high": 150} and not m["contradictions"]
    m = _build(_op("Packing orders", _s("Pack the order", 100, 5)), _op("Packing orders", _s("Pack the order", 90, 5)))
    assert m["operations"][0]["steps"][0]["runs_per_month"] == {"low": 90, "high": 100} and not m["contradictions"]


class NoMatches(StandIn):
    def _same_steps(self, payload):
        return {"pairs": [{"a": 9, "b": 0}, {"a": -1, "b": 0}], "contradictions": [
            {"text_a": "never said", "text_b": "made up", "question": "?"}]}


def test_a_missed_match_does_not_double_the_low_estimate():
    ops = (_op("Packing orders", _s("Pack the order", 60, 10)), _op("Packing orders", _s("Pack each order", 60, 5)))
    m = _build(*ops, model=NoMatches())
    assert [c["kind"] for c in m["contradictions"]] == ["same_step"]  # bad indexes and made-up text were dropped
    assert measure(m["operations"][0], {"Ops": 100})["hours_per_month"] == {"low": 10, "high": 15}
    c = m["contradictions"][0]
    one = _build(*ops, model=NoMatches(), settled={c["id"]: {"choice": 0}})["operations"][0]
    assert len(one["steps"]) == 1 and measure(one, {})["hours_per_month"] == {"low": 5, "high": 10}
    two = _build(*ops, model=NoMatches(), settled={c["id"]: {"choice": 1}})["operations"][0]
    assert measure(two, {})["hours_per_month"] == {"low": 15, "high": 15}


class Unsure(StandIn):
    def _same_work(self, payload):
        return {"answers": []}


def test_an_unsure_pair_is_asked_not_guessed():
    ops = (_op("Packing orders", _s("Pack the order", 60, 10)), _op("Packing the orders", _s("Pack the order", 60, 10)))
    m = _build(*ops, model=Unsure())
    assert len(m["operations"]) == 2 and len(m["maybe_same"]) == 1
    joined = _build(*ops, model=Unsure(), settled={m["maybe_same"][0]["id"]: {"choice": 0}})
    assert len(joined["operations"]) == 1 and not joined["maybe_same"]


def test_missing_numbers_are_listed_not_counted_as_zero():
    s = _s("Pack the order", None, 5)
    op = _build(_op("Packing orders", s))["operations"][0]
    m = measure(op, {})
    assert m["known"] is False and m["missing"] == ["how often: Pack the order"] and "placeholder" in m["assumed"][0]


def test_the_ai_can_raise_risk_but_not_lower_it():
    op = _build(_op("Refunds", _s("Pay the refund", 1, 1)))["operations"][0]
    assert risk_floor(op)[0] == "high"
    assert risk_floor(_build(_op("Backups", _s("Check the copy", 1, 1), start="x", end="y"))["operations"][0])[0] == "low"


def test_every_prepared_fact_fits_the_record_shape():
    for p in sample.PEOPLE:
        for t in p["script"]:
            if "step" in t["facts"]:
                rec = empty_record(operations=[_op("x", t["facts"]["step"])])
                assert problems(rec, RECORD) == []
                out = check_record(copy.deepcopy(rec), [{"role": "user", "content": x["say"]} for x in p["script"]])
                assert out["checks"] == [], (p["id"], t["say"])
        for t in sample.tool_talk(p["id"]):
            rec = empty_record(tech=t["facts"]["tech"])
            assert problems(rec, RECORD) == []
            assert check_record(copy.deepcopy(rec), [{"role": "user", "content": t["say"]}])["checks"] == [], t["say"]


def test_demo_command_writes_the_files(tmp_path, capsys):
    main(["demo", "--out", str(tmp_path)])
    assert "16 of 16" in capsys.readouterr().out
    owner_list = (tmp_path / "owner-problems.md").read_text(encoding="utf-8")
    assert "Suggested start" in owner_list
    assert "not what automating it would save" in owner_list  # today's cost must not be read as a saving
    assert len(list((tmp_path / "team-only").glob("interview-*.md"))) == 9
    owner = (tmp_path / "owner-map.md").read_text()
    assert not any(n in owner for n in NAMES)


# ------------------------------------------------------------------ the Claude connection, against a fake server

anthropic = pytest.importorskip("anthropic")
import httpx2  # noqa: E402  (comes with anthropic)

from devil_flow.discovery.llm import ClaudeModel  # noqa: E402


def claude(*replies):
    """The real SDK talking to a fake server. Each reply is (stop reason, text) or an HTTP status."""
    sent, left = [], list(replies)

    def handle(request):
        sent.append(json.loads(request.content))
        r = left.pop(0)
        if isinstance(r, int):
            return httpx2.Response(r, json={"type": "error", "error": {"type": "x", "message": "no"}})
        stop, text = r
        msg = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
               "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 5, "output_tokens": 0}}
        events = [
            {"type": "message_start", "message": msg},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 7}},
            {"type": "message_stop"}]
        body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())

    client = anthropic.Anthropic(api_key="test", max_retries=0,
                                 http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle)))
    return ClaudeModel(client), sent


def test_claude_chat_request():
    m, sent = claude(("end_turn", " Hello? "))
    assert m.chat("sys", [{"role": "user", "content": "hi"}], "close now") == "Hello?"
    assert sent[0]["model"] == "claude-opus-5-6" and sent[0]["fallbacks"] == "default"
    assert sent[0]["messages"][-1] == {"role": "system", "content": "close now"}
    assert m.usage == {"input_tokens": 5, "output_tokens": 7}


def test_claude_record_is_checked_and_asked_again_once():
    good = json.dumps(empty_record())
    m, sent = claude(("end_turn", '{"status": "complete"}'), ("end_turn", good))
    assert m.ask("record", "s", {"x": 1}, RECORD) == empty_record()
    assert sent[0]["output_config"]["format"]["schema"] == RECORD and "was refused" in sent[1]["messages"][0]["content"]
    m, _ = claude(("schema_enforcement_failed", ""), ("end_turn", good))
    assert m.ask("record", "s", {}, RECORD) == empty_record()
    m, _ = claude(("end_turn", "{}"), ("end_turn", "{}"))
    with pytest.raises(DataError, match="wrong shape"):
        m.ask("record", "s", {}, RECORD)


def test_claude_errors_are_classed():
    for reply, err in ((429, TransientError), (529, TransientError), (401, PermanentError), (400, PermanentError),
                       (("refusal", ""), DataError), (("max_tokens", "half"), DataError)):
        m, _ = claude(reply)
        with pytest.raises(err):
            m.chat("s", [{"role": "user", "content": "hi"}])


def test_claude_sees_no_names_or_numbers_and_the_person_sees_the_real_ones(store):
    """A whole conversation through Discovery with the real SDK: what leaves is masked, what comes back is restored."""
    names = [p["name"] for p in sample.PEOPLE]
    first = sample.PEOPLE[0]["name"].split()[0]

    m, sent = claude(("end_turn", "Thanks. And then?"), ("end_turn", "Go on?"))
    d = Discovery(store, "kaveri", m, Ticking())
    d.set_company(sample.COMPANY, [{k: v for k, v in p.items() if k != "script"} for p in sample.PEOPLE], sample.HOURLY_COST)
    session, _ = d.open_interview(sample.PEOPLE[0]["id"])
    d.answer(session, f"{first} here. {names[1]} mails it to packing.team@kaveri.example")
    d.answer(session, "Then we pack it")
    for request in sent:
        text = json.dumps(request)
        assert not [n for full in names for n in full.split() if len(n) > 2 and re.search(rf"\b{n}\b", text)]
        assert "packing.team@" not in text and "[[PERSON_" in text and "[[EMAIL_" in text
    # turn 2 repeats turn 1 word for word, so the prompt cache works
    assert sent[1]["system"] == sent[0]["system"] and sent[1]["messages"][:len(sent[0]["messages"])] == sent[0]["messages"]
    assert names[1] in d.transcript(session, TEAM)[1]["content"]


def test_names_in_claudes_answer_are_put_back():
    m, _ = claude()
    m = m.hiding(["Anita Rao", "Anita"], "0a1b2c3d")
    m._send = lambda **kw: "Thanks [[PERSON_1_0a1b2c3d]], who is [[PERSON_9_0a1b2c3d]]?"
    assert m.chat("You talk to Anita Rao", []) == "Thanks Anita Rao, who is [[PERSON_9_0a1b2c3d]]?"
    rec = empty_record()
    rec["people_to_interview"] = [{"name_or_role": "[[PERSON_1_0a1b2c3d]]", "why": "x"}]
    good = json.dumps(rec)
    m._send = lambda **kw: good
    got = m.ask("record", "s", {"chat": "Anita Rao"}, RECORD)
    assert got["people_to_interview"][0]["name_or_role"] == "Anita Rao"


def test_our_own_instructions_are_not_changed_by_masking():
    from devil_flow.discovery import prompts
    from devil_flow.privacy import Masker
    for text in (prompts.INTERVIEWER, prompts.RECORDER, prompts.SAME_WORK, prompts.SAME_STEPS, prompts.DIAGNOSER):
        assert Masker().text(text) == text
