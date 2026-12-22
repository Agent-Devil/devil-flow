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

from . import audit
from .channels import Dispatcher
from .engine import Engine
from .errors import ApprovalError, FlowInvalid
from .security import new_master_key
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
    try:
        fid, ver = _engine(args).publish(_load(args.flow), by=args.by)
    except FlowInvalid as e:
        print(e)
        sys.exit(1)
    print(f"published {fid} version {ver}")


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
        import time
        while True:
            n = eng.run_until_idle(500)
            eng.tick()
            disp.deliver()
            if not n:
                time.sleep(args.poll)
    n = eng.run_until_idle()
    timed = eng.tick()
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
        _print(eng.decide(args.approval, args.approver or row["approver"], args.decision, args.sig, args.note))
    except ApprovalError as e:
        sys.exit(f"refused: {e}")


def cmd_resolve(args):
    out = json.loads(args.output) if args.output else None
    _engine(args).resolve(args.case, args.step, args.action, args.actor, out, args.note)
    print("ok")


def cmd_cancel(args):
    _engine(args).cancel(args.case, args.actor, args.reason)
    print("cancelled")


def cmd_secret(args):
    eng = _engine(args)
    if args.value is None:
        print("\n".join(eng.secrets.names(args.tenant)))
    else:
        eng.secrets.put(args.tenant, args.name, args.value)
        print(f"stored {args.name} for {args.tenant}")


def _worker_loop(db: str, poll: float):  # pragma: no cover
    import time
    eng = Engine(open_store(db), worker_id="web-worker")
    disp = Dispatcher(eng)
    while True:
        try:
            n = eng.run_until_idle(500)
            eng.tick()
            disp.deliver()
        except Exception as e:  # keep the web service up; the step's own error handling has already run
            print(f"worker loop error: {e!r}", flush=True)
            n = 0
        if not n:
            time.sleep(poll)


def cmd_serve(args):  # pragma: no cover
    from .api import Api
    eng = _engine(args)
    if args.with_worker:
        import threading
        threading.Thread(target=_worker_loop, args=(args.db, args.poll), daemon=True, name="worker").start()
        print("worker running in the same process", flush=True)
    Api(eng, os.environ.get("DEVIL_FLOW_API_TOKEN"), insecure=args.insecure_dev).serve(args.host, args.port)


def cmd_practice(args):  # pragma: no cover
    from .practice import PracticeServer
    secret = os.environ.get("DEVIL_FLOW_WA_APP_SECRET")
    srv = PracticeServer(args.host, args.port, seed=args.seed, webhook_url=args.webhook_url, app_secret=secret)
    print(f"Practice world on {srv.url} (stand-ins for Instagram, WhatsApp, a CRM, a shop, storage, a database, Claude)")
    print("Tenant config that points flows at it:")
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
    sp = add("decide", cmd_decide, "approve or reject (with the signature from the request)")
    sp.add_argument("approval")
    sp.add_argument("decision", choices=["approve", "reject"])
    sp.add_argument("sig")
    sp.add_argument("--approver")
    sp.add_argument("--note")
    sp = add("resolve", cmd_resolve, "unstick a step that needs a person")
    sp.add_argument("case")
    sp.add_argument("step")
    sp.add_argument("action", choices=["retry", "skip", "output", "confirm_effect", "clear_effect"])
    sp.add_argument("--actor", required=True)
    sp.add_argument("--note", required=True)
    sp.add_argument("--output", help="JSON result for 'output' or 'confirm_effect'")
    sp = add("cancel", cmd_cancel, "cancel a case")
    sp.add_argument("case")
    sp.add_argument("--actor", required=True)
    sp.add_argument("--reason", required=True)
    sp = add("secret", cmd_secret, "store (or list) an encrypted secret for a tenant")
    sp.add_argument("tenant")
    sp.add_argument("name", nargs="?")
    sp.add_argument("value", nargs="?")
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
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
