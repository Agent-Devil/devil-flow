"""A sentence becomes a draft that never guesses, a person starts it, and whoever asked has the last look."""
import base64
import datetime as dt
import io
import json
import os
import wave

import pytest

from devil_flow import AccessDenied, Users, listening
from devil_flow.api import Api
from devil_flow.discovery.when import IST
from devil_flow.errors import TransientError
from devil_flow.discovery.sarvam import VoiceError
from devil_flow.jobs import FARTHEST, Jobs, about_money, due_in, person_route
from devil_flow.catch_up import CatchUp
from test_api import call, serve
from test_questions import start as ask
from test_rooms import A, keys, place, say, team  # noqa: F401 - fixtures

NOW = dt.datetime(2026, 12, 23, 11, 0, tzinfo=IST).timestamp()  # a Wednesday
FLOW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows", "quick_job.json")


@pytest.fixture
def shop(engine, clock, keys, team, place):  # noqa: F811
    clock.t = max(clock.now(), NOW)
    with open(FLOW, encoding="utf-8") as fh:
        engine.publish(json.load(fh))
    for who, name in {"ravi": "Ravi Kumar", "imran": "Imran", "hr": "Meena", "raju": "రాజు"}.items():
        team["boss"].name_person(who, name)
    return team


class Fake:
    """Stands in for Claude: gives the prepared answer and keeps what it was sent."""

    def __init__(self, *items):
        self.items, self.sent = list(items), []

    def hiding(self, names, key=None):
        self.hidden = names
        return self

    def ask(self, task, system, payload, schema):
        self.sent.append((task, system, payload))
        if isinstance(self.items[0], Exception):
            raise self.items[0]
        return {"items": self.items}


def day(t):
    return dt.datetime.fromtimestamp(t, IST).strftime("%d %H:%M")


def one(session, words, **kw):
    drafts = Jobs(session, **kw).read(words)["drafts"]
    assert len(drafts) == 1, drafts
    return drafts[0]


def test_paying_is_no_job(shop):
    for words in ("Ravi, pay the printer 5000", "Ravi, transfer ₹2,000 to Suresh", "Ravi, buy paint for Rs 900", "Ravi, send ₹500 to the driver",
                  "Ravi ko bolo 5000 paise bhej de", "Ravi, pay 2 lakh by Friday", "Ravi, send 5000 to Lotus", "Ravi, clear the Lotus bill of 80,000", "Ravi, deposit 2 lakh in the bank",
                  "Ravi, give Meena 1,500 by Friday", "Ravi ko bolo driver ko 5000 bhej do", "Ravi ko bolo रवि को 5000 भेजो", "Ravi, settle Lotus, 12000"):
        d = one(shop["boss"], words)
        assert d["money"] is True and d["said"] == words, words
        with pytest.raises(ValueError, match="needs a yes"):
            Jobs(shop["boss"]).start("ravi", d["what"], "send-money-1")
    for words in ("Ravi, call the customer about the ₹500 refund", "Ravi, send the invoice", "Ravi, send 500 leaflets", "Ravi, give Meena the keys", "Ravi, send order 5000 to Lotus", "Ravi, send bill 4521 to Lotus",
                  "Ravi, clear the table", "Ravi, clear shelf 12 by 5 pm", "Ravi, send 1200 bags to Lotus", "Ravi, 500 leaflets bhejo"):
        assert one(shop["boss"], words)["money"] is False, words


@pytest.mark.parametrize("words, due, unclear", [
    ("send 12 photos by Friday", "25 23:59", False), ("send 3 boxes by friday 5 pm", "25 17:00", False), ("kal shaam 5 baje tak bhejo", "24 17:00", False),
    ("by tomorrow evening", "24 21:00", False), ("before 5 pm", "23 17:00", False), ("in 2 hours", "23 13:00", False), ("by 28 dec", "28 23:59", False),
    ("by Dec 28", "28 23:59", False), ("send 40 pieces", None, False), ("call the printer", None, False), ("good morning, call the printer", None, False),
    ("friday or saturday", None, True), ("not before friday", None, True), ("after friday", None, True), ("before 9 am", None, True)])
def test_a_time_is_read_by_rules_and_never_guessed(words, due, unclear):
    at, unsure = due_in(words, NOW)
    assert (at and day(at), unsure) == (due, unclear)


