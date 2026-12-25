"""One key that opens a made-up company on a live server, so the screen can be tried before there is a real client.

With DEVIL_FLOW_DEMO_KEY set, that key signs in on /app as a made-up person. Add a dash and a name to be someone else:

    <key>                  brand_manager: two posts to approve
    <key>-marketing_head   the post that brand_manager wrote, which somebody else has to approve
    <key>-ravi             sales leads to call
    <key>-asha             a post to correct
    <key>-ops              nothing of their own; sees what waits for others
    <key>-farah            also -joseph and -lakshmi: staff with nothing to decide
    <key>-kavya            the owner: lets people in, and can sign in a second phone as anyone here

The company is demo.py's, in a database file of its own that is deleted when the server stops. The key never reaches
the server's real database: login() returns a session on the demo's engine or nothing. The owner can make codes, so that
joining and signing in can be tried with real phones: a code or a sign-in made here is looked up here, and opens only
this company. None of the made-up people may set passwords or publish flows. All of it is gone when the server stops, so
a phone that was signed in here then needs a new code. Without the variable there is no demo and nothing changes.
"""
from __future__ import annotations

import os
import threading

from .access import Session, User, Users
from .counter import Counter, Turn
from .lock import Locks
from .security import same
from .signin import SignIn

VARIABLE = "DEVIL_FLOW_DEMO_KEY"
MIN_KEY = 24
FIRST = "brand_manager"
LOCK_WAITS = 60  # a new phone lock counts after a minute here, not a day: nobody wants to wait that long to try it


CALLED = {"kavya": ("Kavya", None), "brand_manager": ("Nisha", "Brand manager"), "marketing_head": ("Vikram", "Marketing head"),
          "asha": ("Asha", "Designer"), "ravi": ("Ravi", "Sales lead"), "ops": ("Meena", "Operations"),
          "farah": ("Farah", "Store manager"), "joseph": ("Joseph", "Delivery driver"), "lakshmi": ("Lakshmi", "Quality and kitchen")}


class DemoSession(Session):
    """Whoever is in the made-up company. Even its owner sets no passwords: somebody could type a real one."""

    def can(self, action: str) -> bool:
        return action != "secrets" and super().can(action)

    def _lock_book(self) -> Locks:
        return Locks(self._all, self._signin, waits=LOCK_WAITS)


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
        from .demo import TENANT
        who = self._who(token)
        if who is not None:
            engine = self._start().engine
            role = next((p["role"] for p in Users(engine).list(TENANT) if p["user_id"] == who), None)  # the owner may have changed or removed them
            return DemoSession(engine, User(TENANT, who, role)) if role else None
        running = self._demo
        found = running and Users(running.engine).login(token)  # a phone that came in with a code
        return DemoSession(running.engine, found.user, found._device) if found else None

    def turn(self, token: str | None) -> Turn | None:
        """Somebody at a shared phone in the made-up company. Not part of login(), because that also opens the personal side."""
        return self._demo and Counter(self._demo.engine).turn(token)

    @property
    def running(self):
        """The made-up company's engine, or None while nobody has opened it."""
        return self._demo and self._demo.engine

    def door(self, body: dict):
        """The made-up company's engine, if this code or this waiting phone belongs to it."""
        running = self._demo
        return running.engine if running and (SignIn(running.engine).knows(body.get("code"), body.get("token"))
                                          or Counter(running.engine).knows(body.get("code"), body.get("token"))) else None

    def _start(self):
        from .demo import TENANT, Demo
        from .practice import PracticeServer
        with self._lock:
            if self._demo is None:
                world = PracticeServer().start()
                demo = Demo(world, say=self.say)
                try:
                    demo.live_five_weeks()
                    demo.play()
                    demo.open_flows()
                    demo.fill_rooms()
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
