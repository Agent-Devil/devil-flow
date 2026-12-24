"""One key that opens a made-up company on a live server, so the screen can be tried before there is a real client.

With DEVIL_FLOW_DEMO_KEY set, that key signs in on /app as a made-up person. Add a dash and a name to be someone else:

    <key>                  brand_manager: two posts to approve
    <key>-marketing_head   the post that brand_manager wrote, which somebody else has to approve
    <key>-ravi             sales leads to call
    <key>-asha             a post to correct
    <key>-ops              nothing of their own; sees what waits for others

The company is demo.py's, in a database file of its own that is deleted when the server stops. The key never reaches
the server's real database: login() returns a session on the demo's engine or nothing. None of the made-up people may
add people, set passwords or publish flows. Without the variable there is no demo and nothing changes.
"""
from __future__ import annotations

import os
import threading

from .access import Session, User
from .security import same

VARIABLE = "DEVIL_FLOW_DEMO_KEY"
MIN_KEY = 24
FIRST = "brand_manager"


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
        from .demo import PEOPLE, TENANT
        who = self._who(token)
        if who is None:
            return None
        # like a shared phone: many people use this key, and a sign-in code made here would open nothing
        return Session(self._start().engine, User(TENANT, who, PEOPLE[who]), {"device_id": None, "shared": 1})

    def _start(self):
        from .demo import Demo
        from .practice import PracticeServer
        with self._lock:
            if self._demo is None:
                world = PracticeServer().start()
                demo = Demo(world, say=self.say)
                try:
                    demo.play()
                    demo.open_flows()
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
