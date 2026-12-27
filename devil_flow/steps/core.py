"""General step types: set values, stop with a reason, claim business keys, human tasks, approval gates, HTTP."""
from __future__ import annotations

import base64
import math
import json
import re
import socket
import time
import urllib.error
from urllib.parse import quote, urljoin, urlsplit

from .. import expr, outgoing, renewed
from ..contacts import contact, not_a_person
from ..errors import DataError, PermanentError, StepError, Suspend, TransientError
from ..limits import own_limits
from ..outgoing import with_query
from .base import NOT_DONE, StepType

MOST_PAGES = 500  # of one list
BEARER = "Authorization: Bearer {key}"
AUTH_AS = re.compile(r"[A-Za-z][A-Za-z0-9-]*: ?[ -~]*\{key\}[ -~]*")
SHORT_WAIT = 10  # seconds between two pages, when the other system asks for it
ALL_WAITS = 300  # for one list


class SetStep(StepType):
    name = "core.set"
    side_effect = "pure"
    open_params = True
    description = "Output its params as they are, after expressions are filled in. Use it to reshape data."

    def run(self, ctx, p):
        return dict(p)


class FailStep(StepType):
    name = "core.fail"
    side_effect = "pure"
    params = {"message": {"type": "string", "required": True}, "details": {"type": "any"}}
    description = "Stop here and hand the case to a person with a message (a data error)."

    def run(self, ctx, p):
        raise DataError(p["message"], **({"details": p["details"]} if p.get("details") is not None else {}))


class ClaimKeyStep(StepType):
    """Catches duplicates across cases: a bill re-sent as a photo after the PDF has a different file hash
    (so a different case key) but the same vendor GSTIN + bill number, or vendor + date + total."""

    name = "core.claim_keys"
    side_effect = "pure"
    params = {"namespace": {"type": "string", "required": True}, "keys": {"type": "list", "required": True}}
    description = "Claim business keys for this case; stop for a person if another case already holds one."

    def run(self, ctx, p):
        store = ctx.engine.store
        keys = [str(k) for k in p["keys"] if k not in (None, "", [])]
        with store.tx():
            for k in keys:
                row = store.one("SELECT case_id FROM business_keys WHERE tenant = ? AND namespace = ? AND bkey = ?",
                                (ctx.tenant, p["namespace"], k))
                if row and row["case_id"] != ctx.case_id:
                    raise DataError(f"looks like a duplicate of case {row['case_id']} (same {p['namespace']} key {k})",
                                    duplicate_of=row["case_id"], key=k)
            for k in keys:
                if not store.one("SELECT 1 AS x FROM business_keys WHERE tenant = ? AND namespace = ? AND bkey = ?",
                                 (ctx.tenant, p["namespace"], k)):
                    store.run("INSERT INTO business_keys (tenant, namespace, bkey, case_id, step_id, created_at) "
                              "VALUES (?, ?, ?, ?, ?, ?)",
                              (ctx.tenant, p["namespace"], k, ctx.case_id, ctx.step_id, ctx.engine.clock.now()))
        return {"claimed": keys}


