"""HTTP API (standard library only). Run with: python -m devil_flow serve

Admin routes need "Authorization: Bearer <key>", with a named key from `python -m devil_flow admin-key` (admin_keys.py) or,
while there are none, $DEVIL_FLOW_API_TOKEN.

  POST /flows                              publish a flow document            -> {flow, version}
                                           (refused if it gets a past correction wrong)
  /savings, /corrections, /flows/check     see devil_flow/insights.py
  POST /flows/dry-run                      {flow: {...}, triggers: [...], config} -> results
  POST /cases                              {flow, trigger, tenant?, config?}  -> {case_id, created}
  GET  /cases?status=                      list cases
  GET  /cases/{id}                         case, tasks and step outputs
  GET  /cases/{id}/journal                 every event
  GET  /cases/{id}/audit                   Markdown audit report
  POST /cases/{id}/steps/{step}/resolve    {action, actor, note, output?}
  GET  /stopped                            steps that stopped for the same reason -> [{group, flow, step, error, count, since, cases}]
  POST /stopped/{group}/retry              {note} -> {sent, left}: all of them again, once the cause is fixed
  POST /cases/{id}/cancel                  {actor, reason}
  GET  /approvals?status=pending           approvals
  POST /approvals/{id}/decide              {approver, decision, sig, note?}

With a person's token (from `python -m devil_flow user add`) instead of the admin token, the same routes work
for that person's own client only, limited by their role (access.py). Who acted is taken from the token.
With DEVIL_FLOW_DEMO_KEY set, that key works like a person's token, but only in a made-up company with its own
throwaway database (demo_login.py).
These need a person's token:
  POST /cases/{id}/steps/{step}/finish     {output}  finish a task for a person
  GET  /secrets                            names of stored passwords and keys (never the values)
  POST /secrets                            {name, value}
  GET  /people   POST /people              {name, role, title?} -> {user_id}, or {user_id, role} -> {token}
  POST /people/{id}/name|role|sign-out     {name, title?} | {role} | a lost phone: all their devices
  POST /people/{id}/known                  the owner knows this person, whom a manager let in
  GET|POST /places                         {name, people: [user_id], page?} -> {id, code, link, qr}  a phone several people use (counter.py);
                                           /places/{id}/code {page?} | people {people} | remove
  POST /pin, /people/{id}/pin-code         {pin}  one's own, for those phones; the owner makes a one-time code to set it there
  POST /people/{id}/remove                 {to?}  out at once; `to` takes over. Later: /people/{id}/take-over {to}
  GET  /people/log, /people/left-behind    what happened to people; what still waits for someone who left
  GET  /questions  POST /questions/seen    open and freshly answered questions; {ids} the asker has read (questions.py)
  GET  /cases/{id}/people                  who can be asked about this request
  GET  /locks                              this person's phone locks, and from which amount a yes needs one (lock.py)
  POST /locks/new, then POST /locks        what the phone needs to make one; {id, key, client, auth, proof?}
  POST /locks/question                     {approval_id} | {for: "older"|"money"} -> what the phone signs; its answer
                                           {id, client, auth, signature} goes in as `lock` with the decision
  POST /locks/money, /locks/{id}/remove    {from_amount, lock}  the owner's rule for the company
  POST /find                                {words} -> the places where it was said, among what this person reads (find.py)
  GET|POST /morning                        a line in the morning about how much waits: {on, minute?, week?} (morning.py)
  GET  /day-sheet  POST /day-sheet/opened  what needs the owner or a lead today (day_sheet.py)
  GET|POST /cases/{id}/originals           {words?, content?}  the message, photo, recording or PDF it came from (originals.py)
  GET  /originals/{id}                     the file; POST /originals/{id}/erase, POST /cases/{id}/erase (owner: all of them)
                                           a yes can carry `seen`: [ids]; it is refused if others are there by then
  POST /keeping                            {days}  how long they are kept after the work is over; /keeping/preview
                                           {days} -> {requests} where something would be erased within the hour
  GET  /colleagues                         who can be given a task, by name
  GET  /rooms                              the rooms this person reads, by server, with the last message and how many are new (rooms.py)
  GET  /rooms/{id}/messages, .../people    ?after= what changed since that number, ?before= older ones; who reads this room
  POST /rooms/{id}/messages, .../read      {words, send_id, case_id?} -> {id, n}; {n} read up to there
  POST /messages/{id}/edit|delete          {words} | the words are erased
  GET|POST /servers                        the owner sets up: {name}; POST /servers/{id}/roles {name}, .../rooms {name, roles},
                                           /chat-roles/{id}/people {user_id, in}, /rooms/{id}/roles {roles: [{id, may_write}]},
                                           and .../name {name}, .../remove for a server, a role or a room
  GET|POST /learning                       {title, kind: video|pdf|practice, link | words | file: {name, content}} (lessons.py)
  GET  /learning/{id}/file, .../people     the PDF; who finished it, for whoever added it and the owner
  POST /learning/{id}/give|done|remove     {role | user_id, given} | {done}
  GET  /days                               due and finished per day for five weeks: this person's, and their teams' (days.py)
  POST /sign-in/codes                      {user_id?, page?} -> {code, expires_at, link, qr}  one device, ten minutes
  GET  /devices  POST /sign-out            {device?}  this person's own devices
  POST /join-code  POST /join-code/stop    {page?}  the code for the wall
  POST /jobs/read                          {words}, {room_id, n} or {sound} -> drafts: who, what, until when (jobs.py); starts nothing
  POST /jobs                               {who, what, due_at?, points?, photo?, send_id} -> {case_id}; the colleague does it, the asker checks it
  GET|POST /repeats                        jobs that come back: {who, what, often, minute?, points?, photo?, send_id}; /repeats/{id}/stop (repeats.py)
  POST /rooms/{id}/catch-up                what matters in the messages one hasn't read, each with its message (catch_up.py)
  GET  /listener                           whether jobs and the AI are there; POST /listener {on}, owner only (listening.py)
  GET  /joining                            who asks to join; POST /joining/{id}/let-in {number, role?, title?} | refuse
  GET  /stories                            ?topic=  news from outside, their topics first; POST /stories/topics {topics} (stories.py)
  GET  /look                               {company, mine, may_set}; POST /look {look}, the whole of one's own (looks.py)
  POST /look/company                       {look}  owner only, with name, logo and own_colours; GET /look/logo the PNG

The screen for a client's people (screen.py):
  GET  /app                                the page, no data in it
  GET  /home                               the start page: one thing at a time, and forms to ask with (home_screen.py)
  GET  /app/data                           what it shows (needs a person's token)
  POST /app/submit                         {door, values, submission_id?}  send in a form (needs a person's token)
  POST /app/design/approve|decline         {proposal_id, seen, note?}  (needs an approver's token; design_screen.py)
  POST /app/connect/web|people|timer       what starts a live flow (needs our engineer's token; connect_screen.py)
  POST /app/company/{action}               the owner's pick, our team's set-up steps (needs a person's token; company_screen.py)

The personal side (personal.py). It takes a key of its own, except for the first two, which take a company sign-in:
  GET  /personal                           {open, made_up}
  POST /personal/start                     {name, adult} -> {key, recovery}
  POST /personal/enter                     {code} -> {key, recovery}  a code from another device, or the recovery code
  GET  /personal/me|list|posts|friends     POST /personal/list {words, day?}, /personal/list/{id}/done|remove
  POST /personal/posts                     {words, to: all|close, for_a_day, send_id}; /personal/posts/{id}/remove
  POST /personal/friends/code, .../add     {page?} -> {code, link, qr}; {code} -> {name}
  POST /personal/friends/{id}/{action}     yes | no | close | not-close | remove
  GET  /personal/look                      {look}; POST /personal/look {look}, the whole of it; {} goes back to the usual
  POST /personal/devices/code|sign-out|leave

Public routes, each with its own check:
  POST /codes/look                         {code} -> {for: "sign_in"|"join", company, name}  (signin.py)
  POST /sign-in                            {code, device?, shared?} -> {token}
  POST /join                               {code, name, job?, device?} -> {token, number, expires_at}
  POST /join/check                         {token} -> {state: waiting|in|refused|over}
  POST /place/open                         {code, device?} -> {token}  the phone belongs to the counter now (counter.py)
  POST /place/look                         {token} -> {place, people: [{id, name, pin: set|missing|resting, rests_until}], quiet_seconds}
  POST /place/enter, /place/pin            {token, user_id, pin}, or with the owner's {code} -> {token} for this person's turn
  GET  /approve?id=&d=&sig=                a confirm page for a link sent to an approver (signature checked)
  POST /approve                            the confirm page's form
  GET  /webhooks/whatsapp                  Meta's subscription check (hub.verify_token)
  POST /webhooks/whatsapp                  button replies, booking chats and reports of messages that did not arrive (X-Hub-Signature-256 checked with the app secret)
  GET|POST /interview/{token}              the interview page behind a private link (signature in the token)
  GET  /bridge/jobs                        Tally bridge: jobs for its tenant (Bearer = tenant secret bridge_token)
  POST /bridge/jobs/{msg_id}               Tally bridge: report what Tally said
  POST /intake                             one entry from a client's website (Bearer = the door's key, intake.py)
  GET  /health                             503 when the worker in this process is stuck, so that the host restarts it
"""
from __future__ import annotations

