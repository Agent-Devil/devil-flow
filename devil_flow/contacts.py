"""How to reach someone, read from a client's settings.

Settings are written by hand, and a slip in them must not undo a decision or stop the clock for other clients. So
"ravi": "+91900..." means the same as "ravi": {"address": "+91900..."}, and whatever makes no sense counts as missing.
"""
from __future__ import annotations

import re

# A yes is given by a person. Nobody can have one of these names, so the record never says "approved by system".
NOT_PEOPLE = {"admin", "ai", "api", "assistant", "auto", "automatic", "automation", "bot", "chatbot", "chatgpt", "claude", "devilai", "devilflow", "dryrun", "engine",
              "gemini", "gpt", "openai", "robot", "root", "server", "system", "workflow"}


def not_a_person(user_id) -> bool:
    return isinstance(user_id, str) and re.sub(r"[^a-z0-9]", "", user_id.lower()) in NOT_PEOPLE


def _part(config, name: str) -> dict:
    part = config.get(name) if isinstance(config, dict) else None
    return part if isinstance(part, dict) else {}


def _text(value) -> str | None:
    return str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) and value != "" else None


def contact(config: dict | None, who: str) -> dict | None:
    """This person's entry in config.people, with only a usable address and channel, or None when there is none."""
    entry = _part(config, "people").get(who) if isinstance(who, str) else None
    if _text(entry):
        entry = {"address": entry}
    if not isinstance(entry, dict):
        return None
    return {**{k: v for k, v in entry.items() if k not in ("address", "channel")},
            **{k: _text(entry.get(k)) for k in ("address", "channel") if _text(entry.get(k))}}


def ops(config: dict | None) -> tuple[str, str] | None:
    """Channel and address for alerts, or None when nobody is named."""
    to = _text(_part(config, "contacts").get("ops"))
    return (_text(_part(config, "channels").get("ops")) or "console", to) if to else None
