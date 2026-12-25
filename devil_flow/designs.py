"""The designs a client asked for: the Designer (designer/) as a part of the app.

    the Architect names the pages and screens an automation needs -> a person presses Start
    or the owner or a manager asks for one in plain words
    -> the worker has the Designer make it -> questions, or a design to look at -> changes, as often as needed -> a yes

Only the owner and managers. A yes publishes nothing: it says "this one", and the files can be taken from then on.

Every start costs money at Claude, so only a person starts one, a client has a limit for thirty days, and one that broke off
is never started again by itself. Phone numbers, names of the client's people and passwords are hidden from the model.

A finished design is code that a model wrote. It is shown at an address of its own that works for an hour, in a sandbox:
no sign-in, no storage, no way to send anything anywhere (`HEADERS`).
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import posixpath
import re
import zipfile
from contextlib import nullcontext

from .discovery.service import Discovery
from .engine import new_id
from .errors import AccessDenied
from .privacy import Masker
from .rooms import not_ours, text
from .security import sign, verify
from .sight import person
from .storage import MB
from .store import dumps, loads

KINDS = ("page", "screen")
MONTH = 30 * 86400
BUSY = 60 * 60  # a design another worker has started is left alone this long, in case that worker died
ROOM = MB // 2  # a start needs this much free in the database (storage.py), so nothing is paid for that can't be kept
SEEN_FOR = 60 * 60  # how long an address to look at a design works
YOU_DECIDE = "They left this to you."
STOPPED = "It stopped halfway."
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json", ".svg": "image/svg+xml", ".txt": "text/plain", ".png": "image/png"}
HEADERS = {
    "Content-Security-Policy": "sandbox allow-scripts; default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data: blob:; font-src 'self' data:; media-src 'self' data: blob:; connect-src 'none'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
    "Access-Control-Allow-Origin": "*",  # in the sandbox its own fonts and modules count as another site's
}


def limit() -> int:
    """How often a client may have something made in thirty days, changes included."""
    return int(os.environ.get("DEVIL_FLOW_DESIGNS_A_MONTH") or 20)


def switched_on(engine) -> bool:
    """The made-up company has a practice designer; everyone else needs a key for Claude on the server."""
    return bool(getattr(engine, "practice_designer", False) or os.environ.get("ANTHROPIC_API_KEY"))


# ---------------------------------------------------------------- what is stored

def _new(tenant: str, by: str, now: float, kind: str, title: str, brief: str, facts: str, source: dict | None) -> dict:
    return {"tenant": tenant, "kind": kind, "title": title, "brief": brief, "facts": facts, "source": source, "asked_by": by, "questions": [],
            "answers": [], "changes": [], "change": None, "version": 0, "trouble": None, "run": None, "created_at": now, "events": []}


def _insert(store, design_id: str, d: dict, status: str, now: float, what: str) -> bool:
    d["events"].append({"at": now, "by": d["asked_by"], "what": what})
    return store.run("INSERT INTO designs (design_id, tenant, status, body, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                     (design_id, d["tenant"], status, dumps(d), now, now)) > 0


def _update(store, design_id: str, d: dict, was: str, status: str, now: float, by: str, what: str) -> None:
    d["events"].append({"at": now, "by": by, "what": what})
    if not store.run("UPDATE designs SET status = ?, body = ?, updated_at = ? WHERE tenant = ? AND design_id = ? AND status = ?",
                     (status, dumps(d), now, d["tenant"], design_id, was)):
        raise ValueError("this design changed meanwhile; open it again")


def _read(store, tenant: str, design_id: str) -> tuple[str, dict]:
    row = store.one("SELECT status, body FROM designs WHERE tenant = ? AND design_id = ?", (tenant, design_id))
    if row is None:
        raise KeyError("there is no such design")
    return row["status"], loads(row["body"])


def _version(store, tenant: str, design_id: str, n: int) -> dict:
    row = store.one("SELECT files, about FROM design_versions WHERE tenant = ? AND design_id = ? AND n = ?", (tenant, design_id, n))
    if row is None:
        raise KeyError("there is no such design")
    return {**loads(row["files"]), "about": loads(row["about"])}  # {"files": {path: text}, "given": {path: base64}, "about"}


def want(engine, proposal: dict, steps: list[str], by: str) -> None:
    """The pages and screens an approved automation needs. Nothing is made before a person presses Start."""
    now, d = engine.clock.now(), proposal["design"]
    work = "\n".join([d["summary"], *(f"{k}: {v}" for k, v in (d.get("plan") or {}).items() if v), "What happens, step by step:", *(f"- {s}" for s in steps)])
    for x in d.get("designs") or []:
        new = _new(proposal["tenant"], by, now, x["kind"], x["what"][:120], x["brief"], "",
                   {"proposal_id": proposal["proposal_id"], "name": d["flow"].get("name") or d["flow"]["flow"].replace("_", " "), "work": work})
        _insert(engine.store, new_id("des"), new, "wanted", now, "suggested by the Architect")


# ---------------------------------------------------------------- what a person does

class Designs:
    """One client's designs, for its owner or a manager. `engine` is locked to that client."""

    def __init__(self, engine, user):
        not_ours(user)
        if user.role not in ("owner", "manager"):
            raise AccessDenied("the owner and managers look after the designs")
        self.engine, self.store, self.user = engine, engine.store, user

    def list(self) -> dict:
        rows = self.store.all("SELECT design_id, status, body, updated_at FROM designs WHERE tenant = ? AND status <> 'declined' ORDER BY updated_at DESC, design_id", (self.user.tenant,))
        items = [self._line(r["design_id"], r["status"], loads(r["body"]), r["updated_at"]) for r in rows]
        return {"on": switched_on(self.engine), "left": self._left(), "items": items}

    @staticmethod
    def _line(design_id: str, status: str, d: dict, at: float) -> dict:
        return {"id": design_id, "status": status, "kind": d["kind"], "title": d["title"], "for": d["source"] and d["source"]["name"], "by": person(d["asked_by"]), "at": at,
                "version": d["version"]}

    def _left(self) -> int:
        since = self.engine.clock.now() - MONTH
        used = self.store.one("SELECT COUNT(*) AS n FROM design_runs WHERE tenant = ? AND at > ?", (self.user.tenant, since))["n"]
        coming = self.store.one("SELECT COUNT(*) AS n FROM designs WHERE tenant = ? AND status = 'waiting'", (self.user.tenant,))["n"]
        return max(0, limit() - used - coming)

    def _may_start(self) -> None:
        if not switched_on(self.engine):
            raise ValueError("the Designer is not switched on yet")
        if not self._left():
            raise ValueError(f"all {limit()} designs of the last 30 days are used; the oldest one frees a place again")

    def show(self, design_id: str) -> dict:
        status, d = _read(self.store, self.user.tenant, design_id)
        out = {**self._line(design_id, status, d, d["events"][-1]["at"]), **{k: d[k] for k in ("brief", "facts", "questions", "trouble", "changes")},
               "change": d["change"], "versions": [{"n": n, "see": self._address(design_id, n)} for n in range(d["version"], 0, -1)], "about": None}
        if d["version"]:
            about = _version(self.store, self.user.tenant, design_id, d["version"])["about"]
            verdict = about["verdict"] or {"problems": []}
            out["about"] = {"moment": about["plan"]["moment"], "invented": about["invented"], "not_checked": about["not_checked"],
                            "could_be_better": [f"{p['what']} {p['change']}".strip() for p in verdict["problems"]]}
        return out

    def _address(self, design_id: str, n: int) -> str:
        until = str(int(self.engine.clock.now()) + SEEN_FOR)
        parts = (self.user.tenant, design_id, str(n), until)
        name = _first(_version(self.store, self.user.tenant, design_id, n)["files"])
        return "/designs/see/" + "~".join([*parts, sign("design", *parts)]) + "/" + name

    def ask(self, kind, brief, facts=None, send_id=None) -> dict:
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        brief = text(brief, 4000)
        facts = text(facts, 8000) if facts else ""
        same = hashlib.sha256(f"{self.user.tenant} {self.user.user_id} {send_id}".encode()).hexdigest()[:20] if send_id else None
        design_id, now = f"des_{same}" if same else new_id("des"), self.engine.clock.now()
        with self.engine.storage.need(ROOM, files=True), self.store.tx():
            if same and self.store.one("SELECT 1 AS x FROM designs WHERE tenant = ? AND design_id = ?", (self.user.tenant, design_id)):
                return {"id": design_id}  # the same form, sent again
            self._may_start()
            title = brief.split("\n")[0]
            title = title if len(title) <= 80 else title[:80].rsplit(" ", 1)[0] + "…"
            _insert(self.store, design_id, _new(self.user.tenant, self.user.user_id, now, kind, title, brief, facts, None), "waiting", now, "asked for it")
        return {"id": design_id}

    def _step(self, design_id: str, allowed: tuple, to: str, what: str, change=lambda d: None) -> None:
        room = self.engine.storage.need(ROOM, files=True) if to == "waiting" else nullcontext()
        with room, self.store.tx():
            status, d = _read(self.store, self.user.tenant, design_id)
            if status not in allowed:
                raise ValueError("this design changed meanwhile; open it again")
            if to == "waiting":
                self._may_start()
                d["trouble"] = None
            change(d)
            _update(self.store, design_id, d, status, to, self.engine.clock.now(), self.user.user_id, what)

    def start(self, design_id: str) -> None:
        self._step(design_id, ("wanted", "failed"), "waiting", "started it")

    def answer(self, design_id: str, answers) -> None:
        """One answer for each question that is open, in the same order. An empty one leaves it to the Designer."""
        def put(d):
            if not isinstance(answers, list) or len(answers) != len(d["questions"]):
                raise ValueError("answer every question that was asked")
            d["answers"] += [{"question": q, "answer": text(a, 2000) if a else YOU_DECIDE} for q, a in zip(d["questions"], answers)]
            d["questions"] = []
        self._step(design_id, ("questions",), "waiting", "answered", put)

    def change(self, design_id: str, words) -> None:
        def put(d):
            d["change"] = text(words, 2000)
        self._step(design_id, ("ready", "approved"), "waiting", "asked for a change", put)

    def approve(self, design_id: str, version) -> None:
        def put(d):
            if version != d["version"]:
                raise ValueError("there is a newer version; look at it first")
            d["trouble"] = d["change"] = None
        self._step(design_id, ("ready",), "approved", f"said yes to version {version}", put)

    def remove(self, design_id: str) -> None:
        self._step(design_id, ("wanted", "waiting", "questions", "ready", "approved", "failed"), "declined", "took it off the list")

    def file(self, design_id: str) -> tuple[bytes, str]:
        """Every file of the design somebody said yes to, as one zip."""
        status, d = _read(self.store, self.user.tenant, design_id)
        if status != "approved":
            raise ValueError("say yes to the design first")
        v, out = _version(self.store, self.user.tenant, design_id, d["version"]), io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, content in {**{k: base64.b64decode(b) for k, b in v["given"].items()}, **v["files"]}.items():
                z.writestr(name, content)
        return out.getvalue(), "application/zip"


