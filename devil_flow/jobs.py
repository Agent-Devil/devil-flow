"""A job for a colleague, from one sentence.

    POST /jobs/read   {words} or {room_id, n}          -> {drafts, read_by, people}   nothing is started or kept
                      {sound}                          the same, with `heard`: a voice note (listening.py), not kept either
    POST /jobs        {who, what, due_at?, points?, photo?, send_id} -> {case_id, created}   the person has looked at it

"Ravi, send the new photos to the shop by Friday" becomes a draft: who, what and until when. Whoever wrote it checks the
draft and starts it. From then on it is an ordinary case of the flow quick_job, so the due date, the reminder, "I need
another day", "I can't" and handing it on are the ones every task has (duties.py). When the colleague is done, whoever
asked looks at it and says that it is fine, or what is still missing. Nobody is ranked by how often work came back.

A draft never guesses. If it isn't clear who should do it, `who` is empty and `maybe` holds the people who were named.
If a time could mean two things, `due_at` is empty. For "every Monday by 11 am", `often` and `minute` are filled in instead, and the page
sends the draft to POST /repeats (repeats.py). `unsure` lists what the person should look at. The date is worked
out by plain rules also when the AI has read the sentence. `said` is the sentence itself, to show beside the draft.

`points` and `photo` are what the colleague must tick and show before the job counts as done (points.py). A page that knows
them sends `points: true` with the words; then a list at the end of the message comes back as the draft's `points`.

A job is no way around a yes for money. `money` is true where the sentence is about paying: the page offers the request
for money instead (spend_request), and POST /jobs refuses it. Rules can be talked around, but a job moves no money anyway.

Reading a draft shows only what the reader may read anyway: their own words, or a message in a room of theirs. A job
from a message goes on record with the words of the draft, and the record can't forget. `outside` is true when the
colleague doesn't read that room, so that nobody passes something on without noticing.
"""
from __future__ import annotations

import calendar
import datetime as dt
import re

from . import listening, points as to_tick
from .discovery.when import IST, Wish, read
from .often import ANY_DAY, how_often, weekdays_in
from .rooms import staff, text
from .sight import person

FLOW = "quick_job"
LONGEST = 500
FARTHEST = 366 * 86400
HALF_A_YEAR = 183 * 86400

_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b")
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
# a number is part of a time only with one of these behind it; "send 12 photos by Friday" is not about 12 o'clock
_PLAIN_NUMBER = re.compile(r"(?<![\d/:.])\d+(?![\d/:]|\.\d|(?:st|nd|rd|th)\b|\s*(?:a\.?m\b|p\.?m\b|baje\b|o'?\s?clock\b|min|hour|hr|ghant|"
                           rf"(?:of\s+)?{_MONTH}))", re.I)
