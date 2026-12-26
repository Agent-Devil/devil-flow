"""Masking sensitive details before anything is sent to an AI model.

    reply = ctx.ask_model(call, payload)

``call`` is any function that sends text or JSON to a model and returns its reply. The payload is masked
first: each sensitive value is swapped for a stand-in such as ``[[PAN_1_3f9a]]``. The same value always gets
the same stand-in within one call, so the model can still tell that two bills come from the same vendor.
Stand-ins in the reply are swapped back. Passwords, keys and tokens become ``***`` and never come back.

What is found
  by shape       PAN, GSTIN, Aadhaar (checksum), payment cards (checksum), bank account numbers next to words
                 like "a/c no", IFSC, UPI ids, email addresses, Indian phone numbers, access keys and tokens
  by field name  fields such as phone, email, address, account_number, pan
  by value       names and addresses in the client's config.people, and the client's stored secrets

What is NOT found: names, street addresses and private facts written in ordinary sentences, unless they are
in config.people. Images and PDFs cannot be masked at all, so they are refused unless the client has agreed
(config: {"ai": {"allow_documents": true}}).
"""
from __future__ import annotations

import os
import re
from typing import Any, Callable, Iterable

from .contacts import contact
from .errors import PermanentError
from .security import MASK, SECRET_KEY_PATTERN

_L, _R = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"  # not in the middle of a longer word or number


def _digits(s: str) -> list[int]:
    return [int(c) for c in s if c.isdigit()]


def luhn_ok(s: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(_digits(s))):
        d = d * 2 if i % 2 else d
        total += d - 9 if d > 9 else d
    return total % 10 == 0


_D = [[(i + j) % 5 if i < 5 and j < 5 else (i + (j - 5)) % 5 + 5 if i < 5 else ((i - 5) - j) % 5 + 5 if j < 5
       else ((i - 5) - (j - 5)) % 5 for j in range(10)] for i in range(10)]
_P = [list(range(10)), [1, 5, 7, 6, 2, 8, 3, 0, 9, 4]]
for _ in range(6):
    _P.append([_P[-1][_P[1][j]] for j in range(10)])


def verhoeff_ok(s: str) -> bool:
    """The check digit Aadhaar numbers use."""
    c = 0
    for i, d in enumerate(reversed(_digits(s))):
        c = _D[c][_P[i % 8][d]]
    return c == 0