def route(designs: Designs, method: str, id_: str | None, act: str | None, body: dict) -> tuple | None:
    if method == "GET":
        if not act:
            return 200, designs.show(id_) if id_ else designs.list()
        return (200, *designs.file(id_)) if id_ and act == "file" else None
    if not id_:
        return None if act else (201, designs.ask(body.get("kind"), body.get("brief"), body.get("facts"), body.get("send_id")))
    todo = {"start": lambda: designs.start(id_), "answer": lambda: designs.answer(id_, body.get("answers")), "change": lambda: designs.change(id_, body.get("words")),
            "approve": lambda: designs.approve(id_, body.get("version")), "remove": lambda: designs.remove(id_)}.get(act)
    if todo is None:
        return None
    todo()
    return 200, {"ok": True}


# ---------------------------------------------------------------- looking at one

def _first(files: dict) -> str:
    pages = [n for n in files if n.endswith(".html")]
    return "index.html" if "index.html" in pages else min(pages, key=lambda n: (n.count("/"), n))


def see(engine, path: str) -> tuple[bytes, str] | None:
    """(content, type) of one file of a design, for an address that ``show`` gave out. None when it is not one, or too old."""
    m = re.fullmatch(r"/designs/see/([a-z0-9][a-z0-9_-]*)~(des_[0-9a-f]+)~([0-9]{1,4})~([0-9]{1,12})~([0-9A-Za-z_=-]+)/(.+)", path)
    if not m or not verify(m[5], "design", *m.groups()[:4]) or int(m[4]) < engine.clock.now():
        return None
    try:
        v = _version(engine.for_tenant(m[1]).store, m[1], m[2], int(m[3]))
    except KeyError:
        return None
    kind = TYPES.get(posixpath.splitext(m[6])[1])
    if kind and m[6] in v["files"]:
        return v["files"][m[6]].encode(), kind
    return (base64.b64decode(v["given"][m[6]]), kind) if kind and m[6] in v["given"] else None


