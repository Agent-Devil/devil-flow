"""Delivering outbox messages, and reading replies.

Channels
  console      prints the message (and, for approvals, the command that answers it on the server, without a code: this goes to a log)
  file         appends one JSON line per message to a file (config: DEVIL_FLOW_OUTBOX_FILE)
  whatsapp     WhatsApp Business Platform (Cloud API). Approval requests carry two buttons whose payloads
               hold the approval id, the decision and its signature. The tenant's access token is a secret
               named "whatsapp_token"; config.whatsapp has phone_number_id and, for messages sent outside the
               24-hour customer-service window, an approved template name (approval_template).
  tally_bridge left in the outbox; the Tally bridge agent on the client's PC collects it over the API

What happens when a message doesn't get through (tries, giving up, Meta's later reports) is in delivery.py.

The WhatsApp payload shapes follow Meta's public Cloud API docs as I understand them; they have not been
tested against a live WhatsApp Business account yet.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import re
import urllib.error

from .answers import quiet
from . import outgoing
from .delivery import Deliveries, SendError, why_not
from .errors import PermanentError
from .key_places import KeyPlaces
from .security import scrub, sign
from .store import dumps, loads

GRAPH = os.environ.get("DEVIL_FLOW_GRAPH_URL", "https://graph.facebook.com/v26.0")


def approval_payload(approval_id: str, decision: str, sig: str) -> str:
    return f"a|{approval_id}|{decision[0]}|{sig}"


def parse_approval_payload(payload: str) -> tuple[str, str, str] | None:
    m = re.fullmatch(r"a\|(apr_[0-9a-f]+)\|([ar])\|([0-9a-f]+)", payload or "")
    if not m:
        return None
    return m.group(1), {"a": "approve", "r": "reject"}[m.group(2)], m.group(3)


def digits(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


_GONE_OUT: dict[tuple, list[bool]] = {}  # question -> what went out before it, when the rest failed: not again at the next try

QUESTION, VALUE, TEXT = 1024, 1000, 4096  # the most letters WhatsApp takes: above buttons, as a value in a template (with room for its own words), in a text
CUT = " ... (cut off here, open the app to read all of it)"


def shortened(text: str, most: int, note: str = CUT) -> str:
    """Never cut without a word: the reader would take a part for the whole."""
    return text if len(text) <= most else text[:most - len(note)].rstrip() + note


def _pictures(body: dict) -> list[str]:
    p = body.get("picture") or []
    return [p] if isinstance(p, str) else [str(x) for x in p]


def one_line(text: str) -> str:
    """A value in a template may have no line breaks, tabs or wide gaps."""
    return re.sub(r"\s{2,}", " ", re.sub(r"\s*[\r\n\u2028\u2029]+\s*", " / ", text.strip()).replace("\t", " "))


class WhatsAppCloud:
    def __init__(self, token: str, phone_number_id: str, approval_template: str | None = None, language: str = "en",
                 base_url: str | None = None):
        self.base_url = (base_url or GRAPH).rstrip("/")  # config.whatsapp.api_base points this at the practice stand-in
        self.token = token
        self.phone_number_id = phone_number_id
        self.approval_template = approval_template
        self.language = language

    def build(self, to: str, body: dict) -> dict:
        msg = {"messaging_product": "whatsapp", "to": digits(to)}
        text = body.get("text") or ""
        if body.get("message"):  # already in WhatsApp's shape (the interview booking bot)
            msg.update(body["message"])
        elif body.get("kind") == "approval_request" and "approve" in body:  # without buttons it is a text: open the app
            yes = approval_payload(body["approval_id"], "approve", sign(body["approval_id"], "approve"))
            no = approval_payload(body["approval_id"], "reject", sign(body["approval_id"], "reject"))
            if self.approval_template:  # one message is all we have, so the picture goes in as a link
                shown = _pictures(body)
                picture = f" Picture: {shown[0]}" + (f" (and {len(shown) - 1} more, see the app)" if shown[1:] else "") if shown else ""
                if len(picture) > VALUE // 2:  # a link can't be cut, and the words matter more
                    picture = " The pictures are in the app." if shown[1:] else " The picture is in the app."
                text = shortened(one_line(text), VALUE - len(picture), CUT.replace("read all of it", "read all of it before you answer")) + picture
                msg.update({"type": "template", "template": {
                    "name": self.approval_template, "language": {"code": self.language},
                    "components": [
                        {"type": "body", "parameters": [{"type": "text", "text": text}]},
                        {"type": "button", "sub_type": "quick_reply", "index": "0", "parameters": [{"type": "payload", "payload": yes}]},
                        {"type": "button", "sub_type": "quick_reply", "index": "1", "parameters": [{"type": "payload", "payload": no}]},
                    ]}})
            else:
                msg.update({"type": "interactive", "interactive": {
                    "type": "button", "body": {"text": shortened(text, QUESTION)},
                    "action": {"buttons": [{"type": "reply", "reply": {"id": yes, "title": "Approve"}},
                                           {"type": "reply", "reply": {"id": no, "title": "Reject"}}]}}})
        elif body.get("template"):
            msg.update({"type": "template", "template": {"name": body["template"], "language": {"code": self.language},
                        "components": [{"type": "body", "parameters": [{"type": "text", "text": shortened(one_line(t), VALUE)}
                                                                       for t in map(str, body.get("numbers") or [text])]}]}})
        else:
            msg.update({"type": "text", "text": {"body": shortened(text, TEXT)}})
        return msg

    def send(self, to: str, body: dict, ref: str | None = None) -> dict:
        """`ref` is our own name for this try. Meta repeats it in its reports about the message."""
        if body.get("kind") == "approval_request" and "approve" in body and not self.approval_template:
            key = (digits(to), body["approval_id"], body.get("text"))
            while len(_GONE_OUT) > 1000:
                _GONE_OUT.pop(next(iter(_GONE_OUT)), None)
            answer = self._post(self.build(to, self._shown_first(to, body, _GONE_OUT.setdefault(key, []))), ref)
            _GONE_OUT.pop(key, None)
            return answer
        return self._post(self.build(to, body), ref)

    def _shown_first(self, to: str, body: dict, before: list[bool]) -> dict:
        """What the question is about goes out before it, when there is no room for it above the buttons. The link stands in
        the question too: WhatsApp can take a picture and only report later that it could not fetch it. `before` is noted
        as they go out: a try after a failure goes on from there. It is only this process's memory; after a restart they go again."""
        text, shown = body.get("text") or "", _pictures(body)
        link = f"\n\nPicture: {shown[0]}" + (f" (and {len(shown) - 1} more)" if shown[1:] else "") if shown else ""
        for n, picture in enumerate(shown):
            if n == len(before):
                try:
                    self._post({"messaging_product": "whatsapp", "to": digits(to), "type": "image", "image": {"link": picture}})
                    before.append(True)
                except SendError as e:
                    if e.why != "lasting":
                        raise
                    before.append(False)
            if n and not before[n]:
                link += f"\nPicture: {picture}"  # WhatsApp doesn't take it: the question must still arrive
        if len(text + link) > QUESTION:
            short = shortened(text, 300, " ... (all of it is in the message before this one)")
            fits = len(short + link) <= QUESTION
            whole = text if fits else text + link
            for n, at in enumerate(range(0, len(whole), TEXT), len(shown)):
                if n < len(before):
                    continue
                self._post({"messaging_product": "whatsapp", "to": digits(to), "type": "text", "text": {"body": whole[at:at + TEXT]}})
                before.append(True)
            text, link = short, link if fits else ""
        return {**body, "text": text + link}

    def _post(self, msg: dict, ref: str | None = None) -> dict:
        if ref:
            msg["biz_opaque_callback_data"] = ref
        try:
            _, raw = outgoing.call("POST", f"{self.base_url}/{self.phone_number_id}/messages",
                                   {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}, json.dumps(msg).encode(), 30)
        except outgoing.NotAllowed as e:
            raise SendError(f"WhatsApp's address can't be used: {e}", "account") from None
        except outgoing.TooBig:
            return {}  # it was taken
        except urllib.error.HTTPError as e:
            text = e.read(20_000).decode("utf-8", "replace")
            code, text = _meta_code(text), scrub(text, {self.token})  # Meta repeats a wrong key; this goes to the log and to ops
            raise SendError(f"WhatsApp API {e.code}{'' if code is None else f', error {code}'}: {text[:300]}", why_not(e.code, code))
        except (OSError, http.client.HTTPException) as e:
            raise SendError(f"could not reach WhatsApp: {e}", "passing")
        try:
            return json.loads(raw)
        except ValueError:  # it was taken; what the answer says is only for the record
            return {}


