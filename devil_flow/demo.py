"""One-command demo of the three first flows on made-up data. Nothing leaves this computer.

    python -m devil_flow.demo            play the story, then leave the open work for you on the approval screen
    python -m devil_flow.demo --auto     the made-up people answer too, then a summary, then it ends

The flows are the real ones in flows/: Instagram approvals (instagram_post), data syncing (data_sync) and sales
lead follow-up (lead_followup). The practice world (practice.py) stands in for Instagram, the shop, the warehouse
and the CRM, and fails on purpose twice so the recovery can be seen. Waiting times between retries are skipped.
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import random
import tempfile
import threading
import time

from . import designs
from .channels import Dispatcher
from .days import DAYS, IST
from .engine import Clock, Engine
from .intake import Doors
from .practice import PracticeServer
from .practice_designer import PracticeStudio
from .security import new_master_key, sign
from .storage import MB
from .store import SQLiteStore
from .stories import MADE_UP, put

FLOWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "flows")
FIRST_FLOWS = ("instagram_post", "data_sync", "lead_followup")
ASK_FLOWS = ("leave_request", "spend_request")  # what the staff can ask for on the start page (/home)
TENANT = "kaveri"
PEOPLE = {"brand_manager": "manager", "marketing_head": "manager", "asha": "member", "ravi": "manager", "ops": "manager", "kavya": "owner",
          "farah": "member", "joseph": "member", "lakshmi": "member"}
OPEN_TO = {"ops": FIRST_FLOWS, "marketing_head": ("instagram_post",), "brand_manager": ("instagram_post",), "ravi": ("lead_followup",)}

POSTS = [
    {"post_id": "POST-1", "submitted_by": "asha", "image_url": "https://images.example.com/chilli.jpg",
     "caption": "New: smoky chilli powder, slow-roasted in small batches. In stores from Monday."},
    {"post_id": "POST-2", "submitted_by": "asha", "image_url": "https://images.example.com/offer.jpg",
     "caption": "Weekend offer: buy two masala packs, get one free."},
    {"post_id": "POST-3", "submitted_by": "brand_manager", "image_url": "https://images.example.com/turmeric.jpg",
     "caption": "Behind the scenes: how we test every batch of turmeric."},
    {"post_id": "POST-4", "submitted_by": "asha", "image_url": "masala-final-v2.jpg",
     "caption": "Our new garam masala is here."},
]
FORMS = {  # one form for each of ASK_FLOWS
    "leave": {"flow": "leave_request", "title": "Leave", "id_prefix": "LEAVE", "fields": [
        {"name": "first_day", "kind": "date", "required": True}, {"name": "last_day", "kind": "date", "required": True, "not_before": "first_day"},
        {"name": "reason", "kind": "long", "max": 500}]},
    "spend": {"flow": "spend_request", "title": "Money to spend", "id_prefix": "SPEND", "fields": [
        {"name": "what", "label": "What do you want to buy?", "required": True, "max": 120}, {"name": "amount", "label": "How many rupees?", "kind": "money", "required": True},
        {"name": "why", "kind": "long", "max": 500}]},
}
WINDOWS = [{"window": f"2026-12-23T{h}", "since": f"2026-12-23T{h}:00", "until": f"2026-12-23T{h + 1}:00"}
           for h in (10, 11, 12)]
LEADS = [
    {"lead_id": "LEAD-1", "name": "Meera", "email": "meera@example.com", "phone": "+910000000101",
     "message": "Bulk order for a cafe"},
    {"lead_id": "LEAD-2", "name": "Meera S", "email": "Meera@Example.com", "message": "Did you get my enquiry?"},
    {"lead_id": "LEAD-3", "name": "Joseph", "phone": "+910000000102", "message": "Do you deliver to Kochi?"},
    {"lead_id": "LEAD-4", "name": "Someone", "message": "Please call me"},
]

TEAMS = {"Leads": ("kavya", "ops", "marketing_head", "ravi"), "Marketing": ("marketing_head", "brand_manager", "asha", "kavya")}
JOBS = {  # for the weeks before today
    "ravi": ("Call back the cafe in Jayanagar", "Send the price list", "Follow up on a sample"),
    "asha": ("Draw the label for the new jar", "Photograph the spice shelf", "Correct a caption"),
    "ops": ("Check the van's papers", "Count the jars", "Order cartons"),
    "brand_manager": ("Plan next week's posts", "Answer comments"),
    "marketing_head": ("Look at last week's numbers", "Talk to the printer"),
    "kavya": ("Walk through the store", "Call one customer"),
    "farah": ("Fill the shelves", "Check the till"),
    "joseph": ("Drive the morning round", "Bring the empty crates back"),
    "lakshmi": ("Taste the new batch", "Clean the grinder"),
}
TALK = [  # room, who, words, the request it points to
    ("Notices", "kavya", "The shop is closed on 26 January. Please move deliveries to the 27th.", None),
    ("Shop floor", "ops", "The van comes at 4 today, not at 3.", None),
    ("Shop floor", "ravi", "Thanks. Then I'll tell the cafe their order arrives by 6.", None),
    ("Marketing", "asha", "Two posts are ready. Can you look before lunch?", "POST-1"),
    ("Marketing", "brand_manager", "Looking now. The weekend offer needs an end date, I think.", "POST-2"),
]
LESSONS = [  # who adds it, what, for which team
    ("ops", {"title": "Packing glass jars", "kind": "practice", "words": "Pack three jars. Then shake the box. If you hear glass, add paper and try again."}, "Everyone"),
    ("ravi", {"title": "The first call to a new customer", "kind": "practice", "words": "Ask what they need, for when, and how many. Say it back to them. Only then talk about the price."}, "Leads"),
    ("marketing_head", {"title": "Photos in daylight", "kind": "video", "link": "https://videos.example.com/daylight"}, "Marketing"),
]
HEADLINES = [  # invented, every one of them
    "Made up: Spice exports from the south grow for the third month", "Made up: A simpler GST form for small shops",
    "Made up: New rail freight link for the port", "Made up: Free AI training for ten thousand shop owners",
    "Made up: Festival season brings more brands to short films", "Made up: Skill training centres open on Sundays",
    "Made up: Wheat and rice prices stay where they were", "Made up: Health check-ups for drivers at highway stops",
]


class SkippingClock(Clock):
    """Real time, plus whatever waiting the demo has skipped."""

    def __init__(self):
        self.skipped = 0.0

    def now(self) -> float:
        return time.time() + self.skipped


class PlainMessages(Dispatcher):
    @staticmethod
    def render_console(m: dict) -> str:
        return f"    message to {m['recipient']}: {m['body'].get('text', '')}"


def prepare(engine: Engine) -> None:
    """Publish the flows and store made-up keys for the made-up company."""
    for name in ("instagram_token", "shop_token", "warehouse_token", "crm_token"):
        engine.secrets.put(TENANT, name, "practice-" + name)
    for name in (*FIRST_FLOWS, *ASK_FLOWS, "quick_job"):  # quick_job: a job for a colleague in one sentence (jobs.py)
        with open(os.path.join(FLOWS, name + ".json"), encoding="utf-8") as fh:
            engine.publish(json.load(fh), by="demo")


def config(world: PracticeServer) -> dict:
    return {"people": {p: {"address": p, "channel": "console"} for p in PEOPLE}, "contacts": {"ops": "ops"},
            "sales": {"owner": "ravi", "channel": "ravi"}, "leave": {"lead": "ravi", "owner": "marketing_head"},
            "spend": {"lead": "ravi", "owner": "marketing_head"}, **world.config()}


class Demo:
    def __init__(self, world: PracticeServer, say=print):
        self.server, self.world, self.say = world, world.world, say
        self.folder = tempfile.TemporaryDirectory(prefix="devil-flow-demo-", ignore_cleanup_errors=True)
        self.clock = SkippingClock()
        self.engine = Engine(SQLiteStore(os.path.join(self.folder.name, "demo.db")), clock=self.clock, worker_id="demo")
        self.engine.practice_designer = True
        self.engine.storage.limit = 100 * MB  # on a server it shares the disk with the real one
        self.messages = PlainMessages(self.engine, printer=say)
        self.cases: dict[str, str] = {}
        prepare(self.engine)
        for door, form in FORMS.items():
            Doors(self.engine).add(TENANT, door, {**form, "kind": "people", "id_field": "request_id", "person_field": "asked_by", "config": config(world)})

    def close(self) -> None:
        self.folder.cleanup()

    # ------------------------------------------------------------------ running

    def start(self, flow: str, name: str, trigger: dict) -> None:
        self.cases[name], _ = self.engine.start_case(flow, trigger, tenant=TENANT, config=config(self.server), actor="demo")
        self.settle()

    def settle(self) -> None:
        """Run until nothing is left but work for people, skipping the waits between retries."""
        while True:
            self.engine.run_until_idle()
            self.messages.deliver()
            nxt = self.engine.store.one("SELECT MIN(available_at) AS t FROM tasks WHERE status = 'ready'")["t"]
            if nxt is None:
                return
            wait = max(0.0, nxt - self.clock.now()) + 0.01
            self.say(f"    (no answer from the other system; trying again after {wait:.0f} s, skipped here)")
            self.clock.skipped += wait

    def fail(self, path: str, times: int) -> None:
        with self.world.lock:
            self.world.faults.append({"path": path, "status": 503, "times": times})

    def play(self) -> None:
        self.say("\n1. INSTAGRAM APPROVALS: nothing is published until the right person approves")
        for p in POSTS:
            self.say(f"  {p['post_id']} from {p['submitted_by']}")
            self.start("instagram_post", p["post_id"], p)
        self.say("\n2. DATA SYNCING: each hour's shop orders go to the warehouse once")
        for i, w in enumerate(WINDOWS):
            self.say(f"  orders of {w['window']}" + (" (the warehouse is down)" if i == 1 else ""))
            if i == 1:
                self.fail("/db/", 2)
            self.start("data_sync", w["window"], w)
        self.say("\n3. SALES LEADS: each enquiry reaches the CRM once and a salesperson is asked to call")
        for i, lead in enumerate(LEADS):
            self.say(f"  {lead['lead_id']} from {lead['name']}" + (" (the CRM is down)" if i == 0 else ""))
            if i == 0:
                self.fail("/crm/", 1)
            self.start("lead_followup", lead["lead_id"], lead)

    # ------------------------------------------------------------------ the made-up people

    def decide(self, name: str, decision: str, note: str | None = None) -> None:
        for a in self.engine.approvals(self.cases[name], "pending"):
            self.say(f"  {a['approver']}: {decision} {name}")
            self.engine.decide(a["approval_id"], a["approver"], decision, sign(a["approval_id"], decision), note=note)
        self.settle()

    def finish(self, name: str, step: str, output: dict, who: str, did: str) -> None:
        self.say(f"  {who}: {did}")
        self.engine.complete_human(self.cases[name], step, output, actor=who)
        self.settle()

    def answer(self) -> None:
        self.say("\n4. THE PEOPLE ANSWER")
        self.decide("POST-1", "approve")
        self.decide("POST-2", "reject", "the offer has no end date")
        self.decide("POST-3", "approve")
        self.finish("POST-4", "fix", {"image_url": "https://images.example.com/masala.jpg"}, "asha", "fixes the image link of POST-4")
        self.decide("POST-4", "approve")
        self.finish("LEAD-1", "call", {"outcome": "called, quote sent"}, "ravi", "calls Meera")
        self.say("  ravi: closes LEAD-2 as the same person as LEAD-1")
        self.engine.resolve(self.cases["LEAD-2"], "dedupe", "skip", "ravi", note="same person as LEAD-1")
        self.settle()
        self.finish("LEAD-3", "call", {"outcome": "called, wants a price list"}, "ravi", "calls Joseph")
        self.finish("LEAD-4", "no_contact", {}, "ravi", "closes LEAD-4, there is no way to reach them")

    # ------------------------------------------------------------------ results

    def summary(self) -> dict:
        cases = self.engine.cases()
        expected = {o["id"] for w in WINDOWS for o in self.world.orders(w["since"], w["until"])}
        loaded = [row["id"] for row in self.world.tables.get("orders", [])]
        result = {"posts_live": sum(len(m) for m in self.world.ig_media.values()),
                  "orders_missing": len(expected ^ set(loaded)) + len(loaded) - len(set(loaded)),
                  "contacts": len(self.world.contacts),
                  "open_cases": sum(c["status"] != "completed" for c in cases),
                  "broken_records": sum(not self.engine.verify_chain(c["case_id"])[0] for c in cases)}
        self.say(f"\nRESULT, checked in the pretend systems\n"
                 f"  Instagram: {result['posts_live']} of {len(POSTS)} posts live\n"
                 f"  Warehouse: {len(loaded)} orders, {result['orders_missing']} missing or doubled\n"
                 f"  CRM:       {result['contacts']} contacts from {len(LEADS)} enquiries\n"
                 f"  Records:   {len(cases)} cases, {result['open_cases']} still open, "
                 f"{result['broken_records']} with a broken history")
        return result

    def keys(self) -> dict[str, str]:
        from .access import Users
        users = Users(self.engine)
        keys = {who: users.add(TENANT, who, role) for who, role in PEOPLE.items()}
        self.open_flows()
        return keys

    def open_flows(self) -> None:
        """Who sees more than their own part: ops sees everything, the leads see their own team's flow."""
        from .access import Users
        users = Users(self.engine)
        here = {p["user_id"] for p in users.list(TENANT)}
        for who in PEOPLE.keys() - here:
            users.add(TENANT, who, PEOPLE[who])
        for who, flows in OPEN_TO.items():
            for flow in flows:
                users.open_flow(TENANT, flow, who, by="demo")

    def live_five_weeks(self) -> None:
        """Before today: small daily jobs, most done on their day, a few a day or two late, so that the charts have something
        to show. The clock is put back for it and then forward again, so call this before anything else."""
        self.engine.publish({"flow": "daily_job", "case_key": "=trigger.id", "steps": {
            "job": {"type": "human.task", "params": {"assignee": "=trigger.who", "title": "=trigger.title", "due_hours": 8}}}}, by="demo")
        now, luck, open_, n = time.time(), random.Random(5), [], 0
        morning = datetime.datetime.fromtimestamp(now, IST).replace(hour=9, minute=0, second=0, microsecond=0)
        with self.engine.store.tx():  # one write to the disk, not one for each job
            for back in range(DAYS - 1, 0, -1):
                day = morning - datetime.timedelta(days=back)
                self.clock.skipped = day.timestamp() - time.time()
                for case_id, who in [(c, w) for c, w, when in open_ if when == back]:
                    self.engine.complete_human(case_id, "job", {}, actor=who)
                open_ = [x for x in open_ if x[2] != back]
                if day.weekday() == 6:
                    continue
                for who, jobs in JOBS.items():
                    for title in luck.sample(jobs, luck.choice((0, 1, 1, 2))):
                        n += 1
                        case_id, _ = self.engine.start_case("daily_job", {"id": f"JOB-{n}", "who": who, "title": title}, tenant=TENANT)
                        self.engine.run_until_idle()
                        late = 0 if back <= 2 or luck.random() < 0.85 else luck.choice((1, 2))
                        if late:
                            open_.append((case_id, who, back - late))
                        else:
                            self.engine.complete_human(case_id, "job", {}, actor=who)
        self.clock.skipped = 0.0

    def fill_rooms(self) -> None:
        """A server with three rooms, a few messages, three things to learn, a design and some news, so that no tab is empty."""
        from .access import Session, User
        as_ = {who: Session(self.engine, User(TENANT, who, role)) for who, role in PEOPLE.items()}
        owner = as_["kavya"].servers
        server = owner.add_server("Kaveri Foods")
        everyone = {"id": server["everyone"], "may_write": True}
        roles = {}
        for name, people in TEAMS.items():
            roles[name] = owner.add_role(server["id"], name)["id"]
            for who in people:
                owner.set_person(roles[name], who, True)
        rooms = {"Notices": owner.add_room(server["id"], "Notices", [{**everyone, "may_write": False}, {"id": roles["Leads"], "may_write": True}])["id"],
                 "Shop floor": owner.add_room(server["id"], "Shop floor", [everyone])["id"],
                 "Marketing": owner.add_room(server["id"], "Marketing", [{"id": roles["Marketing"], "may_write": True}])["id"]}
        for i, (room, who, words, case) in enumerate(TALK):
            as_[who].rooms.send(rooms[room], words, f"made-up-{i}", self.cases.get(case))
        for who, lesson, to in LESSONS:
            as_[who].lessons.give(as_[who].lessons.add(**lesson)["id"], role=roles.get(to, server["everyone"]))
        as_["ops"].designs.ask("screen", "A screen where our shops say which spices run low.")
        designs.tick(self.engine, PracticeStudio())
        now = self.clock.now()
        put(self.engine, MADE_UP, [{"title": title, "link": f"https://news.example.com/{i}", "at": now - 5 * 3600 * (i + 1)} for i, title in enumerate(HEADLINES)])

    def start_worker(self) -> None:
        """Carry on in the background with whatever people answer on the screen."""
        worker = Engine(self.engine.store, self.engine.registry, self.clock, worker_id="demo-worker")
        out = PlainMessages(worker, printer=self.say)
        self._stop = threading.Event()

        def work():
            while not self._stop.wait(0.5):
                try:
                    worker.run_until_idle()
                    worker.tick()
                    out.deliver()
                    designs.tick(worker, PracticeStudio())
                except Exception as e:  # noqa: BLE001 - keep the demo going
                    self.say(f"worker: {e!r}")

        self._worker = threading.Thread(target=work, daemon=True, name="demo-worker")
        self._worker.start()

    def stop_worker(self) -> None:
        self._stop.set()
        self._worker.join(10)

    def serve(self, port: int) -> None:  # pragma: no cover
        from .api import Api

        self.start_worker()
        keys = self.keys()
        self.say(f"\nYour turn. Open http://127.0.0.1:{port}/home (one thing at a time) or /app (the full list) and paste one of these keys:\n")
        for who, key in keys.items():
            self.say(f"  {who:<16}{key}")
        self.say("\nPress Ctrl+C to stop.\n")
        try:
            Api(self.engine, new_master_key()).serve("127.0.0.1", port)
        except KeyboardInterrupt:
            pass


def main(argv=None) -> dict | None:
    p = argparse.ArgumentParser(prog="devil_flow.demo", description="Demo of the three first flows on made-up data")
    p.add_argument("--auto", action="store_true", help="the made-up people answer too, then the demo ends")
    p.add_argument("--port", type=int, default=8080)
    args = p.parse_args(argv)
    os.environ.setdefault("DEVIL_FLOW_MASTER_KEY", new_master_key())  # this database lives only as long as the demo
    has_screen = importlib.util.find_spec("devil_flow.screen") is not None
    print("Made-up company, made-up people, pretend Instagram, shop, warehouse and CRM. Nothing leaves this computer.")
    server = PracticeServer().start()
    demo = Demo(server)
    try:
        demo.play()
        if has_screen and not args.auto:  # pragma: no cover
            demo.serve(args.port)
            return None
        if not args.auto:  # pragma: no cover
            print("\n(The approval screen is not in this version, so the made-up people answer by themselves.)")
        demo.answer()
        return demo.summary()
    finally:
        demo.close()
        server.stop()


if __name__ == "__main__":
    main()
