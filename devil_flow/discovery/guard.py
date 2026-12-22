"""Plain-code checks around the agents: remove secrets, take names out, and catch numbers nobody said."""
from __future__ import annotations

import re
from typing import Any, Iterable

_SECRETS = [
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I), "[PAN removed]"),
    (re.compile(r"\b(?:\d[ -]?){12,18}\d\b"), "[card or account number removed]"),
    (re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b"), "[Aadhaar number removed]"),
    (re.compile(r"(\b(?:a/c|account)\s*(?:no\.?|number)?\s*(?:is|:|=)?\s*)\d{9,18}\b", re.I), r"\1[account number removed]"),
    (re.compile(r"(?<!\d)(?:\+?91[ -]?)?[6-9]\d{9}(?!\d)"), "[phone number removed]"),
    # "password is Lamp@2024", "OTP 4471"; but not "the password is with IT"
    (re.compile(r"(\b(?:password|passcode|passwd|pwd|pin|otp|cvv)\b\s*(?:is|was|:|=|-)?\s*)"
                r"(?=\S*[\d@#$%^&*!])\S+", re.I), r"\1[secret removed]"),
]


def remove_secrets(text: str) -> str:
    """Passwords, OTPs, PAN, Aadhaar, card, account and phone numbers never reach the AI or the database."""
    for pattern, replacement in _SECRETS:
        text = pattern.sub(replacement, text)
    return text


def clean(obj: Any, fn) -> Any:
    """Copy of obj with ``fn`` applied to every string value."""
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, dict):
        return {k: clean(v, fn) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean(v, fn) for v in obj]
    return obj


def name_parts(names: Iterable[str]) -> set[str]:
    """Every name whole, and each first or last name of 3 letters or more."""
    parts: set[str] = set()
    for name in names:
        parts.add(name)
        parts.update(p for p in name.split() if len(p) >= 3)
    return parts


def name_remover(names: Iterable[str]):
    """A function that swaps every staff name (full, first or last) for "a colleague"."""
    parts = name_parts(names)
    if not parts:
        return lambda text: text
    alts = "|".join(re.escape(p) for p in sorted(parts, key=len, reverse=True))
    pattern = re.compile(rf"(?<!\w)(?:(?:mr|mrs|ms|shri|smt)\.?\s+)?(?:{alts})(?:\s+(?:sir|ma'?am|madam|ji|bhai))?(?!\w)", re.I)
    return lambda text: pattern.sub("a colleague", text)


# ------------------------------------------------------------------ numbers somebody actually said

_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
_TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
_HINDI = {"ek": 1, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8,
          "nau": 9, "das": 10, "pandrah": 15, "bees": 20, "pachees": 25, "tees": 30, "chalis": 40, "pachas": 50}
_LOOSE = {"once": 1, "twice": 2, "couple": 2, "dozen": 12, "aadha": 0.5}
_SCALE = {"hundred": 100, "sau": 100, "thousand": 1000, "hazaar": 1000, "hazar": 1000, "k": 1000,
          "lakh": 100000, "lakhs": 100000, "lac": 100000, "crore": 10000000}


def numbers_said(text: str) -> set[float]:
    """Every number in the text: 1,200 / 1.5 lakh / 40k / twenty five / half an hour (0.5 and 30)."""
    text = re.sub(r"(?<=\d),(?=\d)", "", text.lower())
    out: set[float] = {1.0}  # "every day", "a week", "an hour"
    tokens = re.findall(r"\d+(?:\.\d+)?|[a-z]+", text)
    i = 0
    while i < len(tokens):
        t = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        n: float | None = None
        if t[0].isdigit():
            n = float(t)
        elif t in _TENS:
            n = _TENS[t]
            if nxt in _WORDS and 0 < _WORDS[nxt] < 10:
                out.add(float(n))
                n += _WORDS[nxt]
                i += 1
        elif t == "do" and nxt in {"ghante", "ghanta", "din", "baar", "minute", "hafte", "log"}:
            n = 2
        elif t == "half":
            out.update({0.5, 30.0})
        elif t == "quarter":
            out.update({0.25, 15.0})
        else:
            n = next((float(d[t]) for d in (_WORDS, _HINDI, _LOOSE) if t in d), None)
        if n is not None:
            out.add(float(n))
            scale = tokens[i + 1] if i + 1 < len(tokens) else ""
            if scale in _SCALE:
                out.add(float(n * _SCALE[scale]))
                i += 1
        i += 1
    return out
