"""The Architect with a stand-in for the model. These tests prove the code around the model: what it is told, what
is refused, and that nothing goes live or outside without a person. They say nothing about how well Claude drafts."""
import copy
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from devil_flow import agents, default_registry
from devil_flow.architect import (Architect, ArchitectDesk, BrainError, ClaudeBrain, Company, CompanyInvalid,
                                  DeskError, PracticeBrain, job_from_brief, to_markdown)
from devil_flow.architect.evals import load_job, misses
from devil_flow.architect.prompt import SCHEMA, SYSTEM
from devil_flow.schedule import Timers
from devil_flow.security import sign
from devil_flow.tech import ASK_COMPANY

FOLDER = Path(__file__).parent.parent / "examples" / "architect"
JOBS = sorted((FOLDER / "jobs").glob("*.json"))


@pytest.fixture
def profile():
    return json.loads((FOLDER / "company.json").read_text(encoding="utf-8"))


@pytest.fixture
def company(profile):
    return Company(profile, default_registry())


def sample(name):
    return load_job(FOLDER / "jobs" / f"{name}.json")


def design(name, company, replies=None, **kw):
    j = sample(name)
    return Architect(PracticeBrain(replies or j["replies"]), **kw).design(j["job"], company, j["answers"])


# ------------------------------------------------------------------------------------------ the sample jobs

@pytest.mark.parametrize("path", JOBS, ids=lambda p: p.stem)
def test_sample_jobs_give_the_expected_result(path, company):
    j = load_job(path)
    d = Architect(PracticeBrain(j["replies"])).design(j["job"], company, j["answers"])
    assert misses(d, j["expect"]) == [], d["problems"]
    assert to_markdown(d, company).startswith("# ")


def test_forgotten_approval_is_sent_back_and_fixed(company):
    brain = PracticeBrain(sample("support_late_delivery")["replies"])
    j = sample("support_late_delivery")
    d = Architect(brain).design(j["job"], company, j["answers"])
    assert [a["problems"] == [] for a in d["attempts"]] == [False, True]
    assert "can run without approval" in d["attempts"][0]["problems"][0]
    assert "can run without approval" in brain.messages[1]  # the model was told what to fix


def test_refused_practice_run_publishes_nothing(company):
    d = design("marketing_post", company)
    assert [w["step"] for w in d["practice"]["approved"]] == ["publish", "tell_done"]
    assert [w["step"] for w in d["practice"]["refused"]] == ["tell_no"]
    assert d["practice"]["never_ran"] == ["fix"]  # and the approver is told so


# ------------------------------------------------------------------------------------------ bad designs

def _step(r, sid):
    return next(s for s in r["flow"]["steps"] if s["id"] == sid)


def _params(r, sid, fn):
    s = _step(r, sid)
    p = json.loads(s["params_json"])
    fn(p)
    s["params_json"] = json.dumps(p)


def _edge(r, a, b):
    return next(e for e in r["flow"]["edges"] if (e["from"], e["to"]) == (a, b))


