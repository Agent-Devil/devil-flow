"""Keys that run out and are fetched again by themselves.

Shopify's newer keys last a day, those of Zoho, Google and Microsoft an hour. What lasts is something else: the name and
password of the app, or a "refresh token". So the stored secret can say how to get the key of the moment:

    {"renew_at": "https://accounts.zoho.in/oauth/v2/token",
     "send": {"grant_type": "refresh_token", "client_id": "...", "client_secret": "...", "refresh_token": "..."}}

`send` goes out as a form, and the answer holds access_token and expires_in (OAuth 2.0, RFC 6749). A step asks for the
secret by its name as always and gets the key of the moment. That key is kept, encrypted, in the same secret:

* it is fetched a little before it runs out, by one worker, while the others wait for it. Some systems end the old key
  when they give a new one, or give a new refresh token each time, so two at once would break each other.
* a key that is refused although it should still be good is thrown away once, and fetched again.
* a new refresh token replaces the old one.

Other keys are renewed with the key itself, and only while it is still good; after that a person
has to log in again. `key_in` says which part of `send` is the key, and the question goes out as a GET (README, "Keys"):

    {"renew_at": "https://...", "key_in": "access_token", "send": {"grant_type": "...", "access_token": "..."}}

The clock (Engine.tick) renews such a key halfway through its life, also when no case uses it. No step waits for that. When it
fails for two days, ops hears it, and then once a week: there are weeks left to do something.
"""
from __future__ import annotations

import json
import time
import urllib.error
from urllib.parse import urlencode, urlsplit

from . import outgoing
from .errors import PermanentError, TransientError

OPEN = {"grant_type", "scope", "client_id", "redirect_uri", "audience", "resource", "account_id"}  # parts that are no secret
UNSAID = 3000  # seconds a key is taken to last when the answer doesn't say
FETCHING = 90  # seconds one worker has for it, before another may try. More than a fetch can take, or two would send the same refresh token
ANSWER = 50  # seconds from the first contact until the whole answer is in, give or take one wait of 30
PATIENCE = 45  # seconds the others wait for that worker
HOUR, DAY = 3600, 86400
ROUND = 60  # seconds the clock spends on such keys in one go: when their system is away, each costs half a minute
KEPT = 30 * DAY  # how long a key with `key_in` is taken to last when the answer doesn't say
YOUNG = 60  # a key younger than this that is refused will not get better by a new one


def read(value: str | None) -> dict | None:
    """The recipe in this secret, or None for a plain key."""
    if not value or not value.lstrip().startswith("{"):
        return None
    try:
        doc = json.loads(value)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) and "renew_at" in doc else None


def problem(value: str) -> str | None:
    """What is wrong with a recipe somebody wants to store."""
    doc = read(value)
    if doc is None:
        return None
    url, send = doc["renew_at"], doc.get("send")
    try:
        outgoing.usable(str(url))
    except outgoing.NotAllowed as e:
        return f"renew_at can't be used: {e}"
    if not str(url).startswith("https://") and urlsplit(str(url)).hostname not in ("localhost", "127.0.0.1"):
        return "renew_at must start with https://, because the app's password goes there"
    if not isinstance(send, dict) or not send.get("grant_type") or not all(isinstance(v, str) and v for v in send.values()):
        return 'send must be like {"grant_type": "refresh_token", "client_id": "...", ...}, with every part filled in'
    if "key_in" in doc and doc["key_in"] not in send:
        return "key_in must name the part of send that is the key itself, like access_token"
    return None


def parts(value: str) -> set[str]:
    """Everything in this secret that nobody may see."""
    doc = read(value)
    if doc is None:
        return {value}
    send = doc.get("send") or {}
    return {v for k, v in send.items() if k not in OPEN and isinstance(v, str)} | ({doc["now"]["key"]} if doc.get("now") else set())