import html
import io
import json
import os
import re
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import audit, company_screen, connect_screen, design_screen, home_screen, insights, intake, jobs, personal, repeats, qr, screen, social
from .channels import handle_whatsapp_replies, verify_meta_signature
from .delivery import Deliveries
from .access import Session, Users
from .counter import Counter, Turn
from .counter import door_route as counter_door, person_route as counter_route
from .discovery import booking, call_page
from .discovery.sarvam import default_voice
from .admin_keys import AdminKeys
from .crowd import Crowd, address
from .errors import AccessDenied, ApprovalError, FlowInvalid, TenantBreach
from .points import NotReady
from .flow import advice, parse_flow
from .security import same, verify
from .sight import with_names
from .signin import SignIn
from .store import loads

SILENCE = 30  # seconds a caller may send nothing
LONGEST_HEAD = 60  # seconds for the first line and all headers
LONGEST_BODY = 300  # seconds for a whole body to come in: 5 MB over a slow mobile line takes two minutes
LONGEST_SEND = 300  # seconds for our answer to go out, to a slow phone too
STRANGERS_BODY = 65_536  # bytes we take from a caller before we know who it is
MOST_AT_ONCE = 256  # callers inside at the same moment; each has a thread
BIG_FROM_ANYONE = ("/interview/", "/webhooks/", "/bridge/", "/personal/")  # these check the caller themselves
SAFE = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Frame-Options": "DENY",
        "Strict-Transport-Security": "max-age=31536000"}
APPROVE_PAGE = {"Content-Security-Policy": "default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"}


def _for_the_log(line: str) -> str:
    """One line, without the parts of an address that let somebody in."""
    line = re.sub(r"/(interview|personal)/\S+", r"/\1/***", line)
    line = re.sub(r"(?i)([?&](?:sig|token|key|code|hub\.verify_token)=)[^&\s]*", r"\1***", line)
    return "".join(c if c.isprintable() else "\\x%02x" % ord(c) for c in line)


