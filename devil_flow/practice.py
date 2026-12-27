"""Practice world: stand-ins for the outside systems a client uses, so whole flows run with no real account.

One small HTTP server (standard library only) plays:

  Instagram   POST /instagram/v1/{account}/media           {image_url, caption} -> {id}   (a draft "container"; ready at
                                                                                 once, or `world.ig_new` says so)
              POST /instagram/v1/{account}/media_publish   {creation_id}        -> {id}   (publishes it, once)
              GET  /instagram/v1/{account}/media                                -> {data: [...]}
              GET  /instagram/v1/{container}?fields=status_code                 -> {id, status_code}
  WhatsApp    POST /whatsapp/v1/{phone_id}/messages        a Cloud API message  -> {messages: [{id}]}
  CRM         GET  /crm/v1/contacts?email=&phone=                               -> {data: [...]}
              POST /crm/v1/contacts                        {name, email, ...}   -> {id}  (409 if the email exists)
              PATCH /crm/v1/contacts/{id}                  fields to change     -> the contact
              POST /crm/v1/deals                           {contact_id, title, value?} -> {id}
  Shop        GET  /shop/v1/orders?since=&until=&limit=                         -> {orders: [...]} (made-up, repeatable;
                                                                                 50 a page, the next in a Link header)
  Courier     GET  /courier/v1/shipments?since=&until=                          -> {shipments: [...]} (from the same
                                                                                 orders: most shipped, some not)
  Storage     PUT|POST /storage/v1/{bucket}/{key...}       any body (like S3)   -> {bucket, key, etag}
              GET  /storage/v1/{bucket}/{key...}           the stored object
              GET  /storage/v1/{bucket}?prefix=            -> {keys: [...]}
  Database    POST /db/v1/{table}/rows                     {rows: [...], key?}  -> {inserted, updated}
              GET  /db/v1/{table}/rows?field=value                              -> {rows: [...]}
  Claude      POST /anthropic/v1/messages                  a Messages API call  -> a made-up answer (see below)
  Sarvam      POST /sarvam/speech-to-text                  a WAV clip (form)    -> {transcript} (see `sarvam/hears`)
              POST /sarvam/text-to-speech/stream           {text, speaker, ..}  -> a short beep (WAV; the real one is MP3)

Every service route needs "Authorization: Bearer <anything>" (or x-api-key, as Claude's API uses, or api-subscription-key, as Sarvam's does) (the token "bad" gets 401, like a revoked key).
A repeated request with the same Idempotency-Key gets the first answer again and changes nothing.

The Claude stand-in is NOT a model. It answers the classify step's prompt by counting keywords, so flows that
use Claude can be run and tested without an API key. Results from it say nothing about how real Claude does.

Control routes (no token, for tests and demos):
  GET  /_control/state                 everything the stand-ins hold
  GET  /_control/log                   every request received
  POST /_control/reset                 empty everything
  POST /_control/fail                  {path, status, times}: the next `times` requests whose path starts with
                                       `path` get `status` (e.g. 503 or 429) to practise retries
  POST /_control/whatsapp/reply        {message_id, button: "approve"|"reject"|0|1, from?}: a person presses a
                                       button or picks a list row (by its place); the stand-in sends a signed
                                       Meta-style webhook to --webhook-url
  POST /_control/whatsapp/say          {from, text, phone_id?}: a person types a message; sent on the same way
  POST /_control/sarvam/hears          {texts: [...]}: what the next clips will be heard as, in order; after that,
                                       "practice words"

Run:  python -m devil_flow practice --port 8090 [--webhook-url http://127.0.0.1:8080/webhooks/whatsapp]
"""
from __future__ import annotations

import email
import hashlib
import hmac
import io
import json
import math
import random
import re
import threading
import time
import urllib.parse
import urllib.request
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import outgoing

STAND_IN_MODEL = "practice-stand-in (not a real model)"


