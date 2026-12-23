"""Try the approval screen with made-up Instagram posts. Nothing leaves this computer.

    python examples/screen_demo.py [port]

Runs flows/instagram_post.json against the practice world (devil_flow/practice.py), which stands in for Instagram.
Prints an access key for each made-up person.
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
from devil_flow.practice import PracticeServer  # noqa: E402

TENANT = "kaveri"
PEOPLE = {"brand_manager": "manager", "marketing_head": "manager", "asha": "member"}
POSTS = [  # (id, caption, image); the last one breaks the rules on purpose
    ("POST-1", "New: smoky chilli powder, slow-roasted in small batches. In stores from Monday.", "https://images.example.com/chilli.jpg"),
    ("POST-2", "Sankranti sweets need good jaggery. Tell us your family's recipe in the comments.", "https://images.example.com/jaggery.jpg"),
    ("POST-3", "Behind the scenes: how we test every batch of turmeric for colour and purity.", "https://images.example.com/turmeric.jpg"),
    ("POST-4", "Weekend offer: buy two masala packs, get one free. Ends Sunday night.", "https://images.example.com/offer.jpg"),
    ("POST-5", "Our new garam masala is here.", "masala-final-v2.jpg"),
]


def build(folder: str, world: PracticeServer) -> tuple[Engine, dict[str, str]]:
    """An engine with the posts run up to the approvals, and an access key for each person."""
    engine = Engine(SQLiteStore(os.path.join(folder, "demo.db")), default_registry())
    engine.secrets.put(TENANT, "instagram_token", "ig-practice-token")
    with open(os.path.join(ROOT, "flows", "instagram_post.json"), encoding="utf-8") as fh:
        engine.publish(json.load(fh), by="demo")
    config = {"people": {p: {"address": p, "channel": "console"} for p in PEOPLE}, **world.config()}
    for post_id, caption, image in POSTS:
        engine.start_case("instagram_post", {"post_id": post_id, "caption": caption, "image_url": image, "submitted_by": "asha"},
                          tenant=TENANT, config=config)
    engine.run_until_idle()
    users = Users(engine)
    return engine, {who: users.add(TENANT, who, role) for who, role in PEOPLE.items()}


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    world = PracticeServer().start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        engine, keys = build(folder, world)
        worker = Engine(engine.store, engine.registry, worker_id="demo-worker")
        threading.Thread(target=worker.work_forever, daemon=True).start()
        print(f"\nOpen http://127.0.0.1:{port}/app and paste one of these keys (made-up posts, pretend Instagram):\n")
        for who, key in keys.items():
            print(f"  {who:<16}{key}")
        print("\nPress Ctrl+C to stop.\n", flush=True)
        try:
            Api(engine, "demo-" + keys["brand_manager"]).serve("127.0.0.1", port)
        except KeyboardInterrupt:
            pass
        finally:
            world.stop()
