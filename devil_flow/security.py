"""Secrets, signatures and masking.

* Secrets (API tokens, Tally bridge keys) are stored encrypted per tenant. Each tenant's key is derived
  from one master key with HKDF, so one leaked tenant key does not open the others. The master key comes
  from the DEVIL_FLOW_MASTER_KEY environment variable (32+ random bytes, base64), never from a flow.
* Approval replies are signed with HMAC-SHA256 so a decision cannot be forged or replayed for another case.
* Anything that looks like a secret is masked before it is written to the journal or shown to an AI model.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from typing import Any

from .errors import TenantBreach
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


def _master_key() -> bytes:
    raw = os.environ.get("DEVIL_FLOW_MASTER_KEY")
    if not raw:
        raise RuntimeError("DEVIL_FLOW_MASTER_KEY is not set; generate one with: python -m devil_flow keygen")
    key = base64.urlsafe_b64decode(raw.encode() + b"=" * (-len(raw) % 4))
    if len(key) < 32:
        raise RuntimeError("DEVIL_FLOW_MASTER_KEY must be at least 32 bytes")
    return key


def new_master_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")


def _tenant_key(tenant: str, purpose: str) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=f"devil-flow:{purpose}:{tenant}".encode()).derive(_master_key())


class SecretStore:
    def __init__(self, store, clock):
        self.store = store
        self.clock = clock

    def _own(self, tenant: str) -> None:
        if self.store.tenant not in (None, tenant):
            raise TenantBreach(f"work for client '{self.store.tenant}' asked for the secrets of client '{tenant}'")

    def _fernet(self, tenant: str):
        from cryptography.fernet import Fernet

        return Fernet(base64.urlsafe_b64encode(_tenant_key(tenant, "secrets")))

    def put(self, tenant: str, name: str, value: str) -> None:
        self._own(check_tenant(tenant))
        ct = self._fernet(tenant).encrypt(value.encode()).decode()
        with self.store.tx():
            self.store.run("DELETE FROM secrets WHERE tenant = ? AND name = ?", (tenant, name))
            self.store.run("INSERT INTO secrets (tenant, name, ciphertext, updated_at) VALUES (?, ?, ?, ?)",
                           (tenant, name, ct, self.clock.now()))

    def get(self, tenant: str, name: str) -> str | None:
        self._own(tenant)
        row = self.store.one("SELECT ciphertext FROM secrets WHERE tenant = ? AND name = ?", (tenant, name))
        if row is None:
            return None
        return self._fernet(tenant).decrypt(row["ciphertext"].encode()).decode()

    def names(self, tenant: str) -> list[str]:
        self._own(tenant)
        return [r["name"] for r in self.store.all("SELECT name FROM secrets WHERE tenant = ? ORDER BY name", (tenant,))]


def signing_key() -> bytes:
    raw = os.environ.get("DEVIL_FLOW_SIGNING_KEY")
    if raw:
        return raw.encode()
    return hashlib.sha256(b"devil-flow-signing:" + _master_key()).digest()


def sign(*parts: str) -> str:
    msg = "|".join(parts).encode()
    return hmac.new(signing_key(), msg, hashlib.sha256).hexdigest()[:32]


def verify(signature: str, *parts: str) -> bool:
    return hmac.compare_digest(signature or "", sign(*parts))