class World:
    """All the state of the practice world, behind one lock."""

    def __init__(self, seed: int = 2026, webhook_url: str | None = None, app_secret: str | None = None):
        self.seed = seed
        self.webhook_url = webhook_url
        self.app_secret = app_secret
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        with self.lock:
            self.ig_containers: dict[str, dict] = {}
            self.ig_new = "FINISHED"  # how a new container starts
            self.ig_media: dict[str, list] = {}
            self.wa_messages: list[dict] = []
            self.contacts: dict[str, dict] = {}
            self.deals: dict[str, dict] = {}
            self.objects: dict[str, dict] = {}
            self.tables: dict[str, list] = {}
            self.idem: dict[str, tuple[int, dict]] = {}
            self.faults: list[dict] = []
            self.log: list[dict] = []
            self.sarvam: dict[str, list] = {"hears": [], "clips": [], "spoken": []}
            self.n = 0

    def next_id(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}_{self.n:05d}"

    def state(self) -> dict:
        with self.lock:
            return {"instagram": {"containers": self.ig_containers, "media": self.ig_media},
                    "whatsapp": {"messages": self.wa_messages},
                    "crm": {"contacts": self.contacts, "deals": self.deals},
                    "storage": {k: {kk: vv for kk, vv in v.items() if kk != "body"} for k, v in self.objects.items()},
                    "sarvam": self.sarvam, "db": self.tables, "faults": self.faults}

    # ------------------------------------------------------------------ made-up shop orders
    def orders(self, since: str, until: str) -> list[dict]:
        """The same window always gives the same orders, so a re-run can be checked against the first run."""
        rnd = random.Random(f"{self.seed}|{since}|{until}")
        cities = ["Hyderabad", "Pune", "Chennai", "Jaipur", "Kochi", "Indore"]
        items = ["masala tea 250g", "cold-pressed oil 1L", "millet cookies", "pickle combo", "spice box"]
        out = []
        for i in range(rnd.randint(2, 6)):
            qty = rnd.randint(1, 4)
            price = rnd.choice([149.0, 249.0, 399.0, 525.0, 899.0])
            out.append({"id": f"ORD-{rnd.randint(0, 10**6 - 1):06d}", "item": rnd.choice(items),
                        "qty": qty, "total": round(qty * price, 2), "city": rnd.choice(cities),
                        "email": f"buyer{rnd.randint(1, 40)}@example.com", "placed_at": since})
        return out

    def shipments(self, since: str, until: str) -> list[dict]:
        """Shipments for the orders of a window: one order is never shipped, and one parcel has no order
        (a courier mix-up), so a matching flow has something to find."""
        orders = self.orders(since, until)
        rnd = random.Random(f"{self.seed}|ship|{since}|{until}")
        out = []
        skip = rnd.randrange(len(orders))
        for i, o in enumerate(orders):
            if i == skip:
                continue
            out.append({"awb": f"AWB{rnd.randint(10**8, 10**9 - 1)}", "ref": o["id"].replace("ORD-", "ord "),
                        "city": o["city"].upper(), "status": rnd.choice(["in_transit", "delivered", "delivered"]),
                        "shipped_on": since[:10] or "2026-12-22"})
        out.append({"awb": f"AWB{rnd.randint(10**8, 10**9 - 1)}", "ref": "ORD-999999", "city": "SURAT",
                    "status": "in_transit", "shipped_on": since[:10] or "2026-12-22"})
        return out

    # ------------------------------------------------------------------ WhatsApp button press -> webhook
    def press(self, message_id: str, button, sender: str | None = None) -> dict:
        with self.lock:
            msg = next((m for m in self.wa_messages if m["id"] == message_id), None)
        if msg is None:
            return {"error": "no such message"}
        body = msg["body"]
        buttons, rows = [], []
        if body.get("type") == "interactive":
            action = body["interactive"]["action"]
            buttons = [b["reply"]["id"] for b in action.get("buttons", [])]
            rows = [r for sec in action.get("sections", []) for r in sec["rows"]]
        elif body.get("type") == "template":
            buttons = [c["parameters"][0]["payload"] for c in body["template"].get("components", [])
                       if c.get("type") == "button"]
        if rows:
            row = rows[int(button)]
            return self.deliver(msg["phone_id"], {
                "from": sender or body.get("to"), "id": f"wamid.reply.{message_id}.{button}", "timestamp": str(int(time.time())),
                "type": "interactive", "interactive": {"type": "list_reply", "list_reply": {"id": row["id"], "title": row["title"]}}})
        if not buttons:
            return {"error": "that message has no buttons"}
        idx = {"approve": 0, "reject": 1}.get(str(button).lower(), button)
        payload = buttons[int(idx)]
        reply_type = "interactive" if body.get("type") == "interactive" else "button"
        m = {"from": sender or body.get("to"), "id": "wamid.reply." + message_id, "timestamp": str(int(time.time())),
             "type": reply_type}
        if reply_type == "interactive":
            m["interactive"] = {"type": "button_reply", "button_reply": {"id": payload, "title": str(button)}}
        else:
            m["button"] = {"payload": payload, "text": str(button)}
        return self.deliver(msg["phone_id"], m)

    def say(self, sender: str, text: str, phone_id: str) -> dict:
        """A person types a message."""
        with self.lock:
            mid = "wamid.in." + self.next_id("m")
        return self.deliver(phone_id, {"from": sender, "id": mid, "timestamp": str(int(time.time())), "type": "text",
                                       "text": {"body": text}})

    def deliver(self, phone_id: str, m: dict) -> dict:
        hook = {"object": "whatsapp_business_account",
                "entry": [{"id": "practice", "changes": [{"field": "messages", "value": {
                    "messaging_product": "whatsapp", "metadata": {"phone_number_id": phone_id},
                    "messages": [m]}}]}]}
        if not self.webhook_url:
            return {"webhook": hook, "delivered": False, "note": "start with --webhook-url to deliver it"}
        raw = json.dumps(hook).encode()
        headers = {"Content-Type": "application/json"}
        if self.app_secret:
            headers["X-Hub-Signature-256"] = "sha256=" + hmac.new(self.app_secret.encode(), raw, hashlib.sha256).hexdigest()
        req = urllib.request.Request(self.webhook_url, data=raw, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return {"delivered": True, "status": resp.status, "response": json.loads(resp.read() or b"null")}
        except urllib.error.HTTPError as e:
            return {"delivered": False, "status": e.code, "response": e.read().decode("utf-8", "replace")[:300]}


# ---------------------------------------------------------------------- the Claude stand-in

def stand_in_claude(request: dict) -> dict:
    """Answer a classify-step prompt by keyword counting. Any other prompt gets a fixed note."""
    text = ""
    for m in request.get("messages") or []:
        c = m.get("content")
        text += c if isinstance(c, str) else "".join(p.get("text", "") for p in c if isinstance(p, dict))
    labels_m = re.search(r"<labels>(.*?)</labels>", text, re.S)
    item_m = re.search(r"<item>(.*?)</item>", text, re.S)
    if labels_m and item_m:
        labels = json.loads(labels_m.group(1))
        item = item_m.group(1).lower()
        scores = {}
        for lab in labels:
            words = set(re.findall(r"[a-z0-9]+", (lab.get("description", "") + " " + " ".join(lab.get("keywords") or [])).lower()))
            words -= {"a", "an", "the", "or", "and", "of", "to", "for", "is", "in", "on", "about", "with"}
            scores[lab["label"]] = sum(1 for w in words if re.search(r"\b" + re.escape(w), item))
        best = max(scores, key=scores.get) if scores else None
        total = sum(scores.values())
        conf = round(scores[best] / total, 2) if best and total else 0.0
        answer = {"label": best if conf else None, "confidence": conf,
                  "reason": "practice stand-in: keyword count, not a real model"}
        out = json.dumps(answer)
    else:
        out = "This is the practice stand-in, not Claude. It only answers classify prompts."
    return {"id": "msg_practice", "type": "message", "role": "assistant", "model": STAND_IN_MODEL,
            "content": [{"type": "text", "text": out}], "stop_reason": "end_turn",
            "usage": {"input_tokens": len(text) // 4, "output_tokens": len(out) // 4}}


# ---------------------------------------------------------------------- HTTP

def _sarvam(world: World, path: str, ctype: str, raw: bytes) -> tuple[bytes, str] | dict:
    """Refuses what Sarvam's documentation says it refuses. It hears nothing: the words come from _control/sarvam/hears."""
    def beep(seconds: float) -> bytes:
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(b"".join(int(6000 * math.sin(i * 0.17)).to_bytes(2, "little", signed=True) for i in range(int(16000 * seconds))))
        return out.getvalue()

    def refuse(why: str):
        raise _Reply(400, {"error": {"message": why, "code": "invalid_request_error"}})

    if path == "speech-to-text":
        form = email.message_from_bytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + raw)
        got = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True) for p in form.get_payload()}
        with wave.open(io.BytesIO(got["file"])) as w:
            seconds = w.getnframes() / w.getframerate()
        if seconds > 30:
            refuse("audio is longer than 30 seconds")
        if got.get("mode", b"transcribe") not in (b"transcribe", b"translate", b"verbatim", b"translit", b"codemix"):
            refuse("unknown mode")
        world.sarvam["clips"].append({"seconds": round(seconds, 2), **{k: v.decode() for k, v in got.items() if k != "file"}})
        return {"request_id": world.next_id("stt"), "language_code": "en-IN",
                "transcript": world.sarvam["hears"].pop(0) if world.sarvam["hears"] else "practice words"}
    if path == "text-to-speech/stream":
        body = json.loads(raw)
        if not 0 < len(body["text"]) <= 3500:
            refuse("text must be 1 to 3500 characters")
        if body.get("speech_sample_rate", 22050) not in (8000, 16000, 22050, 24000):
            refuse("bad sample rate")
        if (body.get("model") == "bulbul:v4-flash") != ("_" in body.get("speaker", "shubh")):
            refuse("this speaker does not belong to this model")
        world.sarvam["spoken"].append(body)
        return beep(0.3), "audio/wav"
    raise _Reply(404, {"error": {"message": "not found"}})