BAD = {
    "invented step type": (lambda r: _step(r, "publish").update(type="instagram.magic"), "unknown type"),
    "invented address": (lambda r: _params(r, "publish", lambda p: p.update(url="https://evil.test/x")), "no other address"),
    "address with a trick ending": (lambda r: _params(r, "publish", lambda p: p.update(
        url="{{ config.instagram.publish_url }}.evil.test")), "no other address"),
    "read address used for a write": (lambda r: _params(r, "publish", lambda p: p.update(
        url="=config.servers.backups_url")), "no other address"),
    "wrong access key": (lambda r: _params(r, "publish", lambda p: p.update(auth_secret="crm_token")), "auth_secret must be"),
    "own headers": (lambda r: _params(r, "publish", lambda p: p.update(headers={"X": "1"})), "headers are not allowed"),
    "field the system does not take": (lambda r: _params(r, "publish", lambda p: p["json"].update(boost=1)), "does not accept"),
    "gate skipped by another path": (lambda r: r["flow"]["edges"].append(
        {"from": "post", "to": "publish", "when": None}), "can run without approval"),
    "gate result ignored": (lambda r: _edge(r, "gate", "publish").update(when=None), "can run without approval"),
    "gate result made optional": (lambda r: _edge(r, "gate", "publish").update(
        when="=gate.approved or true"), "can run without approval"),
    "approver not shown the image": (lambda r: _params(r, "gate", lambda p: p.update(facts={})), "is not shown"),
    "unknown approver": (lambda r: _params(r, "gate", lambda p: p["policy"]["bands"][0].update(
        approvers=["boss"])), "not a known person"),
    "message to a made-up number": (lambda r: _params(r, "tell_done", lambda p: p.update(to="+919999999999")),
                                    "not a known person"),
    "hidden channel": (lambda r: _params(r, "tell_done", lambda p: p.update(channel="tally_bridge")), "channel must be"),
    "reads everyone's contacts": (lambda r: _params(r, "tell_done", lambda p: p.update(text="{{ config.people }}")),
                                  "may not read"),
    "trigger field nobody declared": (lambda r: _params(r, "tell_done", lambda p: p.update(
        text="{{ trigger.hashtags }}")), "trigger_fields has no 'hashtags'"),
    "output that does not exist": (lambda r: _params(r, "tell_done", lambda p: p.update(
        text="{{ publish.json.permalink }}")), "does not output 'permalink'"),
    "placeholder": (lambda r: _params(r, "tell_done", lambda p: p.update(text="TODO")), "placeholder"),
    "two steps, one id": (lambda r: r["flow"]["steps"].append(dict(_step(r, "check"))), "two steps have the id"),
    "broken JSON": (lambda r: _step(r, "check").update(params_json="{"), "not valid JSON"),
    "computed approval policy": (lambda r: _params(r, "gate", lambda p: p.update(policy="=trigger.policy")), "written out"),
    "loop": (lambda r: r["flow"]["edges"].append({"from": "tell_done", "to": "check", "when": None}), "cycle"),
    "made-up quote": (lambda r: r["brief"]["volume"].update(quote="9,000 posts a day"), "not in what the person said"),
    "money without approval": (lambda r: (r["flow"]["steps"].append(
        {"id": "pay", "type": "payout.transfer", "name": "Pay", "params_json": "{}", "join": "all"})), "payout.transfer"),
}


@pytest.mark.parametrize("name", BAD)
def test_bad_designs_are_never_ready(name, company):
    change, expected = BAD[name]
    r = copy.deepcopy(sample("marketing_post")["replies"][-1])
    change(r)
    d = design("marketing_post", company, [r, r, r])
    assert d["outcome"] == "failed" and len(d["attempts"]) == 3
    assert any(expected in p for p in d["problems"]), d["problems"]
    assert to_markdown(d, company).startswith("# I could not make a safe draft")


def test_failure_in_the_practice_run_is_a_problem(company):
    r = copy.deepcopy(sample("marketing_post")["replies"][-1])
    _params(r, "post", lambda p: p.update(caption="=trigger.caption * 2"))
    d = design("marketing_post", company, [r], max_attempts=1)
    assert d["outcome"] == "failed" and "practice run" in d["problems"][0]


def test_a_lookup_that_finds_nothing_may_not_leave_a_hole_in_the_words(company):
    r = copy.deepcopy(sample("support_late_delivery")["replies"][1])
    assert design("support_late_delivery", company, [r], max_attempts=1)["outcome"] == "draft"
    _params(r, "write", lambda p: p.update(instructions="The order is {{ order.json.status }}."))
    d = design("support_late_delivery", company, [r], max_attempts=1)
    assert d["outcome"] == "failed" and len(d["problems"]) == 1
    assert "Website shop finds nothing for 'order'" in d["problems"][0] and "'write' (blank:" in d["problems"][0]


def test_a_hole_is_found_when_it_travels_through_another_step(company):
    r = copy.deepcopy(sample("support_late_delivery")["replies"][1])
    r["flow"]["steps"].append({"id": "facts", "type": "core.set", "name": "Facts", "join": "all",
                               "params_json": json.dumps({"state": "=order.json.status"})})
    r["flow"]["edges"] += [{"from": "order", "to": "facts", "when": None}, {"from": "facts", "to": "write", "when": None}]
    _params(r, "write", lambda p: p.update(instructions="The order is {{ facts.state }}."))
    d = design("support_late_delivery", company, [r], max_attempts=1)
    assert d["outcome"] == "failed" and "'write' (blank: facts.state)" in d["problems"][0]


