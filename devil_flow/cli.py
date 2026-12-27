"""Command line: python -m devil_flow <command> ...

Database: --db URL or $DEVIL_FLOW_DB (default sqlite:///devil_flow.db). Postgres: postgresql://user:pass@host/db
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys
import threading
import time

from . import audit, backup, delivery, insights, ready, schedule
from .channels import Dispatcher
from .discovery import booking, handover
from .engine import Engine
from .errors import AccessDenied, ApprovalError, FlowInvalid, StepError
from .flow import advice, parse_flow
from .security import new_master_key, sign
from .storage import MB
from .store import open_store


def _engine(args) -> Engine:
    return Engine(open_store(args.db), worker_id=getattr(args, "worker", None))


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _print(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def cmd_keygen(args):
    print(new_master_key())


def cmd_init(args):
    _engine(args)
    print(f"database ready: {args.db}")


def cmd_types(args):
    for t in _engine(args).registry.describe():
        req = [k for k, v in t["params"].items() if v.get("required")]
        print(f"{t['type']:<18} {t['side_effect']:<6} {t['description']}  [required: {', '.join(req) or '-'}]")


def cmd_validate(args):
    from .flow import validate
    from .steps import default_registry
    try:
        f = validate(_load(args.flow), default_registry())
        print(f"ok: {f.flow_id} with {len(f.steps)} steps and {len(f.edges)} edges")
    except FlowInvalid as e:
        print(e)
        sys.exit(1)


def cmd_publish(args):
    eng, doc = _engine(args), _load(args.flow)
    try:
        fid, ver = insights.release(eng, doc, by=args.by)
    except FlowInvalid as e:
        print(e)
        sys.exit(1)
    print(f"published {fid} version {ver}")
    for a in advice(parse_flow(doc), eng.registry):
        print(f"worth a look: {a}")


def _triggers_from(args):
    trigs = []
    if args.trigger:
        trigs.append(json.loads(args.trigger))
    for pattern in args.files or []:
        for path in sorted(glob.glob(pattern)):
            trigs.append(file_trigger(path))
    return trigs


def file_trigger(path):
    import hashlib
    with open(path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    return {"path": os.path.abspath(path), "file_name": os.path.basename(path), "file_sha256": digest,
            "received_at": dt.datetime.now(dt.timezone.utc).isoformat()}


def cmd_start(args):
    eng = _engine(args)
    config = _load(args.config) if args.config else None
    for trig in _triggers_from(args):
        cid, created = eng.start_case(args.flow, trig, tenant=args.tenant, config=config, actor=args.by)
        print(f"{cid} {'started' if created else 'already exists'}  {trig.get('file_name', '')}")


def cmd_dryrun(args):
    eng = _engine(args)
    config = _load(args.config) if args.config else None
    try:
        results = eng.dry_run(_load(args.flow), _triggers_from(args), config=config)
    except FlowInvalid as e:
        print(e)
        sys.exit(1)
    for r in results:
        print(f"{r['trigger'].get('file_name') or r['trigger']}: {r['status']}  steps={r['steps']}")
        for p in r["problems"]:
            print(f"    problem: {p.get('error')}")


def cmd_work(args):
    eng = _engine(args)
    disp = Dispatcher(eng)
    if args.forever:  # pragma: no cover
        _start_handover(args.db)
        worker = Worker(args.db, args.poll, name=getattr(args, "worker", None))
        _on_stop(worker.stop)
        worker.loop()
        return
    n = eng.run_until_idle()
    timed = eng.tick()
    booking.tick(eng)
    claude = handover.claude()
    if claude:
        handover.tick(eng, *claude)
    sent = disp.deliver()
    print(f"ran {n} step(s); {len(timed)} approval timeout(s); messages {sent}")


def cmd_cases(args):
    for c in _engine(args).cases(args.status, args.flow, args.limit):
        print(f"{c['case_id']}  {c['status']:<12} {c['flow_id']} v{c['version']}  {c['case_key'][:40]}")


def cmd_show(args):
    eng = _engine(args)
    c = eng.case(args.case)
    print(f"{c['case_id']}  {c['status']}  flow {c['flow_id']} v{c['version']}  tenant {c['tenant']}")
    for t in eng.tasks(args.case):
        print(f"  {t['step_id']:<16} {t['status']:<12} attempt {t['attempt']}")
    if args.outputs:
        _print(eng.state(args.case).outputs)


def cmd_journal(args):
    for e in _engine(args).journal(args.case):
        print(f"{e['n']:>4} {e['kind']:<22} {e['step_id'] or '':<16} {e['actor'] or '':<10} {json.dumps(e['data'], ensure_ascii=False)[:120]}")


def cmd_verify(args):
    ok, problems = _engine(args).verify_chain(args.case)
    print("hash chain intact" if ok else "BROKEN:\n" + "\n".join(problems))
    sys.exit(0 if ok else 2)


def cmd_audit(args):
    text = audit.report(_engine(args), args.case)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"wrote {args.out}")
    else:
        print(text)


def cmd_approvals(args):
    for a in _engine(args).approvals(status=args.status):
        print(f"{a['approval_id']}  {a['status']:<9} {a['approver']:<12} case {a['case_id']}  {a['request'].get('message', '')[:60]}")


def cmd_decide(args):
    eng = _engine(args)
    row = eng.store.one("SELECT approver FROM approvals WHERE approval_id = ?", (args.approval,))
    if row is None:
        sys.exit("no such approval")
    try:
        _print(eng.decide(args.approval, args.approver or row["approver"], args.decision, args.sig or sign(args.approval, args.decision), args.note,
                          via="the command line on our server"))
    except ApprovalError as e:
        sys.exit(f"refused: {e}")


def cmd_resolve(args):
    out = json.loads(args.output) if args.output else None
    _engine(args).resolve(args.case, args.step, args.action, args.actor, out, args.note)
    print("ok")


def cmd_stopped(args):
    from . import together
    eng = _engine(args).for_tenant(args.tenant)
    if args.retry:
        r = together.retry(eng, args.retry, args.actor, args.note)
        print(f"sent off again: {r['sent']}" + (f". Left: {r['left']}, run it once more" if r["left"] else ""))
        return
    for g in together.groups(eng):
        print(f"{g['group']}  {g['count']:>5}  {g['flow']}/{g['step']}: {g['error'][:120]}")


def cmd_why(args):
    from .access import Users
    from .troubleshooter import Troubleshooter, in_words
    token = os.environ.get("DEVIL_FLOW_TOKEN")
    if not token:
        import getpass
        token = getpass.getpass("your access key: ")
    session = Users(_engine(args)).login(token)
    if session is None:
        sys.exit("this access key is not valid")
    try:
        t = Troubleshooter(session, args.case)
        known = t.known()
        print(in_words(known, t.ask() if args.ask else None))
    except KeyError:
        sys.exit("no such case")
    except (AccessDenied, StepError, ValueError) as e:
        sys.exit(f"not possible: {e}")


def cmd_cancel(args):
    _engine(args).cancel(args.case, args.actor, args.reason)
    print("cancelled")


def cmd_secret(args):
    eng = _engine(args)
    if args.name is None:
        print("\n".join(eng.secrets.names(args.tenant)))
    elif args.delete:
        print("deleted" if eng.secrets.delete(args.tenant, args.name) else "no such secret")
    else:
        value = args.value
        if value is None:
            import getpass
            value = getpass.getpass(f"value for {args.name}: ") if sys.stdin.isatty() else sys.stdin.read().rstrip("\r\n")  # a recipe (renewed.py) can have several lines
        eng.secrets.put(args.tenant, args.name, value)
        print(f"stored {args.name} for {args.tenant}")


def cmd_user(args):
    from .access import Users
    users = Users(_engine(args))
    if args.action == "add":
        token = users.add(args.tenant, args.user, args.role, args.days)
        print(f"{args.user} is {args.role} at {args.tenant}. Token (shown once, valid {args.days:g} days):\n{token}")
    elif args.action == "code":
        from .qr import in_terminal
        from .signin import SignIn
        code = SignIn(users.engine).code(args.tenant, args.user, "devil.ai")["code"]
        if args.page:
            print(in_terminal(f"{args.page}#{code}"))
        print(f"Sign-in code for {args.user}, one device, ten minutes: {code}")
    elif args.action in ("open", "close"):
        if not args.flow:
            raise SystemExit("say which flow: --flow")
        if args.action == "open":
            users.open_flow(args.tenant, args.flow, args.user, by="devil.ai")
            print(f"{args.user} sees every case of {args.flow}")
        else:
            print("closed" if users.close_flow(args.tenant, args.flow, args.user) else "it was not open")
    elif args.action == "remove":
        print("removed" if users.remove(args.tenant, args.user) else "no such person")
    else:
        for u in users.list(args.tenant):
            print(f"{u['user_id']:<20} {u['role']}")


def cmd_door(args):
    from .intake import Doors
    doors = Doors(_engine(args))
    if args.action == "list":
        for d in doors.list(args.tenant):
            print(f"{d['door']:<20} {d['doc']['kind']:<8} {d['doc']['flow']:<24} {d['doc']['title']}")
        return
    if not args.door:
        raise SystemExit("name the door")
    if args.action == "add":
        if not args.file:
            raise SystemExit("give the door's settings with --file door.json")
        with open(args.file, encoding="utf-8") as fh:
            key = doors.add(args.tenant, args.door, json.load(fh))
        print(f"door {args.door} is open for {args.tenant}")
        for a in doors.advice(args.tenant, args.door):
            print(f"worth a look: {a}")
    elif args.action == "new-key":
        key = doors.new_key(args.tenant, args.door)
    else:
        key = None
        print("removed" if doors.remove(args.tenant, args.door) else "no such door")
    if key:
        print(f"Key for the website's server (shown once, never put it in a web page):\n{key}")


def cmd_client(args):
    h = handover.Handover(_engine(args), args.tenant)
    try:
        if args.action == "on":
            h.discovery._need("company")
            h.set_up()
            print(f"on for {args.tenant}: with a Claude key on the server, finished interviews are now written up, which costs money")
        elif args.action == "draft-profile":
            profile, to_do = h.draft_profile()
            with open(args.file, "x", encoding="utf-8") as fh:  # never over a file someone has filled in
                json.dump(profile, fh, indent=2, ensure_ascii=False)
            print(f"wrote {args.file}. Still to fill in:" if to_do else f"wrote {args.file}")
            print("\n".join(f"- {t}" for t in to_do))
        else:
            h.set_up(_load(args.file))
            print(f"the Architect now works from this profile for {args.tenant}")
    except FileExistsError:
        sys.exit(f"{args.file} is already there; choose another name")
    except (LookupError, ValueError) as e:
        sys.exit(str(e.args[0] if e.args else e))


def cmd_storage(args):
    r = _engine(args).storage.report()
    print(f"database {r['total'] / MB:.1f} MB" + (f" of {r['limit'] / MB:.0f}" if r["limit"] else ", no limit set"))
    print(f"photos and files {r['files'] / MB:.1f} MB" + (f" of {r['files_limit'] / MB:.0f}" if r["limit"] else ""))


def cmd_rotate(args):
    print(f"encrypted {_engine(args).secrets.rotate()} secret(s) again with the current master key")


def _start_handover(db: str):  # pragma: no cover
    """In its own thread: one call to Claude can take minutes, and other work must not wait for it."""
    claude = handover.claude()
    if not claude:
        return

    def loop():
        eng = Engine(open_store(db), worker_id="handover")
        while True:
            try:
                handover.tick(eng, *claude)
            except Exception as e:
                print(f"handover loop error: {type(e).__name__}", flush=True)
            time.sleep(15)
    threading.Thread(target=loop, daemon=True, name="handover").start()


LAST_MINUTE = 25  # seconds for what is running when we are told to stop. Render ends the process after 30


def _on_stop(leave):  # pragma: no cover - tests/test_soft_stop.py runs it in a process of its own
    """Call leave() once when the host says stop (SIGTERM, at every deploy) or somebody presses Ctrl-C. A second time ends
    the process at once. Without this Python is cut off in the middle of a step; as the first process of a container it
    does not even notice, goes on taking steps and is then killed.
    A thread listens for it, because Python runs its own handlers in the main thread only, and that one may be waiting for
    another system: the signal would then be heard when the answer is there."""
    import signal
    heard, told = os.pipe()
    os.set_blocking(told, False)

    def listen():
        os.read(heard, 1)
        print("stopping: finishing what is running", flush=True)
        leave()
        os.read(heard, 1)
        os._exit(1)
    threading.Thread(target=listen, name="stop", daemon=True).start()
    signal.set_wakeup_fd(told, warn_on_full_buffer=False)  # one byte for each signal, at once and from any thread
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: None)


class Worker:
    """The worker that runs inside the web service. /health asks it whether it still goes round: a step that never
    returns would otherwise stop all work while the page looks fine. The host then starts the service again."""

    def __init__(self, db: str, poll: float, name: str | None = "web-worker"):
        self.db, self.poll, self.name = db, poll, name
        self.engine = None
        self.leaving, self.gone = threading.Event(), threading.Event()
        self.began = time.monotonic()

    def alive(self) -> bool:
        limit = 600 + (self.engine.step_limit + self.engine.lease_s if self.engine else 0)
        return time.monotonic() - (self.engine.seen_at if self.engine else self.began) < limit

    def stop(self) -> None:
        """Take no new step. `gone` is set when the last one is finished."""
        self.leaving.set()

    def loop(self):
        try:
            while not self.leaving.is_set():
                self._round()
        finally:
            self.gone.set()

    def _round(self):
        n = 0
        try:
            if self.engine is None:  # the database may not be up yet
                self.engine = Engine(open_store(self.db), worker_id=self.name)
                self.engine.leaving = self.leaving
            n = self.engine.run_until_idle(500)
            if self.leaving.is_set():
                return
            self.engine.tick()
            booking.tick(self.engine)
            Dispatcher(self.engine).deliver()
        except Exception as e:  # keep the web service up; the step's own error handling has already run
            print(f"worker loop error: {e!r}", flush=True)
        if not n:
            self.leaving.wait(self.poll)


def cmd_serve(args):  # pragma: no cover
    from .api import Api
    eng = _engine(args)
    if eng.store.kind == "sqlite" and eng.store.one("SELECT COUNT(DISTINCT tenant) AS n FROM cases")["n"] > 1:
        print("note: several clients share this SQLite file. SQLite cannot enforce their separation; "
              "use Postgres for real client data (see SECURITY.md)", flush=True)
    worker = None
    if args.with_worker:
        worker = Worker(args.db, args.poll)
        threading.Thread(target=worker.loop, daemon=True, name="worker").start()
        _start_handover(args.db)
        from .stories import Wire
        wire = Wire.from_env(eng)
        if wire:
            wire.start()
        print("worker running in the same process", flush=True)
    from .demo_login import DemoLogin
    token = os.environ.get("DEVIL_FLOW_API_TOKEN")
    srv = Api(eng, token, insecure=args.insecure_dev, demo=DemoLogin.from_env(token), worker=worker).server(args.host, args.port)

    def leave():
        end = time.monotonic() + LAST_MINUTE
        if worker:
            worker.stop()
            worker.gone.wait(LAST_MINUTE)  # callers are still answered meanwhile
        srv.finish(end - time.monotonic())
    # in a thread of its own: this one is the server's, and has to go on serving
    _on_stop(lambda: threading.Thread(target=leave, name="leave").start())
    srv.serve_forever()


def cmd_ours(args):
    from .our_people import OurPeople
    ours = OurPeople(_engine(args))
    if args.action == "list":
        for p in ours.list():
            print(f"{p['name']:<20} until {dt.datetime.fromtimestamp(p['expires_at'], dt.timezone.utc):%Y-%m-%d}")
    elif not args.name:
        raise SystemExit("say who")
    elif args.action == "add":
        print(f"Key of {args.name} (shown once, valid {args.days:g} days):\n{ours.add(args.name, args.days)}")
    else:
        print("removed" if ours.remove(args.name) else "there is no such person")


def cmd_practice(args):  # pragma: no cover
    from .practice import PracticeServer
    secret = os.environ.get("DEVIL_FLOW_WA_APP_SECRET")
    srv = PracticeServer(args.host, args.port, seed=args.seed, webhook_url=args.webhook_url, app_secret=secret)
    print(f"Practice world on {srv.url} (stand-ins for Instagram, WhatsApp, a CRM, a shop, storage, a database, Claude)")
    print("The program that runs the flows needs DEVIL_FLOW_PRIVATE_OK=127.0.0.1 to reach it. Tenant config that points flows at it:")
    _print(srv.config())
    srv.httpd.serve_forever()


def cmd_bridge(args):  # pragma: no cover
    from .bridge import Bridge
    token = open(args.token_file).read().strip()
    b = Bridge(args.server, args.tenant, token, args.tally, args.state)
    if args.once:
        print(f"handled {b.once()} job(s)")
    else:
        b.forever(args.every)


def main(argv=None):
    p = argparse.ArgumentParser(prog="devil_flow", description="Devil Flow workflow engine")
    p.add_argument("--db", default=os.environ.get("DEVIL_FLOW_DB", "sqlite:///devil_flow.db"))
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(fn=fn)
        return sp

    add("keygen", cmd_keygen, "print a new master key for DEVIL_FLOW_MASTER_KEY")
    add("init", cmd_init, "create the database tables")
    add("types", cmd_types, "list step types")
    sp = add("validate", cmd_validate, "check a flow file without publishing")
    sp.add_argument("flow")
    sp = add("publish", cmd_publish, "publish a flow file as a new version")
    sp.add_argument("flow")
    sp.add_argument("--by")
    for name, fn, help_ in (("start", cmd_start, "start cases"), ("dryrun", cmd_dryrun, "dry-run a flow file on samples")):
        sp = add(name, fn, help_)
        sp.add_argument("flow", help="flow id (start) or flow file (dryrun)")
        sp.add_argument("--trigger", help="trigger as JSON")
        sp.add_argument("--files", nargs="*", help="one case per file (glob patterns)")
        sp.add_argument("--tenant", default="default")
        sp.add_argument("--config", help="tenant config JSON file")
        sp.add_argument("--by")
    sp = add("work", cmd_work, "run ready steps, check approval timeouts, send messages")
    sp.add_argument("--forever", action="store_true")
    sp.add_argument("--poll", type=float, default=2.0)
    sp.add_argument("--worker")
    sp = add("cases", cmd_cases, "list cases")
    sp.add_argument("--status")
    sp.add_argument("--flow")
    sp.add_argument("--limit", type=int, default=50)
    sp = add("show", cmd_show, "show a case")
    sp.add_argument("case")
    sp.add_argument("--outputs", action="store_true")
    sp = add("journal", cmd_journal, "print a case's journal")
    sp.add_argument("case")
    sp = add("verify", cmd_verify, "check a case's hash chain")
    sp.add_argument("case")
    sp = add("audit", cmd_audit, "write a case's audit report (Markdown)")
    sp.add_argument("case")
    sp.add_argument("--out")
    sp = add("approvals", cmd_approvals, "list approvals")
    sp.add_argument("--status", default="pending")
    sp = add("decide", cmd_decide, "approve or reject on the server, in the approver's name")
    sp.add_argument("approval")
    sp.add_argument("decision", choices=["approve", "reject"])
    sp.add_argument("sig", nargs="?", help="not needed on the server itself")
    sp.add_argument("--approver")
    sp.add_argument("--note")
    sp = add("resolve", cmd_resolve, "unstick a step that needs a person")
    sp.add_argument("case")
    sp.add_argument("step")
    sp.add_argument("action", choices=["retry", "skip", "output", "confirm_effect", "clear_effect"])
    sp.add_argument("--actor", required=True)
    sp.add_argument("--note", required=True)
    sp.add_argument("--output", help="JSON result for 'output' or 'confirm_effect'")
    sp = add("stopped", cmd_stopped, "steps that stopped for the same reason; --retry sends a group off again")
    sp.add_argument("--tenant", required=True)
    sp.add_argument("--retry", metavar="GROUP")
    sp.add_argument("--actor", default="ops")
    sp.add_argument("--note")
    sp = add("why", cmd_why, "why a case stopped; --ask lets the Troubleshooter agent look further, which costs money")
    sp.add_argument("case")
    sp.add_argument("--ask", action="store_true")
    sp = add("cancel", cmd_cancel, "cancel a case")
    sp.add_argument("case")
    sp.add_argument("--actor", required=True)
    sp.add_argument("--reason", required=True)
    sp = add("secret", cmd_secret, "store (or list) an encrypted secret for a tenant")
    sp.add_argument("tenant")
    sp.add_argument("name", nargs="?")
    sp.add_argument("value", nargs="?", help="better left out: you are then asked for it, so it stays out of your shell history")
    sp.add_argument("--delete", action="store_true")
    sp = add("user", cmd_user, "add, remove or list the people of a client, give one a sign-in code, or open a flow to one of them")
    sp.add_argument("action", choices=["add", "remove", "list", "open", "close", "code"])
    sp.add_argument("--page", help="for code: the address of the sign-in page, to show a QR code")
    sp.add_argument("--flow", help="for open and close: the flow whose cases the person may see")
    sp.add_argument("tenant")
    sp.add_argument("user", nargs="?")
    sp.add_argument("--role", default="viewer")
    sp.add_argument("--days", type=float, default=30)
    sp = add("client", cmd_client, "turn on the way from interviews to a running flow, and fill in the company profile")
    sp.add_argument("action", choices=["on", "draft-profile", "set-profile"])
    sp.add_argument("tenant")
    sp.add_argument("--file", default="company.json", help="the company profile to write (draft-profile) or read (set-profile)")
    sp = add("door", cmd_door, "add, change, remove or list a client's ways in: a website or a form (intake.py)")
    sp.add_argument("action", choices=["add", "new-key", "remove", "list"])
    sp.add_argument("tenant")
    sp.add_argument("door", nargs="?")
    sp.add_argument("--file", help="JSON settings of the door, for add")
    sp = add("ours", cmd_ours, "give one of Devil.ai's own people a key with their name on it, take it away, or list them (our_people.py)")
    sp.add_argument("action", choices=["add", "remove", "list"])
    sp.add_argument("name", nargs="?")
    sp.add_argument("--days", type=float, default=30)
    add("rotate-secrets", cmd_rotate, "after changing the master key, encrypt every secret with the new one")
    add("storage", cmd_storage, "how full the database is, for all clients together (storage.py)")
    sp = add("serve", cmd_serve, "run the HTTP API")
    sp.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    sp.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")))
    sp.add_argument("--insecure-dev", action="store_true")
    sp.add_argument("--with-worker", action="store_true",
                    help="also run steps, approval timeouts and messages in this process (one small server)")
    sp.add_argument("--poll", type=float, default=2.0)
    sp = add("practice", cmd_practice, "run the practice world: stand-ins for Instagram, WhatsApp, a CRM, storage, a database")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8090)
    sp.add_argument("--seed", type=int, default=2026)
    sp.add_argument("--webhook-url", help="where pressed WhatsApp buttons are sent, e.g. http://127.0.0.1:8080/webhooks/whatsapp")
    sp = add("bridge", cmd_bridge, "run the Tally bridge agent (on the client's PC)")
    sp.add_argument("--server", required=True)
    sp.add_argument("--tenant", required=True)
    sp.add_argument("--token-file", required=True)
    sp.add_argument("--tally", default="http://localhost:9000")
    sp.add_argument("--state", default="bridge_state.db")
    sp.add_argument("--every", type=float, default=15)
    sp.add_argument("--once", action="store_true")
    insights.add_commands(add, _engine)
    schedule.add_commands(add, _engine)
    delivery.add_commands(add, _engine)
    backup.add_commands(add, _engine)
    ready.add_commands(add, _engine)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