class _Reply(Exception):
    def __init__(self, status: int, body):
        self.status, self.body = status, body


def make_handler(world: World):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, status: int, body, ctype: str = "application/json"):
            raw = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            if self.more:
                self.send_header("Link", self.more)
            self.end_headers()
            self.wfile.write(raw)

        def _handle(self, method: str):
            self.more = None  # where the next page of a list is
            u = urllib.parse.urlparse(self.path)
            path = u.path.rstrip("/") or "/"
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            with world.lock:
                world.log.append({"t": time.time(), "method": method, "path": path, "query": q,
                                  "idempotency_key": self.headers.get("Idempotency-Key")})
            try:
                if path.startswith("/_control"):
                    return self._send(200, self._control(method, path, raw))
                if path == "/health":
                    return self._send(200, {"ok": True, "practice": True})
                auth = self.headers.get("Authorization", "")
                if self.headers.get("x-api-key"):  # the Claude API sends its key this way
                    auth = "Bearer " + self.headers["x-api-key"]
                if self.headers.get("api-subscription-key"):  # and Sarvam this way
                    auth = "Bearer " + self.headers["api-subscription-key"]
                if not auth.startswith("Bearer ") or auth[7:] in ("", "bad"):
                    raise _Reply(401, {"error": {"message": "invalid or missing token", "code": 190}})
                with world.lock:
                    for f in world.faults:
                        if f["times"] > 0 and path.startswith(f["path"]):
                            f["times"] -= 1
                            raise _Reply(int(f["status"]), {"error": {"message": "practice fault", "status": f["status"]}})
                    key = self.headers.get("Idempotency-Key")
                    ik = f"{method} {path} {key}" if key else None
                    if ik and ik in world.idem:
                        status, body = world.idem[ik]
                        return self._send(status, body)
                    status, body = self._service(method, path, q, raw)
                    if ik and status < 500:
                        world.idem[ik] = (status, body)
                if isinstance(body, tuple):
                    return self._send(status, body[0], body[1])
                return self._send(status, body)
            except _Reply as r:
                return self._send(r.status, r.body)
            except (ValueError, KeyError, TypeError) as e:
                return self._send(400, {"error": {"message": f"bad request: {e}"}})

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def do_PUT(self):
            self._handle("PUT")

        def do_PATCH(self):
            self._handle("PATCH")

        # -------------------------------------------------------------- control
        def _control(self, method, path, raw):
            body = json.loads(raw) if raw else {}
            if path == "/_control/state":
                return world.state()
            if path == "/_control/log":
                with world.lock:
                    return {"requests": list(world.log)}
            if path == "/_control/reset" and method == "POST":
                world.reset()
                return {"ok": True}
            if path == "/_control/fail" and method == "POST":
                with world.lock:
                    world.faults.append({"path": body["path"], "status": int(body.get("status", 503)),
                                         "times": int(body.get("times", 1))})
                return {"ok": True, "faults": world.faults}
            if path == "/_control/whatsapp/reply" and method == "POST":
                return world.press(body["message_id"], body.get("button", "approve"), body.get("from"))
            if path == "/_control/whatsapp/say" and method == "POST":
                return world.say(body["from"], body["text"], body.get("phone_id", "100000000000001"))
            if path == "/_control/sarvam/hears" and method == "POST":
                with world.lock:
                    world.sarvam["hears"] += body["texts"]
                return {"ok": True}
            raise _Reply(404, {"error": "unknown control route"})

        # -------------------------------------------------------------- services
        def _service(self, method, path, q, raw):
            parts = path.strip("/").split("/")
            svc = parts[0]
            jbody = lambda: json.loads(raw) if raw else {}  # noqa: E731
            w = world
            if svc == "sarvam" and method == "POST":
                return 200, _sarvam(w, "/".join(parts[1:]), self.headers.get("Content-Type", ""), raw)
            if svc == "instagram" and len(parts) == 3 and method == "GET":
                c = w.ig_containers.get(parts[2])
                if not c:
                    return 400, {"error": {"message": "unknown container"}}
                now = "PUBLISHED" if c["published_as"] else c["status"]
                return 200, {"id": c["id"], "status_code": now, "status": c.get("about") or f"{now.capitalize()}: practice"}
            if svc == "instagram" and len(parts) >= 4:
                account, what = parts[2], parts[3]
                if what == "media" and method == "POST":
                    b = jbody()
                    cap, img = b.get("caption") or "", b.get("image_url") or ""
                    if len(cap) > 2200:
                        return 400, {"error": {"message": "caption is longer than 2,200 characters"}}
                    if b.get("media_type") == "REELS":
                        img = b.get("video_url") or ""
                        if "image_url" in b:
                            return 400, {"error": {"message": "a reel takes video_url, not image_url"}}
                    elif "video_url" in b:
                        return 400, {"error": {"message": "video_url needs media_type REELS"}}
                    if b.get("media_type") == "CAROUSEL":
                        parts = [w.ig_containers.get(x) for x in str(b.get("children") or "").split(",")]
                        if not 2 <= len(parts) <= 10 or not all(c and c["part"] for c in parts):
                            return 400, {"error": {"message": "children must be 2 to 10 carousel items"}}
                        if any(c["status"] != "FINISHED" for c in parts):
                            return 400, {"error": {"message": "a carousel item is not ready"}}
                        img = parts[0]["image_url"]
                    if not img.startswith("https://"):
                        return 400, {"error": {"message": "image_url or video_url must be a public https link"}}
                    cid = w.next_id("igc")
                    w.ig_containers[cid] = {"id": cid, "account": account, "caption": cap, "image_url": img, "kind": "CAROUSEL_ALBUM" if b.get("media_type") == "CAROUSEL" else "VIDEO" if b.get("video_url") else "IMAGE",
                                            "part": b.get("is_carousel_item") is True,
                                            "children": [c["image_url"] for c in parts] if b.get("media_type") == "CAROUSEL" else [],
                                            "status": w.ig_new, "published_as": None}
                    return 200, {"id": cid}
                if what == "media_publish" and method == "POST":
                    c = w.ig_containers.get(jbody().get("creation_id"))
                    if not c or c["account"] != account or c["part"]:
                        return 400, {"error": {"message": "unknown creation_id"}}
                    if c["published_as"]:
                        return 400, {"error": {"message": "this container was already published",
                                               "published_as": c["published_as"]}}
                    if c["status"] != "FINISHED":  # as Meta answers: 400, not 409 or 425
                        return 400, {"error": {"message": "Media ID is not available", "code": 9007, "error_subcode": 2207027, "is_transient": False,
                                               "error_user_msg": "The media is not ready for publishing, please wait for a moment"}}
                    mid = w.next_id("igm")
                    c["published_as"] = mid
                    w.ig_media.setdefault(account, []).append({"id": mid, "caption": c["caption"], "media_type": c["kind"], "children": c["children"],
                                                               "media_url": c["image_url"], "timestamp": time.time()})
                    return 200, {"id": mid}
                if what == "media" and method == "GET":
                    return 200, {"data": w.ig_media.get(account, [])}
            if svc == "whatsapp" and len(parts) == 4 and parts[3] == "messages" and method == "POST":
                b = jbody()
                if b.get("messaging_product") != "whatsapp" or not b.get("to"):
                    return 400, {"error": {"message": "messaging_product and to are required"}}
                mid = "wamid." + w.next_id("m")
                w.wa_messages.append({"id": mid, "phone_id": parts[2], "to": b["to"], "type": b.get("type"), "body": b,
                                      "text": _wa_text(b)})
                return 200, {"messaging_product": "whatsapp", "contacts": [{"wa_id": b["to"]}], "messages": [{"id": mid}]}
            if svc == "crm" and len(parts) >= 3:
                what = parts[2]
                if what == "contacts" and method == "GET":
                    rows = [c for c in w.contacts.values()
                            if all(str(c.get(k, "")).lower() == str(v).lower() for k, v in q.items())]
                    return 200, {"data": rows}
                if what == "contacts" and method == "POST" and len(parts) == 3:
                    b = jbody()
                    email = (b.get("email") or "").strip().lower()
                    if not email and not b.get("phone"):
                        return 400, {"error": {"message": "a contact needs an email or a phone"}}
                    dup = next((c for c in w.contacts.values() if email and c.get("email") == email), None)
                    if dup:
                        return 409, {"error": {"message": "a contact with this email exists", "id": dup["id"]}}
                    cid = w.next_id("ct")
                    w.contacts[cid] = {**b, "email": email, "id": cid, "created_at": time.time()}
                    return 201, w.contacts[cid]
                if what == "contacts" and method == "PATCH" and len(parts) == 4:
                    c = w.contacts.get(parts[3])
                    if not c:
                        return 404, {"error": {"message": "no such contact"}}
                    c.update({k: v for k, v in jbody().items() if k != "id"})
                    return 200, c
                if what == "deals" and method == "POST":
                    b = jbody()
                    if b.get("contact_id") not in w.contacts:
                        return 400, {"error": {"message": "unknown contact_id"}}
                    did = w.next_id("dl")
                    w.deals[did] = {**b, "id": did, "stage": b.get("stage", "new")}
                    return 201, w.deals[did]
                if what == "deals" and method == "GET":
                    return 200, {"data": list(w.deals.values())}
            if svc == "shop" and parts[2:] == ["orders"] and method == "GET":
                orders, at = w.orders(q.get("since", ""), q.get("until", "")), int(q.get("after") or 0)
                if orders is None:
                    return 200, {"orders": None}
                limit = max(1, min(int(q.get("limit") or 50), 250))
                if at + limit < len(orders):
                    more = urllib.parse.urlencode({**q, "after": at + limit})
                    self.more = f'<http://{self.headers.get("Host")}{path}?{more}>; rel="next"'
                return 200, {"orders": orders[at:at + limit]}
            if svc == "courier" and parts[2:] == ["shipments"] and method == "GET":
                return 200, {"shipments": w.shipments(q.get("since", ""), q.get("until", ""))}
            if svc == "storage" and len(parts) >= 3:
                bucket, key = parts[2], "/".join(parts[3:])
                if key and method in ("PUT", "POST"):
                    etag = hashlib.md5(raw).hexdigest()  # noqa: S324 - an ETag, as S3 does
                    w.objects[f"{bucket}/{key}"] = {"bucket": bucket, "key": key, "etag": etag, "size": len(raw),
                                                    "content_type": self.headers.get("Content-Type", ""), "body": raw}
                    return 200, {"bucket": bucket, "key": key, "etag": etag}
                if key and method == "GET":
                    o = w.objects.get(f"{bucket}/{key}")
                    if not o:
                        return 404, {"error": {"message": "NoSuchKey"}}
                    return 200, (o["body"], o["content_type"] or "application/octet-stream")
                if not key and method == "GET":
                    pre = q.get("prefix", "")
                    return 200, {"keys": sorted(o["key"] for o in w.objects.values()
                                                if o["bucket"] == bucket and o["key"].startswith(pre))}
            if svc == "db" and len(parts) == 4 and parts[3] == "rows":
                table = w.tables.setdefault(parts[2], [])
                if method == "POST":
                    b = jbody()
                    rows, key = b.get("rows") or [], b.get("key")
                    ins = upd = 0
                    for r in rows:
                        old = next((x for x in table if key and x.get(key) == r.get(key)), None)
                        if old is not None:
                            old.update(r)
                            upd += 1
                        else:
                            table.append(dict(r))
                            ins += 1
                    return 200, {"table": parts[2], "inserted": ins, "updated": upd, "rows_now": len(table)}
                if method == "GET":
                    return 200, {"rows": [r for r in table if all(str(r.get(k)) == v for k, v in q.items())]}
            if svc == "anthropic" and parts[1:] == ["v1", "messages"] and method == "POST":
                return 200, stand_in_claude(jbody())
            return 404, {"error": {"message": f"the practice world has no {method} {path}"}}

    return H


