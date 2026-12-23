"""The Reader's AI instructions in three parts, the same layout as devil_flow/agents in the main package:

* the agent     agents/reader/AGENT.md            who it is and its one job
* the protocol  agents/reader/RULES.md            the rules for doing that job
* the skill     skills/indian-gst-bills/SKILL.md  what it needs to know about the bills

The Reader is deployed on its own, without devil_flow, so it has its own small loader.
"""
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
SKILLS = HERE.parent / "skills"


def _read(path):
    """The ``key: value`` lines between the two --- lines at the top, and the text below them."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}, text.strip()
    top, _, body = text[4:].partition("\n---\n")
    return dict((k.strip(), v.strip()) for k, _, v in (line.partition(":") for line in top.splitlines())), body.strip()


@lru_cache(maxsize=None)
def instructions(agent="reader"):
    """The agent, then its protocol, then the skills listed at the top of its AGENT.md."""
    top, who = _read(HERE / agent / "AGENT.md")
    _, rules = _read(HERE / agent / "RULES.md")
    parts = [f"<agent>\n{who}\n</agent>", f"<rules>\n{rules}\n</rules>"]
    for s in filter(None, (s.strip() for s in top.get("skills", "").split(","))):
        parts.append(f'<skill name="{s}">\n{_read(SKILLS / s / "SKILL.md")[1]}\n</skill>')
    return "\n\n".join(parts)
