"""The screens that take a client from interviews to a running flow: who sees what, and what each button may do."""
import pytest

from devil_flow import screen
from devil_flow.access import Users
from devil_flow.api import Api
from devil_flow.architect.brain import PracticeBrain
from devil_flow.company_screen import _rupees
from devil_flow.discovery.handover import Handover
from devil_flow.discovery.standin import StandIn

from test_api import call, serve
from test_handover import SAID, PEOPLE, engine, interviewed, profile, replies, world  # noqa: F401 - fixtures


@pytest.fixture
def site(engine, world):  # noqa: F811
    interviewed(engine)
    h = Handover(engine, "kaveri", StandIn(), PracticeBrain(replies()))
    h.set_up(profile(world))
    users = Users(engine)
    keys = {"owner": users.add("kaveri", "nandini", "owner"), "team": users.add("kaveri", "dev", "engineer"),
            "manager": users.add("kaveri", "farhan", "manager"), "other": users.add("zenith", "boss", "owner"),
            "other_team": users.add("zenith", "dev", "engineer")}
    srv, base = serve(Api(engine, token="t0ken").handler())

    def see(who):
        code, d = call(base, "GET", "/app/data", headers={"Authorization": f"Bearer {keys[who]}"})
        assert code == 200
        return d["company"]

    def press(who, what, **body):
        return call(base, "POST", f"/app/company/{what}", body, headers={"Authorization": f"Bearer {keys[who]}"})
    yield engine, h, see, press
    srv.shutdown()


def listed(site, show=True):
    engine, h, see, press = site
    h.run()
    engine.clock.advance(1)
    assert press("team", "make_list")[0] == 200
    h.run()
    if show:
        assert press("team", "show_list", version=see("team")["version"])[0] == 200
    return next(p["id"] for p in see("team")["problems"] if p["name"] == "Logging new leads")


def test_from_interviews_to_a_question_answered(site):
    engine, h, see, press = site
    assert press("team", "make_list")[0] == 400  # nothing written up yet
    h.run()
    engine.clock.advance(1)
    assert press("team", "make_list")[0] == 200 and see("team")["making"]
    press("team", "make_list")  # pressed twice: still one list
    assert h.run() == 1 and h.run() == 0
    seen = see("team")
    assert not seen["making"] and seen["up_to_date"] and seen["new_records"] == 0 and not seen["shown"]

    # the owner sees nothing, and can pick nothing, until our team has read it
    problem = next(p["id"] for p in seen["problems"] if p["name"] == "Logging new leads")
    assert see("owner")["problems"] == []
    assert press("owner", "pick", problem_id=problem)[0] == 400
    assert press("team", "show_list", version=seen["version"] - 1)[0] == 400
    assert press("team", "show_list", version=seen["version"])[0] == 200
    listed_ = see("owner")["problems"]
    assert [p["id"] for p in listed_] == [p["id"] for p in seen["problems"]]
    assert sum(p["suggested"] for p in listed_) == 1

    assert press("owner", "pick", problem_id=problem)[0] == 200
    assert press("owner", "pick", problem_id=problem)[0] == 400  # already on its way
    assert next(p for p in see("owner")["problems"] if p["id"] == problem)["taken"]
    for who in ("rohit", "meenakshi"):  # nobody can be asked, so the question comes to us
        b = h.booking._of(who)
        b["state"]["no_questions"] = True
        h.booking._save(b)
    h.run()
    [now] = see("team")["picked"]
    q = next(q for q in now["questions"] if q["status"] == "team")
    assert now["stage"] == "questions" and "questions" not in see("owner")["picked"][0]
    assert press("team", "answer", question_id=q["question_id"], answer="  ")[0] == 400
    assert press("team", "answer", question_id=q["question_id"], answer=SAID)[0] == 200
    assert press("team", "answer", question_id=q["question_id"], answer=SAID)[0] == 400  # answered once
    engine.clock.advance(3600)
    for _ in range(6):  # the rest of the questions, until the design is done
        for q in see("team")["picked"][0].get("questions", []):
            if q["status"] == "team":
                press("team", "answer", question_id=q["question_id"], answer=SAID)
        engine.clock.advance(3600)
        h.run()
    [now] = see("owner")["picked"]
    assert now["stage"] == "approval" and now["waits_for"] == ["farhan"]


