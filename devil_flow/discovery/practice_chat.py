"""Play one person's WhatsApp chat with the wingman against the practice WhatsApp, on a clock we move by hand.

Used by the tests and by ``python -m devil_flow.discovery chat``. Messages really go out through the engine's outbox
to the practice server, and replies come back in the shape Meta sends.
"""
from __future__ import annotations

from ..channels import Dispatcher
from ..engine import Engine
from . import booking
from .when import when_text


class Chat:
    def __init__(self, engine: Engine, server, phone: str):
        self.engine, self.server, self.phone = engine, server, phone
        self.dispatcher = Dispatcher(engine)
        self.seen = 0
        self.lines: list[tuple[str, str, str, list[str]]] = []  # (time, who, text, buttons)
        self.last: dict | None = None  # the last message this person got

    def run(self) -> list[dict]:
        """Do what is due and deliver it. Returns the messages this person got."""
        booking.tick(self.engine)
        self.dispatcher.deliver()
        world = self.server.world
        new, self.seen = world.wa_messages[self.seen:], len(world.wa_messages)
        mine = [m for m in new if m["to"] == self.phone]
        for m in mine:
            m["said"] = words(m["body"])
            m["titles"] = titles(m["body"])
            self.lines.append((when_text(self.engine.clock.now()), "Bot", m["said"], m["titles"]))
            self.last = m
        return mine

    def wait(self, **delta) -> list[dict]:
        """Let time pass in 5-minute steps, as the worker would see it."""
        minutes = delta.get("days", 0) * 1440 + delta.get("hours", 0) * 60 + delta.get("minutes", 0)
        got = []
        for _ in range(int(minutes // 5)):
            self.engine.clock.advance(300)
            got += self.run()
        return got

    def say(self, text: str) -> list[dict]:
        self.lines.append((when_text(self.engine.clock.now()), "Person", text, []))
        return self._in(self.server.world.say(self.phone, text, self.last["phone_id"]))

    def press(self, title: str) -> list[dict]:
        self.lines.append((when_text(self.engine.clock.now()), "Person", f"[{title}]", []))
        return self._in(self.server.world.press(self.last["id"], self.last["titles"].index(title)))

    def _in(self, reply: dict) -> list[dict]:
        booking.handle_whatsapp(self.engine, reply["webhook"])
        return self.run()

    def markdown(self, name: str) -> str:
        out, day = [], None
        for at, who, text, buttons in self.lines:
            d, t = at.split(", ")
            if d != day:
                out.append(f"\n### {d}\n")
                day = d
            quoted = text.replace("\n", "\n> ")
            tail = f"\n>\n> Buttons: {' · '.join(buttons)}" if buttons else ""
            out.append(f"**{name if who == 'Person' else 'Wingman'}**, {t}\n\n> {quoted}{tail}\n")
        return "\n".join(out)


def words(body: dict) -> str:
    """The text as the person reads it, with a template's blanks filled in."""
    if body["type"] == "template":
        text = booking.TEMPLATES[body["template"]["name"]][0]
        for i, p in enumerate(body["template"]["components"][0]["parameters"], 1):
            text = text.replace(f"{{{i}}}", p["text"])
        return text
    return body["interactive"]["body"]["text"] if body["type"] == "interactive" else body["text"]["body"]


def titles(body: dict) -> list[str]:
    """What the person can press, in order."""
    if body["type"] == "template":
        return [b[0] for b in booking.TEMPLATES[body["template"]["name"]][1]]
    if body["type"] != "interactive":
        return []
    action = body["interactive"]["action"]
    if "sections" in action:
        return [r["title"] for s in action["sections"] for r in s["rows"]]
    if "buttons" in action:
        return [b["reply"]["title"] for b in action["buttons"]]
    return []


def link_in(message: dict) -> str:
    return message["body"]["interactive"]["action"]["parameters"]["url"]
