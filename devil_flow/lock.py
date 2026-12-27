"""A yes for money needs the phone's lock: fingerprint, face or PIN, asked again at that moment.

An open app proves that somebody holds the phone. With this, the phone also checks its lock and signs our question
with a key that never leaves it (a passkey, the browser's WebAuthn). We check that signature here.

* Each question is for one thing, such as one approval, works once and lasts five minutes. So an answer can't be used
  for another request.
* The phone must say that it checked the person. A phone without a lock doesn't pass.
* It proves the phone's lock, not the person. Whoever knows the PIN passes. For large amounts ask for two people.
* A new lock counts after a day, and the person hears about it at once on every way we have. Otherwise whoever can sign
  in as someone else, as the owner can, could make a lock for them and say yes in their name before they know. With an
  older lock of theirs as proof it counts at once. Signing out all devices, for a lost phone, removes the locks too.

When a yes needs it: when the approval step says ``"lock": true`` (a new payee, changed bank details), and for every
amount from the one the owner has set for the company (``money_lock``). Until the owner has set one, that is every amount;
DEVIL_FLOW_MONEY_LOCK changes this start for the whole server: an amount, or "off". A no never needs it. Only a signed-in person
in the app can give such a yes, so not a button in WhatsApp, not a link, and not our own access to the server.

The owner's amount is compared with the ``amount`` of the approval step. A flow that has money in its form but gives that
step no amount is not covered by it; whoever publishes the flow or opens the form is told so (advice() in flow.py).

The keys belong to the address of the site (DEVIL_FLOW_ORIGIN). Moving to another address means new locks for everyone.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import urllib.parse

from .errors import AccessDenied

DAY = 86400
ASK_LASTS = 300
MANY = 5
PRESENT, VERIFIED, HAS_KEY = 1, 4, 64  # marks in the phone's answer
ES256, RS256 = -7, -257


def needs_lock(store, tenant: str, request: dict) -> bool:
    """Does a yes to this approval request need the phone's lock?"""
    if request.get("lock"):
        return True
    amount = abs((request.get("facts") or {}).get("amount") or 0)
    start = money_lock(store, tenant)
    return start is not None and amount != 0 and not amount < start


def money_lock(store, tenant: str) -> float | None:
    row = store.one("SELECT from_amount FROM money_lock WHERE tenant = ?", (tenant,))
    return row["from_amount"] if row else _before_the_owner_chose()


def _before_the_owner_chose() -> float | None:
    said = (os.environ.get("DEVIL_FLOW_MONEY_LOCK") or "0").strip().lower()
    if said == "off":
        return None
    try:
        amount = float(said)
    except ValueError:
        return 0.0
    return amount if 0 <= amount < 1e12 else 0.0  # what can't be read must not switch it off


def _place() -> tuple[str | None, str]:
    """Our own address, and the name the keys belong to. Without a setting only a laptop's own localhost works."""
    origin = (os.environ.get("DEVIL_FLOW_ORIGIN") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")
    return (origin, urllib.parse.urlparse(origin).hostname or "") if origin else (None, "localhost")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _bytes(value, what: str) -> bytes:
    if not isinstance(value, str) or len(value) > 8000 or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError(f"{what} is missing or not readable")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _public_key(der: bytes):
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    try:
        key = load_der_public_key(der)
    except (ValueError, UnsupportedAlgorithm):
        raise ValueError("this phone's key is not readable") from None
    if not (isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1) or isinstance(key, rsa.RSAPublicKey) and key.key_size >= 2048):
        raise ValueError("this kind of key is not supported")
    return key


