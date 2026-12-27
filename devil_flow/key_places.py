"""Where a client's stored keys may go. A flow names the address, and we write the flows, so the client's owner has the last word.

The first time a flow wants to send a key somewhere, nothing is sent: the step stops, and the owner finds the question on the
Organisation page. After a yes the step is tried again as any stopped step is. The yes is for one key and one server
(https://api.example.com), not for one page of it. The home address of Claude and of WhatsApp needs no yes for their own key.

A client without any person on it has nobody to ask: a trial on a laptop. There every address is allowed.
"""
from __future__ import annotations

from urllib.parse import urlsplit

from .errors import PermanentError
from .outgoing import STAND_INS

HOME = {"anthropic_api_key": "https://api.anthropic.com", "whatsapp_token": "https://graph.facebook.com"}


def place_of(url: str) -> str:
    p = urlsplit(url)
    port = {("https", 443): None, ("http", 80): None}.get((p.scheme, p.port), p.port)
    host = f"[{p.hostname}]" if ":" in (p.hostname or "") else p.hostname
    return f"{p.scheme}://{host}" + (f":{port}" if port else "")


class KeyPlaces:
    def __init__(self, engine, tenant: str):
        self.engine, self.store, self.tenant = engine, engine.store, tenant

    def check(self, name: str, value: str, url: str, case_id: str | None = None) -> None:
        """Raises PermanentError, and writes the question down, unless the key may go there."""
        try:
            place, p = place_of(url), urlsplit(url)
        except ValueError:
            raise PermanentError("the web address can't be used", not_applied=True) from None
        if HOME.get(name) == place or value.startswith("practice-") or (p.hostname, p.port) in STAND_INS:  # nothing real (practice.py)
            return
        row = self.store.one("SELECT state FROM key_places WHERE tenant = ? AND name = ? AND place = ?", (self.tenant, name, place))
        if row is None:
            if not self.store.one("SELECT 1 AS x FROM users WHERE tenant = ? LIMIT 1", (self.tenant,)):
                return
            self.store.run("INSERT INTO key_places (tenant, name, place, state, asked_at, case_id) VALUES (?, ?, ?, 'asked', ?, ?) ON CONFLICT DO NOTHING",
                           (self.tenant, name, place, self.engine.clock.now(), case_id))
        if row is None or row["state"] == "asked":
            raise PermanentError(f"the owner has to say first that the key '{name}' may go to {place}. They are asked in the app, under Organisation", not_applied=True)
        if row["state"] != "yes":
            raise PermanentError(f"the owner said that the key '{name}' may not go to {place}", not_applied=True)

    def list(self) -> list[dict]:
        return self.store.all("SELECT name, place, state, asked_at, answered_by, answered_at FROM key_places WHERE tenant = ? ORDER BY asked_at DESC, name, place",
                              (self.tenant,))

    def answer(self, name, place, allow, by: str) -> None:
        """The owner's yes or no, which can be changed later. Only for what a flow asked. Needs the engine for all clients."""
        if not isinstance(allow, bool):
            raise ValueError("allow must be true or false")
        from .signin import SignIn
        with self.store.tx():
            if not self.store.run("UPDATE key_places SET state = ?, answered_by = ?, answered_at = ? WHERE tenant = ? AND name = ? AND place = ?",
                                      ("yes" if allow else "no", by, self.engine.clock.now(), self.tenant, str(name), str(place))):
                raise ValueError("no flow has asked for that")
            SignIn(self.engine).log(self.tenant, by, "key_allowed" if allow else "key_refused", by, f"{name} to {place}")