def _meta_code(text: str) -> int | None:
    try:
        code = json.loads(text)["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return None
    return code if isinstance(code, int) else None


def verify_meta_signature(app_secret: str, raw_body: bytes, header: str | None) -> bool:
    if not header or not header.startswith("sha256="):
        return False
    want = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header[7:])


def replies_from_webhook(payload: dict) -> list[dict]:
    """Pull button replies out of a WhatsApp webhook body: [{"from": "9198...", "payload": "..."}]."""
    out = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            for m in (change.get("value") or {}).get("messages") or []:
                p = None
                if m.get("type") == "interactive":
                    p = ((m.get("interactive") or {}).get("button_reply") or {}).get("id")
                elif m.get("type") == "button":
                    p = (m.get("button") or {}).get("payload")
                if p:
                    out.append({"from": m.get("from"), "payload": p, "message_id": m.get("id")})
    return out


def handle_whatsapp_replies(engine, payload: dict) -> list[dict]:
    """Turn button replies into decisions. The reply must come from the phone the request was sent to."""
    from .errors import ApprovalError

    results = []
    for r in replies_from_webhook(payload):
        parsed = parse_approval_payload(r["payload"])
        if not parsed:
            results.append({"from": r["from"], "ignored": "not an approval reply"})
            continue
        aid, decision, sig = parsed
        row = engine.store.one("SELECT approver, request FROM approvals WHERE approval_id = ?", (aid,))
        if row is None:
            results.append({"approval_id": aid, "error": "unknown approval"})
            continue
        addr = (loads(row["request"]).get("approver") or {}).get("address", "")
        if digits(addr) != digits(r["from"]):
            results.append({"approval_id": aid, "error": "reply came from a different phone number"})
            continue
        try:
            res = engine.decide(aid, row["approver"], decision, sig, via=f"WhatsApp reply {r.get('message_id')}")
            results.append({"approval_id": aid, "decision": decision, "result": res})
        except ApprovalError as e:
            results.append({"approval_id": aid, "error": str(e)})
    return results


