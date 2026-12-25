"""What is still missing before a flow can run for a real client.

    python -m devil_flow ready instagram_post --tenant acme [--config acme.json]

A published flow can be fine and still stop at its first real case: a setting nobody filled in, a key that is not stored,
an approver without a number. This reads the flow, the client's settings and the names of the stored keys, and lists all
of that at once. It calls nobody and changes nothing, so it cannot say whether a key works or a number is right.

The settings are those of the timers and doors that start this flow, or the file given with --config.
"""
from __future__ import annotations

import json
import os
import re
from urllib.parse import urlsplit

from . import expr, outgoing
from .contacts import contact, ops
from .duties import work_hours
from .flow import Flow
from .store import loads

MISSING, LOOK = "missing", "look"  # it will stop or tell nobody / it may be meant that way
SENDS = ("whatsapp", "file")  # besides the console, which nobody reads (channels.py)
_HERE = ("localhost", "127.0.0.1", "::1", "0.0.0.0")
_PHONE = re.compile(r"\+?[\d\s()-]{11,20}")


def _chain(node) -> list[str] | None:
    """["shop", "orders_url"] for config.shop.orders_url, config["shop"]["orders_url"] and get(config.shop, "orders_url"),
    else None."""
    names = []
    while type(node) is not expr.Name:
        if type(node) is expr.Attr:
            node, name = node.obj, node.name
        elif type(node) is expr.Index and type(node.key) is expr.Lit:
            node, name = node.obj, node.key.value
        elif type(node) is expr.Call and node.fn == "get" and len(node.args) == 2 and type(node.args[1]) is expr.Lit:
            node, name = node.args[0], node.args[1].value
        else:
            return None
        names.append(name)
    return names[::-1] if names and node.name == "config" else None


def _dig(config, path: list[str]):
    for name in path:
        if isinstance(config, list) and isinstance(name, int):
            config = config[name] if -len(config) <= name < len(config) else None
        else:
            config = config.get(name) if isinstance(config, dict) else None
    return config


def _empty(node, config):
    """Every setting an expression reads that nobody filled in. coalesce() falls back on what comes later, so it only
    lacks something when nothing in it is sure to be there."""
    path = _chain(node)
    if path:
        if _dig(config, path) in (None, ""):
            yield path
        return
    if type(node) is expr.Call and node.fn == "coalesce":
        ways = [list(_empty(a, config)) for a in node.args]
        if all(lacks or (type(a) is expr.Lit and a.value is None) for a, lacks in zip(node.args, ways)):
            yield from [p for lacks in ways for p in lacks]
        return
    parts = [getattr(node, p) for p in ("obj", "key", "arg", "left", "right") if hasattr(node, p)] + getattr(node, "args", []) + getattr(node, "items", [])
    for part in parts:
        yield from _empty(part, config)


def _words(node, config) -> set[str]:
    """What an expression may give, as far as the settings tell: both sides of an if(), every entry of a map."""
    if type(node) is expr.Lit:
        found = node.value
    elif _chain(node):
        found = _dig(config, _chain(node))
    elif type(node) is expr.Call and node.fn == "if":
        return set().union(*(_words(a, config) for a in node.args[1:]))
    elif type(node) is expr.Call and node.fn == "coalesce":
        out: set[str] = set()
        for a in node.args:
            sure = type(a) is expr.Lit or _chain(a)
            words = _words(a, config)
            out |= words
            if sure and words:
                break
        return out
    elif type(node) is expr.Call and node.fn == "get" and node.args and _chain(node.args[0]):
        found = list((_dig(config, _chain(node.args[0])) or {}).values()) if isinstance(_dig(config, _chain(node.args[0])), dict) else None
    else:
        return set()  # only a real case can tell
    return {str(v) for v in (found if isinstance(found, list) else [found]) if isinstance(v, (str, int)) and not isinstance(v, bool) and v != ""}


def _parts(value) -> list:
    if isinstance(value, dict):
        value = list(value.values())
    return [p for v in value for p in _parts(v)] if isinstance(value, list) else [value]


def _may_be(value, config) -> set[str]:
    if isinstance(value, list):
        return set().union(set(), *(_may_be(v, config) for v in value))
    if not isinstance(value, str):
        return set()
    if value.startswith("="):
        return _words(expr.parse(value[1:]), config)
    if "{{" not in value:
        return {value} if value else set()
    # a text with something of the case in it: what comes before that is enough for an address
    start = ""
    for part in re.split(r"(\{\{.*?\}\})", value):
        if part.startswith("{{"):
            if not _chain(expr.parse(part[2:-2].strip())):
                break
            part = expr.render(part, {"config": config})
        start += part
    return {start} if start else set()