def test_a_sentence_becomes_a_draft_and_starts_nothing(shop, engine):
    d = one(shop["boss"], "Ravi, please send the 12 new photos to the shop by Friday")
    assert (d["who"]["id"], d["what"], day(d["due_at"]), d["unsure"]) == ("ravi", "Send the 12 new photos to the shop by Friday", "25 23:59", [])
    for words, who, what in (("ask Meena to call the printer", "hr", "Call the printer"), ("Please tell ravi kumar to lock up", "ravi", "Lock up"),
                             ("Imran ko bolo stock count kare", "imran", "Stock count kare"), ("I'll call the printer", "boss", "Call the printer"),
                             ("@raju bring the van", "raju", "Bring the van"), ("రాజు, bring the van", "raju", "Bring the van"),
                             ("Can Meena print the list?", "hr", "Print the list"), ("remind me to call the bank", "boss", "Call the bank")):
        d = one(shop["boss"], words)
        assert (d["who"] and d["who"]["id"], d["what"]) == (who, what), words
    assert engine.for_tenant(A).cases() == []


def test_who_is_left_open_when_it_is_not_clear(shop):
    d = one(shop["boss"], "Send the photos to Ravi")  # Ravi gets them; nobody said who sends
    assert d["who"] is None and [p["id"] for p in d["maybe"]] == ["ravi"] and d["unsure"] == ["who"]
    assert one(shop["boss"], "Ravi is on leave")["who"] is None
    assert one(shop["boss"], "Ravindra, open the shop")["who"] is None  # not our Ravi
    shop["boss"].name_person("imran", "Ravi Shah")
    d = one(shop["boss"], "Ravi, open the shop")
    assert d["who"] is None and [p["id"] for p in d["maybe"]] == ["imran", "ravi"]
    assert one(shop["boss"], "Ravi Shah, open the shop")["who"]["id"] == "imran"
    assert "vik" not in [p["id"] for p in Jobs(shop["boss"]).read("hello")["people"]]  # who only looks can't be given work


def test_two_jobs_in_one_message(shop):
    drafts = Jobs(shop["boss"]).read("Ravi, send the photos by Friday. The blue ones too.\nMeena, call the printer")["drafts"]
    assert [(d["who"]["id"], d["what"]) for d in drafts] == [("ravi", "Send the photos by Friday. The blue ones too."), ("hr", "Call the printer")]


def test_from_a_message_of_a_room_one_reads(shop, place):  # noqa: F811
    n = say(shop["ravi"], place["back"], "Meena, bring the keys tomorrow")["n"]
    d = Jobs(shop["imran"]).read(room=place["back"], n=n)["drafts"][0]
    assert d["who"]["id"] == "hr" and d["outside"] is True  # she doesn't read this room
    n2 = say(shop["ravi"], place["back"], "I'll bring the van")
    d = Jobs(shop["imran"]).read(room=place["back"], n=n2["n"])["drafts"][0]
    assert d["who"]["id"] == "ravi" and d["outside"] is False  # "I" is who wrote it, not who reads it
    with pytest.raises(KeyError):
        Jobs(shop["hr"]).read(room=place["back"], n=n)
    shop["ravi"].rooms.delete(n2["id"])
    with pytest.raises(ValueError, match="deleted"):
        Jobs(shop["imran"]).read(room=place["back"], n=n2["n"])
    for bad in (0, None, True, "1", 10**9):
        with pytest.raises((ValueError, KeyError)):
            Jobs(shop["imran"]).read(room=place["back"], n=bad)


def start(session, engine, who="ravi", send_id="send-job-1", **kw):
    made = Jobs(session).start(who, "Send the photos", send_id, **kw)
    engine.run_until_idle()
    return made["case_id"]


def test_the_asker_has_the_last_look(shop, engine, clock):
    cid = start(shop["imran"], engine, due_at=clock.now() + 7200)
    eng = engine.for_tenant(A)
    assert eng.assignee(cid, "do") == "ravi" and shop["ravi"].card(cid)["due"] == pytest.approx(clock.now() + 7200)
    assert shop["ravi"].card(cid)["title"] == "Send the photos"
    shop["ravi"].finish_task(cid, "do", {"note": "all sent"})
    engine.run_until_idle()
    assert eng.assignee(cid, "check") == "imran"
    with pytest.raises(AccessDenied):  # who did the work can't call it fine
        shop["ravi"].finish_task(cid, "check", {"fine": True})
    shop["imran"].finish_task(cid, "check", {"fine": False, "missing": "the blue one"})
    engine.run_until_idle()
    from devil_flow.screen import task_message
    assert "the blue one" in task_message(eng, cid, "again")["text"]
    shop["ravi"].finish_task(cid, "again", {})
    engine.run_until_idle()
    shop["imran"].finish_task(cid, "check_again", {"fine": True})
    engine.run_until_idle()
    assert eng.case(cid)["status"] == "completed"


