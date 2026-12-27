"""Reads a day and time out of a short chat message, with plain rules and no AI.

    read("tomorrow 4 pm", now, hours)      -> tomorrow at 16:00
    read("kal shaam 5 baje", now, hours)   -> the same in Hinglish
    read("friday after 3", now, hours)     -> Friday, from 15:00, not exact, so offer times instead of booking

When a message could mean two things it is never ``exact``. All times are Indian time.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass

from .replies import negative_word

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class Hours:
    """When interviews may happen. Days: Monday is 0. Times are minutes after midnight."""
    days: tuple[int, ...] = (0, 1, 2, 3, 4, 5)
    opens: int = 10 * 60
    closes: int = 18 * 60
    holidays: tuple[str, ...] = ()  # "2026-12-25"

    def open_on(self, day: dt.date) -> bool:
        return day.weekday() in self.days and day.isoformat() not in self.holidays


@dataclass
class Wish:
    day: dt.date | None = None
    minute: int | None = None  # after midnight
    until: int | None = None
    exact: bool = False
    now: bool = False

    @property
    def empty(self) -> bool:
        return self.day is None and self.minute is None and self.until is None and not self.now


_DAYS = ("mon(?:day)?", "tue(?:s|sday)?", "wed(?:nesday)?", "thu(?:r|rs|rsday)?", "fri(?:day)?", "sat(?:urday)?", "sun(?:day)?")
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_REFUSES = re.compile(r"\b(not|no|can'?t|cannot|won'?t|don'?t|isn'?t|nahi+n?|mat|except|unless|busy)\b")
_LOOSE = re.compile(r"\b(after|before|around|about|between|by|till|until|from|onwards?|maybe|or|baad|pehle)\b")
_BEFORE = re.compile(r"\b(before|by|till|until|pehle)\b")
_NOW = re.compile(r"\b(right now|now|abhi|immediately)\b")
_PARTS = ((re.compile(r"\b(morning|subah)\b"), 0, 12 * 60), (re.compile(r"\b(afternoon|dopahar)\b"), 12 * 60, 16 * 60),
          (re.compile(r"\b(evening|shaam|sham|tonight)\b"), 16 * 60, 21 * 60))
_TIME = re.compile(r"(?<![\d.:/])(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\b\.?|p\.?m\b\.?|baje\b|o'?\s?clock\b)?"
                   r"(?![\d/]|\s*(?:min|hour|hr|day|week|people|times|ghant|din))")
_LEAD = re.compile(r"(?:\b(?:at|around|about|by|after|before|till|until|from|between|or|to|and)|-)\s*$")
_IN = re.compile(r"\b(?:in|after)\s+(\d{1,3}|an?|half an?)\s*(min(?:ute)?s?|h(?:ou)?rs?)\b|\b(\d{1,2})\s*ghante?\s*(?:baad|mein|me)\b")


def read(text: str, now: dt.datetime, hours: Hours = Hours()) -> Wish:
    t = " " + "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text.lower().replace("’", "'")) + " "
    # A recognisable hour in an unreadable sentence is not agreement to a date.
    # Translate only explicit day tokens for this parser, never a customer's stored message.
    if negative_word(t):
        return Wish()
    t = re.sub(r"(?<!\S)(?:आज|ఈరోజు|నేడు|இன்று|ಇಂದು|ഇന്ന്|আজ|આજે|ਅੱਜ)(?=\s|[,!?.।])", "today", t)
    t = re.sub(r"(?<!\S)(?:రేపు|repu|நாளை|ನಾಳೆ|നാളെ|उद्या|আগামীকাল|આવતીકાલે)(?=\s|[,!?.।])", "tomorrow", t)
    t = t.replace("।", " ")
    if re.search(r"[\u0900-\u0dff]", t):
        return Wish()
    today = now.date()
    refuses = bool(_REFUSES.search(t))

    m = _IN.search(t)
    if m:
        n = m.group(1) or m.group(3)
        count = 0.5 if n.startswith("half") else 1 if n in ("a", "an") else int(n)
        minutes = count if (m.group(2) or "h").startswith("min") else count * 60
        then = now + dt.timedelta(minutes=minutes)
        return Wish(then.date(), then.hour * 60 + then.minute, exact=not refuses)

    days: list[dt.date] = []
    loose = False
    by_weekday = False

    def take(pattern: str) -> list[re.Match]:
        nonlocal t
        found = list(re.finditer(pattern, t))
        t = re.sub(pattern, " ~ ", t)
        return found

    def dated(day: int, month: int, year: int | None = None) -> None:
        try:
            d = dt.date(year or today.year, month, day)
            if d < today and year is None:
                d = d.replace(year=today.year + 1)
            days.append(d)
        except ValueError:
            pass

    if take(r"\b(?:day after tomorrow|parso+n?)\b"):
        days.append(today + dt.timedelta(days=2))
    if take(r"\b(?:tomorrow|tomorow|tommorow|tommorrow|tmrw?|kal)\b"):
        days.append(today + dt.timedelta(days=1))
    if take(r"\b(?:today|aaj)\b"):
        days.append(today)
    if take(r"\b(?:next week|agle hafte)\b"):
        days.append(today + dt.timedelta(days=7 - today.weekday()))
        loose = True
    for m in take(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b"):
        year = int(m.group(3)) if m.group(3) else None
        dated(int(m.group(1)), int(m.group(2)), year + 2000 if year and year < 100 else year)
    for m in take(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?{_MONTH}\b"):
        dated(int(m.group(1)), _MONTHS.index(m.group(2)) + 1)
    for m in take(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*(?:[:.]\d|am|pm))"):
        dated(int(m.group(2)), _MONTHS.index(m.group(1)) + 1)
    for m in take(r"\b(\d{1,2})(?:st|nd|rd|th)\b"):
        first = today.replace(day=1)
        for _ in range(3):
            try:
                d = first.replace(day=int(m.group(1)))
            except ValueError:
                d = None
            if d and d >= today:
                days.append(d)
                break
            first = (first + dt.timedelta(days=32)).replace(day=1)
    for i, name in enumerate(_DAYS):
        for m in take(rf"\b(next\s+)?{name}\b"):
            ahead = (i - today.weekday()) % 7
            if m.group(1):
                ahead = 7 - today.weekday() + i
            else:
                by_weekday = True
            days.append(today + dt.timedelta(days=ahead))

    part = next(((lo, hi) for p, lo, hi in _PARTS if p.search(t)), None)
    minutes: list[int] = []
    bare: list[int] = []
    for m in _TIME.finditer(t):
        h, mm, tail = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
        if h > 23 or mm > 59:
            continue
        if tail == "pm" and h < 12:
            h += 12
        elif tail == "am":
            h %= 12
        elif tail not in ("am", "pm") and h < 12:
            in_hours = hours.opens <= h * 60 + mm < hours.closes
            if part:
                h += 12 if part[0] >= 12 * 60 else 0
            elif not in_hours and (hours.opens <= (h + 12) * 60 + mm < hours.closes or h < 8):
                h += 12
        clear = m.group(2) or tail or _LEAD.search(t[:m.start()])
        (minutes if clear else bare).append(h * 60 + mm)
    if re.search(r"\bnoon\b", t):
        minutes.append(12 * 60)
    # a number on its own is a time only next to a day ("friday 4") or when it is the whole message ("4")
    if not minutes and len(bare) == 1 and (days or part or re.fullmatch(r"\s*\d{1,2}\s*", t)):
        minutes = bare

    if not days and not minutes and not part:
        return Wish(now=bool(_NOW.search(t)) and not refuses)
    day = days[0] if days else None
    if not minutes and part:
        return Wish(day, part[0], part[1])
    minute = min(minutes) if minutes else None
    if by_weekday and day == today and minute is not None and minute <= now.hour * 60 + now.minute:
        day += dt.timedelta(days=7)
    if minute is not None and _BEFORE.search(t) and len(minutes) == 1:
        return Wish(day, None, minute)
    exact = len(set(minutes)) == 1 and len(set(days)) <= 1 and not (loose or refuses or _LOOSE.search(t))
    return Wish(day, minute, exact=exact)


def clock_text(minute: int) -> str:
    h, m = divmod(minute, 60)
    return f"{(h - 1) % 12 + 1}:{m:02d} {'am' if h < 12 else 'pm'}"


def when_text(t: float) -> str:
    d = dt.datetime.fromtimestamp(t, IST)
    return f"{d:%a} {d.day} {d:%b}, {clock_text(d.hour * 60 + d.minute)}"
