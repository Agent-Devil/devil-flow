"""The WhatsApp wingman: booking an interview, the link, and follow-up questions, against the practice WhatsApp."""
import datetime as dt
import hashlib
import hmac
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from devil_flow import Engine, FakeClock
from devil_flow.api import Api
from devil_flow.architect.desk import ArchitectDesk
from devil_flow.discovery import NotAllowed, Viewer, booking, sample
from devil_flow.discovery.__main__ import main, run_company
from devil_flow.discovery.booking import TEMPLATES, Booking, BookingError
from devil_flow.discovery.practice_chat import Chat, link_in
from devil_flow.discovery.service import Discovery
from devil_flow.discovery.standin import ScriptedStaff, StandIn
from devil_flow.discovery.when import IST, read
from devil_flow.practice import PracticeServer

TEAM, OWNER, HEAD = Viewer("team", "us"), Viewer("owner", "Nandini"), Viewer("head", "Farhan", "Support")
WED = dt.datetime(2026, 12, 23, 11, 0, tzinfo=IST)  # a Wednesday
PEOPLE = [{k: v for k, v in p.items() if k != "script"} for p in sample.PEOPLE]
ANITA, FARHAN = "919000000001", "919000000002"


# ------------------------------------------------------------------ reading a typed time

@pytest.mark.parametrize("text, want", [
    ("tomorrow 4 pm", "24 16:00"), ("Tomorrow at 4", "24 16:00"), ("4pm tomorrow works for me", "24 16:00"),
    ("kal 4 baje", "24 16:00"), ("parso subah 11 baje", "25 11:00"), ("kal shaam 5 baje", "24 17:00"),
    ("day after tomorrow 10:30", "25 10:30"), ("friday 3.30 pm", "25 15:30"), ("today 5", "23 17:00"),
    ("24 dec 12 pm", "24 12:00"), ("24th at 3", "24 15:00"), ("Dec 28 at 2pm", "28 14:00"), ("28/12 14:00", "28 14:00"),
    ("next monday 11 am", "28 11:00"), ("wed 10 am", "30 10:00"), ("in 2 hours", "23 13:00"), ("tomorrow noon", "24 12:00"),
    ("can we change to thursday 2 pm", "24 14:00"), ("tomorrow 4 pm for 30 minutes", "24 16:00"),
])
def test_reads_a_clear_time(text, want):
    w = read(text, WED)
    assert w.exact and f"{w.day.day} {w.minute // 60:02d}:{w.minute % 60:02d}" == want


@pytest.mark.parametrize("text", [
    "not tomorrow 4 pm", "I can't do 4 pm tomorrow", "tomorrow after 4", "3 or 4 pm tomorrow", "between 2 and 5 tomorrow", "friday",
    "tomorrow morning", "next week", "around 4 tomorrow", "4 pm on thursday or friday", "kal 4 baje nahi",
    "I have 110 messages a day", "we are 4 people", "hello", "", "99", "32/13 at 4 or so", "tomorrow 25:00"])
def test_never_books_on_a_vague_time(text):
    assert not read(text, WED).exact


def test_time_windows():
    assert (read("tomorrow after 4", WED).minute, read("before 1 pm friday", WED).until) == (16 * 60, 13 * 60)
    w = read("friday morning", WED)
    assert (w.day.day, w.minute, w.until) == (25, 0, 12 * 60)


# ------------------------------------------------------------------ a world with one client

@pytest.fixture
def world():
    srv = PracticeServer().start()
    yield srv
    srv.stop()


def make(store, world, tenant="kaveri", **settings):
    engine = Engine(store, clock=FakeClock(WED.timestamp()), worker_id="w")
    Discovery(store, tenant, None, engine.clock).set_company(sample.COMPANY, PEOPLE, sample.HOURLY_COST)
    engine.secrets.put(tenant, "whatsapp_token", "practice")
    wa = world.config()["whatsapp"]
    Booking(engine, tenant).set_up(link_base="https://devil.example", phone_number_id=wa["phone_number_id"],
                                   api_base=wa["api_base"], **settings)
    return engine


@pytest.fixture
def engine(store, world):
    return make(store, world)