def test_a_branch_for_nothing_found_is_accepted(company):
    r = copy.deepcopy(sample("it_backup_check")["replies"][0])
    _params(r, "look", lambda p: p.update(instructions="Size: {{ read.json.size_gb }} GB."))
    r["flow"]["steps"].append({"id": "silent", "type": "human.task", "name": "No answer", "join": "all", "params_json":
                               json.dumps({"assignee": "imran", "title": "No backup result", "instructions": "Look."})})
    _edge(r, "judge", "look").update(when="=not judge.ok and read.json.size_gb != null")
    r["flow"]["edges"].append({"from": "judge", "to": "silent", "when": "=read.json.size_gb == null"})
    d = design("it_backup_check", company, [r], max_attempts=1)
    assert d["outcome"] == "draft", d["problems"]


def test_a_refusal_nobody_hears_about_is_a_problem(company):
    r = copy.deepcopy(sample("marketing_post")["replies"][-1])
    r["flow"]["steps"] = [s for s in r["flow"]["steps"] if s["id"] != "tell_no"]
    r["flow"]["edges"] = [e for e in r["flow"]["edges"] if e["to"] != "tell_no"]
    d = design("marketing_post", company, [r], max_attempts=1)
    assert d["outcome"] == "failed" and "when 'gate' is refused nobody is told" in d["problems"][0]


def test_a_real_timer_gives_scheduled_work_every_field_it_reads(company, engine, clock):
    d = design("it_backup_check", company)
    engine.publish(d["flow"])
    timers = Timers(engine)
    timers.add("acme", d["flow"]["flow"], 24 * 60, company.config)
    clock.advance(2 * 24 * 3600)
    timers.start_due()
    case = engine.for_tenant("acme").cases()[0]
    given = engine.case(case["case_id"])["trigger"]
    assert set(d["trigger_example"]) <= set(given)
    assert case["case_key"] == given["window"]
    for name in given:  # the skill tells the Architect these names
        assert name in agents.skill("building-flows")["text"]


# ------------------------------------------------------------------------------------------ asking first

def test_draft_with_a_blank_brief_becomes_questions(company):
    r = copy.deepcopy(sample("marketing_post")["replies"][-1])
    r["brief"]["success"] = {"answer": "More followers", "quote": "", "not_applicable": False}  # nobody said this
    d = design("marketing_post", company, [r])
    assert d["outcome"] == "questions" and [q["about"] for q in d["questions"]] == ["success"]
    assert d["flow"] is None


def test_staff_disagreements_are_settled_before_the_model_is_called(company):
    brief = {"format": "architect_brief/1", "problem": {"name": "Missed enquiries", "summary": "Some get no call."},
             "steps": [], "baseline": {}, "missing": [], "settle_first": ["Who calls first, Ravi or Neha?"]}
    job, settle = job_from_brief(brief)
    brain = PracticeBrain([])
    d = Architect(brain).design(job, company, settle_first=settle)
    assert d["outcome"] == "questions" and d["questions"][0]["question"] == settle[0] and brain.messages == []


# ------------------------------------------------------------------------------------------ fetching first

def test_a_company_nobody_asked_about_its_tools_is_asked_before_the_model_is_called(profile):
    del profile["tech"]
    company = Company(profile, default_registry())
    brain, j = PracticeBrain(sample("sales_lead")["replies"]), sample("sales_lead")
    d = Architect(brain).design(j["job"], company, j["answers"])
    assert d["outcome"] == "questions" and [q["question"] for q in d["questions"]] == list(ASK_COMPANY.values())
    assert brain.messages == []
    said = [{"question": q["question"], "answer": "I don't know"} for q in d["questions"]]  # an answer too: asked once only
    d = Architect(brain).design(j["job"], company, j["answers"] + said)
    assert d["outcome"] == "draft"


def test_only_the_open_part_is_asked_and_the_interviews_come_before_the_profile(company):
    brain, j = PracticeBrain(sample("sales_lead")["replies"]), sample("sales_lead")
    tech = {"tools": [{"name": "Zoho", "kind": "app", "holds": ["leads"], "costs": []}], "settled": ["connections"]}
    d = Architect(brain).design(j["job"], company, j["answers"], tech=tech)
    assert d["questions"] == [{"about": "costs", "question": "What do you pay for Zoho, by the month or the year?"}]
    tech["tools"][0]["costs"] = [{"amount": 900, "per": "month"}]
    d = Architect(brain).design(j["job"], company, j["answers"], tech=tech)
    assert d["outcome"] == "draft" and "Zoho" in brain.messages[0] and "order history" not in brain.messages[0]


