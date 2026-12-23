"""Command line: python -m devil_flow.architect <command> ...

  design    draft a flow for a job and print the page a person would read (saves nothing)
  propose   the same, saved in the database so it can be answered, changed and approved
  answer / revise / approve / decline / show / list    work on saved proposals
  eval      put the sample jobs to real Claude and score them (spends API credit)

Add --practice FILE to design or propose to replay a sample job's prepared replies instead of calling Claude.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from ..engine import Engine
from ..steps import default_registry
from ..store import open_store
from .brain import ClaudeBrain, PracticeBrain
from .company import Company
from .core import Architect, job_from_brief
from .desk import ArchitectDesk
from .evals import load_job, run_evals
from .render import to_markdown


def _json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _show(p: dict, company: Company):
    print(to_markdown(p["design"], company, p.get("setup_needed")))
    print(f"proposal {p['proposal_id']}  status {p['status']}" + (f"  fingerprint {p['fingerprint']}" if p["fingerprint"] else ""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="devil_flow.architect", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=os.environ.get("DEVIL_FLOW_DB", "sqlite:///devil_flow.db"))
    ap.add_argument("--tenant", default="default")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, *args):
        sp = sub.add_parser(name)
        sp.add_argument("--company", required=True, help="company profile (JSON)")
        for flags, kw in args:
            sp.add_argument(flags, **kw)
        return sp

    pid, by = ("proposal", {}), ("--by", {"required": True})
    source = [("--job", {"help": "the job in plain words"}),
              ("--brief", {"help": "a brief from the Diagnoser (JSON)"}),
              ("--answers", {"help": 'JSON file: [{"question": ..., "answer": ...}]'}),
              ("--practice", {"help": "sample job file to replay"})]
    add("design", *source, ("--json", {"action": "store_true", "help": "print the flow file only"}))
    add("propose", *source, by)
    add("answer", pid, ("answers_file", {}), by)
    add("revise", pid, ("change", {}), by)
    add("approve", pid, ("fingerprint", {}), by, ("--note", {"default": ""}))
    add("decline", pid, ("reason", {}), by)
    add("show", pid)
    add("list")
    add("eval", ("jobs", {"help": "folder of sample jobs"}), ("--trials", {"type": int, "default": 3}))
    a = ap.parse_args(argv)

    try:
        company = Company(_json(a.company), default_registry())
        if a.cmd == "eval":
            return _eval(run_evals(ClaudeBrain(), company, a.jobs, a.trials))
        if a.cmd in ("design", "propose"):
            job, answers, settle, tech, brain = _source(a, ap)
            if a.cmd == "design":
                d = Architect(brain).design(job, company, answers, settle_first=settle, prefix=a.tenant, tech=tech)
                print(json.dumps(d["flow"], indent=2, ensure_ascii=False) if a.json else to_markdown(d, company))
                return 0 if d["outcome"] != "failed" else 1
            desk = ArchitectDesk(Engine(open_store(a.db)), Architect(brain))
            p = desk.ask(a.tenant, job, company, a.by, settle, answers, tech)
            _show(p, company)
            return 0
        desk = ArchitectDesk(Engine(open_store(a.db)), Architect(ClaudeBrain()))
        if a.cmd == "list":
            for p in desk.list(a.tenant):
                print(f"{p['proposal_id']}  {p['status']:<18} {p['job'][:70]}")
        elif a.cmd == "show":
            _show(desk.get(a.tenant, a.proposal), company)
        elif a.cmd == "answer":
            _show(desk.answer(a.tenant, a.proposal, _json(a.answers_file), company, a.by), company)
        elif a.cmd == "revise":
            _show(desk.revise(a.tenant, a.proposal, a.change, company, a.by), company)
        elif a.cmd == "approve":
            p = desk.approve(a.tenant, a.proposal, a.fingerprint, company, a.by, a.note)
            print(f"live: {p['published']['flow']} version {p['published']['version']}")
        elif a.cmd == "decline":
            desk.decline(a.tenant, a.proposal, a.by, a.reason)
            print("declined")
        return 0
    except (RuntimeError, OSError, ValueError) as e:  # all carry a plain sentence
        print(e, file=sys.stderr)
        return 1


def _source(a, ap):
    if a.practice:
        j = load_job(a.practice)
        return j["job"], j["answers"], j.get("settle_first"), None, PracticeBrain(j["replies"])
    if bool(a.job) == bool(a.brief):
        ap.error("give one of --job, --brief or --practice")
    brief = _json(a.brief) if a.brief else {}
    job, settle = (a.job, None) if a.job else job_from_brief(brief)
    return job, _json(a.answers) if a.answers else [], settle, brief.get("tech"), ClaudeBrain()


def _eval(rows: list[dict]) -> int:
    for r in rows:
        u = r["usage"]
        print(f"{'pass' if not r['misses'] else 'FAIL'}  {r['job']:<28} {r['kind']:<9} trial {r['trial']}  "
              f"{r['attempts']} attempt(s)  {u['input_tokens']} in / {u['output_tokens']} out  {'; '.join(r['misses'])}")
    good = sum(not r["misses"] for r in rows)
    print(f"{good} of {len(rows)} passed")
    return 0 if good == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