def _signed(der: bytes, signature: bytes, data: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding
    key = _public_key(der)
    try:
        if isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(signature, data, ec.ECDSA(hashes.SHA256()))
        else:
            key.verify(signature, data, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        return False
    return True


class Locks:
    """`engine` is the one for all clients, because the client's own database role can't change these tables. `waits` is
    how long a new lock doesn't count. Only the made-up company (demo_login.py) gives another time than a day."""

    def __init__(self, engine, signin, waits: int = DAY):
        self.engine, self.store, self.signin, self.waits = engine, engine.store, signin, waits

    def _now(self) -> float:
        return self.engine.clock.now()

    def list(self, tenant: str, user_id: str) -> list[dict]:
        rows = self.store.all("SELECT lock_id AS id, name, created_at, counts_from FROM locks WHERE tenant = ? AND user_id = ? ORDER BY created_at, lock_id",
                              (tenant, user_id))
        return [{**r, "counts": r["counts_from"] <= self._now()} for r in rows]

    def _counting(self, tenant: str, user_id: str) -> list[str]:
        return [r["key_id"] for r in self.store.all("SELECT key_id FROM locks WHERE tenant = ? AND user_id = ? AND counts_from <= ? ORDER BY created_at",
                                                    (tenant, user_id, self._now()))]

    # ------------------------------------------------------------------ the question and its answer

    def ask(self, tenant: str, user_id: str, purpose: str) -> str:
        """A question for this person's phone, for this one purpose."""
        challenge = _b64(secrets.token_bytes(32))
        with self.store.tx():
            self.store.run("DELETE FROM lock_asks WHERE expires_at < ? OR (tenant = ? AND user_id = ? AND purpose = ?)", (self._now(), tenant, user_id, purpose))
            self.store.run("INSERT INTO lock_asks (challenge, tenant, user_id, purpose, expires_at) VALUES (?, ?, ?, ?, ?)",
                           (challenge, tenant, user_id, purpose, self._now() + ASK_LASTS))
        return challenge

    def _answered(self, tenant: str, user_id: str, purpose: str, kind: str, client: bytes, auth: bytes) -> None:
        """Is this an answer to our question, given on our own page, by a phone that checked its lock? Uses the question up."""
        try:
            said = json.loads(client)
        except ValueError:
            said = None
        if not isinstance(said, dict) or said.get("type") != kind or said.get("crossOrigin") is True:
            raise AccessDenied("this is not an answer from the phone's lock")
        origin, name = _place()
        if said.get("origin") != origin and (origin or not re.fullmatch(r"http://localhost(:\d+)?", str(said.get("origin")))):
            raise AccessDenied("this answer was given on another site")
        if len(auth) < 37 or auth[:32] != hashlib.sha256(name.encode()).digest():
            raise AccessDenied("this answer was given for another site")
        if not auth[32] & PRESENT or not auth[32] & VERIFIED:
            raise AccessDenied("the phone did not check its lock. Set a PIN, fingerprint or face on it first")
        if not self.store.run("DELETE FROM lock_asks WHERE challenge = ? AND tenant = ? AND user_id = ? AND purpose = ? AND expires_at >= ?",
                              (str(said.get("challenge")), tenant, user_id, purpose, self._now())):
            raise AccessDenied("this took too long, or was for something else. Please try again")

    def to_prove(self, tenant: str, user_id: str, purpose: str) -> dict:
        """What the page hands to navigator.credentials.get."""
        keys = self._counting(tenant, user_id)
        if not keys:
            waiting = self.list(tenant, user_id)
            raise AccessDenied(f"your phone's lock counts {'a day' if self.waits >= DAY else 'a minute'} after you set it up" if waiting else "set up your phone's lock first")
        return {"challenge": self.ask(tenant, user_id, purpose), "rpId": _place()[1], "timeout": ASK_LASTS * 1000, "userVerification": "required",
                "allowCredentials": [{"type": "public-key", "id": k} for k in keys]}

    def prove(self, tenant: str, user_id: str, purpose: str, answer) -> str:
        """Check the phone's answer. Returns the name of the lock, for the record."""
        if not isinstance(answer, dict):
            raise AccessDenied("this needs your phone's lock")
        client, auth, signature = (_bytes(answer.get(k), k) for k in ("client", "auth", "signature"))
        with self.store.tx():
            lock = self.store.one("SELECT * FROM locks WHERE key_id = ? AND tenant = ? AND user_id = ? AND counts_from <= ?",
                                  (str(answer.get("id")), tenant, user_id, self._now()))
            if lock is None:
                raise AccessDenied("this lock isn't one of yours, or doesn't count yet")
            self._answered(tenant, user_id, purpose, "webauthn.get", client, auth)
            if not _signed(_bytes(lock["public_key"], "key"), signature, auth + hashlib.sha256(client).digest()):
                raise AccessDenied("the phone's signature is not right")
            used = int.from_bytes(auth[33:37], "big")
            if (used or lock["used"]) and used <= lock["used"]:  # most phones always say 0; one that counts must count up
                raise AccessDenied("this lock looks like a copy. Remove it and set it up again")
            self.store.run("UPDATE locks SET used = ? WHERE key_id = ?", (used, lock["key_id"]))
        return lock["name"]

    # ------------------------------------------------------------------ setting one up

    def to_add(self, tenant: str, user_id: str) -> dict:
        """What the page hands to navigator.credentials.create."""
        name = _place()[1]
        return {"challenge": self.ask(tenant, user_id, "add"), "rp": {"id": name, "name": "Devil.ai"}, "timeout": ASK_LASTS * 1000,
                "user": {"id": _b64(hashlib.sha256(f"{tenant}:{user_id}".encode()).digest()), "name": user_id, "displayName": self.signin.name(tenant, user_id) or user_id},
                "pubKeyCredParams": [{"type": "public-key", "alg": a} for a in (ES256, RS256)], "attestation": "none",
                "authenticatorSelection": {"authenticatorAttachment": "platform", "residentKey": "preferred", "userVerification": "required"},
                "excludeCredentials": [{"type": "public-key", "id": r["key_id"]} for r in
                                       self.store.all("SELECT key_id FROM locks WHERE tenant = ? AND user_id = ?", (tenant, user_id))]}

    def add(self, tenant: str, user_id: str, made: dict, name: str, proof=None) -> dict:
        """`made` is what the phone made: {id, key, client, auth}. `proof` is an answer by an older lock, to the purpose 'older'."""
        client, auth, key = (_bytes(made.get(k), k) for k in ("client", "auth", "key"))
        _public_key(key)
        with self.store.tx():
            sure = proof is not None and bool(self.prove(tenant, user_id, "older", proof))
            self._answered(tenant, user_id, "add", "webauthn.create", client, auth)
            size = int.from_bytes(auth[53:55], "big")
            if not auth[32] & HAS_KEY or not size or made.get("id") != _b64(auth[55:55 + size]):
                raise ValueError("this phone's key is not readable")
            if len(self.list(tenant, user_id)) >= MANY:
                raise ValueError(f"{MANY} locks are enough; remove one first")
            if self.store.one("SELECT 1 AS x FROM locks WHERE key_id = ?", (made["id"],)):
                raise ValueError("this lock is already set up")
            lock, now = {"id": "lock_" + secrets.token_hex(8), "counts_from": self._now() + (0 if sure else self.waits)}, self._now()
            self.store.run("INSERT INTO locks (lock_id, tenant, user_id, key_id, public_key, name, used, created_at, counts_from) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (lock["id"], tenant, user_id, made["id"], made["key"], name, int.from_bytes(auth[33:37], "big"), now, lock["counts_from"]))
            self.signin.log(tenant, user_id, "lock_added", user_id, name)
            self.signin.tell(tenant, user_id, f"The lock of a phone or computer ({name}) was set up to say yes to money in your name. "
                                              "If that wasn't you, open the app and remove it now" + ("." if sure else ". It doesn't count until tomorrow." if self.waits >= DAY else ". It doesn't count yet."))
        return lock

    def remove(self, tenant: str, user_id: str, lock_id: str) -> bool:
        with self.store.tx():
            row = self.store.one("SELECT name FROM locks WHERE tenant = ? AND user_id = ? AND lock_id = ?", (tenant, user_id, lock_id))
            if row is None or not self.store.run("DELETE FROM locks WHERE lock_id = ?", (lock_id,)):
                return False
            self.signin.log(tenant, user_id, "lock_removed", user_id, row["name"])
            self.signin.tell(tenant, user_id, f"Your lock on {row['name']} was removed. It can't say yes to money for you any more. "
                                              "If that wasn't you, open the app and look at your phones.")
        return True

    def news(self, tenant: str, user_id: str) -> list[dict]:
        """Locks set up or removed in the last week, for every device of this person to show. A device remembers by itself
        what was tapped away on it: whoever is signed in as someone else must not be able to tap it away for them."""
        rows = self.store.all("SELECT entry_id AS id, at, what, detail AS name FROM people_log WHERE tenant = ? AND user_id = ? "
                              "AND what IN ('lock_added', 'lock_removed') AND at > ? ORDER BY at DESC, entry_id LIMIT 20", (tenant, user_id, self._now() - 7 * DAY))
        return [{"id": r["id"], "at": r["at"], "name": r["name"], "removed": r["what"] == "lock_removed"} for r in rows]

    # ------------------------------------------------------------------ the company's rule

    def set_money_lock(self, tenant: str, by: str, from_amount, answer) -> None:
        """From which amount a yes needs the lock: 0 is every amount, None is never. Itself needs the owner's lock."""
        if from_amount is not None and (type(from_amount) not in (int, float) or not 0 <= from_amount < 1e12):
            raise ValueError("choose an amount, or nothing to switch it off")
        with self.store.tx():
            self.prove(tenant, by, "money", answer)
            self.store.run("INSERT INTO money_lock (tenant, from_amount, set_by, set_at) VALUES (?, ?, ?, ?) ON CONFLICT (tenant) DO UPDATE "
                           "SET from_amount = excluded.from_amount, set_by = excluded.set_by, set_at = excluded.set_at", (tenant, from_amount, by, self._now()))
            self.signin.log(tenant, by, "money_lock", by, "off" if from_amount is None else f"from {from_amount:g}")

