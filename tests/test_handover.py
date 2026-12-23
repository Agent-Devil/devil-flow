"""One made-up company the whole way: invitation, interview, record, map, problem list, pick, questions, draft,
approval and a running flow. The practice WhatsApp and CRM and the stand-in AI play the outside world."""
import datetime as dt
import json
import threading
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from devil_flow import Engine, FakeClock
from devil_flow.api import Api
from devil_flow.architect.brain import PracticeBrain
from devil_flow.architect.company import CompanyInvalid
from devil_flow.architect.desk import DeskError
from devil_flow.architect.evals import load_job
from devil_flow.discovery import NotAllowed, Viewer, handover, sample
from devil_flow.discovery.booking import Booking
from devil_flow.discovery.handover import Handover
from devil_flow.discovery.practice_chat import Chat, link_in
from devil_flow.discovery.service import Discovery
from devil_flow.discovery.standin import ScriptedStaff, StandIn
from devil_flow.discovery.when import IST
from devil_flow.practice import PracticeServer

EXAMPLES = Path(__file__).parents[1] / "examples" / "architect"
TEAM, OWNER, HEAD = Viewer("team", "us"), Viewer("owner", "Nandini"), Viewer("head", "Farhan", "Support")
START = dt.datetime(2026, 12, 23, 11, 0, tzinfo=IST).timestamp()  # a Wednesday
SAID = "Within ten minutes, about 900 rupees a month"
PEOPLE = [{k: v for k, v in p.items() if k != "script"} for p in sample.PEOPLE]
PHONES = {p["id"]: f"9190000000{i:02d}" for i, p in enumerate(PEOPLE, 1)}


@pytest.fixture
def world():
    srv = PracticeServer().start()
    yield srv
    srv.stop()


@pytest.fixture
def engine(store, world):
    e = Engine(store, clock=FakeClock(START), worker_id="w")
    e.secrets.put("kaveri", "whatsapp_token", "practice")
    e.secrets.put("kaveri", "crm_token", "practice")
    Discovery(store, "kaveri", None, e.clock).set_company(sample.COMPANY, PEOPLE, sample.HOURLY_COST)
    wa = world.config()["whatsapp"]
    Booking(e, "kaveri").set_up(link_base="https://devil.example", phone_number_id=wa["phone_number_id"], api_base=wa["api_base"])
    return e


def profile(world):
    doc = json.loads((EXAMPLES / "company.json").read_text())
    doc["config"]["crm"] = world.config()["crm"]
    return doc


def replies():
    """The Architect's stand-in: one question of its own, then the prepared draft for a new lead."""
    draft = load_job(EXAMPLES / "jobs" / "sales_lead.json")["replies"][-1]
    for a in draft["brief"].values():
        a["quote"] = SAID  # a quote must be something staff really said
    ask = {**draft, "outcome": "questions", "flow": None,
           "questions": [{"about": "success", "question": "How soon should a new lead be in the CRM?"}]}
    return [ask, draft]


@pytest.fixture
def web(engine):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Api(engine, "t0ken", interviewer=StandIn()).handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def interview(engine, world, web, person):
    """Invited on WhatsApp, says "now", opens the link and talks until the Interviewer is done."""
    desk = Booking(engine, "kaveri")
    desk.allow(person["id"], PHONES[person["id"]], "ticked the form")
    desk.invite(person["id"])
    chat = Chat(engine, world, PHONES[person["id"]])
    chat.run()
    url = link_in(chat.say("now")[0]).replace("https://devil.example", web)

    def say(text):
        data = urllib.parse.urlencode({"said": text}).encode()
        with urllib.request.urlopen(urllib.request.Request(url, data, {"Accept": "application/json"})) as r:
            return json.loads(r.read())
    staff, talk = ScriptedStaff(person), say("")
    while talk["open"]:
        talk = say(staff.answer(talk["text"]))
    return chat


