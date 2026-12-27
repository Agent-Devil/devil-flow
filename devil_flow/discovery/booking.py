"""The WhatsApp booking bot. It finds a time for each person's interview and sends them the link when it is time.

Until the interview is done it only books. The interview itself never happens in WhatsApp, and no AI is used: replies
are buttons, a list of times, or a typed time read by plain rules (when.py). After the interview the same chat carries
our engine's follow-up questions (wingman.py).

    to_ask -> asked -> booked -> ready -> connected -> done
                 \\-> postponed (asked again later)   declined (left alone)   needs_person (our team takes over)

WhatsApp rules built in:
* nobody is messaged before their yes to WhatsApp messages is written down (``allow``);
* a free-form message is allowed only within 24 hours of the person's last one. After that the same message goes out
  as a template, and Meta must approve the texts in TEMPLATES first.

The shapes follow Meta's public docs as understood; only the practice WhatsApp (practice.py) has seen them.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import re
import uuid

from ..channels import digits
from ..engine import Engine
from ..security import sign, verify
from ..store import dumps, loads
from .guard import remove_secrets
from .replies import wants_stop
from .service import Discovery, NotAllowed, Viewer
from .wingman import Wingman
from .when import IST, Hours, Wish, clock_text, read, when_text

MINUTE, HOUR, DAY = 60, 3600, 86400
WINDOW = 23.5 * HOUR  # WhatsApp allows 24 hours; keep a margin
MAX_AHEAD = 30 * DAY
LINK_LIFE = 7 * DAY
TAKES_TIME = ("booked", "ready", "connected")

CHANGE, LATER, NO = ("Change time", "list"), ("Later", "later"), ("I'd rather not", "no")

# Sent to Meta for approval, word for word. {1}, {2} are filled in; Meta refuses one at the very start or end.
TEMPLATES = {
    "interview_invite": (
        "Hello {1}, this is Devil.ai's booking assistant (an automated chat). {2} asked us to learn how work gets done, so "
        "that slow, repeated work can be taken off people. Could you talk with our AI interviewer for about {3} minutes? "
        "It isn't a test, and you can say no.\n\nWhat day and time suits you? You can type it, such as \"tomorrow 4 pm\".",
        (("Show me times", "list"), LATER, NO)),
    "interview_ask_again": (
        "Hello {1}, this is Devil.ai's booking assistant again, about your interview for {2}. What day and time suits you? "
        "You can type it, such as \"tomorrow 4 pm\".",
        (("Show me times", "list"), LATER, NO)),
    "interview_reminder": (
        "Hello {1}, your Devil.ai interview is at {2} today. I'll message you when it starts.", (CHANGE, LATER)),
    "interview_ready": (
        "Hello {1}, it's time for your Devil.ai interview. It takes about {2} minutes and you can stop whenever you like. "
        "Somewhere quiet works best.", (("Start now", "start"), CHANGE, LATER)),
    "interview_question": (
        "Hello {1}, this is Devil.ai's assistant again. We are building the automation from your interview, and we have a "
        "short question about your work. May I ask it here?", (("Ask me", "ask"), LATER, ("No thanks", "no"))),
}

_STOP = re.compile(r"\s*(stop|unsubscribe|opt out)\W*", re.I)
_DECLINE = re.compile(r"\b(not interested|no thanks|no thank you|rather not|(?:don'?t|do not) want)\b", re.I)
_LATER = re.compile(r"\b(later|postpone|not now|busy|another day|some other|baad me(?:in)?|cancel)\b", re.I)
_CHANGE = re.compile(r"\b(change|reschedule|different time|show|times|slots?)\b", re.I)
_YES = re.compile(r"\s*(yes|yeah|yep|ok|okay|sure|fine|haan?|ji|start|ready)\b[\s\w.!]{0,12}", re.I)
_THANKS = re.compile(r"\W*(?:ok(?:ay)?\W+)?(thanks?|thank you|thx|dhanyavaad|great|good|cool|done|noted|see you)\b.{0,20}|\W*", re.I)

ABOUT = "It's a talk about how your work gets done. It isn't a test, and you can say no."


class BookingError(Exception):
    """The team asked for something the booking bot can't do."""