def invited(engine, world, who="anita", phone=ANITA, tenant="kaveri"):
    desk = Booking(engine, tenant)
    desk.allow(who, phone, "ticked the form, 23 Dec")
    desk.invite(who)
    chat = Chat(engine, world, phone)
    chat.seen = len(world.world.wa_messages)
    chat.run()
    return chat


def status(engine, who="anita", tenant="kaveri"):
    return next(p for p in Booking(engine, tenant).overview(TEAM)["people"] if p["person_id"] == who)


# ------------------------------------------------------------------ booking

def test_from_invitation_to_link(engine, world):
    chat = invited(engine, world)
    assert chat.last["body"]["type"] == "template" and "Anita" in chat.last["said"] and "automated" in chat.last["said"]
    [m] = chat.say("tomorrow 4 pm")
    assert "Booked: Thu 24 Dec, 4:00 pm" in m["said"] and m["body"]["type"] == "interactive"
    got = chat.wait(hours=28, minutes=55)
    assert [g["body"].get("template", {}).get("name") for g in got] == ["interview_reminder"]  # over a day later: a template
    [ready] = chat.wait(minutes=5)
    assert ready["said"].startswith("Hello Anita, it's time")
    [m] = chat.press("Start now")
    assert re.fullmatch(r"https://devil\.example/interview/bk_\w+\.\w{32}", link_in(m))
    assert status(engine)["status"] == "connected"


def test_pick_from_the_list_then_move_it_then_postpone(engine, world):
    chat = invited(engine, world)
    [m] = chat.press("Show me times")
    assert len(m["titles"]) == 10 and m["titles"][-1] == "Ask me later" and all(len(t) <= 24 for t in m["titles"])
    assert {t.split(",")[0] for t in m["titles"][:-1]} == {"Wed 23 Dec", "Thu 24 Dec", "Fri 25 Dec"}
    chat.press(m["titles"][4])
    assert status(engine)["time"] == m["titles"][4]
    [m] = chat.press("Change time")
    assert "your time stays" in m["said"]
    assert "Moved: Mon 28 Dec, 11:00 am" in chat.say("monday 11")[0]["said"]
    chat.press("Later")
    assert status(engine)["status"] == "booked"  # nothing is lost until they choose
    [m] = chat.press("Next week")
    assert "Wednesday 30 Dec" in m["said"] and status(engine) | {"time": None} == status(engine) and status(engine)["status"] == "postponed"
    [again] = chat.wait(days=7)[:1]
    assert again["body"]["template"]["name"] == "interview_ask_again"


def test_a_vague_time_offers_times_that_fit(engine, world):
    chat = invited(engine, world)
    [m] = chat.say("friday after 3")
    assert m["titles"][0] == "Fri 25 Dec, 3:00 pm" and all(t.startswith("Fri") for t in m["titles"][:-1])
    assert "Booked: Fri 25 Dec, 4:00 pm" in chat.say("4 pm")[0]["said"]  # still talking about Friday


@pytest.mark.parametrize("text, reason", [("sunday 11 am", "not a working day"), ("tomorrow 9 pm", "between 10:00 am and 5:20 pm"),
                                          ("today 10 am", "has passed"), ("20 feb 11 am", "30 days ahead")])
def test_a_time_we_cannot_do_is_explained(engine, world, text, reason):
    chat = invited(engine, world)
    [m] = chat.say(text)
    assert reason in m["said"] and m["titles"] and status(engine)["status"] == "asked"


def test_only_as_many_at_once_as_allowed(store, world):
    engine = make(store, world, at_once=1)
    a, f = invited(engine, world), invited(engine, world, "farhan", FARHAN)
    a.say("tomorrow 4 pm")
    f.seen = len(world.world.wa_messages)
    [m] = f.say("tomorrow 4:20 pm")
    assert "already taken" in m["said"] and "Thu 24 Dec, 4:00 pm" not in m["titles"] and "Thu 24 Dec, 3:00 pm" in m["titles"]


def test_no_answer_is_reminded_once_then_left_to_us(engine, world):
    chat = invited(engine, world)
    got = chat.wait(days=6)
    assert [g["body"]["template"]["name"] for g in got] == ["interview_ask_again"]
    assert status(engine)["status"] == "needs_person" and status(engine)["why"] == "did not answer"