class HumanTaskStep(StepType):
    name = "human.task"
    side_effect = "pure"
    params = {
        "assignee": {"type": "string", "required": True},
        "title": {"type": "string", "required": True},
        "instructions": {"type": "string"},
        "data": {"type": "any"},
        "channel": {"type": "string"},
        "due_hours": {"type": "number"},
        "due": {"type": "string"},
        "tell_after_hours": {"type": "number"},
        "same_as": {"type": "string"},
        "points": {"type": "list"},
        "photo": {"type": "boolean"},
    }
    description = ("Pause and ask a person to do something and enter the result (complete it with resolve/complete). "
                   "due_hours, or due as 2026-12-30, says when it is needed; then the person is reminded, and tell_after_hours "
                   "later (24 when not set) whoever asked hears that it is late. "
                   "same_as names an earlier human.task: whoever had that one last gets this one too, also after it was handed on. "
                   "points is a list of short sentences the person must tick, and photo: true asks for a photo of the work; "
                   "without them the task can't be finished.")

    def check(self, step, flow):
        from ..points import checked, yes_or_no
        problems, before = [], step.params.get("same_as")
        if before is not None and (before not in flow.ancestors(step.id) or flow.steps[before].type != self.name):
            problems.append("same_as must name a human.task that comes before this one")
        for name, check in (("points", checked), ("photo", yes_or_no)):
            value = step.params.get(name)
            if isinstance(value, str) or isinstance(value, list) and any(isinstance(v, str) and (v.startswith("=") or "{{" in v) for v in value):
                continue  # worked out from the request, so it is checked when the task is handed out
            try:
                check(value)
            except ValueError as e:
                problems.append(str(e))
        return problems

    def run(self, ctx, p):
        from ..duties import due_of, work_hours
        from ..points import checked, yes_or_no
        try:
            points, photo = checked(p.get("points")), yes_or_no(p.get("photo"))
        except ValueError as e:
            raise DataError(f"what must be ticked or shown: {e}") from None
        try:
            work = work_hours(ctx.config)
        except ValueError as e:  # the person must get the task all the same
            ctx.note("the working hours can't be used, so all hours count", why=str(e))
            work = None
        try:
            due = due_of(p, ctx.now.timestamp(), work)
            late = p.get("tell_after_hours")
            if late is not None and not 0 < float(late) <= 8760:
                raise ValueError("tell_after_hours must be more than 0, and at most a year")
        except ValueError as e:
            raise DataError(f"the time this is needed: {e}") from None
        had = ctx.engine.assignee(ctx.case_id, p["same_as"]) if p.get("same_as") else None
        if had and ctx.engine.may_take(had):
            p = {**p, "assignee": had}
        person = contact(ctx.config, p["assignee"]) or {}
        extra = [f"{len(points)} point{'s' * (len(points) > 1)} to tick"] * bool(points) + ["a photo to add"] * photo
        ctx.send(p.get("channel") or person.get("channel", "console"), person.get("address", p["assignee"]),
                 {"kind": "human_task", "case_id": ctx.case_id, "step": ctx.step_id, "title": p["title"],
                  "text": (p.get("instructions") or p["title"]) + (f" ({' and '.join(extra)})" if extra else ""), "data": p.get("data")})
        raise Suspend("waiting for a person", assignee=p["assignee"], title=p["title"], **({"due": due} if due else {}),
                      **({"tell_after_hours": float(late)} if late is not None else {}),
                      **({"points": points} if points else {}), **({"photo": True} if photo else {}))