# ---------------------------------------------------------------- the worker's side

def claude_studio():
    """The Designer with real Claude if this server has a key, else None: then nothing is made."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    from .architect.brain import ClaudeBrain
    from .designer import Studio, look
    return Studio(ClaudeBrain(max_tokens=64000), look.look if look.available() else None)


def tick(engine, studio) -> int:
    """Make every design that is waiting. Returns how many were tried."""
    now = engine.clock.now()
    for r in engine.store.all("SELECT tenant, design_id, body FROM designs WHERE status = 'making' AND updated_at < ?", (now - BUSY,)):
        _end(engine.for_tenant(r["tenant"]), r["design_id"], loads(r["body"])["run"], None, {})
    done = 0
    for r in engine.store.all("SELECT tenant, design_id FROM designs WHERE status = 'waiting' ORDER BY updated_at, design_id"):
        done += _make(engine.for_tenant(r["tenant"]), r["design_id"], studio)
    return done


def _make(engine, design_id: str, studio) -> int:
    store, tenant, run = engine.store, engine.tenant, new_id("run")
    with store.tx():  # the claim is saved before the slow call, so two workers never make the same one
        status, d = _read(store, tenant, design_id)
        d["run"] = run
        if status != "waiting" or not store.run("UPDATE designs SET status = 'making', body = ?, updated_at = ? WHERE tenant = ? AND design_id = ? AND status = 'waiting'",
                                                (dumps(d), engine.clock.now(), tenant, design_id)):
            return 0
        store.run("INSERT INTO design_runs (run_id, tenant, design_id, at, usage) VALUES (?, ?, ?, ?, ?)", (run, tenant, design_id, engine.clock.now(), None))
    out, given = None, {}
    try:
        facts, given, masker = _known(engine, d)
        last = _version(store, tenant, design_id, d["version"]) if d["version"] else None
        out = studio.make(d["brief"], d["kind"], facts, given, d["answers"], [*d["changes"], *([d["change"]] if d["change"] else [])],
                          {"plan": last["about"]["plan"], "files": last["files"]} if last else None, masker)
    except Exception as e:  # noqa: BLE001 - one design that fails must not hold up the others
        print(f"designs {tenant}: {type(e).__name__}", flush=True)  # the text may hold a client's data
    _end(engine, design_id, run, out, given)
    return 1


def _end(engine, design_id: str, run: str, out: dict | None, given: dict) -> None:
    store, tenant, now = engine.store, engine.tenant, engine.clock.now()
    with store.tx():
        if out:
            store.run("UPDATE design_runs SET usage = ? WHERE tenant = ? AND run_id = ?", (dumps(out["usage"]), tenant, run))
        status, d = _read(store, tenant, design_id)
        if status != "making" or d["run"] != run:
            return  # it took so long that it was given up
        if out and out["outcome"] == "questions":
            d["questions"], to, what = out["questions"], "questions", "asked before going on"
        elif out and out["outcome"] == "design":
            d["version"] += 1
            d["changes"] += [d["change"]] if d["change"] else []
            d["change"], to, what = None, "ready", f"made version {d['version']}"
            used = {k: base64.b64encode(b).decode() for k, b in given.items() if k not in out["files"] and any(k in t for t in out["files"].values())}
            files = dumps({"files": out["files"], "given": used})
            store.run("INSERT INTO design_versions (tenant, design_id, n, files, size, about, made_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (tenant, design_id, d["version"], files, len(files),
                       dumps({k: out[k] for k in ("plan", "verdict", "invented", "not_checked")}), now))
        else:  # what was there stays, and so do the words of the change, to send again
            d["trouble"] = "It did not pass our checks." if out else STOPPED
            to, what = ("ready" if d["version"] else "failed"), "could not finish it"
        _update(store, design_id, d, "making", to, now, "Devil.ai", what)


def _known(engine, d: dict) -> tuple[str, dict[str, bytes], Masker]:
    """(everything known that the design may use, the company's logo, what hides names from the model)"""
    store, tenant = engine.store, d["tenant"]
    profile = (Discovery(store, tenant, None, engine.clock)._get("handover") or {}).get("profile") or {}
    look = store.one("SELECT look FROM looks WHERE tenant = ? AND user_id = ''", (tenant,))
    look = loads(look["look"]) if look else {}
    logo = store.one("SELECT content FROM logos WHERE tenant = ?", (tenant,))
    colour = str(look.get("colour") or "")
    name, about = profile.get("name") or look.get("name"), profile.get("about") or ""
    parts = [d["facts"], f"The company: {name}. {about}" if name else about,
             f"The company's own colour is {colour}." if colour.startswith("#") else "",
             "logo.png is the company's logo." if logo else "",
             f"This is for an automation the company runs.\n{d['source']['work']}" if d["source"] else ""]
    names = [v for p in (profile.get("people") or {}).values() for v in (p.get("name"), p.get("address"))]
    names += [r["name"] for r in store.all("SELECT name FROM profiles WHERE tenant = ?", (tenant,))]
    return ("\n\n".join(p.strip() for p in parts if p.strip()), {"logo.png": base64.b64decode(logo["content"])} if logo else {},
            Masker(names, engine.secrets.values(tenant)))
