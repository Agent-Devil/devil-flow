"""One key that opens a made-up company on a live server, so the screen can be tried before there is a real client.

With DEVIL_FLOW_DEMO_KEY set, that key signs in on /app as a made-up person. Add a dash and a name to be someone else:

    <key>                  brand_manager: two posts to approve
    <key>-marketing_head   the post that brand_manager wrote, which somebody else has to approve
    <key>-ravi             sales leads to call
    <key>-asha             a post to correct
    <key>-ops              nothing of their own; sees what waits for others
    <key>-owner            the owner: the people, the codes to sign in and to join, the rule for the phone's lock

From the owner on everything goes the real way: a code signs a phone in, someone new asks to join, a phone's lock says
yes to money. Only one thing differs: a new lock counts after a minute instead of a day, because the company is gone by
then. That is a number on the demo's own engine, so no setting and no request can shorten the day anywhere else.

The company is demo.py's, in a database file of its own that is deleted when the server stops, with everyone's sign-in.
Nothing in it opens the server's real database: login() returns a session on the demo's engine or nothing, and api.py
asks the real database first about every code. Nobody in it can publish flows, and its messages are
thrown away instead of sent. Without the variable there is no demo and nothing changes.
"""
from __future__ import annotations

import os
import threading

from .access import Session, User, Users
from .security import same
from .signin import SignIn

VARIABLE = "DEVIL_FLOW_DEMO_KEY"
MIN_KEY = 24
FIRST = "brand_manager"
LOCK_WAITS = 60
CALLED = {"owner": ("Kavya", None), "brand_manager": ("Nisha", "Brand manager"), "marketing_head": ("Vikram", "Marketing head"),
          "asha": ("Asha", "Designer"), "ravi": ("Ravi", "Sales lead"), "ops": ("Meena", "Operations")}


class DemoLogin:
    """Starts the made-up company the first time the key is used, so a server that nobody tries spends nothing on it."""

    def __init__(self, key: str, say=lambda text: None):
        if len(key) < MIN_KEY:
            raise ValueError(f"{VARIABLE} must have at least {MIN_KEY} characters")
        self.key = key
        self.say = say
        self._lock = threading.Lock()
        self._demo = self._world = None

    @classmethod
    def from_env(cls, admin_token: str | None = None) -> "DemoLogin | None":
        """None without a usable key. A bad one must not stop the real service, so it is only reported."""
        key = (os.environ.get(VARIABLE) or "").strip()
        if not key:
            return None
        if admin_token and same(key, admin_token):
            print(f"the demo is off: {VARIABLE} must not be the same as the admin token", flush=True)
            return None
        try:
            return cls(key)
        except ValueError as e:
            print(f"the demo is off: {e}", flush=True)
            return None

    def _who(self, token: str | None) -> str | None:
        from .demo import PEOPLE
        found = None
        for name, wanted in [(FIRST, self.key), *((p, f"{self.key}-{p}") for p in PEOPLE)]:
            if same(token or "", wanted):
                found = name
        return found

    def login(self, token: str | None) -> Session | None:
        """For the key, which starts the company, or for a phone that signed in there with a code."""
        from .demo import TENANT
        who = self._who(token)
        if who is None:
            engine = self.engine
            return Users(engine).login(token) if engine else None
        engine = self._start().engine
        role = next((p["role"] for p in Users(engine).list(TENANT) if p["user_id"] == who), None)  # the owner may have changed or removed them
        return Session(engine, User(TENANT, who, role)) if role else None

    @property
    def engine(self):
        """The made-up company's own engine, or None while nobody has used the key."""
        demo = self._demo
        return demo and demo.engine

    def _start(self):
        from .demo import TENANT, Demo
        from .practice import PracticeServer
        with self._lock:
            if self._demo is None:
                world = PracticeServer().start()
                demo = Demo(world, say=self.say)
                try:
                    demo.play()
                    demo.open_flows()
                    demo.engine.lock_waits = LOCK_WAITS
                    for who, (name, title) in CALLED.items():
                        SignIn(demo.engine).call(TENANT, who, name, title)
                except BaseException:
                    demo.close()
                    world.stop()
                    raise
                demo.start_worker()
                self._demo, self._world = demo, world
            return self._demo

    def close(self) -> None:
        with self._lock:
            if self._demo is not None:
                self._demo.stop_worker()
                self._demo.close()
                self._world.stop()
                self._demo = self._world = None