_MONTH_FIRST = re.compile(rf"\b{_MONTH}\s+\d{{1,2}}\b", re.I)
_A_DATE = re.compile(rf"(?<![\d/])\d{{1,2}}(?:/\d{{1,2}}(?:/\d{{2,4}})?(?![\d/])|(?:st|nd|rd|th)?\s*(?:of\s+)?{_MONTH})|\b{_MONTH}\s+\d{{1,2}}\b", re.I)
_ISO = re.compile(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b")
_DASHED = re.compile(r"(?<![\d.-])(\d{1,2})[-.](\d{1,2})[-.](\d{4}|\d{2})(?![\d.-]*\d)")
_NUMBERS = {w: n for n, words in enumerate(("a an one ek", "two do", "three teen", "four char", "five paanch", "six", "seven", "eight", "nine", "ten"), 1) for w in words.split()}
_N = rf"(?P<n>\d{{1,3}}|{'|'.join(_NUMBERS)})"
_AHEAD = (re.compile(rf"\b(?:in|within)\s+(?:the\s+next\s+)?{_N}\s+(?P<unit>days?|weeks?|hours?|hrs?|min(?:ute)?s?)\b(?:\s+time\b)?", re.I),
          re.compile(rf"\b{_N}\s+(?P<unit>din|ghant[ae]|minute?)\s+(?:mein|me|main)\b", re.I))
_END_OF_MONTH = re.compile(r"\b(?:the\s+)?(?:month[\s-]end|end of (?:the |this )?month)\b", re.I)
_END_OF_DAY = re.compile(r"\b(?:eod|end of (?:the |this )?day)\b", re.I)
# words for time that are no moment by themselves
_TIMELY = re.compile(r"\b(?:soon|later|asap|urgent(?:ly)?|jaldi|weekend|(?:by|before|after|until|till|within|for|in|on|next|this|end of)\s+(?:\w+\s+){0,2}"
                     r"(?:days?|weeks?|months?|years?|quarters?|hours?|minutes?|hafte|mahine)|in a (?:few|couple)|eow|eom|"
                     r"(?:by|before|on|until|till|for|after)\s+(?:the\s+)?(?:christmas|xmas|new year|diwali|deepavali|holi|eid|dussehra|dasara|pongal|sankranti|ugadi|onam|navratri|durga puja|"
                     r"ganesh chaturthi|republic day|independence day|easter|lunch|dinner|breakfast|closing|opening))\b", re.I)
_LOOSE_DAY = re.compile(r"\b(?:next week|agle hafte)\b", re.I)
# "by 5": morning, evening or the fifth?
_BARE_HOUR = re.compile(r"\b(?:by|before|at|till|until|around)\s+\d{1,2}\b(?![:/-]?\d|\.\d|/|-\d|\s*(?:a\.?m\b|p\.?m\b|baje\b|o'?\s?clock\b|st\b|nd\b|rd\b|th\b|(?:of\s+)?" + _MONTH + "))", re.I)
_A_DAY = rf"(?:{ANY_DAY}|today|tomorrow|tmrw?|aaj|kal|parso+n?|day after tomorrow|\d{{1,2}}(?:/\d{{1,2}}(?:/\d{{2,4}})?|(?:st|nd|rd|th)\b|\s+{_MONTH})|{_MONTH}\s+\d)"
_BEFORE = re.compile(r"\b(?:before|pehle)\b", re.I)
_BEFORE_A_DAY = re.compile(rf"\bbefore\s+(?:the\s+|next\s+|this\s+)?{_A_DAY}|{_A_DAY}\s+(?:se|ke)\s+pehle\b", re.I)
_UNIT = r"(?:days?|din|weeks?|hafte|months?|mahine|years?|quarters?|hours?|hrs?|ghant[ae]|min(?:ute)?s?)"
# "two days before Friday", but "the day before Friday" is a day we know
_COUNTED_FROM = re.compile(rf"(?<!the day )(?<!the )\b{_UNIT}\s+(?:before|after|from|prior|ahead|pehle|baad)\b", re.I)
# with one of these in it and no date found, somebody meant a time that we can't read
_ABOUT_TIME = re.compile(rf"\b(?!may\b){_MONTH}|\b(?:by|in|until|till|before|from|after|for|next|this|of)\s+may\b|\b{_N}\s+{_UNIT}\b|\b(?:{ANY_DAY}|midnight|tonight)\b|"
                         r"\b(?:by|on|before|until|till)\s+(?:the\s+)?\d{1,3}(?:st|nd|rd|th)\b", re.I)
_NTH_THING = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)\s+(?!(?:of|tak|ko|se|ke|at|by|before|after|or|and|in|for|morning|evening|afternoon)\b|{_MONTH})(?=[^\W\d])", re.I)
_WITH_YEAR = (re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?(?P<m>{_MONTH}),?\s+(?P<y>20\d\d)\b", re.I),
              re.compile(rf"\b(?P<m>{_MONTH})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>20\d\d)\b", re.I))