class ApprovalGateStep(StepType):
    """Pauses the case until the right people approve.

    params
      amount        number the policy bands are chosen by (e.g. the bill total)
      message       what the approver reads
      facts         the evidence shown with the request (vendor, bill no., amount)
      picture       link to the picture the question is about, or a list of them, sent along with it
      line          the one thing to know before answering ("Third ladder this month"), shown largest
      checks        [{"name": "The payee is on our list", "ok": "=trigger.payee in config.payees"}]. Whatever is not
                    exactly true has failed. Then the message has no button for a yes, and a yes needs a reason
      lock          true: a yes needs the approver's phone lock and can only be given in the app (lock.py). For a new
                    payee or changed bank details. For amounts the owner sets it for the whole company
      maker         who created the request; they can never approve it (maker-checker), and
                    neither can whoever started the case, even when the name turns out empty. Without this
                    setting, the person who started the case may approve it
      policy        {"bands": [{"up_to": 50000, "approvers": ["owner"], "quorum": 1},
                               {"up_to": null,  "approvers": ["owner", "partner"], "quorum": 2}]}
      timeout_hours how long before the request expires (default 24)
      escalate_to   people asked once if the first round expires, or at once when too few others may answer, each
                    within their own limit. As many people as before must agree, and a yes that was given stands.
                    With too few new people, whoever was silent is reminded instead
      channel       default channel when a person has none (console, whatsapp)

    Approver ids are looked up in config.people: {"owner": {"address": "+9198...", "channel": "whatsapp"}}.
    Output: {"approved": true|false, "approvers": [...], "rejected_by": ..., "note": ..., "decided_at": ...}
    One rejection rejects. Route on it with an edge ``when: "=gate.approved"``.
    """

    name = "approval.gate"
    side_effect = "pure"
    params = {
        "amount": {"type": "number"},
        "message": {"type": "string", "required": True},
        "facts": {"type": "object"},
        "picture": {"type": "any"},
        "line": {"type": "string"},
        "checks": {"type": "list"},
        "lock": {"type": "boolean"},
        "maker": {"type": "string"},
        "policy": {"type": "object", "required": True},
        "timeout_hours": {"type": "number"},
        "escalate_to": {"type": "list"},
        "channel": {"type": "string"},
    }
    description = "Pause until approvers chosen by amount band approve (signed replies, maker-checker, quorum, escalation)."

    def check(self, step, flow):
        policy = step.params.get("policy")
        if not isinstance(policy, dict):  # worked out from the request, it could name anyone
            return ["policy must be written out, not computed; only the names in it may be"]
        bands = policy.get("bands")
        if not isinstance(bands, list) or not bands or not all(isinstance(b, dict) for b in bands):
            return ["policy.bands must be a non-empty list, each like {\"up_to\": 50000, \"approvers\": [\"owner\"], \"quorum\": 1}"]
        problems = []
        last = None
        for i, b in enumerate(bands):
            who, quorum, up = b.get("approvers"), b.get("quorum", 1), b.get("up_to")
            if not isinstance(who, list) or not who:
                problems.append(f"policy band {i + 1} has no approvers; write them as a list")
                who = []
            if not isinstance(quorum, int) or isinstance(quorum, bool) or quorum < 1:
                problems.append(f"policy band {i + 1}: quorum must be a whole number from 1")
            elif who and quorum > len(who):
                problems.append(f"policy band {i + 1}: quorum is larger than its approver list")
            if up is not None and (not isinstance(up, (int, float)) or isinstance(up, bool)):
                problems.append(f"policy band {i + 1}: up_to must be a number, or null for any amount")
            elif i < len(bands) - 1 and up is None:
                problems.append("only the last policy band can have up_to: null; the ones after it would never be used")
            elif up is not None:
                if last is not None and up <= last:
                    problems.append("policy bands must be in increasing order of up_to")
                last = up
        if bands[-1].get("up_to") is not None:
            problems.append("the last policy band must have up_to: null (covers any amount)")
        if len(bands) > 1 and "amount" not in step.params:
            problems.append("a policy with several bands needs an amount; without one the first band would always be used")
        escalate = step.params.get("escalate_to")
        people = [a for b in bands if isinstance(b.get("approvers"), list) for a in b["approvers"]] + (escalate if isinstance(escalate, list) else [])
        problems += [f"approver '{a}' sounds like a machine, and a yes is given by a person" for a in people if not_a_person(a)]
        if not isinstance(step.params.get("lock", False), bool):
            problems.append("lock must be true or false")  # not worked out from the request, which could switch it off
        checks = step.params.get("checks", [])
        if not isinstance(checks, list) or not all(isinstance(c, dict) and set(c) == {"name", "ok"} and isinstance(c["name"], str) for c in checks):
            problems.append('checks must be a list like [{"name": "The payee is on our list", "ok": "=..."}]')
        return problems

    @staticmethod
    def _amount(p) -> float:
        """Whatever isn't clearly an amount goes to a person. Counted as 0 it would go to whoever decides
        the smallest amounts, and the owner's limit for the phone's lock wouldn't count."""
        if "amount" not in p:
            if len(p["policy"]["bands"]) > 1:  # a flow published before check() refused this
                raise DataError("the policy goes by amount, but this step is not given one")
            return 0.0
        value = p["amount"]
        try:
            amount = float(value) if isinstance(value, (int, float, str)) and not isinstance(value, bool) else math.nan
        except (ValueError, OverflowError):
            amount = math.nan
        if not math.isfinite(amount):
            raise DataError("the amount is missing or not a number")
        return amount

    def run(self, ctx, p):
        amount = self._amount(p)
        band = next(b for b in p["policy"]["bands"] if b.get("up_to") is None or abs(amount) <= float(b["up_to"]))  # money that comes back is money too

        def person(pid):
            info = contact(ctx.config, pid)
            if info is None:
                raise DataError(f"approver '{pid}' is not in config.people")
            if not_a_person(pid):
                raise DataError(f"approver '{pid}' sounds like a machine, and a yes is given by a person")
            return {"id": pid, **info}

        approvers = [person(a) for a in band["approvers"]]
        escalate = [person(a) for a in (p.get("escalate_to") or [])]
        # The maker can be a name someone typed or left out, so whoever started the case may not approve it either.
        not_by = [who for who in (p["maker"], ctx.env["case"]["started_by"]) if who] if "maker" in p else []
        ctx.open_approval(approvers=approvers, quorum=int(band.get("quorum", 1)),
                          timeout_s=float(p.get("timeout_hours") or 24) * 3600, message=p["message"],
                          facts={**(p.get("facts") or {}), "amount": amount}, line=p.get("line"), picture=p.get("picture") or None,
                          failed=[str(c["name"] or "a check without a name") for c in p.get("checks") or [] if c["ok"] is not True], lock=p.get("lock") is True, maker=p.get("maker"), not_by=not_by,
                          escalate_to=escalate, channel=p.get("channel") or "console", own_limits=own_limits(p["policy"]["bands"]))
        raise Suspend("waiting for approval", band=band)


