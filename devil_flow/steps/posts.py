"""Look at a post before anybody is asked to approve it: its text, and the picture or video behind the link.

Sites such as Instagram refuse a picture of the wrong kind or shape, but only once it is sent, which is after the
approval. The writer then hears it last. Here the limits stand in the flow (`rules`), so every site has its own.

The size is read from the first bytes of the file; no picture library is needed. A picture that a phone turned only by
a mark in the file (EXIF) counts as it is stored. Of a video only the parts that say what it is are loaded.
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

NUMBERS = ("most_letters", "most_hashtags", "most_names", "most_mb", "narrowest", "widest", "most_pictures", "video_most_mb", "shortest_s", "longest_s")
LISTS = ("kinds", "video_kinds")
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


PART = 1_000_000  # bytes of a video that are loaded at a time


def _boxes(raw: bytes, i: int = 0):
    """(name, start of its content, end) of the boxes an MP4 or MOV file is made of. The last end can lie outside `raw`."""
    while i + 8 <= len(raw):
        size, start = int.from_bytes(raw[i:i + 4], "big"), i + 8
        if size == 1:
            size, start = int.from_bytes(raw[i + 8:i + 16], "big"), i + 16
        end = i + size if size else 1 << 62  # 0: up to the end of the file
        if end < start:
            return
        yield raw[i + 4:i + 8], start, end
        i = end


def video_kind(raw: bytes) -> str | None:
    if raw[4:8] == b"ftyp":
        return None if look_at(raw)[0] else "MOV" if raw[8:12] == b"qt  " else "MP4"
    if raw[4:8] in (b"moov", b"mdat", b"wide"):  # older MOV files have no mark at the front
        return "MOV"
    return "WebM" if raw[:4] == b"\x1aE\xdf\xa3" else "AVI" if raw[:4] == b"RIFF" and raw[8:12] == b"AVI " else None


def length(raw: bytes) -> tuple[float | None, int | None]:
    """(seconds, where to read on). The length stands in the index (moov), which many phones write behind the pictures."""
    end = 0
    for name, start, end in _boxes(raw):
        if name == b"moov":
            for inner, at, _ in _boxes(raw, start):
                if inner == b"mvhd" and at + 32 <= len(raw):
                    wide = raw[at] == 1
                    unit = int.from_bytes(raw[at + 20:at + 24] if wide else raw[at + 12:at + 16], "big")
                    many = int.from_bytes(raw[at + 24:at + 32] if wide else raw[at + 16:at + 20], "big")
                    return (many / unit if unit and many else None), None
                break  # it always comes first
            return None, None
    return None, end if len(raw) <= end < 1 << 62 else None


def _whole(headers) -> int | None:
    """The size of a file of which we loaded a part."""
    said = (headers.get("Content-Range") or "").rpartition("/")[2] or headers.get("Content-Length") or ""
    return int(said) if said.isdecimal() and len(said) < 16 else None


class PostCheckStep(StepType):
    name = "post.check"
    side_effect = "read"
    connector = "http"
    params = {"text": {"type": "string"}, "picture": {"type": "string"}, "pictures": {"type": "any"}, "video": {"type": "string"}, "rules": {"type": "object", "required": True}}
    description = ("Check a post before it goes to an approver. text and picture (a link) are each needed when given here. rules: "
                   "most_letters, most_hashtags, most_names (@ names), kinds ([\"JPEG\"]), most_mb, narrowest and widest (width divided "
                   "by height). With a link in video that one is looked at instead of the picture; its rules are video_kinds ([\"MP4\", "
                   "\"MOV\"]), video_most_mb, shortest_s and longest_s. With links in pictures (a list, or a text with spaces or lines "
                   "between them) those are looked at instead, at most most_pictures of them. Outputs ok, problems (a list of sentences for the writer), picture (what it is, for the approver), video (true "
                   "or false) and link (the picture's or video's address as the web writes it: use this one when posting). For several pictures "
                   "links has their addresses; otherwise it is empty.")

    def line(self, p):
        return "http://" + (urlsplit(str(p.get("video") or p.get("picture") or "")).hostname or "")

    def check(self, step, flow):
        rules = step.params.get("rules")
        if not isinstance(rules, dict):
            return []
        problems = [f"rules: unknown rule '{k}'" for k in rules if k not in (*NUMBERS, *LISTS)]
        problems += [f"rules: {k} must be a number" for k in NUMBERS
                     if k in rules and not str(rules[k]).startswith("=") and (isinstance(rules[k], bool) or not isinstance(rules[k], (int, float)))]
        problems += [f'rules: {k} must be a list, like ["{like}"]' for k, like in zip(LISTS, ("JPEG", "MP4")) if not isinstance(rules.get(k, []), list)]
        return problems

    def run(self, ctx, p):
        rules, wrong, about, link = p["rules"], [], None, None
        if "text" in p:
            wrong += self._text(str(p["text"] or ""), rules)
        what, links = "video" if p.get("video") else "picture", []
        several = p.get("pictures") if what == "picture" else None
        several = several.split() if isinstance(several, str) else [str(x or "") for x in several or []]
        if len(several) > 1:
            most, seen = rules.get("most_pictures"), []
            if most is not None and len(several) > most:
                wrong.append(f"The post has {len(several)} pictures; at most {most:g} are allowed.")
                several = []  # they are not all loaded for nothing
            for n, one in enumerate(several, 1):
                one, more, about = self._link(one, rules, what)
                links.append(one)
                seen.append(about or "not usable")
                wrong += [f"Picture {n}: {m}" for m in more]
            about = f"{len(links)} pictures: " + "; ".join(seen) if links else None
        elif several or what in p:
            link, more, about = self._link(several[0] if several else p[what], rules, what)
            wrong += more
        return {"ok": not wrong, "problems": wrong, "picture": about, "video": what == "video", "link": link, "links": links}

    def _link(self, link, rules, what):
        """(the link as the web writes it, what is wrong with it, what it is)"""
        link = str(link or "").strip().replace(" ", "%20")
        try:
            link = outgoing.written(link) if link.startswith("https://") else link
            return link, *self._file(link, rules, what)
        except outgoing.NotAllowed as e:
            return link, [f"The link to the {what} can't be used: {e}."], None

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

    def _file(self, url, rules, what):
        """(what is wrong with it, what it is)"""
        if not url.startswith("https://"):
            return [f"The {what} must be a link that starts with https://."], None
        try:
            if MADE_UP.search(urlsplit(url).hostname.lower()):
                return [], "not looked at: a made-up address"
            if what == "video":
                return self._video(url, rules)
            _, headers, raw = outgoing.fetch("GET", url, {"Accept": "image/*"}, None, 30, public=True)
        except outgoing.TooBig:
            return [f"The picture is larger than {outgoing.BIGGEST // 1_000_000} MB."], None
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return [f"There is no {what} at this link (HTTP {e.code})."], None
            if e.code in (408, 425, 429) or e.code >= 500:
                raise TransientError(f"HTTP {e.code} from the site with the {what}")
            return [], f"could not be looked at: its site answered HTTP {e.code}"  # to us; it may well let others in
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            why = getattr(e, "reason", e)
            if getattr(why, "errno", None) == socket.EAI_NONAME:
                return [f"The link to the {what} names a site that does not exist."], None
            if isinstance(why, ssl.SSLCertVerificationError):
                return [f"The {what}'s site has an expired or wrong certificate, so others will not open the link either."], None
            raise TransientError(f"could not reach {outgoing.shown(url)}: {e}")
        return self._picture(headers, raw, rules)

    @staticmethod
    def _video(url, rules):
        def part(at):
            return outgoing.fetch("GET", url, {"Accept": "video/*", "Range": f"bytes={at}-{at + PART - 1}"}, None, 30, public=True, first=PART)
        _, headers, raw = part(0)
        kind = video_kind(raw)
        if kind is None:
            page = "text/html" in (headers.get("Content-Type") or "")
            return ["The link opens a web page, not the video itself." if page else "The link does not lead to a video."], None
        size, (seconds, further) = _whole(headers), length(raw)
        if further and size and further < size:
            status, _, rest = part(further)
            seconds = length(rest)[0] if status == 206 else None  # 200: the site only gives the file from its start
        wrong, kinds, most = [], rules.get("video_kinds"), rules.get("video_most_mb")
        if kinds and kind not in kinds:
            wrong.append(f"The video is a {kind} file; it must be {' or '.join(kinds)}.")
        if most is not None and size and size > most * 1_000_000:
            wrong.append(f"The video has {size / 1_000_000:,.0f} MB; at most {most:g} are allowed.")
        if seconds and rules.get("shortest_s") is not None and seconds < rules["shortest_s"]:
            wrong.append(f"The video is {seconds:.1f} seconds long; it must be at least {rules['shortest_s']:g}.")
        if seconds and rules.get("longest_s") is not None and seconds > rules["longest_s"]:
            wrong.append(f"The video is {seconds / 60:.1f} minutes long; at most {rules['longest_s'] / 60:g} are allowed.")
        about = [f"{kind} video", *([f"{seconds:.0f} seconds"] if seconds else ["length not known"]), *([f"{size / 1_000_000:.1f} MB"] if size else [])]
        return wrong, ", ".join(about)

    @staticmethod
    def _picture(headers, raw, rules):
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