def test_it_comes_back_to_whoever_did_it(shop, engine):
    cid, eng = start(shop["imran"], engine), engine.for_tenant(A)
    shop["ravi"].hand_on(cid, "do", "hr")
    shop["hr"].finish_task(cid, "do", {})
    engine.run_until_idle()
    shop["imran"].finish_task(cid, "check", {"fine": False, "missing": "the blue one"})
    engine.run_until_idle()
    assert eng.assignee(cid, "again") == "hr"


def test_the_first_one_gets_it_when_the_other_has_left(shop, engine):
    cid, eng = start(shop["imran"], engine), engine.for_tenant(A)
    shop["ravi"].hand_on(cid, "do", "hr")
    shop["hr"].finish_task(cid, "do", {})
    engine.run_until_idle()
    Users(engine).remove(A, "hr")
    shop["imran"].finish_task(cid, "check", {"fine": False})
    engine.run_until_idle()
    assert eng.assignee(cid, "again") == "ravi"


def test_same_as_must_name_a_task_before_it(engine):
    import json
    import pathlib
    doc = json.loads(pathlib.Path("flows/quick_job.json").read_text())
    for wrong in ("check_again", "again", "nothing", 5):
        doc["steps"]["again"]["params"]["same_as"] = wrong
        with pytest.raises(Exception, match="same_as"):
            engine.for_tenant(A).publish(doc)


@pytest.mark.parametrize("words, unclear", [("send it by 31 Feb", True), ("send it on 31 Feb by 5 pm", True), ("send it by Feb 30", True), ("send it by 5/13", True),
                                            ("send 12 markers by Friday", False), ("send it by 28 Feb", False)])
def test_a_day_that_does_not_exist_is_unclear(shop, words, unclear):
    d = one(shop["boss"], "Ravi, " + words)
    assert (d["due_at"] is None, d["unsure"]) == (unclear, ["when"] if unclear else [])
    if "Friday" in words:
        assert day(d["due_at"]) == "25 23:59"


def test_back_twice_means_talk_and_an_own_job_needs_no_look(shop, engine):
    cid, eng = start(shop["imran"], engine), engine.for_tenant(A)
    for who, step, out in (("ravi", "do", {}), ("imran", "check", {"fine": False}), ("ravi", "again", {}), ("imran", "check_again", {"fine": False})):
        shop[who].finish_task(cid, step, out)
        engine.run_until_idle()
    assert eng.assignee(cid, "talk") == "imran"
    own = start(shop["imran"], engine, who="imran", send_id="send-job-2")
    shop["imran"].finish_task(own, "do", {})
    engine.run_until_idle()
    assert eng.case(own)["status"] == "completed"


def test_the_screen_knows_what_to_ask(shop, engine):
    from devil_flow.screen import data
    cid = start(shop["imran"], engine)
    boxes = lambda who: {f["name"]: (f["kind"], f["required"]) for t in data(shop[who])["stuck"] if t["mine"] for f in t["finish"]["fields"]}  # noqa: E731
    assert boxes("ravi") == {"note": ("text", False)}
    shop["ravi"].finish_task(cid, "do", {})
    engine.run_until_idle()
    assert boxes("imran") == {"fine": ("yesno", True), "missing": ("text", False)}


def test_the_ordinary_reminders_work(shop, engine, clock):
    cid = start(shop["imran"], engine, due_at=clock.now() + 3600)
    shop["ravi"].cannot(cid, "do", "I am at the bank")
    assert [n["what"] for n in shop["imran"].news()] == ["cannot"]
    shop["imran"].hand_on(cid, "do", "hr")
    assert engine.for_tenant(A).assignee(cid, "do") == "hr"