def current(secrets, tenant: str, name: str) -> tuple[str, set[str]] | None:
    """(the key to send now, everything that must not be seen). None when there is no such secret."""
    value, patience = secrets.get(tenant, name), time.monotonic() + PATIENCE
    if read(value) is None:
        return None if value is None else (value, {value})
    if "key_in" in read(value):  # good until the other system says no; keep_alive() renews it in time
        return read(value)["send"][read(value)["key_in"]], parts(value)
    while True:
        with secrets.held(tenant, name) as (value, write):
            doc, now = read(value), secrets.clock.now()
            if doc is None:  # just replaced by a plain key, or deleted
                return None if value is None else (value, {value})
            held = doc.get("now") or {}
            if held and now < held["until"]:
                return held["key"], parts(value)
            ours = now >= doc.get("busy_until", 0)
            if ours:
                write(json.dumps({**doc, "busy_until": now + FETCHING}))
        if ours:
            break
        if time.monotonic() > patience:
            raise TransientError(f"the key '{name}' is being renewed", not_applied=True, answered=True)
        time.sleep(0.2)
    fresh = None
    try:
        fresh = _fetch(doc, name, secrets)
    finally:
        with secrets.held(tenant, name) as (value, write):
            latest = read(value)
            if latest and (latest["renew_at"], latest["send"]) == (doc["renew_at"], doc["send"]):  # nobody put in another meanwhile
                latest.pop("busy_until", None)
                if fresh:
                    latest["now"] = {k: fresh[k] for k in ("key", "until", "since")}
                    if fresh["refresh_token"] and "refresh_token" in latest["send"]:
                        latest["send"] = {**latest["send"], "refresh_token": fresh["refresh_token"]}
                write(json.dumps(latest))
    return fresh["key"], parts(json.dumps(doc)) | {fresh["key"]} | ({fresh["refresh_token"]} if fresh["refresh_token"] else set())


def refused(secrets, tenant: str, name: str, key: str) -> bool:
    """The other system did not take this key. True when it is one that renews itself, and worth a try with a new one."""
    doc = read(secrets.get(tenant, name))
    if doc is None:
        return False
    if "key_in" in doc:
        return doc["send"][doc["key_in"]] != key  # renewed a moment ago. An ended key can't be renewed
    with secrets.held(tenant, name) as (value, write):
        doc = read(value)
        held = (doc or {}).get("now") or {}
        if held.get("key") != key:
            return doc is not None  # another worker has a new one already
        if secrets.clock.now() - held["since"] < YOUNG:
            return False
        write(json.dumps({k: v for k, v in doc.items() if k != "now"}))
        return True