def _with_key(ctx, key: str, how: str | None) -> dict:
    """The header that carries the key, in the way the other system wants it."""
    how = how or BEARER
    if any(c in key for c in "\r\n"):
        raise PermanentError("the stored key has a line break in it; store it again", not_applied=True)
    if how == "basic":
        packed = base64.b64encode(key.encode()).decode()
        ctx.hide(packed, *key.split(":", 1))
        return {"Authorization": f"Basic {packed}"}
    if not AUTH_AS.fullmatch(how):
        raise PermanentError(f"auth_as must be like '{BEARER}', or basic", not_applied=True)
    name, text = how.split(":", 1)
    return {name: text.strip().replace("{key}", key)}


class _Http(StepType):
    params = {
        "url": {"type": "string", "required": True},
        "query": {"type": "object"},
        "headers": {"type": "object"},
        "json": {"type": "any"},
        "auth_secret": {"type": "string"},
        "auth_as": {"type": "string"},
        "timeout_s": {"type": "number"},
        "safe_to_resend": {"type": "bool"},
    }
    connector = "http"
    usual_empty = ("auth_as", "query_names", "query_always")
    method = "GET"

    def check(self, step, flow):
        how = step.params.get("auth_as")
        if how is None or str(how).startswith("=") or how == "basic" or AUTH_AS.fullmatch(str(how)):
            return []
        return [f"auth_as must be like '{BEARER}' or 'X-Api-Key: {{key}}', or basic for a key that is name:password"]

    def line(self, p):
        a = urlsplit(p["url"])
        return f"{a.scheme}://{a.hostname}" + (f":{a.port}" if a.port else "")

    def _call(self, ctx, p, idem_key=None):
        return self._ask(ctx, p, with_query(p["url"], p.get("query")), idem_key)[0]

    def _ask(self, ctx, p, url, idem_key=None):
        """(the step's output, the headers of the answer, its size)"""
        headers = {"Accept": "application/json", **(p.get("headers") or {})}
        key = None
        if p.get("auth_secret"):
            key = ctx.secret(p["auth_secret"], url)
            headers.update(_with_key(ctx, key, p.get("auth_as")))
        data = None
        if p.get("json") is not None:
            data = json.dumps(p["json"]).encode()
            headers["Content-Type"] = "application/json"
        if idem_key:
            headers["Idempotency-Key"] = idem_key
        try:
            try:
                status, got, raw = outgoing.fetch(self.method, url, headers, data, float(p.get("timeout_s") or 30))
            except urllib.error.HTTPError as e:
                if not p.get("answer_from") or e.code not in (302, 303):
                    raise
                status, got, raw = self._answer_elsewhere(url, e, p)
        except outgoing.NotAllowed as e:
            raise PermanentError(f"the web address can't be used: {e}", not_applied=True)
        except outgoing.TooBig as e:
            if self.side_effect == "read":
                raise DataError(f"{e}. Ask for less at a time")
            status, got, raw = 200, {}, b""  # the write went through; only its answer is of no use
        except urllib.error.HTTPError as e:
            whole = ctx.scrub(outgoing.said(e, 20_000).decode("utf-8", "replace"))  # before anything is cut off
            body, (why, passing) = whole[:500], _reason(whole)
            wait = {k: v for k, v in {"retry_after_s": outgoing.wait_asked(e.headers, ctx.now.timestamp())}.items() if v}
            if 300 <= e.code < 400:  # only a write gets here. After 302 and 303 the other system may well have done it
                raise DataError(f"HTTP {e.code}: the address has moved to {outgoing.shown(e.headers.get('Location') or 'somewhere else')}. "
                                "Put the right address in the settings", body=body, answered=True, not_applied=e.code not in (302, 303))
            if e.code == 401 and key and renewed.refused(ctx.engine.secrets, ctx.tenant, p["auth_secret"], key):
                raise TransientError("HTTP 401: the key ran out early; a new one is fetched", body=body, answered=True, not_applied=True)
            if e.code in (401, 403):
                raise PermanentError(f"HTTP {e.code}: not allowed (check the credential){why}", body=body, answered=True, not_applied=True)
            if e.code == 429 or e.code >= 500:
                raise TransientError(f"HTTP {e.code}{why}", body=body, not_applied=e.code == 429, away=e.code in (502, 503, 504), **wait)
            if passing:  # it says itself that this will pass
                raise TransientError(f"HTTP {e.code}{why}", body=body, answered=True, **wait)
            # 408 and 409 leave room for an earlier copy of the request having worked; the rest are plain refusals
            raise DataError(f"HTTP {e.code}{why}", body=body, answered=True, not_applied=e.code not in (408, 409))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            why = getattr(e, "reason", e)
            raise TransientError(f"could not reach {outgoing.shown(p['url'])}: {e}", not_applied=isinstance(why, (ConnectionRefusedError, socket.gaierror)),
                                 away=getattr(why, "errno", None) != socket.EAI_NONAME)  # no such name: more likely a typing mistake
        body = raw.decode("utf-8", "replace")
        try:
            parsed = json.loads(body) if body else None
        except ValueError:
            parsed = None
        return {"status": status, "json": parsed, "text": None if parsed is not None else ctx.scrub(body)[:2000]}, got, len(raw)