def test_it_sees_only_names_of_skills_until_it_reads_one(company):
    brain, j = PracticeBrain(sample("marketing_post")["replies"]), sample("marketing_post")
    d = Architect(brain).design(j["job"], company, j["answers"])
    text = agents.skill("content-production")["text"]
    assert '"content-production"' in brain.messages[0] and "2.5 words" not in brain.messages[0]
    assert text in brain.messages[1]
    assert '"content-production"' not in brain.messages[1].split("<fetched")[0]  # not offered again
    assert d["fetched"] == ["content-production"] and len(d["attempts"]) == 1  # reading does not use up an attempt
    page = to_markdown(d, company)
    assert "## This may cause a problem" in page and "Posts wait whenever Meera is away." in page and "Why this way" in page


def test_asking_for_the_same_thing_again_or_for_nothing_real_ends(company):
    fetch = sample("marketing_post")["replies"][0]
    d = design("marketing_post", company, [fetch] * 4)  # read once, then three wasted attempts
    assert d["outcome"] == "failed" and len(d["attempts"]) == 3 and "nothing new" in d["problems"][0]
    assert design("marketing_post", company, [{**fetch, "fetch": ["../../secrets"]}] * 3)["fetched"] == []


def test_it_can_read_the_companys_own_documents_with_private_details_masked(profile):
    profile["documents"] = {"returns": {"description": "How returns work", "text": "Call 98480 22338 within 15 days."}}
    company = Company(profile, default_registry())
    replies = sample("marketing_post")["replies"]
    brain, j = PracticeBrain([{**replies[0], "fetch": ["company/returns"]}, replies[1]]), sample("marketing_post")
    assert Architect(brain).design(j["job"], company, j["answers"])["outcome"] == "draft"
    assert "within 15 days" not in brain.messages[0] and "within 15 days" in brain.messages[1]
    assert not any("22338" in m for m in brain.messages)


def test_the_architect_itself_knows_no_field_of_work():
    own = agents.instructions("architect").lower()
    for word in ("video", "reel", "caption", "instagram", "footage", "premiere", "invoice", "gst"):
        assert not re.search(rf"\b{word}s?\b", own), word


# ------------------------------------------------------------------------------------------ company profile

def test_model_sees_no_contacts_addresses_or_secrets(company):
    brain = PracticeBrain(sample("sales_lead")["replies"])
    j = sample("sales_lead")
    Architect(brain).design(j["job"], company, j["answers"])
    assert "+91000000002" not in brain.messages[0] and "https://" not in brain.messages[0]
    assert "payout.transfer" not in brain.messages[0]  # not connected, so not offered


def test_private_details_are_masked_for_the_model_and_restored_in_the_design(company, profile):
    profile["people"]["asha"]["name"] = "Asha Deshpande"
    company = Company(profile, default_registry())
    j = sample("sales_lead")
    extra = " Asha Deshpande on 98480 22338 knows more. The old login was hunter2-hunter2."
    brain, sent = PracticeBrain([]), []

    def complete(system, message, schema):  # quotes the masked text back, as the real model is told to
        message = "\n\n".join(message)
        sent.append(message)
        reply = copy.deepcopy(j["replies"][0])
        job = message.split("<job>\n")[1].split("\n</job>")[0]
        reply["brief"]["volume"]["quote"] = reply["summary"] = job[job.index("[[PERSON"):job.index(" knows more")]
        return reply, {"model": "practice", "input_tokens": 0, "output_tokens": 0}

    brain.complete = complete
    d = Architect(brain).design(j["job"] + extra, company, j["answers"], secrets=["hunter2-hunter2"])
    assert d["outcome"] == "draft" and d["summary"] == "Asha Deshpande on 98480 22338"
    assert not any(v in sent[0] for v in ("Deshpande", "22338", "hunter2"))
    assert '"auth_secret": "crm_token"' in sent[0]  # names of keys are needed for the design; their values never go