class Check:
    """One flow with one set of settings. `engine` is the client's own (Engine.for_tenant)."""

    def __init__(self, engine, flow: Flow, config: dict):
        self.engine, self.flow, self.config = engine, flow, {**flow.config, **config}
        self.keys = set(engine.secrets.names(engine.tenant))
        self.users = {r["user_id"] for r in engine.store.all("SELECT user_id FROM users WHERE tenant = ?", (engine.tenant,))}
        self.whatsapp: set[str] = set()  # who is reached that way
        self.found: dict[str, tuple[str, list[str]]] = {}  # text: (level, the places it is about)

    def add(self, level: str, text: str, where: str | None = None) -> None:
        old, places = self.found.get(text, (level, []))
        if where and where not in places:
            places.append(where)
        self.found[text] = (MISSING if MISSING in (old, level) else LOOK, places)

    def run(self) -> list[tuple[str, str]]:
        for step in self.flow.steps.values():
            self._settings_of(step)
            self._keys_of(step)
            self._addresses_of(step)
            self._people_of(step)
        for e in self.flow.edges:
            if e.when:
                self._read(e.when, f"way from {e.src} to {e.dst}", LOOK)
        if self.flow.case_key:
            self._read(self.flow.case_key, "case key", MISSING)
        self._ops()
        try:
            work_hours(self.config)
        except ValueError as e:
            self.add(LOOK, f"{e}. Until then all hours count, also at night")
        if self.whatsapp:
            self._whatsapp_set_up()
        out = [(level, text + (f" ({', '.join(places)})" if places else "")) for text, (level, places) in self.found.items()]
        return sorted(out, key=lambda f: f[0] != MISSING)

    def _read(self, value, where: str, level: str) -> None:
        for source in expr.expressions_in(value):
            for path in _empty(expr.parse(source), self.config):
                self.add(level, f"config.{'.'.join(map(str, path))} is not filled in", where)

    def _settings_of(self, step) -> None:
        kind = self.engine.registry.get(step.type)
        for name, value in step.params.items():
            free = step.type != "approval.gate" and kind and name in kind.params and not kind.params[name].get("required")
            for part in _parts(value):
                alone = isinstance(part, str) and part.startswith("=") and _chain(expr.parse(part[1:]))
                if not (alone and name in (kind.usual_empty if kind else ())):
                    self._read(part, f"step {step.id}: {name}", LOOK if alone and free else MISSING)

    def _keys_of(self, step) -> None:
        urls = _may_be(step.params.get("url"), self.config)
        if step.type == "storage.table" and urls and not any(u.startswith("s3") for u in urls):
            return  # a folder needs no key
        names = {n for p, v in step.params.items() if p.endswith("_secret") for n in _may_be(v, self.config)}
        if step.type == "classify.item" and "claude" in _may_be(step.params.get("engine"), self.config):
            names.add("anthropic_api_key")
        for name in sorted(names):
            self._key(name, f"step {step.id}")

    def _key(self, name: str, where: str) -> None:
        if name not in self.keys:
            self.add(MISSING, f"the key '{name}' is not stored: python -m devil_flow secret {self.engine.tenant} {name}", where)
        elif (self.engine.secrets.get(self.engine.tenant, name) or "").startswith("practice-"):
            self.add(MISSING, f"the key '{name}' is the one from the practice world", where)

    def _addresses_of(self, step) -> None:
        for url in sorted(_may_be(step.params.get("url"), self.config)):
            if step.type == "storage.table":
                continue  # a bucket or a folder
            try:
                outgoing.usable(url)
            except outgoing.NotAllowed as e:
                self.add(MISSING, f"the address {outgoing.shown(url)} can't be used: {e}", f"step {step.id}")
                continue
            a = urlsplit(url)
            if a.hostname in _HERE:
                self.add(LOOK, f"step {step.id} calls this machine itself ({a.scheme}://{a.netloc}), like in the practice world")
            elif a.scheme == "http":
                self.add(LOOK, f"step {step.id} calls {a.hostname} without encryption (http)")
        if step.type == "payout.transfer" and (_may_be(step.params.get("provider"), self.config) or {"sandbox"}) == {"sandbox"}:
            self.add(LOOK, f"step {step.id} pays in the sandbox: no money moves")

    def _people_of(self, step) -> None:
        p = step.params
        channel = next(iter(_may_be(p.get("channel"), self.config)), None)
        if step.type == "human.task":
            for who in sorted(_may_be(p.get("assignee"), self.config)):
                self._reach(who, channel, step, "gets a task")
        elif step.type == "notify.message":
            for who in sorted(_may_be(p.get("to"), self.config)):
                self._reach(who, channel, step, "gets a message")
        elif step.type == "approval.gate":
            bands = p["policy"]["bands"]
            for who in sorted(_may_be([a for b in bands for a in b["approvers"]] + (p.get("escalate_to") or []), self.config)):
                if contact(self.config, who) is None:
                    self.add(MISSING, f"{who} is not in config.people, so step {step.id} stops instead of asking them for a yes")
                else:
                    self._reach(who, channel, step, "is asked for a yes")

    def _reach(self, who: str, channel: str | None, step, why: str) -> None:
        them = contact(self.config, who) or {}
        # an approval looks at the person's own channel first, the other two at the step's
        channel = (them.get("channel") or channel if step.type == "approval.gate" else channel or them.get("channel")) or "console"
        if channel == "whatsapp":
            self._by_whatsapp(who, them.get("address", who), f"{why} in step {step.id}")
        elif channel == "console":
            if who in self.users and step.type != "notify.message":
                self.add(LOOK, f"{who} gets no message and only sees it in the app", f"{why} in step {step.id}")
            else:
                self.add(MISSING, f"nothing reaches {who}, it only goes to the server's log", f"{why} in step {step.id}")
        elif channel not in SENDS:
            self.add(MISSING, f"there is no way to send by '{channel}', only by {' or '.join(SENDS)}", f"{who} {why} in step {step.id}")

    def _by_whatsapp(self, who: str, address: str, where: str) -> None:
        self.whatsapp.add(who)
        if not _PHONE.fullmatch(address) or not 11 <= len(re.sub(r"\D", "", address)) <= 15:
            self.add(MISSING, f"{who} has no phone number with its country code for WhatsApp", where)

    def _ops(self) -> None:
        to = ops(self.config)
        if to is None:
            self.add(MISSING, "config.contacts.ops is not filled in, so nobody hears when a case stops")
        elif to[0] == "console":
            self.add(MISSING, "config.channels.ops is not filled in: when a case stops, that only goes to the server's log")
        elif to[0] == "whatsapp":
            self._by_whatsapp("ops", to[1], "hears when a case stops")
        elif to[0] not in SENDS:
            self.add(MISSING, f"there is no way to send by '{to[0]}', only by {' or '.join(SENDS)}", "config.channels.ops")

    def _whatsapp_set_up(self) -> None:
        self._key("whatsapp_token", "WhatsApp")
        for name in ("phone_number_id", "approval_template"):
            if not _dig(self.config, ["whatsapp", name]):
                why = "" if name == "phone_number_id" else ". Without a template WhatsApp only lets a message through within 24 hours after that person wrote"
                self.add(MISSING if name == "phone_number_id" else LOOK, f"config.whatsapp.{name} is not filled in{why}")
        base = str(_dig(self.config, ["whatsapp", "api_base"]) or "")
        if urlsplit(base).hostname in _HERE:
            self.add(MISSING, "config.whatsapp.api_base still points at the practice world")
        if not os.environ.get("DEVIL_FLOW_WA_APP_SECRET"):
            self.add(LOOK, "DEVIL_FLOW_WA_APP_SECRET is not set here. The server needs it, or answers on WhatsApp are refused")