_TWO_WAYS = re.compile(r"\b(?:or|not|don'?t|except|unless|after|maybe|nahi+n?|mat|baad)\b", re.I)
_ORDER = re.compile(r"^(?:(?:please|pls|hey|hi|hello|ok|so)[\s,]+)*(?:(?:ask|tell|remind|get|can|could|will)\s+)?$", re.I)
_AFTER = re.compile(r"^(?:\s*[,:-]\s*|\s+ko\s+|\s+)(?:(?:please|pls)\s+)?(?:(?:to|will|should|must|has to|needs to|can you|could you|bolo|kaho|bolna)\s+)?(?:(?:please|pls)\s+)?", re.I)
_NEWS = re.compile(r"^\s+(?:is|was|has(?!\s+to\b)|had|said|says|did|came|went|are|and|or|i|we|'s)\b", re.I)
_SUM = r"(?:₹|\brs\b\.?|\binr\b)\s*\d|\d[\d,.]*\s*(?:k\b|rs\b|rupees?\b|rupaye\b|rupaiya\b|lakhs?\b|crores?\b|/-)"
_LABEL = r"(?:list|copy|of|order|invoice|bill|number|no|code|page|room|form|ticket|case|batch|item|part|model|file|version|all|about)\b"
_PAPER = r"(?!\s+(?:slips?|sheets?|list|details|reports?|receipts?|reminders?|proof|screenshot|link|status|copy|history|policy|form|request|box|book|register|counter)\b)"
_PAYING = re.compile(rf"\b(?:send|give|transfer|release|clear|settle|make|do|process|hand over|return|lend|deposit)\s+(?:\w+\s+){{0,4}}?(?:money|cash|payments?|dues|salary|salaries|wages|advance|refunds?){_PAPER}(?![\w])"
                     rf"|\b(?:clear|settle)\s+(?:\w+\s+){{0,3}}?(?:bills?|balance|account){_PAPER}(?![\w])"
                     rf"|\b(?:recharge|top ?up)\b[^.!?\n]{{0,60}}?(?:{_SUM}|\bfor\s+\d{{2,}})"
                     rf"|(?:^|[,.;:!]|\b(?:and|then|please|pls|bhai)\b)\s*(?:refund{_PAPER}|pay(?!\s*(?:attention|heed|a visit|slip|roll|day))|(?:gpay|google pay)(?!\s+(?:is|qr|code|app|machine)))\s+\w"
                     rf"|\b(?:gpay|google pay|phonepe|paytm|upi|neft|imps|rtgs)\b[^.!?\n]{{0,60}}?(?:{_SUM}|\b\d[\d,]{{2,}})"
                     rf"|\b(?:order|book|spend|reimburse|lend)\b[^.!?\n]{{0,60}}?\bfor\s+(?:{_SUM}|\d[\d,]{{3,}})"
                     rf"|\b(?:pay|paying|transfer|buy|purchase|refund(?!\s+of)|(?:send|give)\s+(?:\w+\s+)?(?=₹|rs\b|inr\b|\d))[^.!?\n]{{0,60}}?(?:{_SUM})"
                     rf"|\b(?:pay|clear|settle|deposit)\b[^.!?\n]{{0,60}}?(?:{_SUM}|\b\d[\d,]{{2,}})"
                     # a bare number with nothing counted behind it: "send 5000 to Lotus", but not "send order 5000 to Lotus"
                     rf"|\b(?:send|give|transfer|wire)\s+(?:(?!{_LABEL})\w+\s+){{0,3}}\d[\d,]{{2,}}(?=\s*(?:$|[.!?;,]|(?:to|for|by|now|today|tomorrow|as)\b))"
                     rf"|\d[\d,]{{2,}}\s*(?:bhej|de\s*do|dedo|jama|भेज|दे|जमा|ट्रांसफर)|(?:₹\s*\d|\d\s*(?:रुप|लाख|हज़ार|हजार|करोड़))[^.!?\n]{{0,40}}(?:भेज|दे|जमा|ट्रांसफर)"
                     rf"|\bpais[ae]\b[^.!?\n]{{0,40}}\d|\d[^.!?\n]{{0,20}}\bpais[ae]\b", re.I)
_GREETING = re.compile(r"\bgood\s+(?:morning|afternoon|evening|night)\b", re.I)
_POLITE = re.compile(r"^(?:can|could|will|would)\b|\b(?:can|could|will|would) you\b|\bplease\b|\bpls\b", re.I)
_NOT_TO = re.compile(r"^not to\s+", re.I)
_MYSELF = re.compile(r"^(?:ok[\s,]+)?(?:i'll|i will|i'm going to|i am going to|let me|main|mai|(?:please\s+)?remind me to)\s+", re.I)


def _wish(words: str, now: float) -> tuple[Wish, str]:
    """What when.py reads, and the words it read, without the numbers that are no time."""
    kept = [m.span() for m in _MONTH_FIRST.finditer(words)]
    words = _GREETING.sub(lambda m: " " * len(m[0]), words.replace("’", "'"))
    words = _NTH_THING.sub(lambda m: m[0] if re.search(r"\b(?:by|on|before|until|till)\s+(?:the\s+)?$", words[:m.start()], re.I) else " " * len(m[0]), words)  # "the 3rd floor"
    clean = _PLAIN_NUMBER.sub(lambda m: m[0] if any(a <= m.start() < b for a, b in kept) else " ", words)
    return read(clean, dt.datetime.fromtimestamp(now, IST)), clean