def test_an_approved_flow_belongs_to_that_client_only(engine, company, desk_for):
    engine.secrets.put("kaveri", "instagram_token", "x")
    desk = desk_for("marketing_post")
    p = ask(desk, "marketing_post", company)
    flow = desk.approve("kaveri", p["proposal_id"], p["fingerprint"], company, "farhan")["published"]["flow"]
    assert engine.for_tenant("kaveri").flow(flow).version == 1
    with pytest.raises(KeyError):
        engine.flow(flow, tenant="other")


def test_company_profile_mistakes_are_explained(profile):
    profile["go_live_approvers"] = ["nobody"]
    profile["systems"]["crm"]["actions"]["add_lead"]["step"] = "crm.magic"
    with pytest.raises(CompanyInvalid, match="nobody.*unknown step type 'crm.magic'"):
        Company(profile, default_registry())


# ------------------------------------------------------------------------------------------ the desk

@pytest.fixture
def desk_for(engine):
    return lambda name, extra=(): ArchitectDesk(engine, Architect(PracticeBrain(sample(name)["replies"] + list(extra))))


def ask(desk, name, company, tenant="kaveri", by="asha"):
    j = sample(name)
    return desk.ask(tenant, j["job"], company, by, answers=j["answers"])


def test_go_live_needs_the_right_person_the_same_draft_and_the_connection(engine, company, desk_for):
    desk = desk_for("marketing_post")
    p = ask(desk, "marketing_post", company)
    pid, seen = p["proposal_id"], p["fingerprint"]
    assert p["status"] == "ready_for_approval" and "instagram_token" in p["setup_needed"][0]
    with pytest.raises(DeskError, match="may not approve"):
        desk.approve("kaveri", pid, seen, company, "asha")
    with pytest.raises(DeskError, match="changed after you opened it"):
        desk.approve("kaveri", pid, "0" * 16, company, "farhan")
    with pytest.raises(DeskError, match="not connected yet"):
        desk.approve("kaveri", pid, seen, company, "farhan")
    with pytest.raises(DeskError, match="no such proposal"):  # another client cannot see it
        desk.get("other", pid)
    assert engine.store.all("SELECT * FROM flows") == []
    engine.secrets.put("kaveri", "instagram_token", "x")
    live = desk.approve("kaveri", pid, seen, company, "farhan", "looks right")
    assert live["published"] == {"flow": "kaveri_instagram_post", "version": 1}
    with pytest.raises(DeskError, match="'live'"):
        desk.approve("kaveri", pid, seen, company, "farhan")
    assert [e["by"] for e in desk.get("kaveri", pid)["events"]] == ["asha", "farhan"]


def test_asker_cannot_approve_and_checks_run_again_at_approval(engine, company, profile, desk_for):
    engine.secrets.put("kaveri", "instagram_token", "x")
    p = ask(desk_for("marketing_post"), "marketing_post", company, by="farhan")
    desk = desk_for("marketing_post")
    with pytest.raises(DeskError, match="cannot also approve"):
        desk.approve("kaveri", p["proposal_id"], p["fingerprint"], company, "farhan")
    p = ask(desk, "marketing_post", company)
    del profile["people"]["meera"]  # the approver has left since
    with pytest.raises(DeskError, match="no longer passes"):
        desk.approve("kaveri", p["proposal_id"], p["fingerprint"], Company(profile, default_registry()), "farhan")


def test_a_draft_never_replaces_a_running_flow(engine, company, desk_for):
    engine.secrets.put("kaveri", "instagram_token", "x")
    first, second = (ask(desk_for("marketing_post"), "marketing_post", company) for _ in range(2))
    desk = desk_for("marketing_post")
    desk.approve("kaveri", first["proposal_id"], first["fingerprint"], company, "farhan")
    with pytest.raises(DeskError, match="went live meanwhile"):
        desk.approve("kaveri", second["proposal_id"], second["fingerprint"], company, "farhan")
    assert ask(desk, "marketing_post", company)["design"]["flow"]["flow"] == "kaveri_instagram_post_2"