def interviewed(engine, model=None):
    """Everyone interviewed, without WhatsApp; two people in Sales can be asked more."""
    d = Discovery(engine.store, "kaveri", model or StandIn(), engine.clock)
    for p in sample.PEOPLE:
        staff = ScriptedStaff(p)
        session, question = d.open_interview(p["id"])
        while d.is_open(session):
            question = d.answer(session, staff.answer(question))
    desk = Booking(engine, "kaveri")
    for who in ("rohit", "meenakshi"):
        desk.allow(who, PHONES[who], "form")
        desk.finished(desk._of(who)["booking_id"])
    return d


def pick(d, name="Logging new leads"):
    problem = next(p for p in d.see_problems(OWNER)["problems"] if p["name"] == name)["id"]
    d.pick(problem, OWNER)
    return problem


def answer_everything(engine, world, chats, h):
    """Staff answer on WhatsApp until nobody has an open question."""
    for _ in range(12):
        engine.clock.advance(3600)
        for c in chats.values():
            for m in c.run():
                if "Ask me" in m["titles"]:
                    c.press("Ask me")
            while h.wingman._mine(h.booking._of(c.who), "asked"):
                c.say(SAID)
        if not [q for q in h.wingman.questions() if q["status"] in ("waiting", "asked")]:
            break


def test_the_whole_way(engine, world, web):
    model, brain = StandIn(), PracticeBrain(replies())
    h = Handover(engine, "kaveri", model, brain)
    h.set_up(profile(world))
    chats = {}
    for p in sample.PEOPLE:
        chats[p["id"]] = interview(engine, world, web, p)
        chats[p["id"]].who = p["id"]
    assert Booking(engine, "kaveri").overview(OWNER)["finished"] == len(PEOPLE)

    # every record is written by itself; the map and the list wait for our team
    assert handover.tick(engine, model, brain) == len(PEOPLE) and handover.tick(engine, model, brain) == 0
    seen = h.progress(TEAM)
    assert seen["interviews"] == {"finished": 9, "records_written": 9} and seen["map"] == {"made": False, "new_records": 9}
    engine.clock.advance(1)
    d = h.discovery
    d.build_map()
    d.diagnose()
    seen = h.progress(OWNER)
    assert seen["map"] == {"made": True, "new_records": 0} and seen["problems"] == {"made": True, "up_to_date": True}

    # the owner picks; the Architect's questions go out in two rounds and the answers come back
    pick(d)
    assert h.progress(OWNER)["picked"][0]["stage"] == "drafting"
    rounds = 0
    while handover.tick(engine, model, brain):
        [now] = h.progress(OWNER)["picked"]
        if now["stage"] != "questions":
            break
        rounds += 1
        assert now["questions_open"] >= 1 and "questions" not in now
        answer_everything(engine, world, chats, h)
        engine.clock.advance(3600)
    assert rounds == 2 and now["stage"] == "approval", h.progress(TEAM)
    assert "900 rupees" in brain.messages[0] and "ten minutes" in brain.messages[1]
    assert handover.tick(engine, model, brain) == 0  # approving stays with a person

    p = h.desk.get("kaveri", now["proposal_id"])
    with pytest.raises(DeskError):
        h.desk.approve("kaveri", p["proposal_id"], p["fingerprint"], h.company(), "Nandini")  # who asked cannot approve
    h.desk.approve("kaveri", p["proposal_id"], p["fingerprint"], h.company(), "farhan")
    [now] = h.progress(OWNER)["picked"]
    assert now["stage"] == "live" and now["cases"] == 0

    # and it runs
    own = engine.for_tenant("kaveri")
    case, _ = own.start_case(now["flow"], p["design"]["trigger_example"], config=h.company().runtime_config())
    engine.run_until_idle()
    assert own.case(case)["status"] == "waiting"  # for Ravi's call
    own.complete_human(case, "call", {"result": "Interested"}, actor="ravi")
    engine.run_until_idle()
    assert own.case(case)["status"] == "completed"
    assert len(world.world.contacts) == 1 and h.progress(OWNER)["picked"][0]["cases"] == 1


def ready(engine, world, brain, model=None):
    d = interviewed(engine)
    h = Handover(engine, "kaveri", model or StandIn(), brain)
    h.set_up(profile(world))
    h.run()
    d.build_map()
    d.diagnose()
    return d, h


