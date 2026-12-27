"""Secrets, signatures and masking.

* Secrets (API tokens, Tally bridge keys) are stored encrypted. Every secret has its own key, derived with
  HKDF from one master key, the client and the secret's name. So one leaked key opens one secret, and an
  encrypted value moved to another client or another name does not open. The master key comes from the
  DEVIL_FLOW_MASTER_KEY environment variable (32+ random bytes, base64), never from a flow or the database.
* To change the master key: set the new one, put the old one in DEVIL_FLOW_OLD_MASTER_KEYS (comma-separated),
  run ``python -m devil_flow rotate-secrets``, then remove the old one once open approvals are answered.
* Approval replies are signed with HMAC-SHA256 so a decision cannot be forged or replayed for another case.
* Anything that looks like a secret is masked before it is written to the journal or shown to an AI model.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import os
import re
from typing import Any
from urllib.parse import quote

from . import renewed
from .errors import AccessDenied, PermanentError, TenantBreach
from .store import check_tenant

SECRET_KEY_PATTERN = re.compile(
    r"(secret|password|passwd|token|api[_-]?key|authorization|account_number|(^|_)(pin|otp|cvv)($|_))", re.I)
MASK = "***"


def mask(obj: Any) -> Any:
    """Copy of obj with secret-looking keys replaced by ***."""
    if isinstance(obj, dict):
        return {k: (MASK if SECRET_KEY_PATTERN.search(str(k)) and v not in (None, "") else mask(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask(v) for v in obj]
    return obj


def _decode_key(raw: str, name: str) -> bytes:
    key = base64.urlsafe_b64decode(raw.encode() + b"=" * (-len(raw) % 4))
    if len(key) < 32:
        raise RuntimeError(f"{name} must be at least 32 bytes")
    return key


def _master_key() -> bytes:
    raw = os.environ.get("DEVIL_FLOW_MASTER_KEY")
    if not raw:
        raise RuntimeError("DEVIL_FLOW_MASTER_KEY is not set; generate one with: python -m devil_flow keygen")
    return _decode_key(raw, "DEVIL_FLOW_MASTER_KEY")


def _old_master_keys() -> list[bytes]:
    raw = os.environ.get("DEVIL_FLOW_OLD_MASTER_KEYS", "")
    return [_decode_key(k.strip(), "DEVIL_FLOW_OLD_MASTER_KEYS") for k in raw.split(",") if k.strip()]


def new_master_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")


def _fernet(master: bytes, info: str):
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info.encode()).derive(master)
    return Fernet(base64.urlsafe_b64encode(key))


def seal(info: str, data: bytes) -> str:
    """Encrypted with a key of its own, made from the master key and `info`."""
    return _fernet(_master_key(), info).encrypt(data).decode()


def unseal(info: str, sealed: str) -> bytes | None:
    """What was sealed, or None when no master key we have opens it."""
    from cryptography.fernet import InvalidToken

    for master in [_master_key(), *_old_master_keys()]:
        try:
            return _fernet(master, info).decrypt(sealed.encode())
        except InvalidToken:
            continue
    return None


PIECE = 20  # letters of a key that already say too much


def _spellings(value: str) -> set[str]:
    """A key as it may come back: as it is, inside JSON (some write / as \\/), and inside a web address."""
    return {value, json.dumps(value)[1:-1], value.replace("/", "\\/"), quote(value, safe="")}


def _blank_pieces(text: str, known: list[str]) -> str:
    """A key can also come back cut short, by the other system or by us: then its beginning or its end is there.
    What stands right against it goes too, because it can be more of the key in another spelling."""
    def length(rest: str, whole: list[str]) -> int:
        """How much of `rest` belongs to a key that begins the same way."""
        most = 0
        for v in whole:
            n = 0
            while n < len(rest) and (rest[n] == v[n:n + 1] or not (rest[n].isspace() or rest[n] in "\"'<>")):
                n += 1
            most = max(most, n)
        return most

    for begin in {v[:PIECE] for v in known}:
        at = 0
        while (at := text.find(begin, at)) >= 0:
            n = length(text[at:], [v for v in known if v.startswith(begin)])
            text, at = text[:at] + MASK + text[at + n:], at + len(MASK)
    for end in {v[-PIECE:] for v in known}:
        while (at := text.rfind(end)) >= 0:
            stop = at + PIECE
            n = length(text[:stop][::-1], [v[::-1] for v in known if v.endswith(end)])
            text = text[:stop - n] + MASK + text[stop:]
    return text


def scrub(obj: Any, values: set[str]) -> Any:
    """Copy of obj with these secret values blanked out, wherever they appear, also when only a piece of one is there.
    Do this before cutting a text short: of a key cut within its first letters nothing can be recognised."""
    if not values:
        return obj
    known = sorted({s for v in values for s in _spellings(v)}, key=len, reverse=True)
    long = [v for v in known if len(v) > PIECE]

    def clean(x: Any) -> Any:
        if isinstance(x, str):
            for v in known:
                x = x.replace(v, MASK)
            return _blank_pieces(x, long) if len(x) >= PIECE else x
        if isinstance(x, dict):
            return {clean(k): clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [clean(v) for v in x]
        return x
    return clean(obj)


def client_file(tenant: str, path: str, required: bool = False) -> str:
    """The real path of a client's file. With DEVIL_FLOW_FILES_DIR set, a client can only use files under
    <that folder>/<client>/, so a case cannot name another client's file or one of the server's own."""
    root = os.environ.get("DEVIL_FLOW_FILES_DIR")
    if not root:
        if required:
            raise AccessDenied("files need DEVIL_FLOW_FILES_DIR to be set on the server")
        return path
    home = os.path.realpath(os.path.join(root, check_tenant(tenant)))
    real = os.path.realpath(os.path.join(home, path))
    if os.path.commonpath([home, real]) != home:
        raise AccessDenied("this file is not in the client's own folder")
    return real


class SecretStore:
    def __init__(self, store, clock):
        self.store = store
        self.clock = clock

    def scoped(self, tenant: str) -> "SecretStore":
        """The same secrets, limited to one client."""
        return SecretStore(self.store.scoped(tenant), self.clock)

    def _own(self, tenant: str) -> None:
        if self.store.tenant not in (None, tenant):
            raise TenantBreach(f"work for client '{self.store.tenant}' asked for the secrets of client '{tenant}'")

    @staticmethod
    def _seal(tenant: str, name: str, value: str) -> str:
        return "v2:" + seal(f"devil-flow:secret-v2:{tenant}:{name}", value.encode())

    @staticmethod
    def _open(tenant: str, name: str, sealed: str) -> str:
        info = f"devil-flow:secret-v2:{tenant}:{name}"
        if sealed.startswith("v2:"):
            sealed = sealed[3:]
        else:  # stored before each secret had its own key
            info = f"devil-flow:secrets:{tenant}"
        value = unseal(info, sealed)
        if value is not None:
            return value.decode()
        raise PermanentError(f"secret '{name}' of client '{tenant}' does not open: the master key is wrong or the stored value was changed")

    def put(self, tenant: str, name: str, value: str) -> None:
        self._own(check_tenant(tenant))
        if not name or not value:
            raise ValueError("a secret needs a name and a value")
        if wrong := renewed.problem(value):
            raise ValueError(wrong)
        sealed = self._seal(tenant, name, value)
        with self.store.tx():
            self.store.run("DELETE FROM secrets WHERE tenant = ? AND name = ?", (tenant, name))
            self.store.run("INSERT INTO secrets (tenant, name, ciphertext, updated_at) VALUES (?, ?, ?, ?)",
                           (tenant, name, sealed, self.clock.now()))

    def get(self, tenant: str, name: str) -> str | None:
        self._own(tenant)
        row = self.store.one("SELECT ciphertext FROM secrets WHERE tenant = ? AND name = ?", (tenant, name))
        return None if row is None else self._open(tenant, name, row["ciphertext"])

    def delete(self, tenant: str, name: str) -> bool:
        self._own(tenant)
        return self.store.run("DELETE FROM secrets WHERE tenant = ? AND name = ?", (tenant, name)) > 0

    def values(self, tenant: str) -> list[str]:
        """Every secret of one client, only so that masking can remove them from text."""
        return [part for n in self.names(tenant) for part in renewed.parts(self.get(tenant, n))]

    @contextlib.contextmanager
    def held(self, tenant: str, name: str):
        """(the stored value, a function that replaces it) while no other worker can touch it. For renewed.py."""
        self._own(tenant)
        with self.store.tx():
            row = self.store.one(self.store.lock_row_sql("SELECT ciphertext FROM secrets WHERE tenant = ? AND name = ?"), (tenant, name))

            def write(value: str) -> None:
                self.store.run("UPDATE secrets SET ciphertext = ? WHERE tenant = ? AND name = ?", (self._seal(tenant, name, value), tenant, name))
            yield None if row is None else self._open(tenant, name, row["ciphertext"]), write

    def rotate(self) -> int:
        """Encrypt every client's secrets, the originals of their requests, and people's personal side, again with the current master key. All or nothing."""
        from .agent_place import seal_again as seal_places
        from .originals import seal_again
        from .personal import seal_again as seal_personal
        if self.store.tenant is not None:
            raise TenantBreach("changing the master key works across all clients")
        with self.store.tx():
            rows = self.store.all(self.store.lock_row_sql("SELECT * FROM secrets"))  # held, or a refresh token that comes in now would be lost
            for r in rows:
                value = self._open(r["tenant"], r["name"], r["ciphertext"])
                self.store.run("UPDATE secrets SET ciphertext = ? WHERE tenant = ? AND name = ?",
                               (self._seal(r["tenant"], r["name"], value), r["tenant"], r["name"]))
            return len(rows) + seal_again(self.store) + seal_personal(self.store) + seal_places(self.store)

    def names(self, tenant: str) -> list[str]:
        self._own(tenant)
        return [r["name"] for r in self.store.all("SELECT name FROM secrets WHERE tenant = ? ORDER BY name", (tenant,))]


def _signing_keys() -> list[bytes]:
    """The key new signatures use, then older ones that are still accepted."""
    raw = os.environ.get("DEVIL_FLOW_SIGNING_KEY")
    if raw:
        return [raw.encode()]
    return [hashlib.sha256(b"devil-flow-signing:" + k).digest() for k in [_master_key(), *_old_master_keys()]]


def _sign(key: bytes, parts: tuple[str, ...]) -> str:
    return hmac.new(key, "|".join(parts).encode(), hashlib.sha256).hexdigest()[:32]


def sign(*parts: str) -> str:
    return _sign(_signing_keys()[0], parts)


def signatures(*parts: str) -> list[str]:
    """This signature with today's key, then with older ones: to find again what was stored before the key changed."""
    return [_sign(k, parts) for k in _signing_keys()]


def same(a: str | None, b: str | None) -> bool:
    """Compare two secrets without revealing, through timing, how much of them matched."""
    return hmac.compare_digest((a or "").encode(), (b or "").encode())


def verify(signature: str, *parts: str) -> bool:
    return any([same(signature, _sign(k, parts)) for k in _signing_keys()])