def _fetch(doc: dict, name: str, secrets) -> dict:
    from .security import scrub

    where, hide = outgoing.shown(doc["renew_at"]), parts(json.dumps(doc))
    what = f"could not renew the key '{name}' at {where}"
    try:
        if "key_in" in doc:
            _, raw = outgoing.call("GET", outgoing.with_query(doc["renew_at"], doc["send"]), {"Accept": "application/json"}, None, 30, longest=ANSWER)
        else:
            _, raw = outgoing.call("POST", doc["renew_at"], {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
                                   urlencode(doc["send"]).encode(), 30, longest=ANSWER)
    except urllib.error.HTTPError as e:
        said = scrub(outgoing.said(e, 20_000).decode("utf-8", "replace"), hide)[:300]
        if e.code in (408, 429) or e.code >= 500:
            wait = outgoing.wait_asked(e.headers, secrets.clock.now())
            # "answered" is about the system the step wanted to call: it is not the one that is away
            raise TransientError(f"{what}: HTTP {e.code}", body=said, not_applied=True, answered=True, away=e.code in (502, 503, 504), **({"retry_after_s": wait} if wait else {})) from None
        raise PermanentError(f"{what}: HTTP {e.code}. The app's access may have been taken back", body=said, not_applied=True) from None
    except (outgoing.NotAllowed, outgoing.TooBig) as e:
        raise PermanentError(f"{what}: {e}", not_applied=True) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise TransientError(f"{what}: {e}", not_applied=True, answered=True, away=True) from None
    try:
        got = json.loads(raw)
        key = got["access_token"]
        lasts = float(got.get("expires_in") or (KEPT if "key_in" in doc else UNSAID))
    except (ValueError, TypeError, KeyError):  # Zoho says no with HTTP 200 and {"error": ...}
        said = scrub(raw.decode("utf-8", "replace"), hide)[:300]
        raise PermanentError(f"{what}: the answer has no key in it. The app's access may have been taken back", body=said, not_applied=True) from None
    now, again = secrets.clock.now(), got.get("refresh_token")
    if not isinstance(key, str) or not key:
        raise PermanentError(f"{what}: the answer has no key in it", not_applied=True)
    return {"key": key, "since": now, "until": now + lasts - min(120, lasts / 10), "refresh_token": again if isinstance(again, str) else None}


def keep_alive(engine) -> None:
    """Part of the clock (Engine.tick), about once an hour: renew the keys with `key_in` that are halfway through their life."""
    if engine.clock.now() < engine.keys_looked_at + HOUR:
        return
    engine.keys_looked_at, began = engine.clock.now(), time.monotonic()
    for r in engine.store.all("SELECT tenant, name FROM secrets ORDER BY tenant, name"):
        if time.monotonic() - began > ROUND:  # the clock has other work; those that were tried are not tried again today
            engine.keys_looked_at -= HOUR - 60
            return
        try:
            _keep_one(engine, r["tenant"], r["name"])
        except Exception as e:  # noqa: BLE001 - one client's key must not stop the clock for the others
            print(f"renewing the key '{r['name']}' of {r['tenant']}: {type(e).__name__}", flush=True)


def _keep_one(engine, tenant: str, name: str) -> None:
    secrets, now = engine.for_tenant(tenant).secrets, engine.clock.now()
    if "key_in" not in (read(secrets.get(tenant, name)) or {}):
        return
    with secrets.held(tenant, name) as (value, write):
        doc = read(value)
        if "key_in" not in (doc or {}) or now < doc.get("next", 0):
            return
        write(json.dumps({**doc, "next": now + HOUR}))  # another worker leaves it alone meanwhile
    fresh = wrong = None
    try:
        fresh = _fetch(doc, name, secrets)
    except (PermanentError, TransientError) as e:
        wrong = e
    tell = False
    with secrets.held(tenant, name) as (value, write):
        latest = read(value)
        if not latest or (latest["renew_at"], latest["send"]) != (doc["renew_at"], doc["send"]):
            return  # somebody put in another one meanwhile
        if fresh:
            for k in ("failing", "told"):
                latest.pop(k, None)
            latest.update(send={**latest["send"], latest["key_in"]: fresh["key"]}, until=fresh["until"], next=now + (fresh["until"] - now) / 2)
        else:  # also the usual answer for a key younger than a day
            latest.update(failing=latest.get("failing", now), next=now + DAY)
            tell = now - latest["failing"] >= 2 * DAY - HOUR and now - latest.get("told", 0) >= 7 * DAY - HOUR
            if tell:
                latest["told"] = now
        write(json.dumps(latest))
    if tell:
        _warn(engine, tenant, name, wrong, latest.get("until"))


def _warn(engine, tenant: str, name: str, wrong, until: float | None) -> None:
    import datetime as dt

    from .contacts import ops
    from .steps.core import _reason
    from .storage import tell_us

    ends = f"It ends on {dt.datetime.fromtimestamp(until, dt.timezone.utc):%d %B %Y}" if until else "When it ends is not known"
    text = (f"The key '{name}' of {tenant} can't be renewed: {wrong}{_reason(wrong.details.get('body') or '')[0]}. {ends}. After that its flows stop, "
            "and somebody has to log in there again and store the new key. Doing that now avoids the stop.")
    one = engine.for_tenant(tenant)  # the client's ops, as its latest cases name them; without one, our own team
    rows = one.store.all("SELECT config FROM cases WHERE tenant = ? AND dry_run = 0 ORDER BY created_at DESC LIMIT 20", (tenant,))
    to = next((o for o in (ops(json.loads(r["config"] or "{}")) for r in rows) if o), None)
    if to:
        one.enqueue_message(None, *to, {"kind": "alert", "text": text}, tenant=tenant)
    else:
        tell_us(engine, text)