def test_nothing_happens_for_a_client_that_was_not_set_up(engine, world):
    interviewed(engine)
    assert handover.tick(engine, StandIn(), PracticeBrain([])) == 0
    with pytest.raises(CompanyInvalid):
        Handover(engine, "kaveri").set_up({"name": "Kaveri"})


def test_a_failing_step_is_tried_again_then_comes_to_us(engine, world):
    class Down(StandIn):
        def ask(self, task, *a):
            self.calls.append((task, None))
            raise RuntimeError("Claude is busy")
    interviewed(engine)
    down = Down()
    h = Handover(engine, "kaveri", down)
    h.set_up(profile(world))
    assert h.run() == 0 and h.run() == 0 and len(down.calls) == len(PEOPLE)  # not again at once
    assert h.progress(TEAM)["stuck"] == []
    for _ in range(20):
        engine.clock.advance(3600)
        h.run()
    assert len(down.calls) == 4 * len(PEOPLE)
    stuck = h.progress(TEAM)["stuck"]
    assert len(stuck) == len(PEOPLE) and stuck[0]["error"] == "Claude is busy" and "stuck" not in h.progress(OWNER)
    h.try_again(stuck[0]["job"])
    assert Handover(engine, "kaveri", StandIn()).run() == 1
    with pytest.raises(LookupError):
        h.try_again("record:nope")


def test_two_workers_do_not_start_the_same_draft(engine, world):
    d, h = ready(engine, world, None)
    problem = pick(d)

    class Slow(PracticeBrain):
        def complete(self, *a):
            assert Handover(engine, "kaveri", None, PracticeBrain(replies())).run() == 0  # another worker, meanwhile
            return super().complete(*a)
    d_brief = h._picked()[problem]
    d_brief["tech"] = {"tools": [{"name": "CRM", "kind": "app", "holds": ["leads"], "connects_to": ["Excel"], "cost_notes": ["free"]}]}
    d_brief["settle_first"] = []
    d._put("picked", d_brief, problem)
    h = Handover(engine, "kaveri", None, Slow(replies()))
    assert h.run() == 1 and len(h.desk.list("kaveri")) == 1


def test_our_team_answers_what_staff_cannot_and_a_repeated_question_stops(engine, world):
    again = replies()[0]
    d, h = ready(engine, world, PracticeBrain([again, again]))
    problem = pick(d)
    for q in ("rohit", "meenakshi"):  # nobody can be asked
        b = h.booking._of(q)
        b["state"]["no_questions"] = True
        h.booking._save(b)
    for _ in range(4):
        h.run()
        for q in h.progress(TEAM)["picked"][0]["questions"]:
            assert q["status"] in ("team", "answered")
            if q["status"] == "team":
                h.wingman.answer_for(q["question_id"], SAID)
        engine.clock.advance(3600)
    assert h.progress(TEAM)["picked"][0]["stage"] == "stuck"
    assert "already answered" in h.progress(TEAM)["stuck"][0]["error"]
    assert len(h.brain.messages) == 2 and problem == h.progress(OWNER)["picked"][0]["problem_id"]


def test_picking_again_after_a_no_starts_a_new_draft(engine, world):
    d, h = ready(engine, world, PracticeBrain([]))
    pick(d)
    h.run()
    first = h.desk.list("kaveri")[0]
    engine.clock.advance(60)
    pick(d)  # pressed twice while it is being worked on: nothing new
    assert h.run() == 0 and len(h.desk.list("kaveri")) == 1
    h.desk.decline("kaveri", first["proposal_id"], "farhan", "not now")
    engine.clock.advance(60)
    assert h.progress(OWNER)["picked"][0]["stage"] == "declined" and h.run() == 0
    pick(d)
    assert h.run() == 1 and len(h.desk.list("kaveri")) == 2


def test_who_sees_progress(engine, world):
    d, h = ready(engine, world, None)
    with pytest.raises(NotAllowed):
        h.progress(HEAD)
    assert not {"stuck", "questions"} & set(h.progress(OWNER))