class Booking:
    def __init__(self, engine: Engine, tenant: str):
        self.engine = engine.for_tenant(tenant)
        self.store, self.clock, self.tenant = self.engine.store, self.engine.clock, tenant
        self.discovery = Discovery(self.store, tenant, model=None, clock=self.clock)
        self.settings = self.discovery._get("booking") or {}
        s = self.settings
        self.hours = Hours(tuple(s.get("days", Hours.days)), s.get("opens", Hours.opens), s.get("closes", Hours.closes),
                           tuple(s.get("holidays", ())))
        self.minutes = s.get("minutes", 40)
        self.wingman = Wingman(self)

    # ---------------------------------------------------------------- what our team does

    def set_up(self, *, phone_number_id: str, link_base: str, **more) -> None:
        """``link_base`` is the public address of this server. Optional: minutes, days, opens, closes, holidays,
        at_once (how many interviews may run together), voice (see call_page.py), language and api_base (for the
        practice WhatsApp)."""
        extra = set(more) - {"minutes", "days", "opens", "closes", "holidays", "at_once", "voice", "language", "api_base"}
        if extra:
            raise BookingError(f"unknown booking settings: {', '.join(sorted(extra))}")
        doc = {"phone_number_id": phone_number_id, "link_base": link_base.rstrip("/"), **more}
        if doc.get("closes", Hours.closes) - doc.get("opens", Hours.opens) < doc.get("minutes", 40):
            raise BookingError("the working day is shorter than one interview")
        if doc.get("voice") not in (None, "sarvam", "browser"):
            raise BookingError("voice is sarvam, browser (practice only) or None (typing)")
        self.discovery._put("booking", doc)
        self.__init__(self.engine, self.tenant)

    def allow(self, person_id: str, phone: str, how: str) -> None:
        """Write down that this person agreed to WhatsApp messages, and how ("ticked the form on 23 Dec")."""
        self._person(person_id)
        number = digits(phone)
        if len(number) == 10:
            number = "91" + number
        if not 11 <= len(number) <= 15:
            raise BookingError("that is not a full phone number")
        if not how.strip():
            raise BookingError("say how and when this person agreed")
        if not self.settings:
            raise BookingError("set up booking first")
        with self._locked():
            if self.store.one("SELECT 1 AS x FROM discovery_bookings WHERE tenant = ? AND phone = ? AND person_id <> ?",
                              (self.tenant, number, person_id)):
                raise BookingError("someone else already has this phone number")
            old = self._of(person_id)
            if old:
                old["phone"], old["state"]["agreed"] = number, how
                return self._save(old)
            self.store.run(
                "INSERT INTO discovery_bookings (tenant, booking_id, person_id, phone, line, status, starts_at, next_at, state, "
                "updated_at) VALUES (?, ?, ?, ?, ?, 'allowed', NULL, NULL, ?, ?)",
                (self.tenant, f"bk_{uuid.uuid4().hex[:20]}", person_id, number, self.settings["phone_number_id"],
                 dumps({"agreed": how}), self.clock.now()))

    def invite(self, person_id: str) -> None:
        """Ask this person for a time, now or when the working day starts."""
        with self._locked():
            b = self._of(person_id)
            if b is None:
                raise BookingError("this person has not agreed to WhatsApp messages yet")
            if b["status"] != "allowed":
                raise BookingError(f"this person was already invited (now: {b['status']})")
            b["status"], b["next_at"] = "to_ask", self._next_open(self.clock.now())
            self._save(b)

    def book_for(self, person_id: str, starts_at: float) -> None:
        """Our team books a time agreed some other way, such as on the phone."""
        with self._locked():
            b = self._of(person_id)
            if b is None:
                raise BookingError("this person has not agreed to WhatsApp messages yet")
            if b["status"] in ("connected", "done"):
                raise BookingError(f"this interview is already {b['status']}")
            wrong = self._problem(starts_at, b)
            if wrong:
                raise BookingError(wrong)
            b["status"], b["starts_at"], b["next_at"] = "booked", starts_at, self._first_reminder(starts_at)
            b["state"].pop("why", None)
            self._save(b)

    def overview(self, viewer: Viewer) -> dict:
        """The team sees each person. The owner sees counts only, never who said no or did not answer."""
        if viewer.kind == "head":
            raise NotAllowed("department heads do not see bookings")
        rows = [self._load(r) for r in self.store.all(
            "SELECT * FROM discovery_bookings WHERE tenant = ? ORDER BY starts_at, person_id", (self.tenant,))]
        if viewer.kind == "owner":
            return {"agreed": len(rows), "booked": sum(b["status"] in TAKES_TIME for b in rows),
                    "finished": sum(b["status"] == "done" for b in rows)}
        failed = {r["recipient"]: r["error"] for r in self.store.all(
            "SELECT recipient, error FROM outbox WHERE tenant = ? AND channel = 'whatsapp' AND status IN ('failed', 'pending') AND error IS NOT NULL ORDER BY created_at",
            (self.tenant,))}
        return {"people": [{
            "person_id": b["person_id"], "name": self._person(b["person_id"])["name"], "status": b["status"],
            "time": when_text(b["starts_at"]) if b["starts_at"] else None, "why": b["state"].get("why"),
            "last_words": b["state"].get("last_words"), "send_error": failed.get(b["phone"])} for b in rows]}

    # ---------------------------------------------------------------- a message from the person

    def receive(self, booking_id: str, msg: dict) -> None:
        with self._locked():
            b = self._by_id(booking_id)
            s = b["state"]
            seen = s.setdefault("seen", [])
            if msg["id"] in seen:  # Meta sends a message again when it is unsure we got it
                return
            s["seen"] = (seen + [msg["id"]])[-30:]
            s["last_in"] = self.clock.now()
            asked_when = s.pop("asked_when", False)  # the last thing we asked was "when should I ask again?"
            parts = (msg.get("payload") or "").split("|")
            if parts[0] == "b" and len(parts) == 4:
                self._press(b, parts[2], parts[3])
            else:
                self._typed(b, msg.get("text"), asked_when)
            self._save(b)

    def _press(self, b: dict, action: str, arg: str) -> None:
        if b["status"] == "done":
            return self.wingman.press(b, action)
        if b["state"].get("session"):
            return self._send_link(b)
        if action == "pick" and arg.isdigit():
            self._book(b, float(arg))
        elif action == "start":
            self._start(b)
        elif action == "later":
            self._ask_when(b)
        elif action == "wait" and arg.isdigit():
            self._postpone(b, self._now().date() + dt.timedelta(days=int(arg)))
        elif action == "no":
            self._decline(b)
        else:
            self._offer(b)

    def _typed(self, b: dict, text: str | None, asked_when: bool) -> None:
        said = text or ""
        stop = bool(_STOP.fullmatch(said)) or wants_stop(said)
        if b["status"] == "done":
            return self.wingman.typed(b, text, stop=stop, later=bool(_LATER.search(said)),
                                      thanks=bool(text and _THANKS.fullmatch(text)))
        if stop or _DECLINE.search(said):
            return self._decline(b)
        if b["state"].get("session"):  # the interview has started: only the link helps now
            return None if text and _THANKS.fullmatch(text) else self._send_link(b)
        if text is None:  # a voice note, a picture
            return self._unclear(b, "[not text]")
        wish = read(text, self._now(), self.hours)
        s = b["state"]
        if asked_when and wish.day and not wish.exact:
            return self._postpone(b, wish.day)
        if wish.now:
            return self._start(b)
        if wish.exact:
            day = wish.day or (dt.date.fromisoformat(s["day"]) if s.get("day") else None)
            start = self._at(day or self._now().date(), wish.minute)
            if day is None and start < self.clock.now():
                start += DAY
            return self._book(b, start)
        if _LATER.search(text) and wish.minute is None:
            return self._ask_when(b)
        if not wish.empty:
            refused = re.search(r"\b(not|can'?t|cannot|nahi+n?|won'?t|busy)\b", text, re.I)
            return self._offer(b) if refused else self._offer(b, wish=wish)
        if _CHANGE.search(text):
            return self._offer(b)
        if _THANKS.fullmatch(text) or b["status"] == "declined":
            return None
        if _YES.fullmatch(text):
            if b["status"] == "ready":
                return self._start(b)
            if b["status"] != "booked":
                return self._offer(b)
            return None
        self._unclear(b, text)

    # ---------------------------------------------------------------- what the bot does

    def _offer(self, b: dict, first: str = "", wish: Wish | None = None) -> None:
        """Send a list of free times. The person can still type another."""
        wish = wish or Wish()
        times = self._free_times(b, wish)
        if not times and not wish.empty:
            first, wish = first or "I have nothing free then.", Wish()
            times = self._free_times(b, wish)
        if not times:
            self._hand_over(b, "no free time left to offer")
            return self._say(b, "I have no free times left, so someone from the Devil.ai team will message you.")
        b["state"]["day"] = wish.day.isoformat() if wish.day else None
        if b["status"] not in TAKES_TIME:
            b["status"], b["next_at"] = "asked", self._next_working_day()
        keep = f" Until you pick, your time stays {when_text(b['starts_at'])}." if b["status"] in TAKES_TIME else ""
        text = f"{first} Which time suits you? Pick one, or type another.{keep}".strip()
        self._say(b, text, rows=[(when_text(t), "pick", str(int(t))) for t in times] + [("Ask me later", "later", "")])

    def _book(self, b: dict, start: float) -> None:
        wrong = self._problem(start, b)
        if wrong:
            return self._offer(b, wrong, Wish(day=dt.datetime.fromtimestamp(start, IST).date()))
        if start - self.clock.now() < 5 * MINUTE:
            return self._start(b)
        s = b["state"]
        moved = b["status"] == "booked" and b["starts_at"] != start
        b["status"], b["starts_at"], b["next_at"] = "booked", start, self._first_reminder(start)
        for k in ("why", "unclear", "nudged", "day"):
            s.pop(k, None)
        remind = "I'll remind you an hour before, then" if b["next_at"] < start else "I'll"
        self._say(b, f"{'Moved' if moved else 'Booked'}: {when_text(start)}. {remind} send you the link here when it's time.",
                  buttons=[CHANGE, LATER])

    def _start(self, b: dict) -> None:
        now = self.clock.now()
        if b["status"] != "ready":
            wrong = self._problem(now, b)
            if wrong:
                return self._offer(b, "I can't start it right now. " + wrong)
            b["starts_at"] = now
        self._send_link(b)

    def _send_link(self, b: dict) -> None:
        b["status"], b["next_at"] = "connected", self.clock.now() + 30 * MINUTE
        b["state"]["link_until"] = self.clock.now() + LINK_LIFE
        for k in ("why", "unclear", "nudged"):
            b["state"].pop(k, None)
        self._say(b, "Here is your private link to the interview. It is only for you, so please don't forward it.",
                  link=("Join", self.link(b)))

    def _ask_when(self, b: dict) -> None:
        b["state"]["asked_when"] = True
        if b["status"] in ("asked", "postponed", "needs_person", "declined"):
            b["status"], b["next_at"] = "asked", self._next_working_day()
        keep = f" Until you choose, your time stays {when_text(b['starts_at'])}." if b["status"] in TAKES_TIME else ""
        self._say(b, f"No problem. When should I ask you again?{keep}",
                  buttons=[("Tomorrow", "wait", "1"), ("Next week", "wait", "7"), NO])

    def _postpone(self, b: dict, day: dt.date) -> None:
        s = b["state"]
        s["postponed"] = s.get("postponed", 0) + 1
        b["starts_at"] = None
        if s["postponed"] > 3:
            self._hand_over(b, "postponed more than 3 times")
            return self._say(b, "All right. I won't keep asking. Someone from the Devil.ai team will get in touch.")
        ask = self._next_open(max(self._at(day, self.hours.opens), self.clock.now() + HOUR))
        b["status"], b["next_at"] = "postponed", ask
        s.pop("nudged", None)
        d = dt.datetime.fromtimestamp(ask, IST)
        self._say(b, f"All right, I'll ask you again on {d:%A} {d.day} {d:%b}. If you want a time before that, just type it here.")

    def _decline(self, b: dict) -> None:
        if b["status"] in ("declined", "done"):
            return
        b["status"], b["starts_at"], b["next_at"] = "declined", None, None
        self._say(b, "That's fine, and I won't message you again. If you change your mind, type a day and time here.")

    def _unclear(self, b: dict, text: str) -> None:
        """Not a time. Explain once, then pass it to our team and stay quiet, so nobody is stuck with a bot."""
        s = b["state"]
        s["unclear"] = s.get("unclear", 0) + 1
        if s["unclear"] == 1:
            return self._offer(b, f"I can only set the time here. {ABOUT}")
        s["last_words"] = remove_secrets(text)[:300]
        if s["unclear"] == 2:
            if b["status"] in TAKES_TIME:
                s["why"] = "wrote something the bot can't answer"  # the booking stands
            else:
                self._hand_over(b, "wrote something the bot can't answer")
            self._say(b, "I'm passing this to the Devil.ai team, and someone will message you. You can still type a time here.")

    @staticmethod
    def _hand_over(b: dict, why: str) -> None:
        b["status"], b["next_at"], b["state"]["why"] = "needs_person", None, why

    # ---------------------------------------------------------------- when the clock says so

    def due(self, booking_id: str) -> None:
        with self._locked():
            b = self._by_id(booking_id)
            now = self.clock.now()
            if b["next_at"] is None or b["next_at"] > now:
                return
            self._due(b, now)
            self._save(b)

    def _due(self, b: dict, now: float) -> None:
        s, status = b["state"], b["status"]
        first = self._person(b["person_id"])["name"].split()[0]
        if status in ("to_ask", "asked", "postponed", "done") and self._next_open(now) > now:
            b["next_at"] = self._next_open(now)  # nobody is asked at night or on a holiday
        elif status == "done":
            self.wingman.due(b)
        elif status == "to_ask":
            b["status"], b["next_at"] = "asked", self._next_working_day()
            self._send_template(b, "interview_invite", first, self._company(), str(self.minutes))
        elif status == "postponed":
            self._ask_again(b)
        elif status == "asked":
            if s.get("nudged"):
                self._hand_over(b, "did not answer")
            else:
                self._ask_again(b)
                s["nudged"] = True
        elif status == "booked" and now < b["starts_at"] - MINUTE:
            b["next_at"] = b["starts_at"]
            self._send_template(b, "interview_reminder", first, when_text(b["starts_at"]).split(", ")[1])
        elif status == "booked" and now > b["starts_at"] + 30 * MINUTE:
            self._ask_again(b)  # our server was down at the time, so this one isn't theirs
        elif status == "booked" or (status == "ready" and not s.get("nudged")):
            s["nudged"] = status == "ready"
            b["status"], b["next_at"] = "ready", now + (30 if s["nudged"] else 10) * MINUTE
            self._send_template(b, "interview_ready", first, str(self.minutes))
        elif status == "ready":
            s["missed"] = s.get("missed", 0) + 1
            b["starts_at"] = None
            if s["missed"] >= 2:
                self._hand_over(b, "missed two booked times")
            else:
                self._ask_again(b)
        elif status == "connected" and not s.get("session"):
            b["next_at"], s["why"] = None, "got the link but has not opened it"
        elif status == "connected" and now < s["link_until"]:
            b["next_at"] = s["link_until"]
        elif status == "connected" and self.discovery.close_after_main_talk(s["session"]):
            b["status"], b["next_at"] = "done", None  # they only left out the last questions, about tools
        elif status == "connected":
            b["next_at"], s["why"] = None, "started the interview but did not finish it"
        else:
            b["next_at"] = None

    def _ask_again(self, b: dict) -> None:
        b["state"].pop("nudged", None)
        b["status"], b["starts_at"], b["next_at"] = "asked", None, self._next_working_day()
        self._send_template(b, "interview_ask_again", self._person(b["person_id"])["name"].split()[0], self._company())

    # ---------------------------------------------------------------- the interview link

    def link(self, b: dict) -> str:
        return f"{self.settings['link_base']}/interview/{b['booking_id']}.{sign('interview', self.tenant, b['booking_id'])}"

    def link_open(self, booking_id: str) -> dict | None:
        """The booking behind a link, if the link still works."""
        b = self._by_id(booking_id)
        return b if b["status"] == "connected" and self.clock.now() < b["state"].get("link_until", 0) else None

    def session_started(self, booking_id: str, session: str) -> str:
        """Tie the interview to the booking. If two taps raced, the first one wins; returns the session to use."""
        with self._locked():
            b = self._by_id(booking_id)
            b["state"].setdefault("session", session)
            b["state"].pop("why", None)
            b["next_at"] = b["state"]["link_until"]
            self._save(b)
            return b["state"]["session"]

    def finished(self, booking_id: str) -> None:
        with self._locked():
            b = self._by_id(booking_id)
            b["status"], b["next_at"] = "done", None
            self._save(b)

    def use_voice(self, booking_id: str, what: str, amount: float, limit: float) -> bool:
        """Count what a call uses of the voice service. False once it would pass ``limit``."""
        with self._locked():
            b = self._by_id(booking_id)
            used = b["state"].setdefault("voice_used", {})
            if used.get(what, 0) + amount > limit:
                return False
            used[what] = round(used.get(what, 0) + amount, 1)
            self._save(b)
            return True

    # ---------------------------------------------------------------- times

    def _now(self) -> dt.datetime:
        return dt.datetime.fromtimestamp(self.clock.now(), IST)

    @staticmethod
    def _at(day: dt.date, minute: int) -> float:
        return dt.datetime.combine(day, dt.time(minute // 60, minute % 60), IST).timestamp()

    def _next_open(self, t: float) -> float:
        """``t`` itself if it is in working hours, else when the next working day starts."""
        d = dt.datetime.fromtimestamp(t, IST)
        if self.hours.open_on(d.date()) and d.hour * 60 + d.minute < self.hours.closes:
            return max(t, self._at(d.date(), self.hours.opens))
        for i in range(1, 60):
            day = d.date() + dt.timedelta(days=i)
            if self.hours.open_on(day):
                return self._at(day, self.hours.opens)
        raise BookingError("no working day in the next two months")

    def _next_working_day(self) -> float:
        return self._next_open(self.clock.now() + DAY)

    def _first_reminder(self, start: float) -> float:
        return start - HOUR if start - self.clock.now() > 2 * HOUR else start

    def _taken(self, b: dict) -> list[float]:
        if not self.settings.get("at_once"):
            return []
        marks = ", ".join("?" * len(TAKES_TIME))
        return [r["starts_at"] for r in self.store.all(
            f"SELECT starts_at FROM discovery_bookings WHERE tenant = ? AND booking_id <> ? AND starts_at IS NOT NULL "
            f"AND status IN ({marks})", (self.tenant, b["booking_id"], *TAKES_TIME))]

    def _problem(self, start: float, b: dict, taken: list[float] | None = None) -> str | None:
        d = dt.datetime.fromtimestamp(start, IST)
        minute = d.hour * 60 + d.minute
        last = self.hours.closes - self.minutes
        if start < self.clock.now() - MINUTE:
            return "That time has passed."
        if start > self.clock.now() + MAX_AHEAD:
            return "I can only book up to 30 days ahead."
        if not self.hours.open_on(d.date()):
            return f"{d:%A} {d.day} {d:%b} is not a working day here."
        if not self.hours.opens <= minute <= last:
            return f"Interviews can start between {clock_text(self.hours.opens)} and {clock_text(last)}."
        length = self.minutes * MINUTE
        clashes = sum(abs(t - start) < length for t in (self._taken(b) if taken is None else taken))
        if clashes and clashes >= self.settings["at_once"]:
            return "That time is already taken."
        return None

    def _free_times(self, b: dict, wish: Wish) -> list[float]:
        """Up to 9 half-hour starts: all on the day asked for, or 3 on each of the next 3 working days."""
        first = wish.day or self._now().date()
        taken = self._taken(b)
        lo, hi = wish.minute or 0, wish.until or 24 * 60
        out: list[float] = []
        for i in range(1 if wish.day and self.hours.open_on(wish.day) else 14):
            day = first + dt.timedelta(days=i)
            free = [t for m in range(self.hours.opens, self.hours.closes, 30) if lo <= m < hi
                    for t in [self._at(day, m)] if t > self.clock.now() + 5 * MINUTE and not self._problem(t, b, taken)]
            if wish.day:
                out = _spread(free, 9)
            else:
                out += _spread(free, 3)
            if len(out) >= 9 or (wish.day and out):
                break
        return out[:9]

    # ---------------------------------------------------------------- sending

    def _company(self) -> str:
        return self.discovery._need("company")["company"]["name"]

    def _person(self, person_id: str) -> dict:
        p = next((p for p in self.discovery._need("company")["people"] if p["id"] == person_id), None)
        if p is None:
            raise LookupError(f"no such person: {person_id}")
        return p

    def _send_template(self, b: dict, name: str, *values: str) -> None:
        """Free-form if the person wrote in the last 24 hours, else the approved template with the same words."""
        text, buttons = TEMPLATES[name]
        for i, v in enumerate(values, 1):
            text = text.replace(f"{{{i}}}", v)
        if self.clock.now() - b["state"].get("last_in", float("-inf")) < WINDOW:
            return self._say(b, text, buttons=buttons)
        self._queue(b, text, {"type": "template", "template": {
            "name": name, "language": {"code": self.settings.get("language", "en")},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": v} for v in values]}] + [
                {"type": "button", "sub_type": "quick_reply", "index": str(i),
                 "parameters": [{"type": "payload", "payload": _payload(b, *action)}]}
                for i, (_, *action) in enumerate(buttons)]}})

    def _say(self, b: dict, text: str, buttons=(), rows=(), link: tuple[str, str] | None = None) -> None:
        if rows:
            action = {"button": "See times", "sections": [{"title": "Free times", "rows": [
                {"id": _payload(b, *act), "title": title} for title, *act in rows]}]}
            message = {"type": "interactive", "interactive": {"type": "list", "body": {"text": text}, "action": action}}
        elif buttons:
            action = {"buttons": [{"type": "reply", "reply": {"id": _payload(b, *act), "title": title}} for title, *act in buttons]}
            message = {"type": "interactive", "interactive": {"type": "button", "body": {"text": text}, "action": action}}
        elif link:
            action = {"name": "cta_url", "parameters": {"display_text": link[0], "url": link[1]}}
            message = {"type": "interactive", "interactive": {"type": "cta_url", "body": {"text": text}, "action": action}}
        else:
            message = {"type": "text", "text": {"body": text}}
        self._queue(b, text, message)

    def _queue(self, b: dict, text: str, message: dict) -> None:
        via = {k: self.settings[k] for k in ("phone_number_id", "api_base") if self.settings.get(k)}
        self.engine.enqueue_message(None, "whatsapp", b["phone"], {"kind": "booking", "text": text, "message": message, "via": via})

    # ---------------------------------------------------------------- storage

    @contextlib.contextmanager
    def _locked(self):
        """One booking change at a time per client, so two people can't take the last place in one time."""
        with self.store.tx():
            if self.store.kind == "postgres":
                self.store.all("SELECT pg_advisory_xact_lock(hashtext(?))", (f"booking:{self.tenant}",))
            yield

    @staticmethod
    def _load(row: dict) -> dict:
        return {**row, "state": loads(row["state"])}

    def _of(self, person_id: str) -> dict | None:
        row = self.store.one("SELECT * FROM discovery_bookings WHERE tenant = ? AND person_id = ?", (self.tenant, person_id))
        return self._load(row) if row else None

    def _by_id(self, booking_id: str) -> dict:
        row = self.store.one("SELECT * FROM discovery_bookings WHERE tenant = ? AND booking_id = ?", (self.tenant, booking_id))
        if row is None:
            raise LookupError("no such booking")
        return self._load(row)

    def _save(self, b: dict) -> None:
        self.store.run("UPDATE discovery_bookings SET phone = ?, status = ?, starts_at = ?, next_at = ?, state = ?, updated_at = ? "
                       "WHERE tenant = ? AND booking_id = ?",
                       (b["phone"], b["status"], b["starts_at"], b["next_at"], dumps(b["state"]), self.clock.now(),
                        self.tenant, b["booking_id"]))


def _payload(b: dict, action: str, arg: str = "") -> str:
    return f"b|{b['booking_id']}|{action}|{arg}"


def _spread(times: list[float], n: int) -> list[float]:
    """At most n of them, evenly spread from first to last."""
    if len(times) <= n:
        return times
    return [times[round(i * (len(times) - 1) / (n - 1))] for i in range(n)]


# -------------------------------------------------------------------- the engine's side: webhook and clock

def messages_from_webhook(payload: dict) -> list[dict]:
    out = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for m in value.get("messages") or []:
                kind = m.get("type")
                body = m.get(kind) if isinstance(m.get(kind), dict) else {}
                pressed = body.get("payload") if kind == "button" else (
                    body.get("button_reply") or body.get("list_reply") or {}).get("id") if kind == "interactive" else None
                out.append({"id": m.get("id"), "from": digits(m.get("from")), "payload": pressed,
                            "line": (value.get("metadata") or {}).get("phone_number_id"),
                            "text": body.get("body") if kind == "text" else None})
    return out


def handle_whatsapp(engine: Engine, payload: dict) -> int:
    """Pass each message to the sender's booking. Anyone we don't know gets no answer. Returns how many were ours."""
    ours = 0
    for m in messages_from_webhook(payload):
        if m["payload"] and not m["payload"].startswith("b|"):
            continue  # an approval button; channels.py handles those
        rows = engine.store.all("SELECT tenant, booking_id FROM discovery_bookings WHERE phone = ? AND line = ? AND status <> 'allowed' "
                                "ORDER BY updated_at DESC", (m["from"], m["line"]))
        if m["payload"]:  # the button says which booking; the phone number must still match
            rows = [r for r in rows if r["booking_id"] == m["payload"].split("|")[1]]
        if rows:
            Booking(engine, rows[0]["tenant"]).receive(rows[0]["booking_id"], m)
            ours += 1
    return ours


def tick(engine: Engine) -> int:
    """Send what is due: invitations, reminders, "it's time". The worker calls this every few seconds."""
    due = engine.store.all("SELECT tenant, booking_id FROM discovery_bookings WHERE next_at <= ? ORDER BY next_at", (engine.clock.now(),))
    for r in due:
        try:
            Booking(engine, r["tenant"]).due(r["booking_id"])
        except Exception as e:  # noqa: BLE001 - one client's bad booking must not hold up the others
            print(f"booking {r['booking_id']}: {e!r}", flush=True)
            engine.store.scoped(r["tenant"]).run("UPDATE discovery_bookings SET next_at = ? WHERE tenant = ? AND booking_id = ?",
                                                 (engine.clock.now() + 10 * MINUTE, r["tenant"], r["booking_id"]))
    return len(due)


def find_link(engine: Engine, token: str) -> tuple[Booking, str] | None:
    """Check an interview link. Returns the client's booking desk and the booking id."""
    m = re.fullmatch(r"(bk_[0-9a-f]{20})\.([0-9a-f]{32})", token)
    row = m and engine.store.one("SELECT tenant FROM discovery_bookings WHERE booking_id = ?", (m.group(1),))
    if not row or not verify(m.group(2), "interview", row["tenant"], m.group(1)):
        return None
    return Booking(engine, row["tenant"]), m.group(1)
