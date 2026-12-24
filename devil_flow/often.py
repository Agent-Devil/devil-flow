"""How often something comes back, read from what somebody wrote, with plain rules and no AI.

    how_often("every Monday and Thursday")  -> ({"week": [0, 3]}, False)
    how_often("5th of every month")         -> ({"month": 5}, False)
    how_often("every two weeks")            -> (None, True)     it comes back, but this isn't something we can do
    how_often("on Monday")                  -> (None, False)    once

Monday is 0. The 31st means the last day in a shorter month. All days are Indian days.
"""
from __future__ import annotations

import calendar
import datetime as dt
import re

from .discovery.when import IST

_NAMES = (r"mon(?:day)?s?|somvar|somwar", r"tue(?:s|sday)?s?|mangalvar|mangalwar", r"wed(?:nesday)?s?|budhvar|budhwar", r"thu(?:rs|rsday)?s?|guruvar|guruwar",
          r"fri(?:day)?s?|shukravar|shukrawar", r"sat(?:urday)?s?|shanivar|shaniwar", r"sun(?:day)?s?|ravivar|raviwar")
ANY_DAY = _ANY = "|".join(_NAMES)
_EVERY = r"\b(?:every|each|har)\s+"
_DAYS = re.compile(rf"{_EVERY}((?:{_ANY})\b(?:(?:\s*(?:,|and|&|aur)\s*)+(?:every\s+)?(?:{_ANY})\b)*)", re.I)
_PLURAL = re.compile(r"\bon\s+((?:mon|tues|wednes|thurs|fri|satur|sun)days)\b", re.I)
_DAILY = re.compile(rf"{_EVERY}(?:day|din|morning|evening|afternoon|night|subah|shaam)\b|\b(?:daily|roz|rozana)\b", re.I)
_WEEKDAYS = re.compile(rf"{_EVERY}weekday\b|\bon weekdays\b", re.I)
_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:day\s+)?of\s+(?:every|each)\s+month\b|{_EVERY}month\s+(?:on|by)\s+(?:the\s+)?(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)
_LAST = re.compile(r"\blast day of (?:every|each|the)\s+month\b|\b(?:every|each) month end\b", re.I)
_AGAIN = re.compile(rf"{_EVERY}(?!one\b|body\b|thing\b)|\b(?:weekly|monthly|yearly|quarterly|fortnightly|alternate|hourly|regularly)\b", re.I)
_SOME = re.compile(r"\b(?:every|each)\s+(?:other|second|two|three|\d+)\b|\b(?:except|but not|alternate|fortnightly|or)\b", re.I)
_MONTHS = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
_CLOCK = r"\d{1,2}(?:[:.]\d\d)?\s*(?:am\b|pm\b|a\.m|p\.m|baje\b|o'?\s?clock\b)"
# it doesn't go on for ever, or it is on more days than the rule would say
_LIMITED = re.compile(rf"\b(?:until|till|up ?to)\b(?!\s*{_CLOCK})|\b(?:starting|beginning)\b|\bfrom\s+(?:next|this|today|tomorrow|now|\d|{_ANY}\b|{_MONTHS})|"
                      rf"\bfor\s+(?:the\s+)?(?:next\s+)?(?:\w+\s+)?(?:days|weeks|months|years?|month)\b|\b(?:in|during|through)\s+{_MONTHS}|"
                      r"\d(?:st|nd|rd|th)?\s*(?:,|and|&|aur|-)\s*(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:every|each)|\d(?:st|nd|rd|th)\s*(?:,|and|&|aur)\s*(?:the\s+)?\d", re.I)
_EVERY_NTH = re.compile(r"\b(?:every|each)\s+\d{1,2}(?:st|nd|rd|th)\b", re.I)


# it comes back, but on no day that we know: "twice a week", "Mondays"
_SOMEHOW = re.compile(r"\b(?:once|twice|thrice|times)\s+(?:in\s+)?(?:a|an|every|each|per)\s+(?:day|week|month|year|quarter)\b|\bper\s+(?:day|week|month|year)\b|"
                      r"\b(?:mon|tues|wednes|thurs|fri|satur|sun|week)days\b", re.I)


def weekdays_in(words: str) -> set[int]:
    return {i for i, name in enumerate(_NAMES) if re.search(rf"\b(?:{name})\b", words, re.I)}


def how_often(words: str) -> tuple[dict | None, bool]:
    """(the rule, is it unclear)."""
    comes_back = bool(_AGAIN.search(words) or _DAILY.search(words) or _PLURAL.search(words) or _WEEKDAYS.search(words) or _LAST.search(words)
                      or _EVERY_NTH.search(words))
    if not comes_back:
        return None, bool(_SOMEHOW.search(words))
    found = []
    m = _DAYS.search(words) or _PLURAL.search(words)
    if m:
        found.append({"week": [i for i, name in enumerate(_NAMES) if re.search(rf"\b(?:{name})\b", m[1], re.I)]})
    elif _DAILY.search(words):
        found.append({"week": list(range(7))})
    if _WEEKDAYS.search(words):
        found.append({"week": [0, 1, 2, 3, 4]})
    m = _MONTH.search(words)
    if m and 1 <= int(m[1] or m[2]) <= 31:
        found.append({"month": int(m[1] or m[2])})
    if _LAST.search(words):
        found.append({"month": 31})
    named = weekdays_in(words)
    more = named - set(found[0].get("week", [])) if len(found) == 1 else set()  # "every Monday morning and Thursday evening"
    if len(found) == 1 and not (more or _SOME.search(words) or _LIMITED.search(words) or _EVERY_NTH.search(words) or re.search(r"\b(?:once|twice|thrice|times)\s+(?:a|an|per)\b", words, re.I)):
        return found[0], False
    # "every" may be about the things and not the days: "check every shelf". With nothing about time next to it, it is once
    about_time = found or _SOMEHOW.search(words) or _EVERY_NTH.search(words) or re.search(rf"{_EVERY}(?:\w+\s+)?(?:day|week|month|year|hour|quarter|hafte|mahine|{_ANY})s?\b|"
                                    r"\b(?:weekly|monthly|yearly|quarterly|fortnightly|alternate|hourly|regularly)\b", words, re.I)
    return None, bool(about_time)


def checked(rule) -> dict:
    """The rule as we keep it, or ValueError."""
    if isinstance(rule, dict) and set(rule) == {"week"} and isinstance(rule["week"], list) and rule["week"] and all(
            type(d) is int and 0 <= d <= 6 for d in rule["week"]):
        return {"week": sorted(set(rule["week"]))}
    if isinstance(rule, dict) and set(rule) == {"month"} and type(rule["month"]) is int and 1 <= rule["month"] <= 31:
        return rule
    raise ValueError("choose the days of the week, or a day of the month")


def falls_on(rule: dict, day: dt.date) -> bool:
    if "week" in rule:
        return day.weekday() in rule["week"]
    return day.day == min(rule["month"], calendar.monthrange(day.year, day.month)[1])


def next_day(rule: dict, first: dt.date) -> dt.date:
    """The first such day, from `first` on."""
    return next(d for d in (first + dt.timedelta(days=i) for i in range(32)) if falls_on(rule, d))


def at(day: dt.date, minute: int | None) -> float:
    """That minute of the day in India; without one, the last second of it."""
    start = dt.datetime.combine(day, dt.time(), IST)
    return (start + (dt.timedelta(minutes=minute) if minute is not None else dt.timedelta(days=1, seconds=-1))).timestamp()