class _Incoming(io.RawIOBase):
    """What a caller sends. Until `end` is cleared, all of it together has to come before that moment."""

    def __init__(self, connection):
        self.connection, self.end = connection, time.monotonic() + LONGEST_HEAD

    def readable(self):
        return True

    def readinto(self, room):
        if self.end is not None:
            left = self.end - time.monotonic()
            if left <= 0:
                raise TimeoutError("the headers came too slowly")
            self.connection.settimeout(min(SILENCE, left))
        return self.connection.recv_into(room)


class _BadRequest(Exception):
    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code = code


class Server(ThreadingHTTPServer):
    request_queue_size = 128  # callers who come at the same moment; Python's own number is 5

    def __init__(self, *args):
        super().__init__(*args)
        self._busy, self._free = 0, threading.Condition()

    def process_request(self, request, client_address):
        with self._free:
            full = self._busy >= MOST_AT_ONCE
            self._busy += not full
        if full:
            try:
                request.settimeout(1)
                request.sendall(b"HTTP/1.0 503 Service Unavailable\r\nRetry-After: 5\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass
            return self.shutdown_request(request)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._free:
                self._busy -= 1
                self._free.notify_all()

    def finish(self, within: float) -> None:
        """Let nobody new in, give those inside this many seconds for their answer, and end serve_forever()."""
        self.shutdown()
        with self._free:
            self._free.wait_for(lambda: not self._busy, max(within, 0))


def bridge_jobs(engine, tenant: str) -> list[dict]:
    engine = engine.for_tenant(tenant)
    rows = engine.store.all("SELECT msg_id, case_id, body FROM outbox WHERE channel = 'tally_bridge' AND recipient = ? AND tenant = ? "
                            "AND status = 'pending' ORDER BY created_at", (tenant, tenant))
    return [{"msg_id": r["msg_id"], "case_id": r["case_id"], **{k: v for k, v in loads(r["body"]).items() if k in ("remote_id", "xml", "step")}}
            for r in rows]


def bridge_report(engine, tenant: str, msg_id: str, result: dict) -> dict:
    """The bridge says what Tally answered. Success resumes the waiting tally step; errors go to a person."""
    engine = engine.for_tenant(tenant)
    with engine.store.tx():
        row = engine.store.one("SELECT * FROM outbox WHERE msg_id = ? AND channel = 'tally_bridge' AND recipient = ? AND tenant = ?",
                               (msg_id, tenant, tenant))
        if row is None:
            raise KeyError("no such job for this tenant")
        if row["status"] != "pending":
            return {"already": row["status"]}
        body = loads(row["body"])
        engine.store.run("UPDATE outbox SET status = 'sent', sent_at = ?, error = ? WHERE msg_id = ?",
                         (engine.clock.now(), None if result.get("ok") else json.dumps(result)[:500], msg_id))
        engine._append(row["case_id"], "bridge_report", body["step"], {"result": result})
        bad = (not result.get("ok")) or result.get("errors") or result.get("exceptions")
        if bad:
            engine.store.run("UPDATE tasks SET status = 'needs_human' WHERE case_id = ? AND step_id = ?", (row["case_id"], body["step"]))
            engine._append(row["case_id"], "step_failed", body["step"],
                           {"kind": "data", "error": "Tally refused the voucher: " + "; ".join(result.get("line_errors") or [str(result.get("error", ""))])})
            engine._refresh_case(row["case_id"])
            return {"resumed": False}
        engine._resume(row["case_id"], body["step"], {"mode": "bridge", "remote_id": body["remote_id"], **result}, actor=f"bridge:{tenant}")
        return {"resumed": True}


def _words(body: dict, name: str) -> str | None:
    """What someone typed, trimmed, or None."""
    v = body.get(name)
    if v is not None and not isinstance(v, str):
        raise ValueError(f"{name} must be text")
    if v and len(v) > 1000:
        raise ValueError(f"{name} is too long")
    return (v or "").strip() or None


def _ids(body: dict) -> list[str]:
    ids = body.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or len(ids) > 200:
        raise ValueError("ids must be a list of at most 200 ids")
    return ids


def _no_number(name: str):
    """NaN and Infinity are not JSON, and no limit holds against them."""
    raise ValueError(f"{name} is not a number")


def _code(made: dict, page, kind: str = "") -> dict:
    """A new code, with a QR code of the page's own address when it sends one. The code goes after the #, which
    browsers don't send, so it is in no server's log."""
    if page is None:
        return {**made, "link": None, "qr": None}
    if not isinstance(page, str) or not re.fullmatch(r"(https://|http://(localhost|127\.0\.0\.1)[:/])[A-Za-z0-9.:/_-]{1,75}", page):
        raise ValueError("page must be the address of the sign-in page, without ? or #")
    link = f"{page}#{kind}{made['code']}"
    return {**made, "link": link, "qr": qr.rows(link)}


def door_route(engine, path: str, body: dict) -> dict | None:
    """The routes for a phone that belongs to nobody yet, or to a counter. The code, or the token it was given, is the check."""
    if path not in ("/codes/look", "/sign-in", "/join", "/join/check") and not path.startswith("/place/"):
        return None
    if not isinstance(body, dict):
        raise ValueError("the body must be a JSON object")
    if path.startswith("/place/"):
        return counter_door(engine, path, body)
    door = SignIn(engine)
    if path == "/codes/look":
        return door.look(body.get("code"))
    if path == "/sign-in":
        return door.enter(body.get("code"), body.get("device"), body.get("shared") is True)
    if path == "/join":
        return door.ask(body.get("code"), body.get("name"), body.get("job"), body.get("device"))
    return door.asked(body.get("token"))


def person_route(s: Session, method: str, path: str, q: dict, body: dict) -> tuple:
    """What a logged-in person asked for, with everyone's name filled in."""
    if isinstance(s, Turn):
        s.allow(method, path)
    if isinstance(s, Turn) and method == "POST":
        code, answer, *more = s.noted(path, lambda: _person_route(s, method, path, q, body))
    else:
        code, answer, *more = _person_route(s, method, path, q, body)
    return code, with_names(s.sight.store, s.user.tenant, answer), *more


def _person_route(s: Session, method: str, path: str, q: dict, body: dict) -> tuple:
    """Routes for a logged-in person. The session checks the role and stays inside the person's client."""
    if not isinstance(body, dict):
        raise ValueError("the body must be a JSON object")
    if body.get("tenant") not in (None, s.user.tenant):
        raise AccessDenied("this token is for another client")
    ours = insights.person_route(s, method, path, q, body) or social.person_route(s, method, path, q, body) \
        or counter_route(s, method, path, body, _code) \
        or jobs.person_route(s, method, path, q, body) or repeats.person_route(s, method, path, body)
    if ours:
        return ours
    route = (method, path)
    if route == ("GET", "/app/data"):
        return 200, screen.data(s)
    if route == ("POST", "/app/submit"):
        cid, created = intake.submit(s, body.get("door"), body.get("values"), body.get("submission_id"))
        return (201 if created else 200), {"case_id": cid, "created": created}
    m = re.fullmatch(r"/app/company/([a-z_]+)", path)
    if m and method == "POST":
        return 200, company_screen.act(s, m.group(1), body)
    m = re.fullmatch(r"/app/design/([a-z]+)", path)
    if m and method == "POST":
        return 200, design_screen.act(s, m.group(1), body)
    m = re.fullmatch(r"/app/connect/([a-z]+)", path)
    if m and method == "POST":
        return 200, connect_screen.act(s, m.group(1), body)
    if route == ("GET", "/me"):
        return 200, {**s.me(), "new_devices": s.new_devices(), "new_locks": s.lock_news()}
    if route == ("POST", "/sign-in/codes"):
        return 201, _code(s.sign_in_code(body.get("user_id")), body.get("page"))
    if route == ("GET", "/devices"):
        return 200, {"devices": s.devices()}
    if route == ("POST", "/sign-out"):
        return 200, {"signed_out": s.sign_out(body.get("device"))}
    if route == ("POST", "/join-code"):
        return 201, _code(s.join_code(), body.get("page"))
    if route == ("POST", "/join-code/stop"):
        return 200, {"stopped": s.stop_joining()}
    if route == ("GET", "/joining"):
        return 200, {"joining": s.joining()}
    m = re.fullmatch(r"/joining/(join_[0-9a-f]+)/(let-in|refuse)", path)
    if m and method == "POST":
        if m[2] == "let-in":
            return 200, s.let_in(m[1], body.get("number"), body.get("role", "member"), body.get("title"))
        s.refuse_join(m[1])
        return 200, {"ok": True}
    if route == ("GET", "/locks"):
        return 200, s.locks()
    if route == ("POST", "/locks/new"):
        return 200, s.lock_to_add()
    if route == ("POST", "/locks"):
        return 201, s.add_lock(body, body.get("proof"))
    if route == ("POST", "/locks/question"):
        return 200, s.lock_question(body.get("approval_id"), body.get("for"))
    if route == ("POST", "/locks/money"):
        s.set_money_lock(body.get("from_amount"), body.get("lock"))
        return 200, {"ok": True}
    m = re.fullmatch(r"/locks/(lock_[0-9a-f]+)/remove", path)
    if m and method == "POST":
        return 200, {"removed": s.remove_lock(m[1])}
    if route == ("GET", "/colleagues"):
        return 200, {"colleagues": s.colleagues()}
    if route == ("GET", "/cases"):
        return 200, {"cases": s.cases(q.get("status"), q.get("flow"))}
    if route == ("POST", "/cases"):
        cid, created = s.start_case(body["flow"], body.get("trigger") or {}, body.get("config"))
        return (201 if created else 200), {"case_id": cid, "created": created}
    if route == ("GET", "/stopped"):
        return 200, {"stopped": s.stopped()}
    m = re.fullmatch(r"/stopped/([0-9a-f]{16})/retry", path)
    if m and method == "POST":
        return 200, s.retry_stopped(m[1], _words(body, "note"))
    if route == ("GET", "/approvals"):
        return 200, {"approvals": s.approvals(q.get("case"), q.get("status"))}
    if route == ("POST", "/hand-over"):
        return 200, s.hand_over(body.get("to"))
    if route == ("GET", "/questions"):
        return 200, s.questions.open()
    if route == ("POST", "/questions/seen"):
        return 200, {"seen": s.questions.seen(_ids(body))}
    m = re.fullmatch(r"/cases/(case_[0-9a-f]+)/people", path)
    if m and method == "GET":
        return 200, {"people": s.questions.may_be_asked(m[1])}
    m = re.fullmatch(r"/questions/(que_[0-9a-f]+)/(answer|later|not-me|withdraw|again|erase)", path)
    if m and method == "POST":
        if m[2] == "answer":
            s.questions.answer(m[1], body.get("words"), body.get("elsewhere") is True)
        elif m[2] == "later":
            s.questions.later(m[1], body.get("day"))
        else:
            getattr(s.questions, m[2].replace("-", "_"))(m[1])
        return 200, {"ok": True}
    m = re.fullmatch(r"/cases/(case_[0-9a-f]+)/questions", path)
    if m and method == "GET":
        return 200, {"questions": s.questions.about(m[1])}
    if m and method == "POST":
        return 201, {"id": s.questions.ask(m[1], body.get("to"), body.get("words"))}
    m = re.fullmatch(r"/cases/(case_[0-9a-f]+)/originals", path)
    if m and method == "GET":
        return 200, {"originals": s.originals.about(m[1]), "kept_days": s.kept_days()}
    if m and method == "POST":
        return 201, {"id": s.add_original(m[1], body.get("words"), body.get("content"))}
    m = re.fullmatch(r"/cases/(case_[0-9a-f]+)/erase", path)
    if m and method == "POST":
        return 200, {"erased": s.originals.erase_all(m[1])}
    m = re.fullmatch(r"/originals/(org_[0-9a-f]+)(/erase)?", path)
    if m and method == "GET" and not m[2]:
        return 200, *s.originals.file(m[1])
    if m and method == "POST" and m[2]:
        s.originals.erase(m[1])
        return 200, {"ok": True}
    if route == ("POST", "/keeping/preview"):
        return 200, {"requests": s.keep_preview(body.get("days"))}
    if route == ("POST", "/keeping"):
        s.keep(body.get("days"))
        return 200, {"kept_days": s.kept_days()}
    if route == ("GET", "/away"):
        return 200, {"away": s.away()}
    if route == ("POST", "/away/preview"):
        return 200, s.preview_away(body.get("stand_in"), body.get("user_id"), body.get("limit"))
    if route == ("POST", "/away"):
        return 200, s.set_away(body.get("until"), body.get("stand_in"), body.get("from"), body.get("user_id"), body.get("limit"))
    if route == ("POST", "/away/end"):
        return 200, {"ended": s.end_away(body.get("user_id"))}
    if route == ("POST", "/find"):
        return 200, s.find(body.get("words"))
    if path == "/morning" and method in ("GET", "POST"):
        return 200, s.morning.show() if method == "GET" else s.morning.set(body.get("on"), body.get("minute"), body.get("week"))
    if route == ("GET", "/day-sheet"):
        return 200, s.day_sheet.show()
    if route == ("POST", "/day-sheet/opened"):
        s.day_sheet.opened()
        return 200, {"ok": True}
    if route == ("GET", "/news"):
        return 200, {"news": s.news(q.get("unseen") == "1")}
    if route == ("POST", "/news/seen"):
        return 200, {"seen": s.news_seen(_ids(body))}
    if route == ("GET", "/flows/open"):
        return 200, {"open": s.openings()}
    if route == ("POST", "/flows/open"):
        s.open_flow(body["flow"], body["user_id"])
        return 200, {"ok": True}
    if route == ("POST", "/flows/close"):
        return 200, {"closed": s.close_flow(body["flow"], body["user_id"])}
    if route == ("POST", "/flows"):
        fid, ver = s.publish(body)
        return 201, {"flow": fid, "version": ver, "advice": s.advice(body)}
    if route == ("POST", "/flows/dry-run"):
        return 200, {"results": s.dry_run(body["flow"], body.get("triggers") or [], body.get("config"))}
    if route == ("GET", "/secrets"):
        return 200, {"names": s.secret_names()}
    if route == ("POST", "/secrets"):
        s.set_secret(body["name"], body["value"])
        return 200, {"ok": True}
    if route == ("GET", "/people"):
        return 200, {"people": s.people()}
    if route == ("POST", "/people"):
        if "user_id" not in body:
            return 201, s.add_named(body.get("name"), body["role"], body.get("title"))
        return 201, {"token": s.add_person(body["user_id"], body["role"])}
    if route == ("GET", "/people/log"):
        return 200, {"log": s.people_log()}
    if route == ("GET", "/people/left-behind"):
        return 200, {"waiting": s.left_behind()}
    m = re.fullmatch(r"/people/([a-z][a-z0-9_.-]*)/(remove|take-over|name|role|sign-out|known)", path)
    if m and method == "POST":
        who, act = m.groups()
        if act == "remove":
            return 200, {"removed": s.remove_person(who, body.get("to"))}
        if act == "take-over":
            return 200, s.take_over(who, body.get("to"))
        if act == "known":
            return 200, {"new": s.know(who)}
        if act == "sign-out":
            return 200, {"devices": s.sign_out_person(who)}
        if act == "name":
            s.name_person(who, body.get("name"), body.get("title"))
        else:
            s.change_role(who, body.get("role"))
        return 200, {"ok": True}
    m = re.fullmatch(r"/approvals/(apr_[0-9a-f]+)/decide", path)
    if m and method == "POST":
        return 200, s.decide(m.group(1), body["decision"], body.get("note"), body.get("lock"), body.get("seen"))
    m = re.fullmatch(r"/cases/(case_[0-9a-f]+)(?:/(card|journal|audit|cancel)|/steps/([a-z][a-z0-9_]*)/(resolve|finish|tick|no-photo|new-date|cannot|hand-on))?", path)
    if m:
        cid, what, step, act = m.groups()
        if method == "GET" and not step:
            if what is None:
                return 200, s.case(cid)
            if what == "card":
                return 200, s.card(cid)
            if what == "journal":
                return 200, {"events": s.journal(cid)}
            if what == "audit":
                return 200, s.audit(cid)
        if method == "POST" and what == "cancel":
            s.cancel(cid, body["reason"])
            return 200, {"ok": True}
        if method == "POST" and act == "resolve":
            s.resolve(cid, step, body["action"], body.get("output"), body.get("note"))
            return 200, {"ok": True}
        if method == "POST" and act == "finish":
            s.finish_task(cid, step, body.get("output") or {})
            return 200, {"ok": True}
        if method == "POST" and act == "tick":
            s.tick(cid, step, body.get("n"), body.get("done"), body.get("reason"))
            return 200, {"ok": True}
        if method == "POST" and act == "no-photo":
            s.no_photo(cid, step)
            return 200, {"ok": True}
        if method == "POST" and act == "new-date":
            s.new_date(cid, step, body.get("day"), _words(body, "reason"))
            return 200, {"ok": True}
        if method == "POST" and act == "cannot":
            s.cannot(cid, step, _words(body, "reason"))
            return 200, {"ok": True}
        if method == "POST" and act == "hand-on":
            s.hand_on(cid, step, body.get("to"), _words(body, "note"))
            return 200, {"ok": True}
    return 404, {"error": "not found"}


class Api:
    def __init__(self, engine, token: str | None, insecure: bool = False, interviewer=None, voice=None, demo=None, worker=None):
        self.engine = engine
        self.worker = worker  # cli.Worker, when the work is done in this process too
        self.interviewer = interviewer  # the AI model for interviews; None: Claude if there is a key
        self.voice = voice  # the speech service for interviews; None: Sarvam if there is a key
        self.demo = demo  # demo_login.DemoLogin, or None: no made-up company on this server
        self.token = token
        self.insecure = insecure
        self.keys = AdminKeys.from_env()
        self.crowd = Crowd()
        if not token and not self.keys and not insecure:
            raise RuntimeError("set DEVIL_FLOW_ADMIN_KEYS or DEVIL_FLOW_API_TOKEN (or pass --insecure-dev for local testing)")

    def handler(self):
        api = self

        class H(BaseHTTPRequestHandler):
            server_version = "DevilFlow/0.1"
            timeout = SILENCE  # without it a caller who sends nothing keeps a thread for ever

            def setup(self):
                super().setup()
                self.rfile.close()
                self._incoming = _Incoming(self.connection)
                self.rfile = io.BufferedReader(self._incoming)

            def parse_request(self):
                try:
                    return super().parse_request()
                finally:
                    self._incoming.end = None  # the body has its own limit
                    self.connection.settimeout(SILENCE)
            answered = False
            _sent = frozenset()
            admin = None  # the name of the admin key, once it was checked

            def log_message(self, fmt, *args):  # quieter logs, no bodies
                by = getattr(self, "admin", None)
                print("%s %s%s" % (self.address_string(), _for_the_log(fmt % args), f" key={by}" if by else ""))

            def send_response(self, *a, **k):
                self._sent = frozenset()
                super().send_response(*a, **k)

            def send_header(self, name, value):
                self._sent = self._sent | {name.lower()}
                super().send_header(name, value)

            def end_headers(self):
                for k, v in SAFE.items():  # unless the page has its own
                    if k.lower() not in self._sent:
                        self.send_header(k, v)
                self.answered = True
                super().end_headers()

            def _send(self, code, obj=None, ctype="application/json", raw: bytes | None = None, headers: dict | None = None):
                data = raw if raw is not None else (json.dumps(obj, default=str, ensure_ascii=False).encode() if ctype == "application/json" else str(obj).encode())
                self.send_response(code)
                self.send_header("Content-Type", ctype + ("; charset=utf-8" if "json" in ctype or "text" in ctype else ""))
                self.send_header("Content-Length", str(len(data)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)

            def _body(self, limit: int = 5_000_000) -> bytes:
                if self.headers.get("Transfer-Encoding"):  # sent in pieces, which we would take for an empty body
                    raise _BadRequest(411, "send the length of the body (Content-Length)")
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 <= n <= limit:
                    raise _BadRequest(413, "body too large")
                raw, end = bytearray(), time.monotonic() + LONGEST_BODY
                self.connection.settimeout(SILENCE)
                try:
                    while len(raw) < n:
                        piece = self.rfile.read1(min(n - len(raw), 65536))
                        if not piece:  # half a form still reads like a form, so it must not go further
                            raise _BadRequest(400, "the connection ended before the whole body was here")
                        raw += piece
                        if time.monotonic() > end:
                            raise TimeoutError
                except TimeoutError:
                    raise _BadRequest(408, "the body came too slowly") from None
                finally:
                    self.connection.settimeout(LONGEST_SEND)
                return bytes(raw)

            def _size(self) -> int:
                said = self.headers.get("Content-Length") or "0"
                return int(said) if said.isascii() and said.isdigit() else 0

            def _json(self, raw: bytes, anything: bool = False):
                body = json.loads(raw or b"{}", parse_constant=_no_number)
                if not anything and not isinstance(body, dict):
                    raise ValueError("the body must be a JSON object")
                return body

            def _admin(self) -> bool:
                if api.insecure:
                    return True
                got = self._key()
                if api.keys is not None:
                    self.admin = api.keys.who(got)
                    return self.admin is not None
                return bool(api.token) and same(got, api.token)

            def _key(self) -> str:
                return (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()

            def _person(self):
                got = self._key()
                return Users(api.engine).login(got) or Counter(api.engine).turn(got) or (api.demo.login(got) or api.demo.turn(got) if api.demo else None)

            def _with_key(self, case_id: str, did: str) -> None:
                """In the case's own record: which admin key did this. The name in the body is only what the caller says."""
                if self.admin:
                    with api.engine.store.tx():
                        api.engine._append(case_id, "admin_key_used", None, {"key": self.admin, "did": did})

            def _bridge_tenant(self) -> str | None:
                tenant = self.headers.get("X-Bridge-Tenant") or ""
                got = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
                want = api.engine.secrets.get(tenant, "bridge_token") if tenant else None
                return tenant if want and same(got, want) else None

            def do_GET(self):
                self._answer("GET")

            def do_HEAD(self):  # what many uptime checks send
                self._answer("GET")

            def do_POST(self):
                self._answer("POST")

            def _answer(self, method):
                self.connection.settimeout(LONGEST_SEND)
                try:
                    self._route(method)
                    return
                except _BadRequest as e:
                    code, why = e.code, str(e)
                except Exception as e:  # noqa: BLE001 - a caller always gets an answer, and the log says what happened
                    if self.answered and isinstance(e, OSError):
                        return  # the caller went away while we were sending
                    traceback.print_exc()
                    if self.answered:
                        return
                    code, why = 500, "something went wrong on our side"
                try:
                    self._send(code, {"error": why})
                except OSError:
                    pass  # nobody is there to hear it

            def _route(self, method):
                u = urllib.parse.urlparse(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                path = u.path.rstrip("/") or "/"
                eng = api.engine
                try:
                    if path != "/health" and not api.crowd.lets_in(address(self.client_address[0], self.headers)):
                        return self._send(429, {"error": "too many requests; wait a moment"}, headers={"Retry-After": "5"})
                    if path == "/intake" and method == "POST":
                        return self._intake()
                    if method == "POST" and not path.startswith(BIG_FROM_ANYONE) and self._size() > STRANGERS_BODY and not (self._admin() or self._person()):
                        return self._send(401, {"error": "missing or wrong API token"})
                    raw = self._body() if method == "POST" else b""
                    if path == "/health":
                        ok = api.worker is None or api.worker.alive()
                        return self._send(200 if ok else 503, {"ok": ok})
                    if path == "/app" and method == "GET":
                        return screen.send_page(self)
                    if path == "/home" and method == "GET":
                        return home_screen.send_page(self)
                    if path in home_screen.FONTS and method == "GET":
                        return home_screen.send_font(self, path)
                    # ---------------- public routes with their own checks
                    if path == "/personal" or path.startswith("/personal/"):
                        key = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
                        return self._send(*personal.handle(eng, api.demo, method, path, key, self._json(raw), _code), headers={"Cache-Control": "no-store"})
                    if path == "/approve":
                        return self._approve_page(method, q, raw)
                    if path == "/webhooks/whatsapp":
                        if method == "GET":
                            wanted = os.environ.get("DEVIL_FLOW_WA_VERIFY_TOKEN")
                            if wanted and q.get("hub.mode") == "subscribe" and same(q.get("hub.verify_token"), wanted):
                                return self._send(200, q.get("hub.challenge", ""), "text/plain")
                            return self._send(403, {"error": "bad verify token"})
                        secret = os.environ.get("DEVIL_FLOW_WA_APP_SECRET", "")
                        if not secret or not verify_meta_signature(secret, raw, self.headers.get("X-Hub-Signature-256")):
                            return self._send(401, {"error": "bad signature"})
                        hook = self._json(raw)
                        return self._send(200, {"results": handle_whatsapp_replies(eng, hook), "not_delivered": Deliveries(eng).reports(hook), "bookings": booking.handle_whatsapp(eng, hook)})
                    if path.startswith("/interview/"):
                        model = api.interviewer or call_page.default_model()
                        code, ctype, page = call_page.handle(eng, method, path.removeprefix("/interview/"), raw,
                                                             "json" in (self.headers.get("Accept") or ""), model,
                                                             api.voice or default_voice(), self.headers.get("Content-Type") or "")
                        return self._send(code, ctype=ctype, raw=page.encode(), headers={
                            **call_page.HEADERS, **({"Location": path} if code == 303 else {})})
                    if path.startswith("/bridge/"):
                        tenant = self._bridge_tenant()
                        if not tenant:
                            return self._send(401, {"error": "bad bridge credentials"})
                        if path == "/bridge/jobs" and method == "GET":
                            return self._send(200, {"jobs": bridge_jobs(eng, tenant)})
                        m = re.fullmatch(r"/bridge/jobs/(msg_[0-9a-f]+)", path)
                        if m and method == "POST":
                            return self._send(200, bridge_report(eng, tenant, m.group(1), self._json(raw)))
                        return self._send(404, {"error": "not found"})
                    if method == "POST":
                        body = self._json(raw) if path.startswith(("/join", "/sign-in", "/codes/", "/place/")) else {}
                        made_up = api.demo.door(body) if api.demo and isinstance(body, dict) and not SignIn(eng).knows(body.get("code"), body.get("token")) \
                            and not Counter(eng).knows(body.get("code"), body.get("token")) else None
                        opened = door_route(made_up or eng, path, body)
                        if opened is not None:
                            return self._send(200, opened)
                    # ---------------- admin routes
                    if not self._admin():
                        session = self._person()
                        if session:
                            body = self._json(raw) if method == "POST" else {}
                            code, res, *ctype = person_route(session, method, path, q, body)
                            if isinstance(res, bytes):  # a file somebody sent: shown by our page, never opened as a page, and not kept by the browser
                                return self._send(code, ctype=ctype[0], raw=res, headers={
                                    "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", "Content-Disposition": "attachment",
                                    "Content-Security-Policy": "default-src 'none'; sandbox"})
                            return self._send(code, res, *ctype or ["text/markdown" if isinstance(res, str) else "application/json"])
                        return self._send(401, {"error": "missing or wrong API token"})
                    body = self._json(raw) if method == "POST" else {}
                    ours = insights.route(eng, method, path, q, body)
                    if ours:
                        return self._send(*ours)
                    if path == "/storage" and method == "GET":  # only with the admin token: it counts all clients
                        return self._send(200, eng.storage.report())
                    if path == "/flows" and method == "POST":
                        fid, ver = insights.release(eng, body, by=body.get("_published_by"))
                        return self._send(201, {"flow": fid, "version": ver, "advice": advice(parse_flow(body), eng.registry)})
                    if path == "/flows/dry-run" and method == "POST":
                        return self._send(200, {"results": eng.dry_run(body["flow"], body.get("triggers") or [], config=body.get("config"))})
                    if path == "/cases" and method == "POST":
                        cid, created = eng.start_case(body["flow"], body.get("trigger") or {}, tenant=body.get("tenant", "default"),
                                                      config=body.get("config"), actor=body.get("actor"))
                        if created:
                            self._with_key(cid, "start")
                        return self._send(201 if created else 200, {"case_id": cid, "created": created})
                    if path == "/cases" and method == "GET":
                        return self._send(200, {"cases": eng.cases(q.get("status"), q.get("flow"))})
                    if path == "/approvals" and method == "GET":
                        return self._send(200, {"approvals": eng.approvals(q.get("case"), q.get("status"))})
                    m = re.fullmatch(r"/approvals/(apr_[0-9a-f]+)/decide", path)
                    if m and method == "POST":
                        settled = eng.decide(m.group(1), body["approver"], body["decision"], body["sig"], body.get("note"))
                        if self.admin:
                            self._with_key(eng.store.one("SELECT case_id FROM approvals WHERE approval_id = ?", (m.group(1),))["case_id"], body["decision"])
                        return self._send(200, settled)
                    m = re.fullmatch(r"/cases/(case_[0-9a-f]+)(/[a-z_/]+)?", path)
                    if m:
                        cid, rest = m.group(1), m.group(2) or ""
                        if rest == "" and method == "GET":
                            return self._send(200, {"case": eng.case(cid), "tasks": eng.tasks(cid), "outputs": eng.state(cid).outputs})
                        if rest == "/journal":
                            return self._send(200, {"events": eng.journal(cid)})
                        if rest == "/audit":
                            return self._send(200, audit.report(eng, cid), "text/markdown")
                        if rest == "/cancel" and method == "POST":
                            eng.cancel(cid, body["actor"], body["reason"])
                            self._with_key(cid, "cancel")
                            return self._send(200, {"ok": True})
                        m2 = re.fullmatch(r"/steps/([a-z][a-z0-9_]*)/resolve", rest)
                        if m2 and method == "POST":
                            eng.resolve(cid, m2.group(1), body["action"], body["actor"], body.get("output"), body.get("note"))
                            self._with_key(cid, f"resolve {m2.group(1)}")
                            return self._send(200, {"ok": True})
                    return self._send(404, {"error": "not found"})
                except FlowInvalid as e:
                    return self._send(422, {"error": "flow is not valid", "problems": e.problems})
                except ApprovalError as e:
                    return self._send(409, {"error": str(e)})
                except AccessDenied as e:
                    return self._send(403, {"error": str(e)})
                except TenantBreach:
                    return self._send(403, {"error": "not allowed"})
                except (KeyError, ValueError) as e:
                    return self._send(400, {"error": str(e), **({"missing": e.missing} if isinstance(e, NotReady) else {})})

            def _intake(self):
                """One entry from a client's website. The answer says only that it arrived."""
                doors = intake.Doors(api.engine)
                door = doors.by_key((self.headers.get("Authorization") or "").removeprefix("Bearer ").strip())
                if door is None or door["doc"]["kind"] != "web":
                    return self._send(401, {"error": "bad key"})
                raw = self._body(intake.MAX_BYTES)
                if (self.headers.get("Content-Type") or "").startswith("application/x-www-form-urlencoded"):
                    values = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()}
                else:
                    values = self._json(raw, anything=True)  # the door says itself what is wrong with it
                sent_id = values.get("submission_id") if isinstance(values, dict) else None
                try:
                    doors.receive(door, values, self.headers.get("Idempotency-Key") or sent_id)
                except intake.TooMany as e:
                    return self._send(429, {"error": str(e)})
                return self._send(200, {"received": True})

            def _approve_page(self, method, q, raw):
                if method == "POST":
                    q = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()}
                aid, d, sig = q.get("id", ""), q.get("d", ""), q.get("sig", "")
                if d not in ("approve", "reject") or not verify(sig, aid, d):
                    return self._send(403, "<p>This link is not valid.</p>", "text/html")
                row = api.engine.store.one("SELECT * FROM approvals WHERE approval_id = ?", (aid,))
                if row is None:
                    return self._send(404, "<p>Unknown request.</p>", "text/html")
                req = loads(row["request"])
                if method == "GET":
                    facts = "".join(f"<tr><th>{html.escape(str(k))}</th><td>{html.escape(str(v))}</td></tr>" for k, v in (req.get("facts") or {}).items())
                    more = f"<p><b>{html.escape(str(req['line']))}</b></p>" if req.get("line") else ""
                    if req.get("failed"):
                        more += f"<p><b>Failed: {html.escape('; '.join(req['failed']))}.</b> A yes needs a reason in the note.</p>"
                    page = (f"<!doctype html><meta name=viewport content='width=device-width'><title>Approval</title>"
                            f"<h2>{html.escape(req.get('message', ''))}</h2>{more}<table>{facts}</table>"
                            f"<form method=post><input type=hidden name=id value='{html.escape(aid)}'>"
                            f"<input type=hidden name=d value='{d}'><input type=hidden name=sig value='{html.escape(sig)}'>"
                            f"<label>Note <input name=note></label> <button>Confirm: {d}</button></form>")
                    return self._send(200, page, "text/html", headers=APPROVE_PAGE)
                note = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()}.get("note")
                try:
                    res = api.engine.decide(aid, row["approver"], d, sig, note)
                except ApprovalError as e:
                    return self._send(409, f"<p>{html.escape(str(e))}</p>", "text/html")
                return self._send(200, f"<p>Recorded: {d}. {'' if res.get('pending') else 'The request is settled.'}</p>", "text/html")

        return H

    def server(self, host: str = "127.0.0.1", port: int = 8080) -> Server:
        srv = Server((host, port), self.handler())
        print(f"Devil Flow API on http://{host}:{srv.server_port}", flush=True)
        return srv

    def serve(self, host: str = "127.0.0.1", port: int = 8080):  # pragma: no cover
        self.server(host, port).serve_forever()