def test_answering_and_asking_for_a_change(company, desk_for):
    desk = desk_for("vague_followups", sample("sales_lead")["replies"] * 2)
    p = ask(desk, "vague_followups", company)
    assert p["status"] == "needs_answers"
    with pytest.raises(DeskError):
        desk.approve("kaveri", p["proposal_id"], "", company, "farhan")
    text = sample("sales_lead")["job"] + " The website sends the form details directly."
    p = desk.answer("kaveri", p["proposal_id"],
                    [{"question": p["design"]["questions"][0]["question"], "answer": text}], company, "asha")
    assert p["status"] == "ready_for_approval"
    p = desk.revise("kaveri", p["proposal_id"], "Tell Farhan by evening", company, "farhan")
    assert p["status"] == "ready_for_approval"
    assert "Tell Farhan by evening" in desk.architect.brain.messages[-1]
    assert desk.decline("kaveri", p["proposal_id"], "farhan", "not now")["status"] == "declined"
    assert [x["status"] for x in desk.list("kaveri")] == ["declined"]


def test_nobody_is_asked_twice_about_the_companys_tools(engine, profile):
    del profile["tech"]
    company, j = Company(profile, default_registry()), sample("sales_lead")
    brain = PracticeBrain(j["replies"] * 4)
    desk = ArchitectDesk(engine, Architect(brain))

    def ask_again(tenant="kaveri"):
        return desk.ask(tenant, j["job"], company, "asha", answers=j["answers"])

    p = ask_again()
    questions = [q["question"] for q in p["design"]["questions"]]
    assert questions == list(ASK_COMPANY.values())
    told = ["Shopify and a sheet", "In the sheet", "None are connected", "I don\u2019t know"]
    desk.answer("kaveri", p["proposal_id"], [{"question": q, "answer": a} for q, a in zip(questions, told)], company, "asha")

    p = ask_again()  # the next job: only what nobody could say is asked again
    assert [q["question"] for q in p["design"]["questions"]] == [ASK_COMPANY["costs"]]
    p = desk.answer("kaveri", p["proposal_id"], [{"question": ASK_COMPANY["costs"], "answer": "2,500 a month"}], company, "asha")
    assert p["status"] == "ready_for_approval"
    p = ask_again()
    assert p["status"] == "ready_for_approval" and len(p["answers"]) == len(j["answers"]) + 4
    assert '"said_on": "2026-01-01"' in brain.messages[-1]  # the model can see how old an answer is

    assert len(ask_again("other")["design"]["questions"]) == 4  # another client's answers are never used
    engine.clock.advance(181 * 86400)
    assert len(ask_again()["design"]["questions"]) == 4  # tools and prices change


# ------------------------------------------------------------------------------------------ on the real engine

@pytest.fixture
def server():
    """A small local server: answers what ``reply`` returns and remembers what it was sent."""
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            seen.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"]))), dict(self.headers)))
            ctype, body = self.server.reply(seen[-1][1])
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.reply = lambda body: ("application/json", b'{"id": "ig_9"}')
    srv.seen, srv.url = seen, f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()


def test_approved_draft_runs_on_the_engine(engine, profile, desk_for, server):
    profile["config"]["instagram"]["publish_url"] = server.url + "/media"
    company = Company(profile, default_registry())
    engine.secrets.put("kaveri", "instagram_token", "ig-secret")
    desk = desk_for("marketing_post")
    p = ask(desk, "marketing_post", company)
    flow = desk.approve("kaveri", p["proposal_id"], p["fingerprint"], company, "farhan")["published"]["flow"]
    for post_id, decision in (("P-1", "approve"), ("P-2", "reject")):
        cid, _ = engine.start_case(flow, {"post_id": post_id, "caption": f"Lamps {post_id}", "image_url": "https://i.invalid/1"},
                                   tenant="kaveri", config=company.runtime_config())
        engine.run_until_idle()
        a = engine.approvals(cid, "pending")[0]
        assert a["approver"] == "meera" and not any(s[1]["caption"] == f"Lamps {post_id}" for s in server.seen)
        engine.decide(a["approval_id"], "meera", decision, sign(a["approval_id"], decision))
        engine.run_until_idle()
        assert engine.case(cid)["status"] == "completed"
    assert [s[1]["caption"] for s in server.seen] == ["Lamps P-1"]
    assert server.seen[0][2]["Authorization"] == "Bearer ig-secret"


# ------------------------------------------------------------------------------------------ the Claude adapter

