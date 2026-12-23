"""Try the set-up screens with a made-up company. Nothing leaves this computer, and no AI is called.

    python examples/company_demo.py [port]

Eight people of a made-up lamp company were interviewed by a stand-in for the AI. Prints an access key for each person:

  1. dev (Devil.ai's engineer) makes the problem list, reads it and shows it to the owner;
  2. nandini (the owner) picks "Logging new leads";
  3. dev answers the questions that staff could not, and the design comes back;
  4. farhan (on the company's list of approvers) reads it and lets it go live;
  5. dev adds a form for staff under "Live automations", nandini fills it in, and ravi is asked to call the lead.

The clock runs 60 times too fast, so that waiting ten minutes for a last word takes ten seconds. The stand-in can only
design a flow for "Logging new leads"; any other pick ends up under "Held up".
"""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DEVIL_FLOW_MASTER_KEY", "ZGVtby1vbmx5LWtleS1ub3QtZm9yLXJlYWwtdXNlLTAwMDAwMDAw")

from devil_flow import Engine, SQLiteStore, default_registry  # noqa: E402
from devil_flow.access import Users  # noqa: E402
from devil_flow.api import Api  # noqa: E402
from devil_flow.architect.brain import BrainError  # noqa: E402
from devil_flow.architect.evals import load_job  # noqa: E402
from devil_flow.discovery import handover, sample  # noqa: E402
from devil_flow.discovery.booking import Booking  # noqa: E402
from devil_flow.discovery.handover import Handover  # noqa: E402
from devil_flow.discovery.service import Discovery  # noqa: E402
from devil_flow.discovery.standin import ScriptedStaff, StandIn  # noqa: E402
from devil_flow.practice import PracticeServer  # noqa: E402

TENANT, SPEED = "kaveri", 60
JOBS = os.path.join(ROOT, "examples", "architect")


class FastClock:
    def __init__(self):
        self.start = time.time()

    def now(self) -> float:
        return self.start + (time.time() - self.start) * SPEED


class DemoBrain:
    """Asks one question, then hands in a draft that was written by hand, quoting whatever was typed as the answer."""

    def __init__(self, booking: Booking):
        self.booking = booking
        self.draft = load_job(Path(JOBS) / "jobs" / "sales_lead.json")["replies"][-1]

    def complete(self, system, message, schema):
        if "Logging new leads" not in message:
            raise BrainError('This stand-in can only design "Logging new leads".')
        said = [q["answer"] for q in self.booking.wingman.questions() if q["status"] == "answered"]
        reply = json.loads(json.dumps(self.draft))
        if said:
            for a in reply["brief"].values():
                a["quote"] = said[-1]
        else:
            reply.update(outcome="questions", flow=None,
                         questions=[{"about": "success", "question": "How soon should a new lead be in the CRM?"}])
        return reply, {"model": "stand-in", "input_tokens": 0, "output_tokens": 0}


def build(folder: str, world: PracticeServer) -> tuple[Engine, dict[str, str]]:
    """An engine with the interviews done, and an access key for each person."""
    engine = Engine(SQLiteStore(os.path.join(folder, "demo.db")), default_registry(), clock=FastClock())
    for name in ("whatsapp_token", "crm_token"):
        engine.secrets.put(TENANT, name, "practice")
    config = world.config()
    people = [{k: v for k, v in p.items() if k != "script"} for p in sample.PEOPLE]
    d = Discovery(engine.store, TENANT, StandIn(), engine.clock)
    d.set_company(sample.COMPANY, people, sample.HOURLY_COST)
    desk = Booking(engine, TENANT)
    desk.set_up(link_base="https://devil.example", phone_number_id=config["whatsapp"]["phone_number_id"],
                api_base=config["whatsapp"]["api_base"])
    for i, p in enumerate(sample.PEOPLE, 1):
        desk.allow(p["id"], f"91900000{i:04d}", "made up for the demo")
        if p is sample.PEOPLE[-1]:
            desk.invite(p["id"])  # the last one has not answered yet
            continue
        staff = ScriptedStaff(p)
        session, question = d.open_interview(p["id"])
        while d.is_open(session):
            question = d.answer(session, staff.answer(question))
        b = desk._of(p["id"])
        b["state"]["no_questions"] = True  # nobody answers WhatsApp here, so every question comes to our team
        desk._save(b)
        desk.finished(b["booking_id"])
    with open(os.path.join(JOBS, "company.json"), encoding="utf-8") as fh:
        profile = json.load(fh)
    profile["config"]["crm"] = config["crm"]
    Handover(engine, TENANT).set_up(profile)
    users = Users(engine)
    return engine, {"dev": users.add(TENANT, "dev", "engineer"), "nandini": users.add(TENANT, "nandini", "owner"),
                    "farhan": users.add(TENANT, "farhan", "manager"),
                    "ravi": users.add(TENANT, "ravi", "manager")}


def work(engine: Engine) -> None:
    brain = DemoBrain(Booking(engine, TENANT))
    while True:
        handover.tick(engine, StandIn(), brain)
        engine.run_until_idle()
        time.sleep(1)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    world = PracticeServer().start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        engine, keys = build(folder, world)
        worker = Engine(engine.store, engine.registry, clock=engine.clock, worker_id="demo-worker")
        threading.Thread(target=work, args=(worker,), daemon=True).start()
        print(f"\nOpen http://127.0.0.1:{port}/app in a window for each key (made-up company, no AI):\n")
        for who, key in keys.items():
            print(f"  {who:<10}{key}")
        print("\nPress Ctrl+C to stop.\n", flush=True)
        try:
            Api(engine, "demo-" + keys["dev"]).serve("127.0.0.1", port)
        except KeyboardInterrupt:
            pass
        finally:
            world.stop()