class Dispatcher:
    """Sends pending outbox messages. Run it in the worker loop or as its own process."""

    def __init__(self, engine, printer=print):
        self.engine = engine
        self.printer = printer

    def _whatsapp(self, tenant, case_id, via=None):
        engine = self.engine.for_tenant(tenant)
        cfg = (engine.case(case_id)["config"] or {}) if case_id else {}
        wa = cfg.get("whatsapp") or via or {}  # a message without a case says which number it goes out from
        token = engine.secrets.get(tenant, "whatsapp_token")
        if token:
            try:
                KeyPlaces(engine, tenant).check("whatsapp_token", token, wa.get("api_base") or GRAPH, case_id)
            except PermanentError as e:
                raise SendError(str(e), "account") from None
        if not token or not wa.get("phone_number_id"):
            raise SendError(f"WhatsApp is not set up for tenant {tenant} (secret whatsapp_token, config.whatsapp.phone_number_id)", "account")
        return WhatsAppCloud(token, wa["phone_number_id"], wa.get("approval_template"), wa.get("language", "en"),
                             wa.get("api_base"))

    def deliver(self, limit: int = 100) -> dict:
        """Send what is due. "failed" counts tries that didn't work, also those that are made again later."""
        sent = failed = 0
        post = Deliveries(self.engine)
        for m in post.due(limit):
            if self.engine.leaving.is_set():
                break  # the next worker sends the rest
            turn = post.take(m)
            if turn is None:
                continue
            try:
                their_id = self._send(m, turn.ref)
            except Exception as e:  # noqa: BLE001 - one bad message must not hold up the others
                post.failed(m, turn, str(e)[:500], e.why if isinstance(e, SendError) else "lasting")
                failed += 1
            else:
                post.sent(m, turn, their_id)
                sent += 1
        return {"sent": sent, "failed": failed}

    def _send(self, m: dict, ref: str) -> str | None:
        """Returns the channel's own id of the message, if it has one."""
        ch = m["channel"]
        if m["case_id"] and self.engine.store.one("SELECT 1 AS x FROM private_cases WHERE case_id = ?", (m["case_id"],)):
            m["body"] = quiet(m["body"])
        if ch == "console":
            self.printer(self.render_console(m))
        elif ch == "file":
            path = os.environ.get("DEVIL_FLOW_OUTBOX_FILE", "outbox.jsonl")
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(dumps({"tenant": m["tenant"], "msg_id": m["msg_id"], "to": m["recipient"], **m["body"]}) + "\n")
        elif ch == "whatsapp":
            answer = self._whatsapp(m["tenant"], m["case_id"], m["body"].get("via")).send(m["recipient"], m["body"], ref)
            return next((x.get("id") for x in (answer or {}).get("messages") or []), None)
        else:
            raise RuntimeError(f"unknown channel {ch}")
        return None

    @staticmethod
    def render_console(m: dict) -> str:
        b = m["body"]
        lines = [f"[{m['channel']} -> {m['recipient']}] {b.get('text', '')}"]
        if b.get("kind") == "approval_request":
            lines += [f"    picture: {x}" for x in _pictures(b)]
        if b.get("kind") == "approval_request" and "approve" in b:
            aid = b["approval_id"]
            lines.append(f"    approve: python -m devil_flow decide {aid} approve")
            lines.append(f"    reject:  python -m devil_flow decide {aid} reject")
        return "\n".join(lines)