def test_a_new_list_is_read_again_before_the_owner_sees_it(site):
    engine, h, see, press = site
    listed(site)
    assert see("owner")["problems"]
    engine.clock.advance(60)
    press("team", "make_list")
    h.run()
    assert see("owner")["problems"] == [] and not see("team")["shown"]


def test_only_the_right_person_can_press(site):
    problem = listed(site)
    _, _, see, press = site
    for what, body in {"make_list": {}, "show_list": {"version": 1}, "answer": {"question_id": "q", "answer": "x"},
                       "try_again": {"job": "list"}}.items():
        for who in ("owner", "manager"):
            assert press(who, what, **body)[0] == 403, (who, what)
    for who in ("team", "manager"):
        assert press(who, "pick", problem_id=problem)[0] == 403
    assert see("manager") is None and see("other") is None and see("other_team") is None
    assert press("other", "pick", problem_id=problem)[0] == 400
    assert press("other_team", "make_list")[0] == 400
    assert press("team", "delete_all")[0] == 400


def test_the_owner_sees_no_names_and_not_who_said_no(site):
    engine, h, see, press = site
    listed(site)
    b = h.booking._of("rohit")
    b["status"] = "declined"
    h.booking._save(b)
    text = str(see("owner"))
    for p in PEOPLE:
        for part in p["name"].split():
            assert part not in text, part
    assert "declined" not in text and "Said no" not in text and set(see("owner")["people"]) == {"agreed", "booked", "finished"}
    rows = {p["name"]: p for p in see("team")["people"]}
    assert len(rows) == len(PEOPLE) and sum(p["status"] == "Said no" for p in rows.values()) == 1


def test_a_stuck_list_is_shown_and_tried_again(site, monkeypatch):
    engine, h, see, press = site
    h.run()
    press("team", "make_list")
    good, h.discovery.model = h.discovery.model, None  # the AI fails
    for _ in range(20):
        h.run()
        engine.clock.advance(3600)
    [stuck] = see("team")["stuck"]
    assert stuck["what"] == "Making the problem list" and "stuck" not in see("owner")
    h.discovery.model = good
    assert h.run() == 0
    assert press("team", "try_again", job=stuck["job"])[0] == 200
    assert h.run() == 1 and see("team")["problems"] and not see("team")["stuck"]


def test_a_list_nobody_starts_on_is_pointed_out(site):
    engine, h, see, press = site
    h.run()
    press("team", "make_list")
    assert not see("team")["ignored"]
    engine.clock.advance(11 * 60)
    assert see("team")["ignored"]  # as on a server without a Claude key
    h.run()
    assert not see("team")["ignored"]


def test_a_client_without_interviews_sees_nothing_new(engine):  # noqa: F811
    users = Users(engine)
    assert screen.data(users.login(users.add("lotus", "asha", "owner")))["company"] is None


def test_money_reads_the_indian_way():
    assert _rupees({"low": 168590, "high": 168590}) == "₹1,70,000"
    assert _rupees({"low": 960, "high": 12345678}) == "₹960 to ₹1,20,00,000"
    assert _rupees({"low": 0, "high": 1820}) == "₹0 to ₹1,800"


def test_our_team_reads_what_is_held_back(site):
    listed(site, show=False)
    _, _, see, press = site
    care = see("team")["care"]
    held = next(t for t in care if t.startswith("Reported to us")).split(": ", 1)[1]
    press("team", "show_list", version=see("team")["version"])
    assert held and held not in str(see("owner")) and "care" not in see("owner")
