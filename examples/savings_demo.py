"""A made-up month at a made-up company, to show the savings report and learning from corrections.

    python examples/savings_demo.py [output folder]

Five departments' flows run on the real engine with a pretend clock. Nothing leaves this computer: a stand-in
answers for Instagram, the CRM, the shop, the helpdesk and AWS. Everything it prints is sample data.
"""
import copy
import datetime as dt
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("DEVIL_FLOW_MASTER_KEY", "ZGVtby1vbmx5LWtleS1ub3QtZm9yLXJlYWwtdXNlLTAwMDAwMDAw")

from devil_flow import Engine, FakeClock, SQLiteStore, default_registry  # noqa: E402
from devil_flow.learning import Learning, ReleaseBlocked, release  # noqa: E402
from devil_flow.savings import IST, Savings, to_html, to_markdown  # noqa: E402
from devil_flow.security import sign  # noqa: E402
from devil_flow.steps.core import HttpGetStep, HttpPostStep  # noqa: E402

TENANT, MONTH = "kaveri_home", "2026-11"
CONFIG = {
    "people": {p: {"address": p, "channel": "console"} for p in
               ("writer", "brand_manager", "marketing_head", "salesperson", "sales_group", "ops", "support_lead",
                "it_lead", "system_owner", "team_head")},
    "instagram": {"publish_url": "https://stand-in.invalid/instagram"},
    "crm": {"contacts_url": "https://stand-in.invalid/crm"},
    "sales": {"owner": "salesperson", "channel": "sales_group"},
    "shop": {"orders_url": "https://stand-in.invalid/orders"},
    "warehouse": {"ingest_url": "https://stand-in.invalid/warehouse"},
    "support": {"lead": "support_lead"},
    "helpdesk": {"assign_url": "https://stand-in.invalid/helpdesk"},
    "access": {"it_lead": "it_lead", "grant_url": "https://stand-in.invalid/aws",
               "groups": {"designer": "assets-read", "developer": "app-deploy"}},
}
TICKETS = [("Refund not received", 5), ("Order is late", 7), ("Parcel not delivered", 4), ("Shade broken", 4),
           ("Which bulb fits?", 3), ("Switch hums at night", 2), ("Colour differs from the photo", 2),
           ("Charged, but the lamp came broken", 2)]
RIGHT = {"which bulb fits?": "product help", "switch hums at night": "repairs",
         "colour differs from the photo": "returns", "charged, but the lamp came broken": "repairs"}


