"""Admin keys with a name and a last day, in place of one shared token.

    python -m devil_flow admin-key asha --days 90

prints a key once, and the entry for DEVIL_FLOW_ADMIN_KEYS (several are separated by commas):

    asha:2027-03-27:<sha256 of the key>

Only the hash is stored, so reading the settings gives nobody a key. As soon as DEVIL_FLOW_ADMIN_KEYS is set, the shared
DEVIL_FLOW_API_TOKEN no longer opens anything: leaving it on would keep the key that these replace. To take one key away,
remove its entry and restart. An entry that can't be read opens nothing and is reported in the log.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import secrets

from .security import same

VARIABLE = "DEVIL_FLOW_ADMIN_KEYS"
LONGEST = 366  # days


def make(name: str, days: int, today: dt.date | None = None) -> tuple[str, str]:
    """A new key, and the entry that lets it in."""
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", name):
        raise ValueError("the name: small letters, digits, - and _, starting with a letter")
    if not 1 <= days <= LONGEST:
        raise ValueError(f"a key lasts from 1 to {LONGEST} days")
    key = "dfa_" + secrets.token_urlsafe(32)
    last = (today or dt.datetime.now(dt.timezone.utc).date()) + dt.timedelta(days=days)
    return key, f"{name}:{last.isoformat()}:{hashlib.sha256(key.encode()).hexdigest()}"


class AdminKeys:
    def __init__(self, entries: str):
        self.keys: list[tuple[str, dt.date, str]] = []
        for i, entry in enumerate((e.strip() for e in entries.split(",")), 1):
            if not entry:
                continue
            m = re.fullmatch(r"([a-z][a-z0-9_-]{0,39}):(\d{4}-\d\d-\d\d):([0-9a-f]{64})", entry)
            try:
                self.keys.append((m[1], dt.date.fromisoformat(m[2]), m[3]))
            except (TypeError, ValueError):
                print(f"{VARIABLE}: entry {i} can't be read, so it opens nothing", flush=True)

    @classmethod
    def from_env(cls) -> "AdminKeys | None":
        """None when the variable isn't set. Set but unreadable is not None: then nobody gets in, instead of the old token."""
        entries = (os.environ.get(VARIABLE) or "").strip()
        return cls(entries) if entries else None

    def who(self, key: str, today: dt.date | None = None) -> str | None:
        """The name of a key that is good today (UTC, last day included)."""
        today, given, found = today or dt.datetime.now(dt.timezone.utc).date(), hashlib.sha256(key.encode()).hexdigest(), None
        for name, last, wanted in self.keys:
            if same(given, wanted) and today <= last:
                found = name
        return found