def test_starting_is_checked_and_happens_once(shop, engine, clock):
    j = Jobs(shop["imran"])
    first = j.start("ravi", "Send it", "send-job-1")
    assert first["created"] and j.start("ravi", "Send it", "send-job-1") == {"case_id": first["case_id"], "created": False}
    assert Jobs(shop["hr"]).start("ravi", "Send it", "send-job-1")["created"]  # another person's number is another job
    now = clock.now()
    for args in (("vik", "x", "send-job-3"), ("dev", "x", "send-job-3"), ("nobody", "x", "send-job-3"), (None, "x", "send-job-3"), (["ravi"], "x", "send-job-3"),
                 ("ravi", " ", "send-job-3"), ("ravi", "x" * 501, "send-job-3"), ("ravi", "x", "no"), ("ravi", "x", "send-job-3", now - 1),
                 ("ravi", "x", "send-job-3", now + FARTHEST + 1), ("ravi", "x", "send-job-3", "friday"), ("ravi", "x", "send-job-3", True)):
        with pytest.raises(ValueError):
            j.start(*args)
    with pytest.raises(AccessDenied):
        Jobs(shop["vik"])


def test_without_the_flow_it_says_so(team):  # noqa: F811
    with pytest.raises(ValueError, match="not set up"):
        Jobs(team["boss"]).read("Ravi, open up")


# ------------------------------------------------------------------ with the AI

def test_what_the_ai_says_is_checked(shop):
    words = "The usual, Ravi: photos to the shop before Friday evening. And Meena knows about the printer."
    good = {"who": "Ravi Kumar", "what": "Send the photos to the shop", "when": "before Friday evening", "quote": "photos to the shop"}
    m = Fake(good, {**good, "quote": "photos to the bank"}, {**good, "who": "Suresh"}, {**good, "when": "by Monday"}, {**good, "what": " "})
    out = Jobs(shop["boss"], m).read(words)
    assert out["read_by"] == "ai"
    assert [(d["who"] and d["who"]["id"], d["due_at"] and day(d["due_at"])) for d in out["drafts"]] == [
        ("ravi", "25 21:00"),   # the date is worked out here, not by the AI
        (None, "25 21:00"),     # nobody here is called Suresh
        ("ravi", None)]         # nobody wrote "by Monday"
    task, system, sent = m.sent[0]
    assert task == "jobs" and "You are the Listener" in system and sent["message"] == words and "Ravi Kumar" in m.hidden


def test_the_rules_take_over_when_the_ai_cannot_answer(shop):
    out = Jobs(shop["boss"], Fake(TransientError("away"))).read("Ravi, open the shop")
    assert out["read_by"] == "rules" and out["drafts"][0]["who"]["id"] == "ravi"