class HttpGetStep(_Http):
    name = "http.get"
    side_effect = "read"
    agent_fills = ("query",)
    method = "GET"
    params = {**_Http.params, "query_names": {"type": "object"}, "query_always": {"type": "object"}, "pages": {"type": "object"}}
    description = ("Read from an HTTP API. Put values that come from outside in query, not in the url: {email: \"=trigger.from\"}. "
                   "query_names: {since: \"updated_at_min\"} sends a value under the name this API has for it (null leaves it out), and "
                   "query_always adds what every call needs; both can come from config, so one flow fits several shops. "
                   "Most APIs give a long list one page at a time: with pages: {list: \"orders\"} all pages are read and json.orders "
                   "holds the whole list (list: \".\" when the answer itself is the list). The next page comes from the answer's Link "
                   "header; if the API names it in a field, add next: \"field\", and as: \"parameter\" when that field is a mark to "
                   "send back and not an address. as_list: \"orders\" gives the list back as json.orders whatever the API calls it. Without pages, the output's more is true when the answer said there is more.")

    def check(self, step, flow):
        c, problems = step.params.get("pages"), super().check(step, flow)
        if not isinstance(c, dict):
            return problems
        problems += [f"pages: unknown key '{k}'" for k in c if k not in ("list", "next", "as", "as_list")]
        if not isinstance(c.get("list"), str):
            problems.append("pages needs list: the field that holds the list, or \".\" when the answer itself is the list")
        if c.get("as") and not c.get("next"):
            problems.append("pages.as needs pages.next, the field to send back")
        return problems

    def run(self, ctx, p):
        names = p.get("query_names") or {}
        query = {names.get(k, k): v for k, v in (p.get("query") or {}).items() if names.get(k, k)}
        url = with_query(p["url"], {**(p.get("query_always") or {}), **query})
        out, headers, size = self._ask(ctx, p, url)
        c = p.get("pages")
        if not c:
            return {**out, "more": bool(outgoing.next_page(url, headers))}
        rows = _field(out["json"], c["list"])
        if not isinstance(rows, list):
            return {**out, **({"json": {c["as_list"]: None}} if c.get("as_list") else {}), "more": False}  # not the answer that was expected; the flow decides what that means
        rows, page, seen, waited = list(rows), out, {url}, 0.0
        while (now := self._next(c, url, page["json"], headers)) is not None:
            now = outgoing.kept_safe(now, url)
            if not outgoing.same_place(now, url):  # the key must not go anywhere else
                raise DataError(f"the next page is on another server: {outgoing.shown(now)}")
            if now in seen:
                raise DataError(f"the list goes round in circles: page {len(seen) + 1} is one we already have")
            if len(seen) >= MOST_PAGES:
                raise DataError(f"the list has more than {MOST_PAGES} pages. Ask for less at a time, or for larger pages")
            seen.add(now)
            url = now
            while True:
                try:
                    page, headers, n = self._ask(ctx, p, url)
                    break
                except TransientError as e:  # starting again at page 1 would end at the same place
                    pause = max(float(e.details.get("retry_after_s") or 2), 0.5)
                    if not e.message.startswith("HTTP 429") or pause > SHORT_WAIT or waited + pause > ALL_WAITS:
                        raise
                    time.sleep(pause)
                    waited += pause
            size += n
            if size > outgoing.BIGGEST:
                raise DataError(f"the list is larger than {outgoing.BIGGEST // 1_000_000} MB. Ask for less at a time")
            more = _field(page["json"], c["list"])
            if not isinstance(more, list):  # handing on what we have would look like the whole list
                raise DataError(f"page {len(seen)} of the list has no list in it")
            rows += more
        if len(seen) > 1:
            ctx.note("read a list of several pages", pages=len(seen), rows=len(rows))
        return {**out, "json": {c["as_list"]: rows} if c.get("as_list") else _with_field(out["json"], c["list"], rows), "more": False}

    @staticmethod
    def _next(c, url, answer, headers):
        if not c.get("next") or c["next"] == "link":
            return outgoing.next_page(url, headers)
        value = _field(answer, c["next"])
        if value in (None, "", False):
            return None
        if c.get("as"):
            return outgoing.set_query(url, c["as"], value)
        if not isinstance(value, str) or not value.startswith(("http://", "https://", "/", "?")):
            raise DataError(f"'{c['next']}' is not an address. If it is a mark to send back, say in pages.as under which name")
        return urljoin(url, value)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _reason(body: str) -> tuple[str, bool]:
    """(what the other system says went wrong, ready to put behind "HTTP 400"; whether it says that this will pass).
    The case only showed the number before, and the person had to look for the reason in the record."""
    try:
        doc = json.loads(body)
    except ValueError:
        return "", False
    e = doc.get("error") if isinstance(doc, dict) and doc.get("error") else doc
    if isinstance(e, dict):
        text = next((e[k] for k in ("error_user_msg", "message", "detail", "error_description", "title") if isinstance(e.get(k), str) and e[k]), None)
    else:
        text = e if isinstance(e, str) else None
    if not text:
        return "", False
    text = re.sub(r"\S+@\S+|\+?\d[\d\s-]{6,}\d", "(left out)", " ".join(text.split())).replace('"', "'")  # an address or number is someone's
    return f': it says "{text[:200]}"', isinstance(e, dict) and e.get("is_transient") is True  # Meta's word for it