def _dated(words: str, here: dt.datetime) -> tuple[list[dt.date | dt.datetime], str]:
    """The days and moments that when.py doesn't know, and the words without them: "in 2 days", "end of the month"."""
    out: list[dt.date | dt.datetime] = []

    def ahead(m) -> str:
        n, unit = _NUMBERS.get(m["n"].lower()) or int(m["n"]), m["unit"].lower()
        if unit[0] in "dw":  # days, din, weeks
            out.append(here.date() + dt.timedelta(days=n * (7 if unit[0] == "w" else 1)))
        else:
            out.append(here + dt.timedelta(minutes=n * (1 if unit[0] == "m" else 60)))
        return " "

    def month(_) -> str:
        out.append(here.date().replace(day=calendar.monthrange(here.year, here.month)[1]))
        return " "

    def today(_) -> str:
        out.append(here.date())
        return " "

    words = _END_OF_DAY.sub(today, _END_OF_MONTH.sub(month, words))
    for pattern in _AHEAD:
        words = pattern.sub(ahead, words)
    return out, words


def _at_odds(words: str, here: dt.datetime) -> bool:
    """Does it name more than one day? "Saturday 25 December" in a year when that is a Friday, "Monday's list by Friday"."""
    days = {read(m[0], here).day for m in _A_DATE.finditer(words)}
    days |= {read(m[0], here).day for m in re.finditer(r"\b(?:day after tomorrow|parso+n?|tomorrow|tmrw?|kal|today|aaj)\b", words, re.I)}
    named = weekdays_in(words)
    return len(days) > 1 or (named != {next(iter(days)).weekday()} if days and named else len(named) > 1)


def due_in(words: str, now: float) -> tuple[float | None, bool]:
    """(until when, is it unclear) from what somebody wrote at `now`. A day alone means its end, in India. A word for
    time without a sure moment is unclear, and never lost without a word."""
    here = dt.datetime.fromtimestamp(now, IST)
    words = _DASHED.sub(lambda m: f"{m[1]}/{m[2]}/{m[3]}", _ISO.sub(lambda m: f"{m[3]}/{m[2]}/{m[1]}", words))
    for pattern in _WITH_YEAR:
        words = pattern.sub(lambda m: f"{m['d']}/{_MONTHS.index(m['m'][:3].lower()) + 1}/{m['y']}", words)
    if _COUNTED_FROM.search(words):
        return None, True
    due, unclear = _due(words, now, here)
    if due is None:
        return None, unclear or bool(_ABOUT_TIME.search(words))
    # without a year, a day far ahead is more likely one that has just gone by
    if _at_odds(words, here) or (due - now > HALF_A_YEAR and not re.search(r"/\d{1,2}/\d", words)):
        return None, True
    return due, False


def _due(words: str, now: float, here: dt.datetime) -> tuple[float | None, bool]:
    found, words = _dated(words, here)
    wish, clean = _wish(words, now)
    if any(read(m[0], here).day is None for m in _A_DATE.finditer(clean)):
        return None, True  # 31 February
    if wish.empty and not found:
        return None, bool(_TIMELY.search(clean) or _BARE_HOUR.search(words))
    if wish.now or len(found) > 1 or _TWO_WAYS.search(clean) or _LOOSE_DAY.search(clean) or _BARE_HOUR.search(words):
        return None, True
    minute = wish.until if wish.until is not None else wish.minute
    if found and (wish.day or (isinstance(found[0], dt.datetime) and not wish.empty)):
        return None, True  # it says two different things
    if found and isinstance(found[0], dt.datetime):
        at = found[0]
    else:
        day = found[0] if found else wish.day or here.date()
        if minute is None and _BEFORE.search(clean):
            if not _BEFORE_A_DAY.search(clean):
                return None, True  # "before the fair on Friday"
            day -= dt.timedelta(days=1)
        at = dt.datetime.combine(day, dt.time(23, 59, 59), IST) if minute is None else dt.datetime.combine(day, dt.time(), IST) + dt.timedelta(minutes=minute)
    return (at.timestamp(), False) if now < at.timestamp() < now + FARTHEST else (None, True)


def minute_in(words: str, now: float) -> int | None:
    """The time of the day in it, for a job that comes back."""
    wish, clean = _wish(words, now)
    return None if _TWO_WAYS.search(clean) else wish.until if wish.until is not None else wish.minute


def _pieces(words: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[.!?;।])\s+|\n+", words) if p.strip()]