def test_the_listener_is_off_unless_somebody_turned_it_on(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up")
    monkeypatch.delenv("DEVIL_FLOW_LISTENER", raising=False)
    assert listening.default_model() is None
    monkeypatch.setenv("DEVIL_FLOW_LISTENER", "on")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert listening.default_model() is None


def test_the_owner_switches_the_ai_on_and_a_day_has_a_limit(shop, clock, monkeypatch):
    item = {"who": "Ravi Kumar", "what": "Open up", "when": None, "quote": "open up"}
    fake = Fake(item)
    use = lambda who: Jobs(shop[who], shop[who].listener.model(fake)).read("Ravi, open up")["read_by"]  # noqa: E731
    assert use("boss") == "rules" and fake.sent == []  # off until somebody says so
    for who in ("ravi", "vik", "dev"):
        with pytest.raises(AccessDenied):
            shop[who].listener.switch(True)
    with pytest.raises(ValueError):
        shop["boss"].listener.switch("yes")
    shop["boss"].listener.switch(True)
    monkeypatch.setattr(listening, "A_DAY", 2)
    assert [use("ravi"), use("hr"), use("ravi")] == ["ai", "ai", "rules"] and len(fake.sent) == 2
    assert shop["hr"].listener.show(True) == {"available": True, "on": True, "left": 0}
    shop["boss"].listener.switch(False)
    shop["boss"].listener.switch(True)
    assert use("hr") == "rules"  # off and on again is no way around it
    clock.advance(86400)
    assert use("hr") == "ai"
    shop["boss"].listener.switch(False)
    assert use("hr") == "rules"


# ------------------------------------------------------------------ catch me up

def kinds(out):
    return [(p["kind"], p["quote"]) for p in out["points"]]


def test_catch_me_up_by_rules(shop, place, clock, engine):  # noqa: F811
    room, ravi, imran = place["open"], shop["ravi"], shop["imran"]
    say(ravi, room, "Good morning all")
    say(ravi, room, "The fair moved to Saturday")
    say(imran, room, "Who has the keys?")
    say(ravi, room, "I do")
    say(imran, room, "Meena, can you print the list?")
    say(imran, room, "Is the van free?")
    out = CatchUp(shop["hr"]).show(room)
    assert (out["new"], out["read_by"], out["more"]) == (6, "rules", False)
    assert kinds(out) == [("you", "Meena, can you print the list?"), ("question", "Is the van free?"), ("day", "The fair moved to Saturday")]
    assert [p["n"] for p in out["points"]] == [5, 6, 2] and out["points"][0]["by"]["id"] == "imran"
    assert next(r for s in shop["hr"].rooms.list() for r in s["rooms"] if r["id"] == room)["unread"] == 6  # still unread
    shop["hr"].rooms.read(room, 5)
    assert kinds(CatchUp(shop["hr"]).show(room)) == [("question", "Is the van free?")]
    shop["hr"].rooms.read(room, 6)
    assert CatchUp(shop["hr"]).show(room) == {"new": 0, "more": False, "points": [], "read_by": "rules"}


def test_catch_me_up_shows_nothing_one_could_not_read(shop, place, clock):  # noqa: F811
    mid = say(shop["ravi"], place["back"], "Meena, this is only for the shop")["id"]
    for who in ("hr", "boss", "vik"):
        with pytest.raises(KeyError):
            CatchUp(shop[who]).show(place["back"])
    m = Fake({"words": "x", "message": 1, "quote": "only for the shop"})
    with pytest.raises(KeyError):
        CatchUp(shop["hr"], m).show(place["back"])
    assert m.sent == []  # and nothing went to the AI
    shop["ravi"].rooms.delete(mid)
    out = CatchUp(shop["imran"], m).show(place["back"])
    assert out["new"] == 0 and m.sent == []
    clock.advance(5)
    shop["boss"].servers.set_person(place["shop"], "hr", True)  # who comes later doesn't get what was before
    say(shop["ravi"], place["back"], "Meena, welcome")
    assert kinds(CatchUp(shop["hr"]).show(place["back"])) == [("you", "Meena, welcome")]


def test_a_request_that_waits_for_the_reader(shop, place, engine):  # noqa: F811
    cid = start(shop["imran"], engine)
    say(shop["imran"], place["open"], "have a look please", case_id=cid)
    assert [p["kind"] for p in CatchUp(shop["ravi"]).show(place["open"])["points"]] == ["request"]
    assert CatchUp(shop["hr"]).show(place["open"])["points"] == []


def test_what_was_decided_comes_from_the_engine(shop, place, engine):  # noqa: F811
    cid = ask(engine, shop)
    a = engine.approvals(cid, "pending")[0]
    shop["ravi"].decide(a["approval_id"], "approve")
    say(shop["imran"], place["open"], "about that thing", case_id=cid)
    fake = Fake({"words": "Something.", "message": 1, "quote": "that thing"})
    for model, by in ((None, "rules"), (fake, "ai")):
        out = CatchUp(shop["boss"], model).show(place["open"])
        assert [p["kind"] for p in out["points"]] == ["decided"] and out["read_by"] == by  # the AI can't replace or repeat it
    assert CatchUp(shop["raju"]).show(place["open"])["points"] == []  # who may not see the request hears nothing of an answer


def test_many_messages(shop, place, clock):  # noqa: F811
    for i in range(230):
        clock.advance(3)
        say(shop["ravi"], place["open"], f"Meena, number {i}")
    out = CatchUp(shop["hr"]).show(place["open"])
    assert (out["new"], out["more"], len(out["points"])) == (200, True, 7) and out["points"][-1]["quote"] == "Meena, number 229"


def test_the_points_of_the_ai_need_a_true_quote(shop, place):  # noqa: F811
    say(shop["ravi"], place["open"], "The fair moved to Saturday")
    good = {"words": "The fair is on Saturday now.", "message": 1, "quote": "moved to Saturday"}
    out = CatchUp(shop["hr"], Fake(good, {**good, "message": 7}, {**good, "quote": "moved to Sunday"})).show(place["open"])
    assert out["read_by"] == "ai" and [(p["words"], p["n"]) for p in out["points"]] == [("The fair is on Saturday now.", 1)]
    out = CatchUp(shop["hr"], Fake({**good, "quote": "moved to Sunday"})).show(place["open"])
    assert out["read_by"] == "rules" and kinds(out) == [("day", "The fair moved to Saturday")]


def test_over_http(engine, shop, place):  # noqa: F811
    srv, base = serve(Api(engine, token="t0ken").handler())
    try:
        me = {"Authorization": "Bearer " + Users(engine).add(A, "imran", "member")}
        code, out = call(base, "POST", "/jobs/read", {"words": "Ravi, open the shop tomorrow"}, me)
        assert code == 200 and out["drafts"][0]["who"]["name"] == "Ravi Kumar" and out["read_by"] == "rules"
        d = out["drafts"][0]
        job = {"who": d["who"]["id"], "what": d["what"], "due_at": d["due_at"], "send_id": "send-http-1"}
        assert call(base, "POST", "/jobs", job, me)[0] == 201 and call(base, "POST", "/jobs", job, me)[0] == 200
        say(shop["ravi"], place["open"], "Imran, the van is back")
        code, out = call(base, "POST", f"/rooms/{place['open']}/catch-up", {}, me)
        assert code == 200 and out["points"][0]["by"]["name"] == "Ravi Kumar"
        assert call(base, "GET", f"/rooms/{place['open']}/catch-up", None, me)[0] == 404
        assert call(base, "POST", "/jobs/read", {"words": "x"})[0] == 401
        assert call(base, "POST", "/jobs/read", {"words": 5}, me)[0] == 400
        assert call(base, "GET", "/listener", None, me) == (200, {"jobs": True, "ai": {"available": False, "on": False, "left": 200},
                                                                      "voice": {"available": False, "on": False, "left": 200}, "may_set": False})
        assert call(base, "POST", "/listener", {"on": True}, me)[0] == 403
    finally:
        srv.shutdown()


# ------------------------------------------------------------------ what the second look found

@pytest.mark.parametrize("words, due, unclear", [
    ("by 5", None, True), ("by 10 tomorrow", None, True), ("by Christmas", None, True), ("next week", None, True), ("asap", None, True), ("on the weekend", None, True),
    ("before the fair on Friday", None, True), ("in 2 days or Friday", None, True), ("by 31-02-2027", None, True), ("before today", None, True), ("send this month's report", None, True),
    ("in 2 days", "25 23:59", False), ("in two days by 5 pm", "25 17:00", False), ("2 din mein", "25 23:59", False), ("within 3 hours", "23 14:00", False),
    ("two days before Friday", None, True), ("a week before 28 Dec", None, True), ("friday se 2 din pehle", None, True), ("2 hours before the meeting", None, True),
    ("the day before Friday", "24 23:59", False), ("by March", None, True), ("by January", None, True), ("until March", None, True), ("by may", None, True),
    ("by midnight", None, True), ("by the 32nd", None, True), ("25 December 2025", None, True), ("Dec 25, 2025", None, True), ("25 December 2026", "25 23:59", False),
    ("Saturday 25 December", None, True), ("Friday 25 December", "25 23:59", False), ("send Monday's list by Friday", None, True), ("by 22 December", None, True),
    ("by 5 August", None, True), ("clean the 3rd floor", None, False), ("clean the 3rd floor by Friday", "25 23:59", False), ("by the 28th", "28 23:59", False), ("ask if we may enter", None, False),
    ("end of the month", "31 23:59", False), ("EOD", "23 23:59", False), ("25-12-2026", "25 23:59", False), ("2026-12-25", "25 23:59", False),
    ("before Friday", "24 23:59", False), ("friday se pehle", "24 23:59", False), ("before Friday 5 pm", "25 17:00", False), ("send the weekly report", None, False)])
def test_a_word_for_time_is_never_lost_without_a_word(words, due, unclear):
    at, unsure = due_in(words, NOW)
    assert (at and day(at), unsure) == (due, unclear)


def test_tomorrow_is_counted_from_when_it_was_written(shop, place, clock):  # noqa: F811
    n = say(shop["ravi"], place["back"], "Imran, send the photos by tomorrow")["n"]
    read = lambda: Jobs(shop["imran"]).read(room=place["back"], n=n)["drafts"][0]  # noqa: E731
    first = read()["due_at"]
    clock.advance(86400)
    assert read()["due_at"] == first and read()["unsure"] == []
    clock.advance(2 * 86400)
    assert read()["due_at"] is None and read()["unsure"] == ["when"]


def test_a_question_is_no_job_unless_it_asks_for_work(shop):
    shop["boss"].name_person("raju", "May Thomas")
    drafts = lambda words: Jobs(shop["boss"]).read(words)["drafts"]  # noqa: E731
    for words in ("May I leave early?", "Ravi, is the door locked?", "Ravi, can I go?"):
        assert drafts(words) == [], words
    assert one(shop["boss"], "May, bring the van")["who"]["id"] == "raju"
    assert one(shop["boss"], "Ravi, can you bring the van?")["what"] == "Bring the van"
    assert one(shop["boss"], "ask Meena not to call")["what"] == "Don't call"


def test_more_ways_to_say_money():
    for words in ("GPay Lotus 5k", "NEFT 1,20,000 to Lotus", "Order 200 boxes for ₹40,000", "Pay Lotus", "Ravi, pay Lotus", "Give the driver 500", "send money to Ravi", "release the payment to Lotus",
                  "clear the dues of the vendor", "settle the bill with Lotus", "refund the customer", "recharge the phone for 299"):
        assert about_money(words), words
    for words in ("Order 200 boxes", "Remind the customer to pay", "Fix the paytm QR", "Pay attention to the door", "Send the list of 1200 to Lotus", "Get ready for 2026",
                  "Send the payment reminder", "Send the cash box to Meena", "Send the salary slips", "Send the bill to Lotus", "Clear the table", "Recharge the battery", "Refund policy goes on the wall"):
        assert not about_money(words), words


# ------------------------------------------------------------------ a voice note

class Ears:
    def __init__(self, words):
        self.words, self.clips = words, []

    def hear(self, clip, usual):
        self.clips.append(clip)
        if isinstance(self.words, Exception):
            raise self.words
        return self.words


def clip(seconds=1.0, rate=16000):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * int(rate * seconds))
    return base64.b64encode(out.getvalue()).decode()