def _sse(reply, stop="end_turn", cached=0):
    events = [
        {"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "content": [],
         "model": "claude-opus-5-6", "stop_reason": None, "stop_sequence": None,
         "usage": {"input_tokens": 10, "output_tokens": 0, "cache_read_input_tokens": cached}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": json.dumps(reply)}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 20}},
        {"type": "message_stop"}]
    return "text/event-stream", "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def test_claude_adapter_speaks_the_real_library(server, company):
    """The real Claude library against a local stand-in server: the request is well formed and the reply is read."""
    anthropic = pytest.importorskip("anthropic")
    j = sample("sales_lead")
    server.reply = lambda body: _sse(j["replies"][0])
    brain = ClaudeBrain(client=anthropic.Anthropic(api_key="test", base_url=server.url, max_retries=0))
    d = Architect(brain).design(j["job"], company, j["answers"])
    assert d["outcome"] == "draft" and d["usage"] == {
        "model": "claude-opus-5-6", "input_tokens": 10, "output_tokens": 20, "cached_tokens": 0}
    sent = server.seen[0][1]
    assert sent["output_config"]["format"]["schema"] == SCHEMA and sent["system"][0]["text"] == SYSTEM
    server.reply = lambda body: _sse({}, stop="max_tokens")
    with pytest.raises(BrainError, match="max_tokens"):
        brain.complete(SYSTEM, "x", SCHEMA)


def test_what_does_not_change_between_rounds_is_sent_the_same_and_cached(server, company):
    """Every round sends the step list and the company again. Byte for byte the same, they are read from the cache for a
    twentieth of the price."""
    anthropic = pytest.importorskip("anthropic")
    j = sample("marketing_post")  # reads a skill first, so there are two rounds
    replies = iter(j["replies"])
    server.reply = lambda body: _sse(next(replies), cached=7)
    brain = ClaudeBrain(client=anthropic.Anthropic(api_key="test", base_url=server.url, max_retries=0))
    d = Architect(brain).design(j["job"], company, j["answers"])
    first, second = (sent["messages"][0]["content"] for _, sent, _ in server.seen)
    assert first[0] == second[0] and first[0]["cache_control"] == {"type": "ephemeral"} and first[1] != second[1]
    assert "<step_types>" in first[0]["text"] and "<company>" in first[0]["text"] and "<job>" in first[1]["text"]
    assert not any("cache_control" in part for part in first[1:] + second[1:])
    assert d["usage"]["cached_tokens"] == 14 and d["usage"]["input_tokens"] == 34  # cached ones are counted in both


def test_pictures_are_sent_the_way_the_api_wants_them(server):
    anthropic = pytest.importorskip("anthropic")
    server.reply = lambda body: _sse({"ok": True})
    brain = ClaudeBrain(client=anthropic.Anthropic(api_key="test", base_url=server.url, max_retries=0))
    brain.complete("s", ["look", {"media_type": "image/jpeg", "data": "AAAA"}], {"type": "object"})
    assert server.seen[0][1]["messages"][0]["content"][1] == {
        "type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AAAA"}}


def test_schema_is_closed_everywhere():
    """Structured outputs need every object to list all its fields as required and allow no others."""
    def walk(n):
        if isinstance(n, dict):
            if n.get("type") == "object":
                assert n["additionalProperties"] is False and set(n["required"]) == set(n["properties"])
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(SCHEMA)


def test_command_line_practice_run(capsys, tmp_path):
    from devil_flow.architect.__main__ import main

    common = ["--db", f"sqlite:///{tmp_path}/a.db", "--tenant", "kaveri"]
    company = ["--company", str(FOLDER / "company.json")]
    assert main([*common, "propose", *company, "--practice", str(FOLDER / "jobs" / "marketing_post.json"),
                 "--by", "asha"]) == 0
    out = capsys.readouterr().out
    pid, seen = out.split("proposal ")[1].split()[0], out.split("fingerprint ")[1].split()[0]
    assert main([*common, "approve", *company, pid, seen, "--by", "farhan"]) == 1
    assert "not connected yet" in capsys.readouterr().err


def test_missing_master_key_is_said_plainly(monkeypatch, capsys):
    from devil_flow.architect.__main__ import main

    monkeypatch.delenv("DEVIL_FLOW_MASTER_KEY")
    assert main(["design", "--company", str(FOLDER / "company.json"),
                 "--practice", str(FOLDER / "jobs" / "marketing_post.json")]) == 1
    assert "DEVIL_FLOW_MASTER_KEY is not set" in capsys.readouterr().err