def by_rules(words: str, ways: dict[str, set[str]], me: str) -> list[dict]:
    """[{who: set of people it can be, named: everybody named, what, when: the words the date is read from}]"""
    out: list[dict] = []
    for piece in _pieces(words):
        found = listening.names_in(piece, ways)
        named = set().union(*(f[2] for f in found)) if found else set()
        who, what = set(), piece
        if piece.endswith("?") and (not _POLITE.search(piece) or re.match(r"(?:can|could|will|would|may|shall|should)\s+(?:i|we)\b", piece, re.I)):
            continue  # it wants an answer, not work
        mine = _MYSELF.match(piece)
        if mine:
            who, what = {me}, piece[mine.end():]
        elif found and _ORDER.match(piece[:found[0][0]].replace("@", "")) and not _NEWS.match(piece[found[0][1]:]):
            who, what = found[0][2], piece[found[0][1]:]
            what = what[_AFTER.match(what).end():] if _AFTER.match(what) else what
            what = _NOT_TO.sub("don't ", what)
        if not who and out:  # it goes on about the job before
            out[-1]["what"] += " " + piece
            out[-1]["when"] += " " + piece
            out[-1]["said"] += " " + piece
            out[-1]["named"] |= named
            continue
        what = what.strip(" ,:-?" if who else " ,:-")
        if what:
            out.append({"who": who, "named": named, "what": what[0].upper() + what[1:], "when": piece, "said": piece})
    return out


def names_of(store, tenant: str) -> dict[str, str | None]:
    return {r["user_id"]: r["name"] for r in store.all("SELECT user_id, name FROM profiles WHERE tenant = ?", (tenant,))}


