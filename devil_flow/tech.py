"""What a company runs on: its tools, where the data sits, what is connected, and what each tool costs.

Asked once at the start, so that nobody finds out halfway through a build that the client is on AWS. The Interviewer asks
each person about their own tools right after the main talk (ASK_STAFF). The Mapper merges the answers. Before designing
anything, the Architect asks whoever wants the work about whatever is still open (open_questions).

The profile, used in the company map, in the brief for the Architect and as ``tech`` in a company file::

    {"tools": [{"name": "AWS", "kind": "cloud", "used_for": ["database"], "holds": ["orders", "stock"],
                "connects_to": [], "connects_by": [], "costs": [{"amount": 18000, "per": "month"}], "cost_notes": []}],
     "settled": ["connections"]}

``settled`` lists topics with nothing more to ask, even though the tools don't show it: "none are connected", or
"nobody knows the cost". In a brief, ``used_here`` says whether the picked work uses the tool; only those costs are asked.
"""
from __future__ import annotations

import re

TOPICS = ("tools", "data", "connections", "costs")
KINDS = ["app", "sheet", "database", "cloud", "files", "connector", "other"]
_KEEPS_DATA = {"sheet", "database", "cloud", "files"}

# asked word for word by the Interviewer, one per message
ASK_STAFF = {
    "tools": "Which other apps, sheets or software do you use for work, even now and then?",
    "data": "Where is the information behind your work kept, for example a database, AWS or another cloud, Google Drive, "
            "a sheet, or a computer in the office?",
    "connections": "Do any of these tools pass information to each other by themselves, for example through an API, an MCP "
                   "connector, Zapier or an automatic export?",
    "costs": "What does the company pay for these tools, by the month or the year? If you don't know, tell me who would.",
}

# asked by the Architect when nobody has answered yet
ASK_COMPANY = {
    "tools": "Which apps, sheets and software does this work touch today?",
    "data": "Where is the information kept, for example a database, AWS or another cloud, Google Drive, a sheet, or a computer "
            "in the office?",
    "connections": "Which of your tools are already connected to each other or to an AI, for example through an API, an MCP "
                   "connector, Zapier or an automatic export?",
    "costs": "What do you pay for each of these tools, by the month or the year?",
}


def intro(named: list[str]) -> str:
    """Opens the follow-up. ``named`` comes from a model, so only short plain names are used."""
    names = [n.strip() for n in named if re.fullmatch(r"[^\n<>{}?]{1,40}", n.strip())][:8]
    heard = f" So far I have {_and(names)}." if names else ""
    return f"One last part, about 2 minutes, on the tools you use.{heard} {ASK_STAFF['tools']}"


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _key(name: str) -> str:
    return re.sub(r"\W+", "", name.lower())


def for_work(profile: dict, tools_used: list[str]) -> dict:
    """The profile for one piece of work: every tool stays, marked with whether this work uses it. No interview ids."""
    used = {_key(n) for n in tools_used}
    return {**profile, "tools": [{**{k: v for k, v in t.items() if k != "sources"}, "used_here": _key(t["name"]) in used}
                                 for t in profile.get("tools", [])]}


def merge(told: list[tuple[str, list[dict]]], asked: set[str]) -> dict:
    """[(interview, its tools)] -> one profile. Different answers are all kept."""
    tools: dict[str, dict] = {}
    for source, listed in told:
        for t in listed:
            key = _key(t["name"])
            if not key:
                continue
            row = tools.setdefault(key, {"name": t["name"], "kind": t["kind"], "used_for": [], "holds": [], "connects_to": [],
                                         "connects_by": [], "costs": [], "cost_notes": [], "sources": []})
            if row["kind"] == "other":
                row["kind"] = t["kind"]
            cost = {"amount": t["cost"]["amount"], "per": t["cost"]["per"]}
            for field, values in (("used_for", [t["used_for"]]), ("holds", t["holds"]), ("connects_to", t["connects_to"]),
                                  ("connects_by", [t["connects_by"]]), ("cost_notes", [t["cost_note"]]), ("sources", [source]),
                                  ("costs", [cost] if cost["amount"] is not None and cost["per"] else [])):
                row[field] += [v for v in values if v and v not in row[field]]
    # "nothing is connected" is a full answer; "I don't know what it costs" is not, someone else may know
    return {"tools": sorted(tools.values(), key=lambda t: t["name"].lower()),
            "settled": ["connections"] if "connections" in asked else []}


def open_questions(profile: dict | None) -> list[dict]:
    """What nobody has said yet, as [{about, question}]. about is "costs" for what the company pays, which is a question for
    the owner or a lead, and "tools" for the rest. Everything when the company was never asked."""
    tools = (profile or {}).get("tools") or []
    settled = set((profile or {}).get("settled") or [])
    known = {
        "tools": bool(tools),
        "data": any(t.get("holds") or t.get("kind") in _KEEPS_DATA for t in tools),
        "connections": any(t.get("connects_to") for t in tools),
        "costs": bool(tools) and not _uncosted(tools),
    }
    out = []
    for topic in TOPICS:
        if topic in settled or known[topic]:
            continue
        question = ASK_COMPANY[topic]
        if topic == "costs" and tools:
            question = f"What do you pay for {_and(_uncosted(tools))}, by the month or the year?"
        out.append({"about": "costs" if topic == "costs" else "tools", "question": question})
    return out


def _uncosted(tools: list[dict]) -> list[str]:
    return [t["name"] for t in tools if t.get("used_here", True) and not t.get("costs") and not t.get("cost_notes")]


def problems(profile) -> list[str]:
    """What is wrong with a profile typed by hand in a company file."""
    if not isinstance(profile, dict) or not isinstance(profile.get("tools", []), list):
        return ["tech must be an object with a list of tools"]
    out = [f"tech.settled: '{s}' is not one of {', '.join(TOPICS)}" for s in profile.get("settled") or [] if s not in TOPICS]
    for i, t in enumerate(profile.get("tools") or []):
        if not isinstance(t, dict) or not str(t.get("name") or "").strip():
            out.append(f"tech.tools[{i}] has no name")
        elif t.get("kind", "other") not in KINDS:
            out.append(f"tech.tools[{i}] ({t['name']}): kind must be one of {', '.join(KINDS)}")
        elif not all(isinstance(c, dict) and isinstance(c.get("amount"), (int, float)) and c.get("per") for c in t.get("costs") or []):
            out.append(f"tech.tools[{i}] ({t['name']}): each cost needs an amount and a period")
    return out
