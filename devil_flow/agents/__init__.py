"""Every AI agent is three separate parts, each in its own file:

* the agent     agents/<agent>/AGENT.md     who it is and its one job
* the protocol  agents/<agent>/RULES.md     the rules for doing that job
* the skill     skills/<skill>/SKILL.md     the information the job needs

``instructions("mapper")`` joins them into the text a model is given. An agent's own skills are listed at the top of its
AGENT.md and always come with it. The other skills are about one field of work (content, for example): the Architect
sees their names and reads one only when the job calls for it. A skill with ``for: <agent>`` at the top belongs to that
agent alone; one it does not always carry is a guide its code picks by the kind of job (``guides``). See agents/README.md.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
SKILLS = HERE.parent / "skills"


def _read(path: Path) -> tuple[dict[str, str], str]:
    """The ``key: value`` lines between the two --- lines at the top, and the text below them."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}, text.strip()
    top, _, body = text[4:].partition("\n---\n")
    return dict((k.strip(), v.strip()) for k, _, v in (line.partition(":") for line in top.splitlines())), body.strip()


@lru_cache(maxsize=None)
def names() -> tuple[str, ...]:
    return tuple(sorted(p.parent.name for p in HERE.glob("*/AGENT.md")))


@lru_cache(maxsize=None)
def skill(name: str) -> dict:
    """{name, description, text, for}. ``for`` names the one agent the skill belongs to, if any."""
    path = SKILLS / name / "SKILL.md"
    if name not in {p.parent.name for p in SKILLS.glob("*/SKILL.md")}:
        raise KeyError(f"there is no skill called '{name}'")
    top, body = _read(path)
    return {"name": name, "description": top["description"], "text": body, "for": top.get("for", "")}


@lru_cache(maxsize=None)
def own_skills(agent: str) -> tuple[str, ...]:
    top, _ = _read(HERE / agent / "AGENT.md")
    return tuple(s.strip() for s in top.get("skills", "").split(",") if s.strip())


@lru_cache(maxsize=None)
def instructions(agent: str, guide: str | None = None) -> str:
    """The agent, then its protocol, then the skills it always has, then the one guide this job needs."""
    _, who = _read(HERE / agent / "AGENT.md")
    _, rules = _read(HERE / agent / "RULES.md")
    if guide is not None and guide not in guides(agent):
        raise KeyError(f"'{guide}' is not a skill for the agent '{agent}'")
    common = _read(HERE / "MEANING.md")[1]
    parts = [f"<agent>\n{who}\n</agent>", f"<rules>\n{common}\n\n{rules}\n</rules>"]
    parts += [f'<skill name="{s}">\n{skill(s)["text"]}\n</skill>' for s in (*own_skills(agent), *([guide] if guide else []))]
    return "\n\n".join(parts)


def _loose() -> list[dict]:
    """Every skill that no agent always carries."""
    carried = {s for a in names() for s in own_skills(a)}
    return [skill(p.parent.name) for p in sorted(SKILLS.glob("*/SKILL.md")) if p.parent.name not in carried]


@lru_cache(maxsize=None)
def field_skills() -> dict[str, dict]:
    """Skills about one field of work, which the Architect may read."""
    return {s["name"]: s for s in _loose() if not s["for"]}


@lru_cache(maxsize=None)
def guides(agent: str) -> dict[str, dict]:
    """Skills that belong to one agent but are only given to it for the kind of job they are about."""
    return {s["name"]: s for s in _loose() if s["for"] == agent}
