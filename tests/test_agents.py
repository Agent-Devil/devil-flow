"""Every agent is three files: who it is, its rules, and the skills it always has."""
import pytest

from devil_flow import agents


def test_every_agent_has_its_three_parts():
    assert agents.names() == ("architect", "classifier", "design-critic", "designer", "diagnoser", "interviewer", "listener", "mapper", "recorder")
    for a in agents.names():
        text = agents.instructions(a)
        assert agents.own_skills(a), a
        assert text.index("<agent>") < text.index("<rules>") < text.index("<skill ")
        assert "---" not in text  # the lines at the top of a file are for code, not for the model


def test_every_skill_says_when_to_use_it():
    for p in agents.SKILLS.glob("*/SKILL.md"):
        s = agents.skill(p.parent.name)
        assert s["description"] and s["text"]


def test_skills_about_one_field_are_kept_apart_from_the_agents():
    assert set(agents.field_skills()) == {"content-production", "connecting-apps"}
    for a in agents.names():  # a skill with "for:" goes to that agent only, and the agent has to exist
        assert not set(agents.guides(a)) & set(agents.field_skills())
    assert {agents.skill(p.parent.name)["for"] for p in agents.SKILLS.glob("*/SKILL.md")} <= {"", *agents.names()}


@pytest.mark.parametrize("name", ["nope", "../agents/architect", ""])
def test_a_skill_that_does_not_exist_is_refused(name):
    with pytest.raises(KeyError):
        agents.skill(name)


def test_the_reader_has_its_own_copy_of_the_three_parts(monkeypatch, tmp_path):
    """It is deployed without devil_flow, so it cannot use this package's loader."""
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "reader"))
    from devil_reader.llm import build_request
    bill = tmp_path / "b.pdf"
    bill.write_bytes(b"%PDF-1.4")
    text = build_request(str(bill), {"name": "Kaveri", "gstin": "29ABCDE1234F1Z5"})["system"]
    assert text.index("<agent>") < text.index("<rules>") < text.index('<skill name="indian-gst-bills">')
    assert "Copy, never fix" in text and "---" not in text