def speak(who, sound=None):
    return person_route(who, "POST", "/jobs/read", {}, {"sound": clip() if sound is None else sound})


def test_a_voice_note_becomes_a_draft(shop, engine, monkeypatch):
    ears = Ears("Ravi, open the shop by 9 am tomorrow")
    monkeypatch.setattr(listening, "default_ears", lambda: ears)
    with pytest.raises(ValueError, match="please type"):
        speak(shop["ravi"])  # the owner has not switched it on
    shop["boss"].listener.switch(True)
    code, out = speak(shop["imran"])
    assert code == 200 and out["heard"] == ears.words and out["drafts"][0]["who"]["id"] == "ravi" and day(out["drafts"][0]["due_at"]) == "24 09:00"
    assert engine.for_tenant(A).cases() == [] and shop["ravi"].listener.show(True)["left"] == listening.A_DAY - 1


def test_a_recording_is_checked_before_it_costs_anything(shop, monkeypatch):
    ears = Ears("Ravi, open up")
    monkeypatch.setattr(listening, "default_ears", lambda: ears)
    shop["boss"].listener.switch(True)
    with pytest.raises(AccessDenied):
        speak(shop["vik"])
    for bad in ("", "%%", 5, base64.b64encode(b"MZ not a sound").decode(), clip(31), clip(1, 8000)):
        with pytest.raises(ValueError):
            speak(shop["ravi"], bad)
    assert ears.clips == [] and shop["ravi"].listener.show(True)["left"] == listening.A_DAY
    monkeypatch.setattr(listening, "A_DAY", 1)
    speak(shop["ravi"])
    with pytest.raises(ValueError, match="for today"):
        speak(shop["ravi"])
    assert len(ears.clips) == 1


def test_nothing_is_made_up_when_it_was_not_heard(shop, monkeypatch, capsys):
    shop["boss"].listener.switch(True)
    for words in ("", "  ", VoiceError("Sarvam /speech-to-text: 402")):
        monkeypatch.setattr(listening, "default_ears", lambda words=words: Ears(words))
        with pytest.raises(ValueError, match="could not hear"):
            speak(shop["ravi"])


def test_the_ears_need_the_switch_on_the_server(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "made-up")
    monkeypatch.delenv("DEVIL_FLOW_LISTENER", raising=False)
    assert listening.default_ears() is None
    monkeypatch.setenv("DEVIL_FLOW_LISTENER", "on")
    assert listening.default_ears() is not None
