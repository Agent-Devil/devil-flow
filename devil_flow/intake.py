"""Doors: the ways work comes in from outside, each able to start one named flow and nothing else.

A door belongs to one client. It names a flow, the fields it accepts, and the settings the case runs with (who
approves, where the CRM is). Those settings are stored here, so they never come from the person or website that
sends something in.

    Doors(engine).add("kaveri", "website", {
        "kind": "web", "flow": "lead_followup", "title": "Website enquiry",
        "id_field": "lead_id", "id_prefix": "WEB",
        "fields": [{"name": "name", "required": True}, {"name": "email", "kind": "email"}, {"name": "phone"}],
        "config": {"people": {...}, "sales": {...}, "crm": {...}}})        -> a key, shown once

| kind   | who uses it                                | how                                                   |
| web    | the client's website, from its own server  | POST /intake with "Authorization: Bearer <key>"       |
| people | the client's staff, logged in              | the form on the screen, POST /app/submit (access.py)  |

Devil Flow makes up the value of ``id_field``. With ``"own_id": true`` the entry brings it, as one of the fields: a real
order number, for instance. The same number then starts one case, as the flow's case_key says.

The key of a web door must stay on the website's server. Do not put it in the page itself, where any visitor can
read it. If it does leak, all it can do is send in more of the same kind of entry, up to the door's limits, and
`door new-key` replaces it.

A field's kind says what is let in. A `date` is a real day written as 2026-12-24, and with ``"not_before": "first_day"`` it
cannot come before that other field. A `money` field takes 1500, 1,500.50 or ₹1,50,000 and refuses anything it cannot
read for certain, because a guess would ask for the wrong amount. A `choice` takes one of its ``"options"``.

A sender that may retry should send its own `submission_id` (or an Idempotency-Key header): the same id through the
same door starts one case, however often it arrives. Without one, every request is a new entry.
"""
from __future__ import annotations

import hashlib
import re
import secrets as random_secrets
import uuid
from datetime import date

from .away import Away
from .errors import AccessDenied
from .expr import render
from .flow import no_amount
from .sight import person
from .store import check_tenant, dumps, loads

MAX_BYTES = 20_000   # one website entry
PER_MINUTE = 30      # entries a web door takes, unless the door says otherwise
PER_DAY = 500
KINDS = {"text": 300, "long": 5000, "email": 254, "phone": 40, "url": 2000, "number": 30,  # field kind -> longest answer
         "date": 10, "money": 30, "choice": 80}
MAX_OPTIONS = 20

_DOOR_RE = re.compile(r"[a-z][a-z0-9_-]{0,40}")
_FIELD_RE = re.compile(r"[a-z][a-z0-9_]{0,40}")
_PREFIX_RE = re.compile(r"[A-Za-z][A-Za-z0-9]{0,11}")
_SUBMISSION_RE = re.compile(r"[A-Za-z0-9_.:-]{8,100}")
_MONEY_RE = re.compile(r"(?:₹|rs\.?|inr)?\s*(\d+|\d{1,3}(?:,\d{2,3})*,\d{3})(\.\d{1,2})?(?:\s*/-)?", re.IGNORECASE)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_SETTINGS = {"kind", "flow", "title", "id_field", "id_prefix", "person_field", "fields", "config", "per_minute", "per_day", "own_id"}