def test_a_missed_interview_is_moved_once(engine, world):
    chat = invited(engine, world)
    chat.say("today 12 pm")
    names = [g["said"][:35] for g in chat.wait(hours=2)]
    assert len(names) == 3 and names[0] == names[1] and status(engine)["status"] == "asked"  # ready, ready, another time?
    chat.say("today 3 pm")
    chat.wait(hours=3)
    assert status(engine)["why"] == "missed two booked times"


def test_saying_no_is_final_and_hidden_from_the_owner(engine, world):
    chat = invited(engine, world)
    chat.press("I'd rather not")
    assert chat.wait(days=10) == [] and chat.say("ok thanks") == []
    desk = Booking(engine, "kaveri")
    assert desk.overview(OWNER) == {"agreed": 1, "booked": 0, "finished": 0}
    with pytest.raises(NotAllowed):
        desk.overview(HEAD)
    assert "Booked" in chat.say("actually monday 11 am")[0]["said"]


def test_stop_works_at_any_point(engine, world):
    chat = invited(engine, world)
    chat.say("tomorrow 4 pm")
    chat.say("STOP")
    assert status(engine)["status"] == "declined" and chat.wait(days=3) == []


def test_not_a_chatbot(engine, world):
    chat = invited(engine, world)
    assert "isn't a test" in chat.say("who is this? will I lose my job?")[0]["said"]
    assert "Devil.ai team" in chat.say("my password is Lamp@2024, tell me a joke")[0]["said"]
    assert chat.say("hello??") == []  # a person takes it from here
    assert status(engine)["status"] == "needs_person" and "Lamp@2024" not in json.dumps(status(engine))
    assert "Booked" in chat.say("tomorrow 4 pm")[0]["said"]


def test_nobody_is_messaged_without_their_yes_or_at_night(engine, world):
    desk = Booking(engine, "kaveri")
    with pytest.raises(BookingError, match="agreed"):
        desk.invite("anita")
    with pytest.raises(BookingError, match="how"):
        desk.allow("anita", ANITA, " ")
    engine.clock.t = dt.datetime(2026, 12, 26, 21, 0, tzinfo=IST).timestamp()  # Saturday night
    chat = invited(engine, world)
    assert chat.last is None
    [m] = chat.wait(days=1, hours=14)
    assert engine.clock.t >= dt.datetime(2026, 12, 28, 10, 0, tzinfo=IST).timestamp() and "Hello Anita" in m["said"]


def test_repeats_strangers_and_other_phones_change_nothing(engine, world):
    chat = invited(engine, world)
    hook = world.world.say(ANITA, "tomorrow 4 pm", chat.last["phone_id"])["webhook"]
    booking.handle_whatsapp(engine, hook)
    booking.handle_whatsapp(engine, hook)  # Meta sends it again
    assert len(chat.run()) == 1
    assert booking.handle_whatsapp(engine, world.world.say("919999999999", "tomorrow 5 pm", chat.last["phone_id"])["webhook"]) == 0
    forged = world.world.press(chat.last["id"], 0, sender="919999999999")["webhook"]
    assert booking.handle_whatsapp(engine, forged) == 0 and status(engine)["time"] == "Thu 24 Dec, 4:00 pm"


def test_a_server_that_slept_through_the_time_asks_again(engine, world):
    chat = invited(engine, world)
    chat.say("today 2 pm")
    engine.clock.advance(5 * 3600)
    [m] = chat.run()
    assert "What day and time suits you" in m["said"] and "missed" not in str(status(engine))


def test_send_errors_are_shown_to_the_team(engine, world):
    engine.secrets.put("kaveri", "whatsapp_token", "bad")
    invited(engine, world)
    assert "401" in status(engine)["send_error"]


def test_same_phone_at_two_clients(store, world):
    engine = make(store, world)
    make(store, world, "asha")
    one, two = invited(engine, world), invited(engine, world, tenant="asha")
    one.press("Show me times")  # a button knows its own booking
    assert status(engine)["status"] == "asked" and status(engine, tenant="asha")["status"] == "asked"
    two.seen = one.seen
    two.say("tomorrow 4 pm")
    assert [status(engine, tenant=t)["status"] for t in ("kaveri", "asha")].count("booked") == 1


