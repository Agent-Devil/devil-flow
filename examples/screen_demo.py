"""Try the screen with made-up Instagram posts and sales leads. Nothing leaves this computer.

    python examples/screen_demo.py [port]

Runs flows/instagram_post.json and flows/lead_followup.json against the practice world (devil_flow/practice.py), which
stands in for Instagram and the CRM. Prints an access key for each made-up person, and a command that sends in a lead
the way a website would.
"""
import json
import os
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DEVIL_FLOW_MASTER_KEY", "ZGVtby1vbmx5LWtleS1ub3QtZm9yLXJlYWwtdXNlLTAwMDAwMDAw")

from devil_flow import Engine, SQLiteStore, default_registry  # noqa: E402
from devil_flow.access import Users  # noqa: E402
from devil_flow.api import Api  # noqa: E402
from devil_flow.intake import Doors  # noqa: E402
from devil_flow.practice import PracticeServer  # noqa: E402

TENANT = "kaveri"
PEOPLE = {"brand_manager": "manager", "marketing_head": "manager", "asha": "member", "ravi": "manager"}
POSTS = [  # (id, caption, image); the last one breaks the rules on purpose
    ("POST-1", "New: smoky chilli powder, slow-roasted in small batches. In stores from Monday.", "https://images.example.com/chilli.jpg"),
    ("POST-2", "Sankranti sweets need good jaggery. Tell us your family's recipe in the comments.", "https://images.example.com/jaggery.jpg"),
    ("POST-3", "Behind the scenes: how we test every batch of turmeric for colour and purity.", "https://images.example.com/turmeric.jpg"),
    ("POST-4", "Weekend offer: buy two masala packs, get one free. Ends Sunday night.", "https://images.example.com/offer.jpg"),
    ("POST-5", "Our new garam masala is here.", "masala-final-v2.jpg"),
]


POST_DOOR = {"kind": "people", "flow": "instagram_post", "title": "New Instagram post", "id_field": "post_id", "id_prefix": "POST",
             "person_field": "submitted_by", "fields": [
                 {"name": "caption", "kind": "long", "required": True, "max": 2200},
                 {"name": "image_url", "label": "Link to the image", "kind": "url", "required": True}]}
LEAD_DOOR = {"kind": "web", "flow": "lead_followup", "title": "Website enquiry", "id_field": "lead_id", "id_prefix": "WEB", "fields": [
    {"name": "name", "required": True}, {"name": "email", "kind": "email"}, {"name": "phone", "kind": "phone"}, {"name": "message", "kind": "long"}]}


def build(folder: str, world: PracticeServer) -> tuple[Engine, dict[str, str], str]:
    """An engine with the posts run up to the approvals, an access key for each person, and the website's key."""
    engine = Engine(SQLiteStore(os.path.join(folder, "demo.db")), default_registry())
    engine.secrets.put(TENANT, "instagram_token", "ig-practice-token")
    engine.secrets.put(TENANT, "crm_token", "crm-practice-token")
    for name in ("instagram_post", "lead_followup"):
        with open(os.path.join(ROOT, "flows", name + ".json"), encoding="utf-8") as fh:
            engine.publish(json.load(fh), by="demo")
    config = {"people": {p: {"address": p, "channel": "console"} for p in PEOPLE}, "sales": {"owner": "ravi", "channel": "ravi"},
              **world.config()}
    Doors(engine).add(TENANT, "post", {**POST_DOOR, "config": config})
    website_key = Doors(engine).add(TENANT, "website", {**LEAD_DOOR, "config": config})
    for post_id, caption, image in POSTS:
        engine.start_case("instagram_post", {"post_id": post_id, "caption": caption, "image_url": image, "submitted_by": "asha"},
                          tenant=TENANT, config=config)
    engine.run_until_idle()
    users = Users(engine)
    keys = {who: users.add(TENANT, who, role) for who, role in PEOPLE.items()}
    for flow in ("instagram_post", "lead_followup"):
        users.open_flow(TENANT, flow, "brand_manager", "demo")
    return engine, keys, website_key


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    world = PracticeServer().start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        engine, keys, website_key = build(folder, world)
        worker = Engine(engine.store, engine.registry, worker_id="demo-worker")
        threading.Thread(target=worker.work_forever, daemon=True).start()
        print(f"\nOpen http://127.0.0.1:{port}/app and paste one of these keys (made-up posts, pretend Instagram):\n")
        for who, key in keys.items():
            print(f"  {who:<16}{key}")
        print("\nTo send in a lead as the website would (ravi is asked to call):\n\n"
              f"  curl http://127.0.0.1:{port}/intake -H 'Authorization: Bearer {website_key}' \\\n"
              """       --data-urlencode 'name=Meera' --data-urlencode 'phone=+91 00000 00101' --data-urlencode 'email=meera@example.com' --data-urlencode 'message=Bulk order for a cafe'""")
        print("\nPress Ctrl+C to stop.\n", flush=True)
        try:
            Api(engine, "demo-" + keys["brand_manager"]).serve("127.0.0.1", port)
        except KeyboardInterrupt:
            pass
        finally:
            world.stop()
