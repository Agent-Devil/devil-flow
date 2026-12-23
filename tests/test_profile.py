"""The company profile, drafted from the interviews and completed by our team."""
import json

import pytest

from devil_flow import cli
from devil_flow.architect.brain import PracticeBrain
from devil_flow.architect.company import Company, CompanyInvalid
from devil_flow.discovery.handover import Handover
from devil_flow.discovery.profile import OURS
from devil_flow.discovery.standin import StandIn

from test_handover import OWNER, PEOPLE, TEAM, engine, interviewed, pick, profile, replies, world  # noqa: F401 - fixtures


@pytest.fixture
def h(engine):  # noqa: F811
    interviewed(engine)
    h = Handover(engine, "kaveri", StandIn(), PracticeBrain(replies()))
    h.set_up()  # no profile yet
    h.run()
    engine.clock.advance(1)
    h.discovery.build_map()
    h.discovery.diagnose()
    return h


def test_the_interviews_fill_in_what_they_can(h):
    p, to_do = h.draft_profile()
    assert p["name"] == "Kaveri Home" and "48 people in Bengaluru" in p["about"]
    assert set(p["people"]) == {x["id"] for x in PEOPLE} and all(x["role"] for x in p["people"].values())
    assert p["tech"]["tools"] and "sources" not in str(p["tech"])
    logging = p["documents"][OURS + "logging_new_leads"]
    assert "Sales" in logging["description"] and "1. " in logging["text"]
    # nobody is made an approver by guessing, so the draft cannot be used as it is
    assert p["go_live_approvers"] == [] and any(t.startswith("go_live_approvers") for t in to_do)
    with pytest.raises(CompanyInvalid, match="go_live_approvers"):
        h.set_up(p)
    assert Company({**p, "go_live_approvers": ["farhan"]}, h.engine.registry).documents


def test_the_draft_holds_no_names_complaints_or_reports(h):
    p, _ = h.draft_profile()
    text = str({k: v for k, v in p.items() if k != "people"})  # people are listed by id, as in every profile
    for person in PEOPLE:
        for part in person["name"].split():
            assert part not in text, part
    m = h.discovery.see_map(TEAM)
    pains = [x for o in m["operations"] for x in o["pain_points"]]
    assert pains and m["flags"]
    for said in pains + [f["text"] for f in m["flags"]]:
        assert said not in text


def test_a_name_in_a_tool_is_taken_out_everywhere(h):
    m = h.discovery._get("map")
    for t in m["tech"]["tools"]:
        if t["name"] == "CRM":
            t["name"] = "Rohit's sheet"
        else:
            t["connects_to"] = ["Rohit's sheet"]
    h.discovery._put("map", m)
    p, to_do = h.draft_profile()
    names = {t["name"] for t in p["tech"]["tools"]}
    assert "Rohit" not in str(p["tech"]) + str(to_do) and "a colleague's sheet" in names
    assert all(set(t["connects_to"]) <= names for t in p["tech"]["tools"])  # links between tools still match
    h.set_up({**p, "go_live_approvers": ["farhan"]})
    assert h.draft_profile()[0]["tech"] == p["tech"]  # not added twice


def test_a_disagreement_is_marked_until_someone_settles_it(h):
    c = next(c for c in h.discovery.see_map(TEAM)["contradictions"] if c["kind"] == "rule")
    text = "\n".join(d["text"] for d in h.draft_profile()[0]["documents"].values())
    assert f"Not settled, staff said different things: {c['question']}" in text
    h.discovery.settle(c["id"], TEAM, choice=0)
    h.discovery.build_map()
    assert f"Settled: {c['question']} {c['values'][0]['value']}" in "\n".join(
        d["text"] for d in h.draft_profile()[0]["documents"].values())


def test_drafting_again_keeps_what_our_team_typed(h):
    p, _ = h.draft_profile()
    p["go_live_approvers"] = ["farhan"]
    p["people"]["farhan"].update(address="+910000000027", channel="console")
    p["about"] = "Typed by us"
    p["tech"]["tools"][0]["costs"] = [{"amount": 1, "per": "month"}]
    p["documents"]["returns"] = {"description": "Returns policy", "text": "Seven days."}
    p["documents"][OURS + "old_work"] = {"description": "x", "text": "x"}
    h.set_up(p)
    again, to_do = h.draft_profile()
    assert OURS + "old_work" not in again["documents"]
    p["documents"].pop(OURS + "old_work")
    assert again == p and not any(t.startswith("go_live_approvers") for t in to_do)
    h.set_up()  # turned on again: the profile is still there
    assert h.company().about == "Typed by us"


def test_the_architect_waits_for_the_profile(h, world):  # noqa: F811
    pick(h.discovery)
    assert h.run() == 0
    assert h.progress(TEAM)["profile"] is False and "profile" not in h.progress(OWNER)
    assert h.progress(OWNER)["picked"][0]["stage"] == "drafting" and not h.progress(TEAM)["stuck"]
    h.set_up(profile(world))
    assert h.run() == 1 and h.progress(TEAM)["profile"]


def test_from_the_command_line(h, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "_engine", lambda args: h.engine)
    file = tmp_path / "kaveri.json"
    cli.main(["client", "draft-profile", "kaveri", "--file", str(file)])
    assert "go_live_approvers" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="already there"):
        cli.main(["client", "draft-profile", "kaveri", "--file", str(file)])
    with pytest.raises(SystemExit, match="go_live_approvers is empty"):
        cli.main(["client", "set-profile", "kaveri", "--file", str(file)])
    doc = json.loads(file.read_text())
    doc["go_live_approvers"] = ["farhan"]
    file.write_text(json.dumps(doc))
    cli.main(["client", "set-profile", "kaveri", "--file", str(file)])
    cli.main(["client", "on", "kaveri"])
    assert h.company().go_live_approvers == ["farhan"]
    with pytest.raises(SystemExit, match="no company yet"):
        cli.main(["client", "on", "nobody"])
