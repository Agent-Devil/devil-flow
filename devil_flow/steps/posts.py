"""Look at a post before anybody is asked to approve it: its text, and the picture behind the link.

Sites such as Instagram refuse a picture of the wrong kind or shape, but only once it is sent, which is after the
approval. The writer then hears it last. Here the limits stand in the flow (`rules`), so every site has its own.

The size is read from the first bytes of the file; no picture library is needed. A picture that a phone turned only by
a mark in the file (EXIF) counts as it is stored.
"""
from __future__ import annotations

import re
import socket
import ssl
import urllib.error
from urllib.parse import urlsplit

from .. import outgoing
from ..errors import TransientError
from .base import StepType

NUMBERS = ("most_letters", "most_hashtags", "most_names", "most_mb", "narrowest", "widest")
MADE_UP = re.compile(r"(^|\.)(example(\.(com|net|org))?|test|invalid)$")  # names kept free for examples (RFC 2606)
SHAPE_ROOM = 0.01  # 1200 x 628 is sold everywhere as 1.91:1


def look_at(raw: bytes) -> tuple[str | None, int, int]:
    """(kind, width, height) of a picture. The kind is None when it is no picture we know, the size 0 when it isn't there."""
    if raw[:3] == b"\xff\xd8\xff":
        i = 2
        while i + 9 <= len(raw):
            if raw[i] != 0xFF:
                break
            mark = raw[i + 1]
            if mark == 0xFF:  # filling
                i += 1
            elif mark == 0x01 or 0xD0 <= mark <= 0xD8:  # these have no length
                i += 2
            elif 0xC0 <= mark <= 0xCF and mark not in (0xC4, 0xC8, 0xCC):
                return "JPEG", int.from_bytes(raw[i + 7:i + 9], "big"), int.from_bytes(raw[i + 5:i + 7], "big")
            else:
                i += 2 + max(int.from_bytes(raw[i + 2:i + 4], "big"), 2)
        return "JPEG", 0, 0
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG", int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "GIF", int.from_bytes(raw[6:8], "little"), int.from_bytes(raw[8:10], "little")
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "WebP", 0, 0
    if raw[4:8] == b"ftyp" and raw[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"avif"):
        return "AVIF" if raw[8:12] == b"avif" else "HEIC", 0, 0
    return None, 0, 0


class PostCheckStep(StepType):
    name = "post.check"
    side_effect = "read"
    connector = "http"
    params = {"text": {"type": "string"}, "picture": {"type": "string"}, "rules": {"type": "object", "required": True}}
    description = ("Check a post before it goes to an approver. text and picture (a link) are each needed when given here. rules: "
                   "most_letters, most_hashtags, most_names (@ names), kinds ([\"JPEG\"]), most_mb, narrowest and widest (width divided "
                   "by height). Outputs ok, problems (a list of sentences for the writer), picture (what it is, for the approver) and link (the "
                   "picture's address as the web writes it: use this one when posting).")

    def line(self, p):
        return "http://" + (urlsplit(str(p.get("picture") or "")).hostname or "")

    def check(self, step, flow):
        rules = step.params.get("rules")
        if not isinstance(rules, dict):
            return []
        problems = [f"rules: unknown rule '{k}'" for k in rules if k not in (*NUMBERS, "kinds")]
        problems += [f"rules: {k} must be a number" for k in NUMBERS
                     if k in rules and not str(rules[k]).startswith("=") and (isinstance(rules[k], bool) or not isinstance(rules[k], (int, float)))]
        if not isinstance(rules.get("kinds", []), list):
            problems.append('rules: kinds must be a list, like ["JPEG"]')
        return problems

    def run(self, ctx, p):
        rules, wrong, about, link = p["rules"], [], None, None
        if "text" in p:
            wrong += self._text(str(p["text"] or ""), rules)
        if "picture" in p:
            link = str(p["picture"] or "").strip().replace(" ", "%20")
            try:
                link = outgoing.written(link) if link.startswith("https://") else link
                more, about = self._picture(link, rules)
            except outgoing.NotAllowed as e:
                more = [f"The link to the picture can't be used: {e}."]
            wrong += more
        return {"ok": not wrong, "problems": wrong, "picture": about, "link": link}

    @staticmethod
    def _text(text, rules):
        if not text.strip():
            return ["The text is missing."]
        wrong = []
        tags, names = len(re.findall(r"#(?!\d+\b)\w", text)), len(re.findall(r"(?<![\w.])@\w", text))  # not the @ of an email
        for have, most, what in ((len(text), rules.get("most_letters"), "letters, spaces included"),
                                 (tags, rules.get("most_hashtags"), "hashtags"), (names, rules.get("most_names"), "@ names")):
            if most is not None and have > most:
                wrong.append(f"The text has {have:,} {what}; at most {most:,} are allowed.")
        return wrong

    def _picture(self, url, rules):
        """(what is wrong with it, what it is)"""
        if not url.startswith("https://"):
            return ["The picture must be a link that starts with https://."], None
        try:
            if MADE_UP.search(urlsplit(url).hostname.lower()):
                return [], "not looked at: a made-up address"
            _, headers, raw = outgoing.fetch("GET", url, {"Accept": "image/*"}, None, 30, public=True)
        except outgoing.TooBig:
            return [f"The picture is larger than {outgoing.BIGGEST // 1_000_000} MB."], None
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return [f"There is no picture at this link (HTTP {e.code})."], None
            if e.code in (408, 425, 429) or e.code >= 500:
                raise TransientError(f"HTTP {e.code} from the site with the picture")
            return [], f"could not be looked at: its site answered HTTP {e.code}"  # to us; it may well let others in
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            why = getattr(e, "reason", e)
            if getattr(why, "errno", None) == socket.EAI_NONAME:
                return ["The link to the picture names a site that does not exist."], None
            if isinstance(why, ssl.SSLCertVerificationError):
                return ["The picture's site has an expired or wrong certificate, so others will not open the link either."], None
            raise TransientError(f"could not reach {outgoing.shown(url)}: {e}")
        kind, wide, high = look_at(raw)
        if kind is None:
            page = "text/html" in (headers.get("Content-Type") or "")
            return ["The link opens a web page, not the picture itself." if page else "The link does not lead to a picture."], None
        wrong, kinds = [], rules.get("kinds")
        if kinds and kind not in kinds:
            wrong.append(f"The picture is a {kind} file; it must be {' or '.join(kinds)}.")
        most = rules.get("most_mb")
        if most is not None and len(raw) > most * 1_000_000:
            wrong.append(f"The picture has {len(raw) / 1_000_000:.1f} MB; at most {most:g} are allowed.")
        if not wide or not high:
            return wrong if wrong or kind in ("WebP", "HEIC", "AVIF") else ["The picture file is broken."], kind
        shape, least, widest = wide / high, rules.get("narrowest"), rules.get("widest")
        if least is not None and shape < least - SHAPE_ROOM:
            wrong.append(f"The picture is too tall ({wide} x {high}). For this width it may be at most {int(wide / least)} high.")
        if widest is not None and shape > widest + SHAPE_ROOM:
            wrong.append(f"The picture is too wide ({wide} x {high}). For this height it may be at most {int(high * widest)} wide.")
        return wrong, f"{kind}, {wide} x {high}"