def test_templates_follow_metas_rules():
    for name, (text, buttons) in TEMPLATES.items():
        assert not re.match(r"\s*\{\d\}", text) and not re.search(r"\{\d\}\W*$", text), name
        assert len(text) <= 1024 and len(buttons) <= 3 and all(len(b[0]) <= 20 for b in buttons), name
        found = re.findall(r"\{(\d)\}", text)
        assert found == [str(i + 1) for i in range(len(found))], name


# ------------------------------------------------------------------ the link

@pytest.fixture
def web(engine):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Api(engine, "t0ken", interviewer=StandIn()).handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def http(url, said=None, **headers):
    data = urllib.parse.urlencode({"said": said}).encode() if said is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers)) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def connected(engine, world, web):
    chat = invited(engine, world)
    [m] = chat.say("now")
    return chat, link_in(m).replace("https://devil.example", web)


def interview(url):
    staff, talk = ScriptedStaff(sample.PEOPLE[0]), json.loads(http(url, "", Accept="application/json")[1])
    staff.lines.pop(0)
    while talk["open"]:
        talk = json.loads(http(url, staff.answer(talk["text"]), Accept="application/json")[1])
    return talk


def test_the_link_opens_our_interviewer(engine, world, web, capfd):
    chat, url = connected(engine, world, web)
    code, page = http(url)
    assert code == 200 and "Hello Anita" in page and engine.store.all("SELECT * FROM discovery_interviews") == []  # a preview starts nothing
    code, page = http(url, "")
    assert "take repetitive work off your plate" in page and "Send" in page
    assert "normal week" in http(url, "Yes, happy to")[1]
    assert chat.say("change to 5 pm")[0]["body"]["interactive"]["type"] == "cta_url"  # too late to move: the same link again
    interview(url)
    assert status(engine)["status"] == "done" and "finished" in http(url)[1]
    assert Booking(engine, "kaveri").overview(OWNER)["finished"] == 1
    assert url.rsplit("/", 1)[1] not in "".join(capfd.readouterr())  # links stay out of the server's log


def leave(url, when):
    """Answer until the Interviewer's message holds ``when``, then close the page."""
    staff, talk = ScriptedStaff(sample.PEOPLE[0]), json.loads(http(url, "", Accept="application/json")[1])
    staff.lines.pop(0)
    while when not in talk["text"]:
        talk = json.loads(http(url, staff.answer(talk["text"]), Accept="application/json")[1])
        assert talk["open"]


def test_leaving_before_the_last_questions_about_tools_still_counts(engine, world, web):
    chat, url = connected(engine, world, web)
    leave(url, "One last part")
    http(url, "Only Excel")
    chat.wait(days=3)
    assert status(engine)["status"] == "connected" and "Where is the information" in http(url)[1]  # they can still come back
    chat.wait(days=5)
    assert status(engine)["status"] == "done" and "finished" in http(url)[1]
    d = Discovery(engine.store, "kaveri", StandIn(), engine.clock)
    [row] = engine.store.all("SELECT session_id FROM discovery_interviews")
    record = d.write_record(row["session_id"])
    assert record["status"] == "complete" and record["tech_asked"] == ["tools"]  # the Architect asks about the rest


def test_leaving_in_the_middle_comes_to_us(engine, world, web):
    chat, url = connected(engine, world, web)
    http(url, "")
    http(url, "Yes, happy to")
    chat.wait(days=8)
    assert status(engine)["status"] == "connected" and "did not finish" in status(engine)["why"]
    assert Booking(engine, "kaveri").overview(OWNER)["finished"] == 0


def test_bad_old_and_early_links(engine, world, web):
    chat, url = connected(engine, world, web)
    assert http(url[:-1] + ("0" if url[-1] != "0" else "1"))[0] == 404 and http(web + "/interview/x")[0] == 404
    engine.clock.advance(8 * 86400)
    assert http(url)[0] == 410
    chat.say("today 5 pm")
    assert http(url)[0] == 410