def checked_id(send_id) -> str:
    if not isinstance(send_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", send_id):
        raise ValueError("send_id must be 8 to 64 letters or digits")
    return send_id


def people_here(session) -> list[dict]:
    """Everybody at the company with the name they go by: [{user_id, name}]."""
    store, tenant = session.sight.store, session.user.tenant
    names = names_of(store, tenant)
    return [{"user_id": u, "name": names.get(u)} for u in staff(store, tenant)]


def ready(session) -> bool:
    """Has the flow been published for this company?"""
    try:
        return bool(session.engine_for("look").flow(FLOW))
    except KeyError:
        return False


def with_points(engine) -> bool:
    """Does the flow published here know points and photos? An older one would lose them without a word."""
    return {"points", "photo"} <= set(engine.flow(FLOW).steps["do"].params)


def proof_for(engine, points, photo) -> dict:
    """The part of a job that says what must be ticked and shown, checked. {} when there is none."""
    points, photo = to_tick.checked(points), to_tick.yes_or_no(photo)
    if any(about_money(p) for p in points):
        raise ValueError("a point is about paying, and that needs a yes first. Ask for the money instead")
    if (points or photo) and not with_points(engine):
        raise ValueError("points and photos are not set up here yet")
    return {**({"points": points} if points else {}), **({"photo": True} if photo else {})}


def about_money(words: str) -> bool:
    return bool(_PAYING.search(words))


class Jobs:
    """One person's way to hand out work. `session` is theirs."""

    def __init__(self, session, model=None):
        self.s, self.user = session, session.user
        self.engine = session.engine_for("start")
        self.model = model

    def _people(self) -> list[dict]:
        return [p for p in people_here(self.s) if self.engine.may_take(p["user_id"])]

    def _set_up(self) -> None:
        if not ready(self.s):
            raise ValueError("handing out jobs is not set up here yet")

    def _message(self, room, n) -> dict:
        if not isinstance(room, str) or type(n) is not int or n < 1:
            raise ValueError("say which message")
        found = [m for m in self.s.rooms.messages(room, before=n + 1)["messages"] if m["n"] == n]
        if not found:
            raise KeyError("there is no such message")
        if found[0]["deleted"]:
            raise ValueError("this message was deleted")
        return found[0]

    def read(self, words=None, room=None, n=None, points=False) -> dict:
        """A sentence of this person's own, or message `n` of a room they read."""
        self._set_up()
        writer, now = self.user.user_id, self.engine.clock.now()
        written = now
        if room is not None:
            m = self._message(room, n)
            words, writer = m["words"], m["by"]["id"]
            written = m["at"]
        words = text(words)
        people = self._people()
        ways = listening.called(people)
        listed = []
        if points is True:
            rest, listed = to_tick.split(words)
            if any(d["who"] for p in listed for d in by_rules(p, ways, writer)):
                # a list of jobs for several people: each line is one, and what stands above it is a heading unless it is a job too
                words = "\n".join([rest] * any(d["who"] for d in by_rules(rest, ways, writer)) + listed)
                listed = []
            elif listed:
                words = rest
        shown = {p["user_id"]: p["name"] or p["user_id"] for p in people}
        found = listening.jobs(self.model, words, sorted(set(shown.values())), shown.get(writer, writer))
        read_by = "rules" if found is None else "ai"
        if found is None:
            found = by_rules(words, ways, writer)
        else:
            found = [{"who": ways.get(" ".join((i["who"] or "").split()).casefold(), set()), "what": i["what"].strip(), "when": i["when"] or "", "said": i["quote"],
                      "named": set().union(*(f[2] for f in listening.names_in(i["quote"], ways)))} for i in found]
        inside = {p["person"]["id"] for p in self.s.rooms.people(room)} if room else None
        drafts = []
        for f in found[:listening.MOST_JOBS]:
            who = next(iter(f["who"])) if len(f["who"]) == 1 else None
            often, unclear = how_often(f["when"])
            due, minute = None, None
            if often:
                minute, unclear = minute_in(f["when"], now), bool(_BARE_HOUR.search(f["when"]))
            elif not unclear:
                due, unclear = due_in(f["when"], written)  # "tomorrow" is the day after it was written
                if due and due <= now:
                    due, unclear = None, True
            drafts.append({"who": person(who), "maybe": [] if who else [person(p) for p in sorted(f["who"] or f["named"])],
                           "what": f["what"][:LONGEST], "due_at": due, "often": often, "minute": minute, "said": f["said"],
                           "money": about_money(f["said"]) or about_money(f["what"]), "outside": bool(who and inside is not None and who not in inside),
                           "unsure": (["who"] if who is None else []) + (["when"] if unclear else [])})
        if points is True:
            for d in drafts:
                d["points"] = []
            if drafts:
                drafts[-1].update(points=listed, money=drafts[-1]["money"] or any(about_money(p) for p in listed))
        return {"drafts": drafts, "read_by": read_by, "people": [person(p["user_id"]) for p in people]}

    def start(self, who, what, send_id, due_at=None, points=None, photo=None) -> dict:
        """`send_id` is the phone's own number for this job. Sent again with the same one, it is started once."""
        self._set_up()
        what, now = text(what, LONGEST), self.engine.clock.now()
        checked_id(send_id)
        if about_money(what):
            raise ValueError("this is about paying, and that needs a yes first. Ask for the money instead")
        if not self.engine.may_take(who):
            raise ValueError("choose who should do this")
        if due_at is not None and (isinstance(due_at, bool) or not isinstance(due_at, (int, float)) or not now < due_at < now + FARTHEST):
            raise ValueError("choose a time from now on, at most a year away")
        extra = proof_for(self.engine, points, photo)
        names = {p["user_id"]: p["name"] or p["user_id"] for p in self._people()}
        case_id, created = self.engine.start_case(FLOW, {
            "job_id": f"{self.user.user_id}:{send_id}", "who": who, "what": what, "due_hours": None if due_at is None else (due_at - now) / 3600,
            "asked_by": names.get(self.user.user_id, self.user.user_id), **extra}, actor=self.user.user_id)
        return {"case_id": case_id, "created": created}


def person_route(s, method: str, path: str, q: dict, body: dict) -> tuple | None:
    """These routes, and those of catch_up.py and listening.py. None when the path is not one of them."""
    m = re.fullmatch(r"/rooms/(room_[0-9a-f]+)/catch-up", path)
    if m and method == "POST":
        from .catch_up import CatchUp
        # the page asks for it with a tap: it may use the AI, so nothing should load it by itself
        return 200, CatchUp(s, s.listener.model()).show(m[1])
    if path == "/listener":
        if method == "POST":
            s.listener.switch(body.get("on"))
        return 200, {"jobs": s.can("start") and ready(s), "ai": s.listener.show(listening.default_model() is not None),
                     "voice": s.listener.show(listening.default_ears() is not None), "may_set": s.user.role == "owner"}
    if method != "POST" or path not in ("/jobs", "/jobs/read"):
        return None
    if path == "/jobs/read":
        jobs = Jobs(s, s.listener.model())
        if body.get("sound") is None:
            return 200, jobs.read(body.get("words"), body.get("room_id"), body.get("n"), body.get("points"))
        jobs._set_up()  # first, because every recording costs money
        heard = s.listener.hear(body["sound"])
        return 200, {**jobs.read(heard), "heard": heard}
    made = Jobs(s).start(body.get("who"), body.get("what"), body.get("send_id"), body.get("due_at"), body.get("points"), body.get("photo"))
    return (201 if made["created"] else 200), made