class TooMany(Exception):
    """The door has taken as many entries as it may for now."""


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def check_door(doc: dict) -> dict:
    """The door's settings with defaults filled in. Raises ValueError with what is wrong."""
    if not isinstance(doc, dict):
        raise ValueError("a door must be a JSON object")
    if set(doc) - _SETTINGS:
        raise ValueError(f"unknown door setting: {', '.join(sorted(set(doc) - _SETTINGS))}")
    if doc.get("kind") not in ("web", "people"):
        raise ValueError("kind must be web or people")
    for k in ("flow", "title", "id_field"):
        if not isinstance(doc.get(k), str) or not doc[k]:
            raise ValueError(f"{k} is missing")
    prefix = doc.get("id_prefix", "IN")
    if not isinstance(prefix, str) or not _PREFIX_RE.fullmatch(prefix):
        raise ValueError("id_prefix: up to 12 letters and digits, starting with a letter")
    person_field = doc.get("person_field")
    if person_field is not None and doc["kind"] != "people":
        raise ValueError("person_field is only for a people door, where the login says who it is")
    if not isinstance(doc.get("config", {}), dict):
        raise ValueError("config must be an object")
    own_id = doc.get("own_id", False)
    if not isinstance(own_id, bool):
        raise ValueError("own_id must be true or false")
    fields, names = [], {None if own_id else doc["id_field"], person_field, "path", "submission_id"}  # a file path may only come from our own code
    if not isinstance(doc.get("fields"), list) or not doc["fields"]:
        raise ValueError("fields must be a list with at least one field")
    for f in doc["fields"]:
        if not isinstance(f, dict) or set(f) - {"name", "label", "kind", "required", "max", "options", "not_before"}:
            raise ValueError("a field may have name, label, kind, required, max, options and not_before")
        name, kind = f.get("name"), f.get("kind", "text")
        if not isinstance(name, str) or not _FIELD_RE.fullmatch(name):
            raise ValueError(f"bad field name {name!r}")
        if name in names:
            raise ValueError(f"field '{name}' is used twice or is set by Devil Flow itself")
        if kind not in KINDS:
            raise ValueError(f"field '{name}': kind must be one of {', '.join(KINDS)}")
        longest = f.get("max", KINDS[kind])
        if type(longest) is not int or not 1 <= longest <= KINDS["long"]:
            raise ValueError(f"field '{name}': max must be 1 to {KINDS['long']}")
        extra = {}
        if (kind == "choice") != ("options" in f):
            raise ValueError(f"field '{name}': a choice, and only a choice, has options")
        if kind == "choice":
            options = f["options"]
            if (not isinstance(options, list) or not 2 <= len(options) <= MAX_OPTIONS or len(set(map(str, options))) != len(options)
                    or not all(isinstance(o, str) and o == o.strip() and 0 < len(o) <= longest for o in options)):
                raise ValueError(f"field '{name}': options must be 2 to {MAX_OPTIONS} different texts of at most {longest} characters")
            extra["options"] = options
        if "not_before" in f:
            if kind != "date" or not any(x["name"] == f["not_before"] and x["kind"] == "date" for x in fields):
                raise ValueError(f"field '{name}': not_before must name a date field above this one, and only a date can have it")
            extra["not_before"] = f["not_before"]
        names.add(name)
        fields.append({"name": name, "label": f.get("label") or name.replace("_", " ").capitalize(), "kind": kind,
                       "required": bool(f.get("required")), "max": longest, **extra})
    if own_id and not any(f["name"] == doc["id_field"] and f["required"] for f in fields):
        raise ValueError(f"with own_id, '{doc['id_field']}' must be a required field")
    for k, default in (("per_minute", PER_MINUTE), ("per_day", PER_DAY)):
        if type(doc.get(k, default)) is not int or doc.get(k, default) < 1:
            raise ValueError(f"{k} must be a whole number above 0")
    return {"kind": doc["kind"], "flow": doc["flow"], "title": doc["title"], "id_field": doc["id_field"], "id_prefix": prefix, "own_id": own_id,
            "person_field": person_field, "fields": fields, "config": doc.get("config", {}),
            "per_minute": doc.get("per_minute", PER_MINUTE), "per_day": doc.get("per_day", PER_DAY)}


def read_money(text: str) -> int | float | None:
    """The amount someone typed, or None when it is not certain what they meant."""
    m = _MONEY_RE.fullmatch(text)
    if not m:
        return None
    whole = int(m[1].replace(",", ""))
    return float(f"{whole}{m[2]}") if m[2] else whole