def _field(doc, path: str):
    """`a.b` of a JSON answer (a.0.b goes into a list); the answer itself for \"\" or \".\"; None when it is not there."""
    for k in path.split(".") if path not in ("", ".") else ():
        if isinstance(doc, list) and k.isdecimal():
            doc = doc[int(k)] if int(k) < len(doc) else None
        else:
            doc = doc.get(k) if isinstance(doc, dict) else None
    return doc


def _with_item(part, item):
    if isinstance(part, dict):
        return {k: _with_item(v, item) for k, v in part.items()}
    if isinstance(part, list):
        return [_with_item(v, item) for v in part]
    return item if part == "{item}" else part


def _among(said, values) -> bool:
    """Written differently is still the same word: "SUCCESS" and "success", true and "true"."""
    return str(said).strip().casefold() in {str(v).strip().casefold() for v in values or []}


def _in_their_words(p) -> object:
    """What is sent, with the names and in the form the other system wants (json_names, json_always, json_shape)."""
    ours, names, always, shape = p.get("json"), p.get("json_names"), p.get("json_always"), p.get("json_shape")
    if not (names or always or shape):
        return ours
    if not isinstance(ours, dict):
        raise PermanentError("json_names, json_always and json_shape need json to be an object", not_applied=True)
    # nothing empty: the other system may know the person already, and would put the empty value over what it has
    fields = {**(always or {}), **{(names or {}).get(k, k): v for k, v in ours.items() if (names or {}).get(k, k) and v not in (None, "")}}

    def fill(part):
        if isinstance(part, dict):
            return {k: fill(v) for k, v in part.items()}
        if isinstance(part, list):
            return [fill(v) for v in part]
        if part == "{fields}":
            return fields
        if isinstance(part, str) and re.fullmatch(r"\{\w+\}", part):
            if part[1:-1] not in ours:
                raise PermanentError(f"json_shape: there is no field {part}", not_applied=True)
            return ours[part[1:-1]]
        return part
    return fill(shape) if shape else fields


def _with_field(doc, path: str, value):
    if path in ("", "."):
        return value
    k, _, rest = path.partition(".")
    return {**doc, k: _with_field(doc[k], rest, value)}