def load(name):
    with open(os.path.join(os.path.dirname(HERE), "flows", name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


def stand_in_registry(rnd):
    class Get(HttpGetStep):
        def _call(self, ctx, p, idem_key=None):
            return {"status": 200, "json": {"orders": [{"id": i, "total": 900} for i in range(rnd.randint(4, 20))]}, "text": None}

    class Post(HttpPostStep):
        def _call(self, ctx, p, idem_key=None):
            return {"status": 201, "json": {"id": "ok"}, "text": None}

    reg = default_registry()
    reg.add(Get())
    reg.add(Post())
    return reg


def triggers(rnd, start):
    """(time, flow, trigger) for the month, in time order."""
    out = []

    def at(day, hour, minute=0):
        return start + ((day - 1) * 24 + hour) * 3600 + minute * 60

    for i in range(240):
        subject = rnd.choices([t for t, _ in TICKETS], [w for _, w in TICKETS])[0]
        out.append((at(rnd.randint(1, 30), rnd.randint(9, 18), rnd.randint(0, 59)), "ticket_routing",
                    {"ticket_id": f"T-{i}", "product": rnd.choice(["table lamp", "floor lamp"]), "subject": subject}))
    for i in range(24):
        out.append((at(i + 2, 10), "instagram_post",
                    {"post_id": f"P-{i}", "caption": "" if i % 8 == 3 else f"Lamp of the day {i}", "submitted_by": "writer",
                     "image_url": f"https://stand-in.invalid/{i}.jpg"}))
    for i in range(80):
        n = i if i % 16 else max(0, i - 3)  # now and then the same person asks again
        out.append((at(rnd.randint(1, 30), rnd.randint(9, 20), i % 60), "lead_followup",
                    {"lead_id": f"L-{i}", "name": f"Visitor {n}", "email": f"visitor{n}@example.invalid", "message": "Price for ten lamps?"}))
    for day in range(1, 31):
        for hour in (8, 20):
            out.append((at(day, hour), "data_sync", {"window": f"{day}-{hour}", "since": f"{day}-{hour - 8}", "until": f"{day}-{hour}"}))
    for i in range(14):
        role = ["developer", "designer", "data analyst"][i % 3]
        out.append((at(2 * i + 1, 11), "access_request",
                    {"request_id": f"A-{i}", "person": f"New joiner {i}", "role": role, "system": "orders database", "requested_by": "team_head"}))
    return sorted(out, key=lambda x: (x[0], x[1], json.dumps(x[2])))


def run_month():
    rnd = random.Random(11)
    start = dt.datetime(2026, 11, 1, tzinfo=IST).timestamp()
    clock = FakeClock(start)
    eng = Engine(SQLiteStore(":memory:"), stand_in_registry(rnd), clock, worker_id="demo", seed=1)
    learning, savings = Learning(eng), Savings(eng)
    with open(os.path.join(HERE, "savings_baselines.json"), encoding="utf-8") as fh:
        for flow_id, doc in json.load(fh).items():
            savings.set_baseline(TENANT, flow_id, doc, by="demo", effective_from=start)
    for name in ("ticket_routing", "instagram_post", "lead_followup", "data_sync", "access_request"):
        eng.publish(load(name))

    for when, flow, trig in triggers(rnd, start):
        clock.t = max(clock.t, when)
        case, _ = eng.start_case(flow, trig, tenant=TENANT, config=CONFIG)
        eng.run_until_idle()
        for _ in range(4):  # people answer after a while
            stuck = [t for t in eng.tasks(case) if t["status"] in ("waiting", "needs_human")]
            if not stuck:
                break
            clock.advance(rnd.randint(2, 40) * 60)
            answer(eng, case, stuck[0], trig, rnd)
            eng.run_until_idle()
        team = (eng.state(case).outputs.get("route") or {}).get("team")
        want = RIGHT.get(trig.get("subject", "").lower())
        if want and team != want:  # the rules were sure, and wrong: a person says so once
            learning.correct(TENANT, case, "ticket_team", {"team": want}, "support_lead", "A broken lamp needs a repair, whoever was charged")
    clock.t = dt.datetime(2026, 12, 1, 9, tzinfo=IST).timestamp()
    return eng


def answer(eng, case, task, trig, rnd):
    step = task["step_id"]
    if step == "gate":
        for a in eng.approvals(case, "pending"):
            say = "reject" if rnd.random() < 0.08 else "approve"
            eng.decide(a["approval_id"], a["approver"], say, sign(a["approval_id"], say), note="Not this time" if say == "reject" else None)
    elif step == "dedupe":
        eng.resolve(case, step, "skip", "salesperson", note="Already talking to this person")
    else:
        done = {"fix": lambda: {"caption": "A better caption", "image_url": trig["image_url"]},
                "call": lambda: {"outcome": "called"},
                "person": lambda: ({"team": RIGHT[trig["subject"].lower()], "why": "This is how we handle it"} if "subject" in trig
                                   else {"group": "orders-read", "why": "Analysts only read"})}[step]()
        eng.complete_human(case, step, done, actor={"fix": "writer", "call": "salesperson"}.get(step, "support_lead" if "subject" in trig else "it_lead"))


def main():
    eng = run_month()
    rep = Savings(eng).report(TENANT, MONTH)
    out = sys.argv[1] if len(sys.argv) > 1 else "savings_demo"
    os.makedirs(out, exist_ok=True)
    for name, text in (("report.html", to_html(rep)), ("report.md", to_markdown(rep)),
                       ("report.json", json.dumps(rep, indent=2, ensure_ascii=False))):
        with open(os.path.join(out, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    print(to_markdown(rep))
    print("## Release check\n")
    good = load("ticket_routing")
    good["description"] += " Now with a clearer question for the person."
    print("A harmless change:", "published version %d" % release(eng, good)[1])
    bad = copy.deepcopy(good)
    bad["steps"]["recall"]["params"]["about"] = {"ticket": "=trigger.ticket_id"}  # saved fixes would never match again
    try:
        release(eng, bad)
        print("A change that forgets past fixes: published. This is a bug.")
    except ReleaseBlocked as e:
        print(f"A change that forgets past fixes: stopped, {len(e.problems)} past corrections fail. First: {e.problems[0]}")
    print(f"\nwrote {out}/report.html, report.md and report.json")


if __name__ == "__main__":
    main()