# Secrets: removed for good. The optional first group is kept (it is the label, not the secret).
_SECRET_TEXT = [
    re.compile(r"()-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"(\bBearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.I),
    re.compile(r"()\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"),
    re.compile(r"()\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|xox[a-z]-[A-Za-z0-9-]{10,}|"
               r"AKIA[0-9A-Z]{16}|AIza[A-Za-z0-9_-]{30,}|EAA[A-Za-z0-9]{30,}|rzp_(?:live|test)_\w{10,}|dfu_[A-Za-z0-9_-]{20,})"),
    re.compile(r"(\b(?:password|passwd|passcode|pwd|otp|cvv|pin|api[ _-]?key|secret(?:[ _-]?key)?|access[ _-]?token)"
               r"[\"']?\s*(?:[:=]|\bis\b)\s*[\"']?)[^\s\"',;]+", re.I),
]

# Personal and account details: swapped for stand-ins. Order matters (a GSTIN contains a PAN).
_PERSONAL: list[tuple[str, re.Pattern, Callable[[str], bool] | None]] = [
    ("EMAIL", re.compile(r"(?<![\w.+-])[\w.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"), None),
    ("UPI", re.compile(r"(?<![\w.-])[\w.-]{2,}@[A-Za-z][A-Za-z0-9]{1,}(?![\w@.-]*\w)"), None),
    ("GSTIN", re.compile(_L + r"\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]" + _R, re.I), None),
    ("PAN", re.compile(_L + r"[A-Z]{3}[ABCFGHJLPT][A-Z][ -]?\d{4}[ -]?[A-Z]" + _R, re.I), None),
    ("IFSC", re.compile(_L + r"[A-Z]{4}0[A-Z0-9]{6}" + _R, re.I), lambda s: any(c.isdigit() for c in s[5:])),
    ("ACCOUNT", re.compile(r"(?i:(?<=a/c )|(?<=a/c no )|(?<=a/c no\. )|(?<=a/c: )|(?<=a/c no: )|(?<=a/c no\.: )|"
                           r"(?<=account )|(?<=account no )|(?<=account no\. )|(?<=account no: )|(?<=account no\.: )|"
                           r"(?<=account: )|(?<=account number )|(?<=account number: )|(?<=account number is ))\d[\d -]{7,20}\d"), None),
    ("CARD", re.compile(_L + r"\d(?:[ -]?\d){12,18}" + _R), luhn_ok),
    ("AADHAAR", re.compile(_L + r"[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}" + _R), verhoeff_ok),
    ("PHONE", re.compile(r"(?<![A-Za-z0-9])(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}" + _R), None),
    ("PHONE", re.compile(r"\+\d{1,3}(?:[ -]?\d){7,12}" + _R), None),
]

# Field names whose whole value is swapped, whatever it looks like.
_FIELDS = re.compile(r"(^|_)(phone|mobile|whatsapp_number|email|address|pan|aadhaar|aadhar|gstin|vpa|upi|ifsc|"
                     r"account_no|account_number|bank_account|date_of_birth|dob|contact_name|person_name)(_no|_number|_id)?$", re.I)
_HARD_SECRET_FIELD = re.compile(SECRET_KEY_PATTERN.pattern.replace("|account_number", ""), re.I)


class UnmaskableContent(PermanentError):
    """An image or document that would reach an AI model without the client's agreement."""


def _is_document(obj: Any) -> bool:
    return isinstance(obj, (bytes, bytearray)) or (
        isinstance(obj, dict) and obj.get("type") in ("image", "document", "file") and "source" in obj)


class Masker:
    """Masks one conversation with a model, and restores the replies. Use a new one for each conversation."""

    def __init__(self, names: Iterable[str] = (), secrets: Iterable[str] = (), allow_documents: bool = False,
                 key: str | None = None):
        # Random, so text inside a document cannot guess a stand-in and have it filled in. A conversation that is
        # saved and picked up later passes its own random key (8 hex digits) again to get the same stand-ins.
        if key is not None and not re.fullmatch(r"[0-9a-f]{8}", key):
            raise ValueError("a stand-in key is 8 hex digits, made at random")
        self._nonce = key or os.urandom(4).hex()
        self._by_value: dict[Any, str] = {}
        self._by_token: dict[str, Any] = {}
        self.counts: dict[str, int] = {}
        self.allow_documents = allow_documents
        self._secrets = sorted({s for s in secrets if s and len(s) >= 4}, key=len, reverse=True)
        words = sorted({n.strip() for n in names if isinstance(n, str) and len(n.strip()) >= 3}, key=len, reverse=True)
        self._names = re.compile("|".join(r"(?<!\w)" + re.escape(w) + r"(?!\w)" for w in words), re.I) if words else None
        self._token_re = re.compile(r"\[\[[A-Z]+_\d+_" + self._nonce + r"\]\]")

    @classmethod
    def for_client(cls, config: dict | None, secrets: Iterable[str] = ()) -> "Masker":
        config = config or {}
        names = []
        people = config.get("people")
        for who in people if isinstance(people, dict) else ():
            person = contact(config, who) or {}
            names += [person.get("name"), person.get("address")]
        return cls(names, secrets, allow_documents=(config.get("ai") or {}).get("allow_documents") is True)

    def kept(self) -> dict:
        """All stand-ins and what they stand for, to save a conversation. Holds the private details, so it must be sealed."""
        return {"key": self._nonce, "values": list(self._by_token.items()), "counts": dict(self.counts)}

    def take_back(self, kept: dict) -> None:
        self._nonce, self.counts = kept["key"], dict(kept["counts"])
        self._by_token = dict(map(tuple, kept["values"]))
        self._by_value = {(type(v).__name__, v): t for t, v in self._by_token.items()}
        self._token_re = re.compile(r"\[\[[A-Z]+_\d+_" + self._nonce + r"\]\]")

    def _token(self, kind: str, value: Any) -> str:
        key = (type(value).__name__, value)
        if key not in self._by_value:
            self.counts[kind] = self.counts.get(kind, 0) + 1
            token = f"[[{kind}_{self.counts[kind]}_{self._nonce}]]"
            self._by_value[key] = token
            self._by_token[token] = value
        return self._by_value[key]

    def _outside_tokens(self, text: str, change: Callable[[str], str]) -> str:
        """Apply a change to the text between stand-ins, so a stand-in is never masked again."""
        out, pos = [], 0
        for m in self._token_re.finditer(text):
            out += [change(text[pos:m.start()]), m.group(0)]
            pos = m.end()
        return "".join(out + [change(text[pos:])])

    def text(self, s: str) -> str:
        for value in self._secrets:
            s = s.replace(value, MASK)
        for pattern in _SECRET_TEXT:
            s = pattern.sub(lambda m: m.group(1) + MASK, s)
        if self._names:
            s = self._outside_tokens(s, lambda t: self._names.sub(lambda m: self._token("PERSON", m.group(0)), t))
        for kind, pattern, ok in _PERSONAL:
            s = self._outside_tokens(s, lambda t: pattern.sub(
                lambda m: self._token(kind, m.group(0)) if ok is None or ok(m.group(0)) else m.group(0), t))
        return s

    def mask(self, obj: Any) -> Any:
        if _is_document(obj):
            if not self.allow_documents:
                raise UnmaskableContent("images and PDFs cannot be masked, and this client has not agreed to send them "
                                        "to an AI model (config ai.allow_documents)")
            return obj
        if isinstance(obj, str):
            return self.text(obj)
        if isinstance(obj, dict):
            return {self.text(k) if isinstance(k, str) else k: self._field(str(k), v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [self.mask(v) for v in obj]
        if isinstance(obj, int) and not isinstance(obj, bool) and abs(obj) >= 10**9:
            return obj if self.text(str(obj)) == str(obj) else self._token("NUMBER", obj)
        return obj

    def _field(self, key: str, value: Any) -> Any:
        if value in (None, "") or isinstance(value, bool):
            return value
        if _HARD_SECRET_FIELD.search(key) and not isinstance(value, (int, float)):
            return MASK  # numbers stay: "max_tokens" and "token_count" are not secrets
        if _FIELDS.search(key) and isinstance(value, (str, int)):
            m = _FIELDS.search(key)
            return self._token(re.sub(r"[^A-Z]", "", m.group(2).upper()), value)
        return self.mask(value)

    def hide_known(self, obj: Any) -> Any:
        """Swap every value that already has a stand-in, wherever it stands. mask() finds an address by its field's name, so
        in a sentence or under another name it would go out. Capitals or not makes no difference from four letters on.
        For a talk of several turns, after mask(). Left alone, because they stand in too many texts: values of one letter
        and numbers below 1000."""
        known = {str(v): t for t, v in self._by_token.items() if len(str(v)) >= (4 if isinstance(v, int) else 2)}
        if not known:
            return obj
        values = sorted(known, key=len, reverse=True)
        find = re.compile("|".join(rf"(?<!\w)({'(?i:' if len(v) > 3 else '(?:'}{re.escape(v)}))(?!\w)" for v in values))

        def hide(o):
            if isinstance(o, str):
                return self._outside_tokens(o, lambda t: find.sub(lambda m: known[values[m.lastindex - 1]], t))
            if isinstance(o, dict):
                return {hide(k): hide(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [hide(v) for v in o]
            return known.get(str(o), o) if isinstance(o, int) and not isinstance(o, bool) else o

        return hide(obj)

    def unmask(self, obj: Any) -> Any:
        if isinstance(obj, str):
            if obj in self._by_token:
                return self._by_token[obj]
            return self._token_re.sub(lambda m: str(self._by_token.get(m.group(0), m.group(0))), obj)
        if isinstance(obj, dict):
            return {self.unmask(k): self.unmask(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [self.unmask(v) for v in obj]
        return obj


def ask_masked(call: Callable[[Any], Any], payload: Any, masker: Masker) -> Any:
    """Mask, call the model, restore. For code outside a step; inside a step use ctx.ask_model."""
    return masker.unmask(call(masker.mask(payload)))