class HttpPostStep(_Http):
    params = {**_Http.params, "check_done": {"type": "object"}, "json_names": {"type": "object"}, "json_always": {"type": "object"},
              "json_shape": {"type": "object"}, "accepted": {"type": "object"}, "answer_from": {"type": "string"},
              "each": {"type": "list"}}
    usual_empty = (*_Http.usual_empty, "answer_from", "json_names", "json_always", "json_shape", "accepted")
    name = "http.post"
    side_effect = "write"
    method = "POST"
    description = ("Write to an HTTP API, once (sends an Idempotency-Key header). Set safe_to_resend when the API "
                   "honours that header, so a call that failed unclearly is sent again instead of going to a person. If the API can "
                   "say whether the change happened, set check_done instead: {url, field, done: [values], not_done: "
                   "[values], wait: [values]}. After an unclear failure the field is read from url first. With first: true it is "
                   "also read before anything is sent, for systems that need time to prepare: a not_done value sends, a wait value "
                   "tries again later, and failed: {value: \"what the person should do\"} stops with those words (why: a second "
                   "field to quote). check_done.each: a list, when the write needs several things to be ready: the same question is asked for each "
                   "of them, with {item} in its url, and all of them must be ready. Some systems answer 200 also when they refuse: accepted: {field: \"data.0.status\", values: "
                   "[\"success\"], why: \"data.0.message\"} says what the answer must hold (without values: the field must be there, and not false or 0). "
                   "refused: [\"error\"] names the values that surely mean no, so that a person may send it again; with any other "
                   "value nobody knows whether it was taken. "
                   "json_names: {name: \"Last_Name\"} sends a field under the name the other system has for it (null leaves it out, and "
                   "empty fields are left out), json_always adds fields, and json_shape: {data: [\"{fields}\"]} puts them where the "
                   "system wants them (\"{email}\" is one field). All of these can come from config, so one flow fits several systems. "
                   "answer_from: some systems do the write and then send us to another host for the answer (a Google Apps Script: "
                   "\"script.googleusercontent.com\"). The answer is fetched there; being sent anywhere else still stops the step. "
                   "each: a list; one write for each of its items, where \"{item}\" in json stands for the item. A write that worked is not "
                   "repeated when a later one fails. It needs safe_to_resend. Outputs answers (a list, in the same order) and last.")

    @staticmethod
    def _answer_elsewhere(url, sent_on, p):
        """The write reached them and they say where the answer is. Only a host the flow names counts: being sent to a
        login page looks just the same, and then nothing was written."""
        there = urljoin(url, sent_on.headers.get("Location") or "")
        if _host(there) != p["answer_from"].strip().lower() or (url.startswith("https:") and not there.startswith("https:")):
            raise sent_on
        try:
            return outgoing.fetch("GET", there, {"Accept": "application/json"}, None, float(p.get("timeout_s") or 30))
        except (OSError, outgoing.NotAllowed) as e:  # HTTPError and timeouts are OSErrors too
            what = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else type(e).__name__
            raise TransientError(f"it was sent, but its answer could not be fetched from {_host(there)} ({what})")

    def check(self, step, flow):
        c, problems = step.params.get("check_done"), super().check(step, flow)
        if "each" in step.params and step.params.get("safe_to_resend") is not True:
            problems.append("each needs safe_to_resend: true; for other writes nobody could say which of them went through")
        a = step.params.get("accepted")
        if isinstance(a, dict):
            if not a.get("field"):
                problems.append("accepted needs field: where the answer says whether it worked")
            problems += [f"accepted: unknown key '{k}'" for k in a if k not in ("field", "values", "refused", "why")]
            problems += [f"accepted.{k} must be a list" for k in ("values", "refused") if not isinstance(a.get(k, []), list)]
        if c is None:
            return problems
        problems += [f"check_done needs {k}" for k in ("url", "field", "done") if not c.get(k)]
        problems += [f"check_done.{k} must be a list" for k in ("done", "not_done", "wait") if not isinstance(c.get(k, []), list)]
        problems += [f"check_done: unknown key '{k}'" for k in c if k not in ("url", "field", "done", "not_done", "wait", "first", "failed", "why", "each")]
        if not str(c.get("url")).startswith("=") and ("each" in c) != ("{item}" in str(c.get("url"))):
            problems.append("check_done.each and {item} in check_done.url go together")
        if c.get("first") and not c.get("not_done"):
            problems.append("check_done.first needs not_done: the values that mean it is ready to be sent")
        if not isinstance(c.get("failed", {}), dict) or (c.get("failed") and not c.get("first")):
            problems.append("check_done.failed must be like {\"EXPIRED\": \"what the person should do\"}, and needs first: true")
        return problems

    def settles(self, params):
        return params.get("safe_to_resend") is True or bool(params.get("check_done"))

    def _look(self, ctx, p):
        """What the other system says about it now: (its answer, the value of the field). With `each` the one that decides:
        a value that stops everything, else one to wait for, else one that isn't done yet."""
        c = p["check_done"]
        if "each" in c:
            if not c["each"] or not isinstance(c["each"], list):
                raise DataError("check_done.each: the list is empty, so there is nothing to ask about")
            urls = [c["url"].replace("{item}", quote(str(item), safe="")) for item in c["each"]]
        else:
            urls = [c["url"]]
        said = [self._state_at(ctx, p, url) for url in urls]
        kinds = (c.get("wait", []), c.get("not_done", []), c["done"])
        got, value = min(said, key=lambda x: next((n for n, k in enumerate(kinds, 1) if x[1] in k), 0))
        if value in c.get("wait", []):
            raise TransientError(f"the other system is still working on it ({c['field']} is {value})", answered=True)
        return got, value

    def _state_at(self, ctx, p, url):
        c = p["check_done"]
        got = HttpGetStep()._call(ctx, {"url": url, "auth_secret": p.get("auth_secret"), "auth_as": p.get("auth_as"), "timeout_s": p.get("timeout_s")})
        value = got["json"].get(c["field"]) if isinstance(got["json"], dict) else None
        if isinstance(value, (dict, list)):
            value = json.dumps(value)
        ctx.note("asked the other system whether it happened", field=c["field"], value=value)
        return got, value

    def reconcile(self, ctx, idem_key, effect):
        p = expr.render(ctx.step.params, ctx.env, ctx.now)
        c = p.get("check_done")
        if not c:
            return None
        got, value = self._look(ctx, p)
        if value in c["done"]:
            return {**got, "checked": True}
        if value in c.get("not_done", []) or value in c.get("failed", {}):
            return NOT_DONE  # after a `failed` value the look before sending stops it
        return None

    def _send(self, ctx, p, key):
        c = p.get("check_done") or {}
        if c.get("first"):
            try:
                got, value = self._look(ctx, p)
                if value in c["done"]:
                    return {**got, "checked": True}
                if value not in c["not_done"]:
                    why = got["json"].get(c["why"]) if c.get("why") and isinstance(got["json"], dict) else None
                    raise DataError((c.get("failed", {}).get(value) or f"the other system isn't ready for this: {c['field']} is {value}. Nothing was sent")
                                    + (f' (it says "{ctx.scrub(str(why))[:200]}")' if why else ""), answered=True)
            except StepError as e:
                e.details["not_applied"] = True  # we only looked
                raise
        out = self._call(ctx, {**p, "json": _in_their_words(p)}, idem_key=key)
        a = p.get("accepted")
        if a:
            said = _field(out["json"], a["field"])
            why = _field(out["json"], a["why"]) if a.get("why") else None
            why, body = _reason(json.dumps({"message": why}))[0], ctx.scrub(json.dumps(out["json"]))[:500]
            if said in (None, "", [], {}) and said is not False and said != 0:
                raise DataError(f"HTTP {out['status']}, but the answer has no {a['field']}, so nobody knows whether it was taken{why}", body=body, answered=True)
            is_ = f"{a['field']} is {ctx.scrub(str(said))[:100]}"
            if _among(said, a.get("refused")) or said is False and not _among(said, a.get("values")):  # a plain no needs no list
                raise DataError(f"HTTP {out['status']}, but it was refused: {is_}{why}", body=body, answered=True, not_applied=True)
            if not (_among(said, a["values"]) if a.get("values") else said):  # it may have been taken: a person looks before it is sent again
                raise DataError(f"HTTP {out['status']}, but {is_}, so nobody knows whether it was taken{why}", body=body, answered=True)
        return out

    def run(self, ctx, p):
        if "each" in p:
            if not p["each"]:
                raise DataError("each: the list is empty, so there is nothing to send", not_applied=True)
            answers = [ctx.effect(f"post {n}", lambda key, item=item: self._send(ctx, {**p, "json": _with_item(p.get("json"), item)}, key),
                                  resend_safe=True)["json"] for n, item in enumerate(p["each"], 1)]
            return {"answers": answers, "last": answers[-1]}
        return ctx.effect("post", lambda key: self._send(ctx, p, key), resend_safe=bool(p.get("safe_to_resend")))
