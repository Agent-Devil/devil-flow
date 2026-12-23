"""Reading a finished design on the screen and letting it go live: only the right person, only what they saw."""
import pytest

from devil_flow.access import Users
from devil_flow.api import Api
from devil_flow.architect.brain import PracticeBrain
from devil_flow.architect.core import Architect
from devil_flow.architect.desk import ArchitectDesk
from devil_flow.architect.evals import load_job
from devil_flow.design_screen import _plain, _would
from devil_flow.discovery.handover import Handover

from test_api import call, serve
from test_handover import EXAMPLES, engine, profile, world  # noqa: F401 - fixtures

JOB = load_job(EXAMPLES / "jobs" / "sales_lead.json")


@pytest.fixture
def site(engine, world):  # noqa: F811
    h = Handover(engine, "kaveri")
    h.set_up(profile(world))
    users = Users(engine)
    keys = {"farhan": users.add("kaveri", "farhan", "manager"), "nandini": users.add("kaveri", "nandini", "owner"),
            "meera": users.add("kaveri", "meera", "manager"), "dev": users.add("kaveri", "dev", "engineer"),
            "far_viewer": users.add("zenith", "farhan", "manager")}
    srv, base = serve(Api(engine, token="t0ken").handler())

    def see(who):
        return call(base, "GET", "/app/data", headers={"Authorization": f"Bearer {keys[who]}"})[1]["designs"]

    def press(who, what, d, **more):
        body = {"proposal_id": d["proposal_id"], "seen": d["seen"], **more}
        return call(base, "POST", f"/app/design/{what}", body, headers={"Authorization": f"Bearer {keys[who]}"})

    def draft(by="nandini"):
        desk = ArchitectDesk(engine, Architect(PracticeBrain(JOB["replies"][-1:])))
        p = desk.ask("kaveri", JOB["job"], h.company(), by, answers=JOB.get("answers"))
        assert p["status"] == "ready_for_approval", p["design"]["problems"]
        return p
    yield engine, h, see, press, draft
    srv.shutdown()


def test_the_named_person_reads_it_and_it_goes_live(site):
    engine, h, see, press, draft = site
    assert see("farhan") == []
    p = draft()
    assert see("nandini") == see("meera") == see("dev") == see("far_viewer") == []
    [d] = see("farhan")
    assert len(d["steps"]) == len(p["design"]["flow"]["steps"]) and "CRM: Add a lead" in d["steps"]
    assert not any("{{" in s or "**" in s for s in d["steps"] + d["practice"]) and not d["connect_first"]
    for who in ("nandini", "meera", "far_viewer"):
        assert press(who, "approve", d)[0] == 400, who
    assert press("dev", "approve", d)[0] == 403
    assert press("farhan", "approve", {**d, "seen": "0" * 16})[0] == 400  # not what they saw
    assert h.desk.get("kaveri", p["proposal_id"])["status"] == "ready_for_approval"

    code, res = press("farhan", "approve", d)
    assert code == 200 and see("farhan") == []
    cid, _ = engine.for_tenant("kaveri").start_case(res["flow"], p["design"]["trigger_example"], config=h.company().runtime_config())
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "waiting"  # for the salesperson's call
    assert press("farhan", "decline", d, note="too late")[0] == 400  # it is live already


def test_nobody_approves_their_own(site):
    _, _, see, press, draft = site
    draft(by="farhan")
    [d] = see("farhan")
    assert d["own"] and press("farhan", "approve", d)[0] == 400


def test_turning_it_down_needs_a_reason(site):
    _, h, see, press, draft = site
    p = draft()
    [d] = see("farhan")
    assert press("farhan", "decline", d)[0] == 400 and press("meera", "decline", d, note="no")[0] == 400
    assert press("farhan", "decline", d, note="Ravi is on leave")[0] == 200
    now = h.desk.get("kaveri", p["proposal_id"])
    assert now["status"] == "declined" and "Ravi is on leave" in now["events"][-1]["what"] and see("farhan") == []


def test_what_is_not_connected_is_named(site):
    engine, h, see, press, draft = site
    draft()
    engine.store.run("DELETE FROM secrets WHERE tenant = ? AND name = ?", ("kaveri", "crm_token"))
    [d] = see("farhan")
    assert "crm_token" in d["connect_first"][0] and press("farhan", "approve", d)[0] == 400


def test_a_client_without_a_company_profile_yet(site):
    _, h, see, press, draft = site
    d = {"proposal_id": draft()["proposal_id"], "seen": "x"}
    h.discovery._put("handover", {})
    assert see("farhan") == [] and press("farhan", "approve", d)[0] == 400


def test_plain_words():
    assert _plain('**ravi does by hand:** Call {{ lead.full_name }}') == "ravi does by hand: Call [full name]"
    assert _would({"system": "CRM", "does": "Add a lead", "with": {"email": "a@b.c", "source": "web"}}) == \
        "CRM: Add a lead. email: a@b.c, source: web"