def _is_day(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def clean(fields: list[dict], values: dict) -> dict:
    """The declared fields only, as trimmed text or a number. Anything else that was sent is dropped, not stored."""
    if not isinstance(values, dict):
        raise ValueError("the entry must be a set of named fields")
    out, wrong = {}, []
    for f in fields:
        v = values.get(f["name"])
        if v is None:
            v = ""
        if not isinstance(v, (str, int, float)) or isinstance(v, bool):
            wrong.append(f"{f['label']} must be text")
            continue
        v = _CONTROL_RE.sub("", str(v).replace("\r\n", "\n")).strip()
        if not v and f["required"]:
            wrong.append(f"{f['label']} is missing")
        elif len(v) > f["max"]:
            wrong.append(f"{f['label']} is too long (at most {f['max']} characters)")
        elif v and f["kind"] == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            wrong.append(f"{f['label']} is not an email address")
        elif v and f["kind"] == "phone" and not 7 <= len(re.sub(r"\D", "", v)) <= 15:
            wrong.append(f"{f['label']} is not a phone number")
        elif v and f["kind"] == "url" and not re.fullmatch(r"https://[^\s/]+\S*", v):
            wrong.append(f"{f['label']} must be a link starting with https://")
        elif v and f["kind"] == "number" and not re.fullmatch(r"-?\d+(\.\d+)?", v):
            wrong.append(f"{f['label']} must be a number")
        elif v and f["kind"] == "number":
            v = float(v) if "." in v else int(v)
        elif v and f["kind"] == "date" and not _is_day(v):
            wrong.append(f"{f['label']} is not a date")
        elif v and "not_before" in f and v < str(out.get(f["not_before"]) or ""):
            wrong.append(f"{f['label']} cannot be before {next(x['label'] for x in fields if x['name'] == f['not_before'])}")
        elif v and f["kind"] == "choice" and v not in f["options"]:
            wrong.append(f"{f['label']} must be one of: {', '.join(f['options'])}")
        elif v and f["kind"] == "money":
            v = read_money(v)
            if not v:
                wrong.append(f"{f['label']} is not an amount we can read. Write it like 1500 or 1500.50")
        out[f["name"]] = v
    if wrong:
        raise ValueError(". ".join(wrong) + ".")
    return out


def _start(engine, door: dict, values: dict, submission_id: str | None, actor: str, person: str | None = None) -> tuple[str, bool]:
    """Start the door's flow with one entry. `engine` is already locked to the door's client."""
    doc = door["doc"]
    trigger = clean(doc["fields"], values)
    if submission_id in (None, ""):
        submission_id = uuid.uuid4().hex
    elif not isinstance(submission_id, str) or not _SUBMISSION_RE.fullmatch(submission_id):
        raise ValueError("submission_id: 8 to 100 letters, digits and _ . : -")
    # one short reference per submission; a person's id is part of it so two people's ids cannot collide
    ref = _hash("|".join((door["tenant"], door["door"], person or "", submission_id)))[:12]
    if not doc.get("own_id"):
        trigger[doc["id_field"]] = f"{doc['id_prefix']}-{ref}"
    if doc["person_field"]:
        trigger[doc["person_field"]] = person
    return engine.start_case(doc["flow"], trigger, config=doc["config"], actor=actor)


class Doors:
    """Making and closing doors. For Devil.ai's own tools: a door's settings decide who approves."""

    def __init__(self, engine):
        engine._all_clients_only("managing doors")
        self.engine, self.store = engine, engine.store

    def add(self, tenant: str, door: str, doc: dict) -> str | None:
        """Add a door, or change an existing one (its key keeps working). Returns the key of a new web door."""
        check_tenant(tenant)
        if not isinstance(door, str) or not _DOOR_RE.fullmatch(door):
            raise ValueError("door name: lower-case letters, digits, - and _, starting with a letter")
        doc = check_door(doc)
        self.engine.for_tenant(tenant).flow(doc["flow"])  # raises if the client has no such flow
        old = self.store.one("SELECT key_hash FROM doors WHERE tenant = ? AND door = ?", (tenant, door))
        if old and bool(old["key_hash"]) == (doc["kind"] == "web"):
            self.store.run("UPDATE doors SET doc = ? WHERE tenant = ? AND door = ?", (dumps(doc), tenant, door))
            return None
        key = "dfi_" + random_secrets.token_urlsafe(32) if doc["kind"] == "web" else None
        with self.store.tx():
            self.remove(tenant, door)
            self.store.run("INSERT INTO doors (tenant, door, doc, key_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                           (tenant, door, dumps(doc), _hash(key) if key else None, self.engine.clock.now()))
        return key

    def advice(self, tenant: str, door: str) -> list[str]:
        """What is allowed, but probably not meant: a form that asks for money, and a yes that is not told how much."""
        doc = next(d["doc"] for d in self.list(tenant) if d["door"] == door)
        money = [f["name"] for f in doc["fields"] if f["kind"] == "money"]
        gates = no_amount(self.engine.for_tenant(tenant).flow(doc["flow"])) if money else []
        return [f"the form asks for money ({', '.join(money)}), but step '{sid}' of {doc['flow']} is not given it as `amount`, so the owner's "
                "limit for the phone's lock doesn't count here" for sid in gates]

    def new_key(self, tenant: str, door: str) -> str:
        """Replace a web door's key. The old one stops working at once."""
        key = "dfi_" + random_secrets.token_urlsafe(32)
        if not self.store.run("UPDATE doors SET key_hash = ? WHERE tenant = ? AND door = ? AND key_hash IS NOT NULL",
                              (_hash(key), tenant, door)):
            raise KeyError(f"no web door '{door}' for this client")
        return key

    def remove(self, tenant: str, door: str) -> bool:
        return self.store.run("DELETE FROM doors WHERE tenant = ? AND door = ?", (tenant, door)) > 0

    def list(self, tenant: str) -> list[dict]:
        return _doors(self.store, tenant)

    # ------------------------------------------------------------------ the website's side

    def by_key(self, key: str | None) -> dict | None:
        if not key or not key.startswith("dfi_"):
            return None
        row = self.store.one("SELECT tenant, door, doc FROM doors WHERE key_hash = ?", (_hash(key),))
        return row and {**row, "doc": loads(row["doc"])}

    def _count(self, door: dict) -> None:
        """Take one place in this minute and this day, or raise TooMany. One statement, so two servers cannot both
        take the last place."""
        now = self.engine.clock.now()
        minute, day = int(now // 60), int(now // 86400)
        if not self.store.run(
                "UPDATE doors SET minute_hits = CASE WHEN minute_no = ? THEN minute_hits + 1 ELSE 1 END, minute_no = ?, "
                "day_hits = CASE WHEN day_no = ? THEN day_hits + 1 ELSE 1 END, day_no = ? "
                "WHERE tenant = ? AND door = ? AND (minute_no <> ? OR minute_hits < ?) AND (day_no <> ? OR day_hits < ?)",
                (minute, minute, day, day, door["tenant"], door["door"],
                 minute, door["doc"]["per_minute"], day, door["doc"]["per_day"])):
            raise TooMany("too many entries, try again later")

    def receive(self, door: dict, values: dict, submission_id: str | None = None) -> tuple[str, bool]:
        """One entry from a website, whose key was already checked by by_key()."""
        self._count(door)
        return _start(self.engine.for_tenant(door["tenant"]), door, values, submission_id, actor=f"door:{door['door']}")


def _doors(store, tenant: str) -> list[dict]:
    rows = store.all("SELECT tenant, door, doc FROM doors WHERE tenant = ? ORDER BY door", (tenant,))
    return [{**r, "doc": loads(r["doc"])} for r in rows]


# ---------------------------------------------------------------------- the staff's side (a logged-in person)

def who_decides(flow, asker: str, config: dict | None = None, person_field: str | None = None, engine=None) -> list[dict] | None:
    """The people who will be asked for a yes, or None when that depends on what is filled in or on the way through."""
    gates = [s for s in flow.steps.values() if s.type == "approval.gate"]
    bands = gates[0].params["policy"]["bands"] if len(gates) == 1 else []
    if len(bands) != 1:
        return None
    names = bands[0]["approvers"]
    if set(re.findall(r"\btrigger\b(?:\.(\w+))?", str(names))) - {person_field}:
        return None
    env = {"config": {**flow.config, **(config or {})}, "trigger": {person_field: asker}, "case": {"started_by": asker}}
    try:
        names = render(names, env)
    except Exception:  # noqa: BLE001  it needs something only a running case has, so there is no answer yet
        return None
    if not isinstance(names, list) or not all(isinstance(n, str) and n for n in names):
        return None
    not_by = [] if "maker" not in gates[0].params else engine.not_by(engine.tenant, [asker]) if engine else [asker]
    names = [n for n in names if n not in not_by]
    if engine is None:
        return [person(n) for n in names] or None
    away, out, asked = Away(engine), [], set(names)
    for n in names:  # an amount can be more than the stand-in may decide, so then only say that this person is away
        other = None if flow.private or gates[0].params.get("amount") else away.stands_in(n, 0, {}, not_by or [asker], asked)
        asked.add(other or n)
        out.append(person(other, for_=n) if other else person(n, away.now()))
    return out or None


def forms(session) -> list[dict]:
    """The forms this person may fill in. Never the door's settings: they hold other people's phone numbers."""
    if not session.can("start"):
        return []
    engine = session.engine_for("start")

    def card(d):
        flow = engine.flow(d["doc"]["flow"])
        return {"door": d["door"], "title": d["doc"]["title"], "fields": d["doc"]["fields"], "private": flow.private,
                "decides": who_decides(flow, session.user.user_id, d["doc"]["config"], d["doc"].get("person_field"), engine)}
    return [card(d) for d in _doors(engine.store, session.user.tenant) if d["doc"]["kind"] == "people"]


def submit(session, door: str, values: dict, submission_id: str | None = None) -> tuple[str, bool]:
    """One entry from a logged-in person. Who sent it comes from the login."""
    engine = session.engine_for("start")
    found = next((d for d in _doors(engine.store, session.user.tenant) if d["door"] == door and d["doc"]["kind"] == "people"), None)
    if found is None:
        raise AccessDenied("there is no such form for you")
    who = session.user.user_id
    return _start(engine, found, values, submission_id, actor=who, person=who)
