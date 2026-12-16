"""GSTIN helpers: format check, checksum, state codes, OCR repair."""
import re

CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

STATES = {
    "07": "Delhi", "09": "Uttar Pradesh", "19": "West Bengal", "24": "Gujarat",
    "27": "Maharashtra", "29": "Karnataka", "32": "Kerala", "33": "Tamil Nadu",
    "36": "Telangana", "37": "Andhra Pradesh",
}

# 2 digits, 5 letters, 4 digits, 1 letter, 1 alnum (entity no.), 'Z', 1 alnum (check)
GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
# Loose pattern for OCR text: 15 alnum chars that roughly look like a GSTIN
LOOSE_RE = re.compile(r"\b[0-9OIlSB]{2}[A-Z0-9]{5}[0-9OIlSB]{4}[A-Z0-9][0-9A-Z]{1}[Z27][0-9A-Z]\b")


def checksum_char(first14: str) -> str:
    total = 0
    for i, c in enumerate(first14):
        p = CHARS.index(c) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return CHARS[(36 - total % 36) % 36]


def make_gstin(state: str, pan: str, entity: str = "1") -> str:
    body = f"{state}{pan}{entity}Z"
    return body + checksum_char(body)


def is_valid(g: str) -> bool:
    if not g or not GSTIN_RE.fullmatch(g):
        return False
    return checksum_char(g[:14]) == g[14]


_TO_DIGIT = {"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "l": "1", "S": "5", "B": "8", "Z": "2", "G": "6"}
_TO_ALPHA = {"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G"}


def repair(raw: str) -> str:
    """Fix common OCR confusions using the fixed GSTIN shape (digits vs letters by position)."""
    s = re.sub(r"[^0-9A-Za-z]", "", raw).upper()
    if len(s) != 15:
        return s
    out = []
    for i, c in enumerate(s):
        if i in (0, 1, 7, 8, 9, 10):
            out.append(_TO_DIGIT.get(c, c))
        elif i in (2, 3, 4, 5, 6, 11):
            out.append(_TO_ALPHA.get(c, c))
        elif i == 13:
            out.append("Z")
        else:
            out.append(c)
    fixed = "".join(out)
    if is_valid(fixed):
        return fixed
    # last resort: try swapping ambiguous chars in the two free positions (12, 14)
    for i in (12, 14):
        alt = {"0": "O", "O": "0", "1": "I", "I": "1", "5": "S", "S": "5", "8": "B", "B": "8"}.get(fixed[i])
        if alt:
            cand = fixed[:i] + alt + fixed[i + 1:]
            if is_valid(cand):
                return cand
    return fixed