def _wa_text(b: dict) -> str:
    if b.get("type") == "text":
        return b["text"]["body"]
    if b.get("type") == "image":
        return b["image"]["link"]
    if b.get("type") == "interactive":
        return b["interactive"]["body"]["text"]
    if b.get("type") == "template":
        for c in b["template"].get("components", []):
            if c.get("type") == "body":
                return c["parameters"][0]["text"]
    return ""


class PracticeServer:
    """Start the practice world in a background thread (tests, demos) or in the foreground (CLI)."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0, **world_kw):
        self.world = World(**world_kw)
        self.httpd = ThreadingHTTPServer((host, port), make_handler(self.world))
        self.url = f"http://{host}:{self.httpd.server_address[1]}"

    def start(self) -> "PracticeServer":
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="practice-world").start()
        outgoing.STAND_INS.add(self.httpd.server_address[:2])
        return self

    def stop(self):
        outgoing.STAND_INS.discard(self.httpd.server_address[:2])
        self.httpd.shutdown()
        self.httpd.server_close()

    def config(self, account: str = "17841400000000", phone_id: str = "100000000000001") -> dict:
        """Tenant config entries that point every connection at this practice world."""
        return {"instagram": {"api_base": f"{self.url}/instagram/v1", "account_id": account},
                "whatsapp": {"api_base": f"{self.url}/whatsapp/v1", "phone_number_id": phone_id},
                "crm": {"api_base": f"{self.url}/crm/v1", "contacts_url": f"{self.url}/crm/v1/contacts"},
                "shop": {"api_base": f"{self.url}/shop/v1", "orders_url": f"{self.url}/shop/v1/orders"},
                "courier": {"api_base": f"{self.url}/courier/v1"},
                "storage": {"api_base": f"{self.url}/storage/v1"},
                "warehouse": {"api_base": f"{self.url}/db/v1", "ingest_url": f"{self.url}/db/v1/orders/rows"},
                "claude": {"api_base": f"{self.url}/anthropic"},
                "sarvam": {"api_base": f"{self.url}/sarvam"}}
