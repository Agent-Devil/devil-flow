"""Hold a draft against the sources that were saved for it, before a person reads it.

Two questions that code can answer: which numbers, dates, names, links and quoted words of the draft stand in no source,
and which paragraphs are a source's own wording. What code can't answer is whether a source says the same *about the same
thing*: a right number used for the wrong thing passes here. That needs a reader, who gets the place in the source with it.
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit

from .base import StepType

MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}
MONTHS |= {m[:3]: i for m, i in list(MONTHS.items())} | {"sept": 9}
SMALL = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                    "sixteen seventeen eighteen nineteen twenty".split())}
TENS = {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
TIMES = {"k": 1e3, "thousand": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "m": 1e6, "mn": 1e6, "million": 1e6,
         "cr": 1e7, "crore": 1e7, "crores": 1e7, "bn": 1e9, "billion": 1e9}
COINS = {"₹": "rupees", "rs": "rupees", "rs.": "rupees", "inr": "rupees", "rupee": "rupees", "rupees": "rupees",
         "$": "dollars", "usd": "dollars", "dollar": "dollars", "dollars": "dollars", "€": "euros", "eur": "euros", "£": "pounds"}
# words that start with a capital without being anybody's name
PLAIN = set("""a about after all also although always an and another any as at because before both but by can could did do does each
even every everyone few finally first five for four from get give had has have he her here his how however i if in instead is it its
just last later let many maybe meanwhile more most my never new next no none not nothing now of often on once one only or other our
out over perhaps please read second see she should since so some sometimes soon start still stop such ten thanks that the their then
there these they third this those three though through to today tomorrow two under until up use very was we were what when where which
while who why will with without would yes yesterday yet you your
ask book buy call check come congratulations dear hello join learn look meet order read say send tell thank try visit watch welcome write
rs inr usd eur ceo faq seo sms i'm i've it's we're we've don't that's you're ai pdf gst india indian indians english hindi telugu tamil kannada malayalam marathi
bengali gujarati punjabi odia urdu monday tuesday wednesday thursday friday saturday sunday mr mrs ms dr""".split()) | set(MONTHS)

_MONTH = "(?P<%s>" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b\.?"
_URL = re.compile(r"https?://[^\s<>\"'“”]+|\bwww\.[^\s<>\"'“”]+", re.I)
_DATES = [re.compile(p, re.I) for p in (
    r"(?<![\d.,/-])(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})(?![\d/-])",
    r"(?<![\d.,/-])(?P<d>\d{1,2})[/.-](?P<m>\d{1,2})[/.-](?P<y>\d{4})(?![\d/-])",  # the day first, as in India
    r"(?<![\d.,])(?P<d>\d{1,2})(?:st|nd|rd|th)?(?: of)? " + _MONTH % "w" + r"(?:,? (?P<y>\d{4})\b)?",
    r"\b" + _MONTH % "w" + r" (?P<d>\d{1,2})(?:st|nd|rd|th)?\b(?![:.,]?\d)(?:,? (?P<y>\d{4})\b)?",
    r"\b" + _MONTH % "w" + r",? (?P<y>\d{4})\b")]
_CLOCK = re.compile(r"(?<![\d.,:])(?P<h>\d{1,2})(?:[:.](?P<n>\d{2}))? ?(?P<half>[ap])\.?m\b\.?|(?<![\d.,:])(?P<h2>\d{1,2}):(?P<n2>\d{2})(?![\d:])", re.I)
_UNIT = r"(?P<times>" + "|".join(sorted(TIMES, key=len, reverse=True)) + r")\b"
_ONES = "(?:" + "|".join(SMALL) + r")\b"
_BELOW = rf"(?:(?:{'|'.join(TENS)})\b(?:[ -]{_ONES})?|{_ONES})"
_SPELLED = rf"(?:(?:{_ONES}|a) hundred\b(?:(?: and)? {_BELOW})?|{_BELOW})"
_PARTS = re.compile(r"\b(?:half|halves|halved|halving|doubl(?:e|es|ed|ing)|tripl(?:e|es|ed|ing)|twice|thrice|(?:a|one|two|three) (?:thirds?|quarters?|fifths?)|dozens?)\b", re.I)
_RANGE = re.compile(r" ?(?:-|–|—|to\b) ?₹? ?")
_NUMBER = re.compile(
    r"(?P<coin>₹|\$|€|£|\b(?:rs\.?|inr|usd|eur)(?=[ \d]))? ?(?<![\w.,])(?P<n>\d+(?:,\d+)*(?:\.\d+)?|" + _SPELLED + r")"
    r"(?:(?:st|nd|rd|th)\b)?(?: ?" + _UNIT + r")?(?: ?(?P<share>%|per ?cent\b|percent\b)|(?P<fold>x\b| times\b)| (?P<coin2>rupees?|dollars?)\b)?(?![^\W_])", re.I)
_QUOTE = re.compile(r"“([^“”]{12,})”|\"([^\"\n]{12,})\"|«([^«»]{12,})»")
_NAME = re.compile(r"[^\W\d_][\w'’&.-]*(?: (?:of|and|&|de|van|bin) (?=[A-Z])| (?=[A-Z]))?")
# letters with the marks that Indian scripts write above, below and beside them
_WORD = re.compile(r"[^\W_](?:[^\W_]|[\u0900-\u0dff\u200c\u200d'’])*")
LEAST_WORDS = 12  # a shorter paragraph is not judged for copying: common phrases would be caught
COPIED = 0.6      # so much of a paragraph in the source's word pairs: reworded, not written
CLOSE = 0.4       # from here on a person is asked to compare the two
RUN = 12          # or so many of the source's words in a row


def plain(text: str) -> str:
    """The same letters and digits however they were typed: १२ and 12, one kind of space."""
    text = re.sub(r"\n\s*\n", "\n\n", unicodedata.normalize("NFC", str(text or ""))).replace("\u200b", "").replace("’", "'")
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() and unicodedata.category(c) == "Nd" else c for c in text)
    return re.sub(r"[^\S\n]+", " ", text)


def link(url: str) -> str:
    """The address without what changes nothing about the page: https, www, a last slash, marks for counting clicks."""
    url = url.rstrip(".,;:!?)]}'*")
    p = urlsplit(url if "://" in url else "https://" + url)
    asked = urlencode([(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid", "igsh")])
    return p.netloc.lower().removeprefix("www.") + p.path.rstrip("/") + ("?" + asked if asked else "")


def _cut(text: str, spans: list) -> str:
    """The text with those places blanked, so that no other rule reads them again."""
    parts, at = [], 0
    for a, b in spans:
        parts += [text[at:a], " " * (b - a)]
        at = b
    return "".join(parts) + text[at:]


def facts(text: str) -> list[dict]:
    """[{kind, words, value, at}] of a text: links, dates, times and numbers. ``text`` comes from plain()."""
    got, spans = [], []

    def note(kind, m, value):
        got.append({"kind": kind, "words": m.group().strip(), "value": value, "at": m.start() + len(m.group()) - len(m.group().lstrip())})
        spans.append(m.span())

    for m in _URL.finditer(text):
        try:
            note("link", m, link(m.group()))
        except ValueError:  # brackets that are no address
            note("link", m, m.group())
    text = _cut(text, spans)
    for pattern in _DATES:
        spans.clear()
        for m in pattern.finditer(text):
            g = m.groupdict()
            if g.get("w") in ("may", "march"):  # "they may 12 times try" is no date
                continue
            month = MONTHS[g["w"].lower()] if g.get("w") else int(g["m"])
            day = int(g["d"]) if g.get("d") else None
            if month <= 12 and (day is None or 1 <= day <= 31):
                note("date", m, (int(g["y"]) if g.get("y") else None, month, day))
        text = _cut(text, spans)
    spans.clear()
    for m in _CLOCK.finditer(text):
        hour, minute = int(m["h"] or m["h2"]), int(m["n"] or m["n2"] or 0)
        if hour < 25 and minute < 60:
            hour = hour % 12 + 12 * (m["half"].lower() == "p") if m["half"] else hour
            note("time", m, (hour, minute))
    text, ends = _cut(text, spans), []
    for m in _NUMBER.finditer(text):
        word = m["n"].lower()
        kind = "share" if m["share"] else "fold" if m["fold"] else COINS.get((m["coin"] or m["coin2"] or "").lower(), "number")
        spelled = not word[0].isdigit()
        value = _said(word) if spelled else float(word.replace(",", ""))
        value = round(value * TIMES.get((m["times"] or "").lower(), 1), 6)
        got.append({"kind": kind, "words": m.group().strip(), "value": value, "at": m.start("n"),
                    "spelled": spelled and value < 20 and not (m["times"] or m["share"] or m["fold"])})
        ends.append((m, got[-1]))
    for (m, one), (n, two) in zip(ends, ends[1:]):  # in "7-18%" and "₹5-7 lakh" both numbers have what stands beside one of them
        if _RANGE.fullmatch(text[m.end():n.start("n")]):
            if n["times"] and not m["times"]:
                one["value"] = round(one["value"] * TIMES[n["times"].lower()], 6)
            if one["kind"] == "number" != two["kind"]:
                one["kind"], one["words"] = two["kind"], text[one["at"]:n.end()].strip()
            elif two["kind"] == "number" != one["kind"] and one["kind"] not in ("share", "fold"):
                two["kind"] = one["kind"]
    return got


def _said(words: str) -> float:
    """The value of a number written in words, below 1,000."""
    total = 0
    for w in re.split(r"[ -]+", words):
        total = max(total, 1) * 100 if w == "hundred" else total + (SMALL.get(w) or TENS.get(w) or 0)
    return total


def _same(fact: dict, other: dict) -> bool:
    if fact["kind"] == "date":
        if other["kind"] == "date":  # the source may say more, not less
            return all(a is None or a == b for a, b in zip(fact["value"], other["value"]))
        return False
    if fact["kind"] == "number" and other["kind"] == "date":  # "in 2026", where the source has the whole date
        return fact["value"] == other["value"][0]
    return fact["kind"] == other["kind"] and fact["value"] == other["value"]


def _sentence(text: str, at: int) -> str:
    a = max((text.rfind(e, 0, at) + len(e) for e in ("\n", ". ", "! ", "? ", "। ") if e in text[:at]), default=0)
    ends = [i for i in (text.find(e, at) for e in ("\n", ". ", "! ", "? ", "। ")) if i >= 0]
    out = text[a:min(ends) + 1 if ends else len(text)].strip()
    return out if len(out) <= 200 else out[:199].rstrip() + "…"


def names(text: str) -> tuple[list[tuple[str, int, bool]], list[str]]:
    """([(a name, where, whether it starts a sentence)], lines written With Capitals, where names can't be told apart)."""
    got, skipped, at = [], [], 0
    for line in text.split("\n"):
        words = re.findall(r"[^\W\d_][\w'-]*", line)
        long = [w for w in words if len(w) > 3]
        if len(long) >= 3 and sum(w[0].isupper() for w in long) > 0.7 * len(long):
            skipped.append(line.strip())
        else:
            i = 0
            while m := _NAME.search(line, i):
                i = m.end()
                if not m.group()[0].isupper() or (m.start() and re.match(r"[\w#@]", line[m.start() - 1])):
                    continue
                a, b, last = m.start(), m.end(), m.group().rstrip()
                while line[b - 1] == " " and not (last.endswith(".") and len(last) > 4) and (n := _NAME.match(line, b)) and n.group()[0].isupper():
                    b, last = n.end(), n.group().rstrip()  # "K. Rao" and "Prof. Rao" go on, "to Delhi. Rao" doesn't
                i = b
                before = a - 1
                while before >= 0 and not (line[before].isalnum() or line[before] in ".!?।:"):
                    before -= 1
                got.append((line[a:b].strip(" .'-&"), at + a, before < 0 or not line[before].isalnum()))
        at += len(line) + 1
    return got, skipped


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n|\n(?=\s*(?:[-*•]|\d+[.)])\s)", text) if p.strip()]


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def likeness(mine: list[str], theirs: list[str]) -> tuple[float, bool, int, int]:
    """(share of my words that stand beside the same neighbour in one place of theirs; whether RUN words in a row are the same;
    where that place is: from, to)"""
    pairs, size = list(zip(mine, mine[1:])), 2 * len(mine)
    runs = {tuple(mine[i:i + RUN]) for i in range(len(mine) - RUN + 1)}
    for i in range(len(theirs) - RUN + 1):
        if tuple(theirs[i:i + RUN]) in runs:
            return _share(pairs, set(zip(theirs[i:i + size], theirs[i + 1:i + size]))), True, i, i + RUN
    best = (0.0, False, 0, 0)
    for a in range(0, max(len(theirs) - len(mine), 0) + 1, max(len(mine) // 2, 1)):
        near = set(zip(theirs[a:a + size], theirs[a + 1:a + size]))
        best = max(best, (_share(pairs, near), False, a, a + size))
    return best


def _share(pairs: list[tuple], near: set[tuple]) -> float:
    same = [p in near for p in pairs]
    return sum(a or b for a, b in zip([False, *same], [*same, False])) / len(same or [1])


class SourceCheckStep(StepType):
    name = "source.check"
    side_effect = "pure"
    params = {"text": {"type": "string", "required": True}, "sources": {"type": "list", "required": True}, "facts": {"type": "any"}}
    description = ("Hold a draft against its saved sources before a person reads it. sources: a list of {name, link, text}. facts: "
                   "the company's own approved facts and names (a text or a list of texts). Finds numbers, dates, times, names, links and "
                   "quoted words that stand in no source, and paragraphs in a source's own wording. Outputs ok, problems (sentences for the "
                   "writer), missing, found (each fact with the words of the source around it), copied (with the source's link) and "
                   "not_checked. ok does not mean true: whether the source says it about the same thing, a reader checks with found.")

    def run(self, ctx, p):
        text, sources = plain(p["text"]), []
        for n, s in enumerate(p["sources"] or [], 1):
            s = s if isinstance(s, dict) else {"text": s}
            sources.append({"name": str(s.get("name") or s.get("link") or f"source {n}"), "link": str(s.get("link") or ""), "text": plain(s.get("text"))})
        own = p.get("facts") or []
        own = plain("\n".join(map(str, own)) if isinstance(own, list) else own)
        if not text.strip():
            return {"ok": False, "problems": ["The text is missing."], "missing": [], "found": [], "copied": [], "not_checked": []}
        shelf = [{"name": "the company's approved facts", "link": "", "text": own}, *sources]
        missing, found, unsure = self._facts(text, shelf)
        copied, near = self._copied(text, sources)
        unsure += near
        wrong = [f"{m['what']} stands in none of the saved sources: \"{m['sentence']}\"" for m in missing]
        wrong += [f"This paragraph is worded like {c['source']}{' (' + c['link'] + ')' if c['link'] else ''}: \"{c['paragraph'][:80].rstrip()}…\" "
                  "Write it in your own words, or quote it." for c in copied]
        return {"ok": not wrong, "problems": wrong, "missing": missing, "found": found, "copied": copied, "not_checked": unsure}

    @staticmethod
    def _facts(text, shelf):
        missing, found, unsure, seen, maybe = [], [], [], set(), []
        for s in shelf:
            s["facts"], s["low"] = facts(s["text"]), " ".join(_words(s["text"]))
            if s["link"]:
                s["facts"] += [{**f, "at": None} for f in facts(s["link"]) if f["kind"] == "link"]

        def settle(kind, what, at, hit):
            if (kind, what.lower()) in seen:
                return
            seen.add((kind, what.lower()))
            if hit:
                s, place = hit
                found.append({"kind": kind, "what": what, "source": s["name"], "link": s["link"],
                              "quote": _sentence(s["text"], place) if place is not None else s["link"]})
            else:
                missing.append({"kind": kind, "what": what, "sentence": _sentence(text, at)})

        text = re.sub(r"(?m)^(\s*)(\d{1,2})[.)](?=\s)", lambda m: m[1] + " " * (len(m[2]) + 1), text)  # the numbers of a list
        for f in facts(text):
            hit = next(((s, o["at"]) for s in shelf for o in s["facts"] if _same(f, o)), None)
            if hit or not f.get("spelled"):  # "two things to know" is a way of speaking
                settle(f["kind"], f["words"], f["at"], hit)

        def has(words):
            for s in shelf:
                if (" " + " ".join(words) + " ") in f" {s['low']} ":
                    first = re.search(r"\W+".join(map(re.escape, words)), s["text"], re.I)
                    return s, first.start() if first else 0
            return None

        for m in _QUOTE.finditer(text):
            words = _words(m[1] or m[2] or m[3])
            if len(words) > 3:
                settle("quote", m.group(), m.start(), has(words))
        called, capitals = names(_cut(text, [m.span() for m in _URL.finditer(text)]))
        low = {w for w in _WORD.findall(text) if w.islower()}
        for name, at, starts in called:
            words = _words(name)
            while words and (words[0] in PLAIN or (starts and words[0] in low)):
                words, starts = words[1:], False
                name = name.partition(" ")[2]
            while words and words[-1] in PLAIN:
                words, name = words[:-1], name.rpartition(" ")[0]
            if starts and len(words) > 2 and not has(words) and has(words[1:]):  # "Phone Asha Rao"
                words, name = words[1:], name.partition(" ")[2]
            if len(name) < 4 and re.search(r"\d", name):  # B2B, H1
                continue
            if starts and len(words) == 1 and not has(words):
                maybe.append(name)
            if words and not (starts and len(words) == 1 and not has(words)):  # the first word of a sentence always has a capital
                settle("name", name, at, has(words))
        if maybe:
            unsure.append("Words that start a sentence and may be names: " + ", ".join(dict.fromkeys(maybe[:12])))
        parts = list(dict.fromkeys(m.group().lower() for m in _PARTS.finditer(text)))
        if parts:
            unsure.append("Amounts said without a number: " + ", ".join(parts[:12]))
        if capitals:
            unsure.append("Names in lines where nearly every word has a capital: " + "; ".join(f'"{c[:80]}"' for c in capitals[:5]))
        if re.search(r"[\u0600-\u06ff\u0900-\u0dff]", text):
            unsure.append("Names in scripts without capital letters.")
        if any(f.get("spelled") for f in facts(text)):
            unsure.append("Numbers below twenty written as words, unless a source has them too.")
        return missing, found, unsure

    @staticmethod
    def _copied(text, sources):
        out, near = [], []
        ready = [(s, _words(s["text"])) for s in sources]
        for para in _paragraphs(_QUOTE.sub(" ", text)):  # words in quotation marks are quoted, not copied
            mine = _words(para)
            if len(mine) < LEAST_WORDS:
                continue
            closest = (CLOSE, None)
            for s, theirs in ready:
                share, run, a, b = likeness(mine, theirs)
                if share >= COPIED or run:
                    out.append({"paragraph": para, "source": s["name"], "link": s["link"], "share": round(share, 2), "theirs": " ".join(theirs[a:b])})
                    break
                closest = max(closest, (share, s["name"]), key=lambda x: x[0])
            else:
                if closest[1]:
                    near.append(f"Close to the wording of {closest[1]}, a person compares them: \"{para[:80].rstrip()}…\"")
        return out, near