def check(engine, flow_id: str, config: dict) -> list[tuple[str, str]]:
    return Check(engine, engine.flow(flow_id), config).run()


def starters(engine, flow_id: str) -> list[tuple[str, dict]]:
    """What starts this flow for the client by itself, each with its settings."""
    out = [(f"timer {t['name']}" + ("" if t["active"] else " (paused)"), loads(t["config"]) or {}) for t in
           engine.store.all("SELECT name, active, config FROM timers WHERE tenant = ? AND flow_id = ? ORDER BY name", (engine.tenant, flow_id))]
    for d in engine.store.all("SELECT door, doc FROM doors WHERE tenant = ? ORDER BY door", (engine.tenant,)):
        doc = loads(d["doc"])
        if doc.get("flow") == flow_id:
            out.append((f"door {d['door']}", doc.get("config") or {}))
    return out


def add_commands(add, make_engine) -> None:
    def ready(a):
        engine = make_engine(a).for_tenant(a.tenant)
        try:
            engine.flow(a.flow)
        except KeyError as e:
            raise SystemExit(str(e.args[0]))
        from_ = starters(engine, a.flow)
        if not from_:
            print("Nothing starts this flow by itself: it has no timer and no door.")
        if a.config:
            with open(a.config, encoding="utf-8") as fh:
                from_ = [(a.config, json.load(fh))]
        stops = 0
        for name, config in from_ or [("no settings", {})]:
            found = check(engine, a.flow, config)
            stops += sum(level == MISSING for level, _ in found)
            print(f"\n{a.flow} with the settings of {name}:")
            for level, text in found:
                print(f"  {'MISSING' if level == MISSING else 'look at'}  {text}")
            if not any(level == MISSING for level, _ in found):
                print("  Nothing is missing. Whether the keys work and the numbers are right, only a real try can tell.")
        if stops:
            raise SystemExit(1)

    sp = add("ready", ready, "what is still missing before a flow can run for a client; calls nobody")
    sp.add_argument("flow")
    sp.add_argument("--tenant", required=True)
    sp.add_argument("--config", help="settings as a JSON file, instead of those of the flow's timers and doors")