def test_without_a_model_the_page_says_so(engine, world, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Api(engine, "t").handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _, url = connected(engine, world, f"http://127.0.0.1:{srv.server_address[1]}")
    code, page = http(url)
    srv.shutdown()
    assert code == 503 and "connected yet" in page


def test_the_chat_demo(tmp_path):
    main(["chat", "--out", str(tmp_path / "chat.md")])
    text = (tmp_path / "chat.md").read_text()
    assert all(w in text for w in ("Booked: Thu 24 Dec, 4:00 pm", "Moved: Mon 28 Dec", "private link", "May I ask it here", "noted"))


def test_the_webhook_needs_metas_signature(engine, world, web, monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_WA_APP_SECRET", "s3cret")
    chat = invited(engine, world)
    raw = json.dumps(world.world.say(ANITA, "tomorrow 4 pm", chat.last["phone_id"])["webhook"]).encode()
    for key, want in (("wrong", 401), ("s3cret", 200)):
        sig = "sha256=" + hmac.new(key.encode(), raw, hashlib.sha256).hexdigest()
        try:
            code = urllib.request.urlopen(urllib.request.Request(web + "/webhooks/whatsapp", raw, {"X-Hub-Signature-256": sig})).status
        except urllib.error.HTTPError as e:
            code = e.code
        assert code == want
    assert status(engine)["status"] == "booked"


class Ticking(FakeClock):
    def now(self):
        self.t += 1
        return self.t


# ------------------------------------------------------------------ after the interview: questions from our engine

@pytest.fixture
def mapped(engine, world):
    """Everyone interviewed and mapped; Anita and Farhan (her lead) have WhatsApp and are done."""
    run_company(Discovery(engine.store, "kaveri", StandIn(), Ticking(engine.clock.t - 86400)), ScriptedStaff)
    desk = Booking(engine, "kaveri")
    for who, phone in (("anita", ANITA), ("farhan", FARHAN)):
        desk.allow(who, phone, "form")
        desk.finished(desk._of(who)["booking_id"])
    return desk


def operation(desk, word):
    return next(o for o in desk.discovery._need("map")["operations"] if word in o["name"].lower())


def chat_with(engine, world, phone):
    c = Chat(engine, world, phone)
    c.seen = len(world.world.wa_messages)
    return c


class AskThenDraft:
    """A stand-in Architect that asks two questions, then says it can't build, so the hand-back can be checked."""
    def __init__(self, questions):
        self.questions, self.got = questions, None

    def design(self, job, company, answers=None, *a, **kw):
        self.got = answers
        out = "cannot_build" if answers else "questions"
        return {"outcome": out, "questions": [] if answers else self.questions, "uses": [], "reply": None}


class NoCompany:
    go_live_approvers = ()

    def setup_needed(self, *a):
        return []


def test_architects_doubt_goes_out_and_the_answer_comes_back(engine, world, mapped):
    op = operation(mapped, "messages")
    brain = AskThenDraft([{"about": "tools", "question": "Which sheet does Farhan Shaikh keep the orders in?"},
                          {"about": "other", "question": "What do you do when no order matches?"}])
    architect = ArchitectDesk(engine, brain)
    p = architect.ask("kaveri", "reply to customers", NoCompany(), "asha")
    rows = mapped.wingman.for_proposal(p, op["id"].replace("op_", "prob_"))
    assert [r["status"] for r in rows] == ["waiting", "waiting"] and {r["person_id"] for r in rows} <= {"anita", "farhan"}
    assert mapped.wingman.for_proposal(p, op["id"].replace("op_", "prob_")) == rows  # asking twice adds nothing
    chat = chat_with(engine, world, ANITA if rows[0]["person_id"] == "anita" else FARHAN)
    [m] = chat.run()
    assert m["body"]["template"]["name"] == "interview_question"  # first a permission, as an approved template
    [m] = chat.press("Ask me")
    assert "a colleague" in m["said"] and "Farhan" not in m["said"] and "without your name" in m["said"]
    [m] = chat.say("Google Sheet called Orders. Anita knows. password: Lamp@2024")
    assert "no order matches" in m["said"] and mapped.wingman.answers(p["proposal_id"]) is None
    chat.say("I ask for the phone number")
    assert chat.say("and I check the old sheet") == []  # an addition
    answers = mapped.wingman.answers(p["proposal_id"])
    assert answers[1]["answer"] == "I ask for the phone number\nand I check the old sheet"
    assert "Lamp" not in str(answers) and "Anita" not in str(answers)
    assert architect.answer("kaveri", p["proposal_id"], answers, NoCompany(), "asha")["status"] == "cannot_build"
    assert brain.got == answers and chat.wait(days=5) == []


def test_a_disagreement_goes_to_the_lead_not_to_either_side(mapped, engine):
    m = mapped.discovery._need("map")
    support = [c for c in m["contradictions"] if "Support" in next(o for o in m["operations"] if o["id"] == c["operation"])["departments"]]
    assert support
    for c in support:
        assert mapped.wingman.route(c["question"], c["operation"]) == ("farhan", None)
    farhan = mapped._of("farhan")
    farhan["state"]["no_questions"] = True
    mapped._save(farhan)
    person, why = mapped.wingman.route(support[0]["question"], support[0]["operation"])
    assert person is None and "lead" in why


def test_unsafe_or_ownerless_questions_come_to_us(mapped):
    op, w = operation(mapped, "messages")["id"], mapped.wingman
    assert w.ask("Please send your CRM password so we can connect it.", op, "p1") == "team"
    assert w.ask("How are shifts planned?", operation(mapped, "shift")["id"], "p1") == "team"  # that person isn't on WhatsApp
    assert w.ask("How?", "op_gone", "p1") == "team"
    assert all(q["why"] for q in w.questions("p1")) and w.answers("p1") is None
    for q in w.questions("p1"):
        w.answer_for(q["question_id"], "We found out by phone")
    assert len(w.answers("p1")) == 3


def test_not_knowing_silence_later_and_no(engine, world, mapped):
    op, w = operation(mapped, "messages")["id"], mapped.wingman
    where = lambda s: {(q["status"], q["why"]) for q in w.questions(s)}  # noqa: E731
    w.ask("Q one?", op, "a")
    chat = chat_with(engine, world, ANITA if w.questions("a")[0]["person_id"] == "anita" else FARHAN)
    chat.run()
    chat.press("Ask me")
    chat.say("no idea sorry")
    assert where("a") == {("team", "replied: no idea sorry")}
    w.ask("Q two?", op, "b")
    assert len(chat.wait(days=6)) == 2 and where("b") == {("team", "did not reply")}  # asked, reminded once, left alone
    w.ask("Q three?", op, "c")
    chat.run()
    chat.press("Later")
    [m] = chat.wait(days=1)
    chat.press("No thanks")
    assert where("c") == {("team", "does not want to be asked")}
    w.ask("Q four?", op, "d")
    assert w.questions("d")[0]["person_id"] != chat_person(chat)


def chat_person(chat):
    return "anita" if chat.phone == ANITA else "farhan"


@pytest.mark.parametrize("words,expected", [("వద్దు", "team"), ("नहीं", "team"), ("What is this?", "waiting"),
                                             ("अभी नहीं", "waiting"), ("అడగండి", "asked"), ("हाँ", "asked")])
def test_followup_needs_a_clear_yes(engine, world, mapped, words, expected):
    op, w = operation(mapped, "messages")["id"], mapped.wingman
    w.ask("Which sheet holds orders?", op, "check-in")
    who = w.questions("check-in")[0]["person_id"]
    chat = chat_with(engine, world, ANITA if who == "anita" else FARHAN)
    chat.run()
    sent = chat.say(words)
    assert w.questions("check-in")[0]["status"] == expected
    assert ("Which sheet holds orders?" in str(sent)) == (expected == "asked")
    if expected == "asked":
        chat.say("నాకు తెలియదు")
        assert w.questions("check-in")[0]["status"] == "team"


def test_at_most_three_questions_in_a_row(engine, world, mapped):
    op = operation(mapped, "messages")["id"]
    for i in range(5):
        mapped.wingman.ask(f"Question {i}?", op, "p")
    chat = chat_with(engine, world, ANITA if mapped.wingman.questions("p")[0]["person_id"] == "anita" else FARHAN)
    chat.run()
    chat.press("Ask me")
    for i in range(3):
        [m] = chat.say(f"answer {i}")
    assert "another day" in m["said"]
    [m] = chat.wait(days=1)
    assert "May I ask" in m["said"]
