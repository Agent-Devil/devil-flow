"""Try discovery from the command line.

    python -m devil_flow.discovery demo --out demo_out           the made-up company, no AI, no key
    python -m devil_flow.discovery demo --claude --out demo_out  the same with real Claude on both sides (costs money)
    python -m devil_flow.discovery talk --as anita               be interviewed yourself by real Claude
"""
from __future__ import annotations

import argparse
import json
import pathlib

from ..store import SQLiteStore
from . import report, sample
from .interviewer import transcript_text
from .service import Discovery, Viewer
from .standin import RolePlayStaff, ScriptedStaff, StandIn

TEAM, OWNER = Viewer("team", "demo"), Viewer("owner", "Nandini Hegde")


def run_company(d: Discovery, staff_for) -> list[tuple[dict, str]]:
    """Interview every made-up person, then map and diagnose. Returns [(person, session id)]."""
    d.set_company(sample.COMPANY, [{k: v for k, v in p.items() if k != "script"} for p in sample.PEOPLE], sample.HOURLY_COST)
    done = []
    for p in sample.PEOPLE:
        staff = staff_for(p)
        session, question = d.open_interview(p["id"])
        while d.is_open(session):
            question = d.answer(session, staff.answer(question))
        d.write_record(session)
        done.append((p, session))
    d.build_map()
    d.diagnose()
    return done


def demo(args) -> None:
    if args.claude:
        from .llm import ClaudeModel
        model = ClaudeModel()
        staff_for = lambda p: RolePlayStaff(model, p)  # noqa: E731
    else:
        model, staff_for = StandIn(), ScriptedStaff
    d = Discovery(SQLiteStore(":memory:"), "kaveri", model)
    done = run_company(d, staff_for)
    out = pathlib.Path(args.out)
    (out / "team-only").mkdir(parents=True, exist_ok=True)
    found = d.see_problems(OWNER)
    first = found["suggested_start"] or found["problems"][0]["id"]
    files = {
        "owner-map.md": report.company_map(d.see_map(OWNER)),
        "owner-problems.md": report.problem_list(found),
        "architect-brief.json": json.dumps(d.pick(first, OWNER), indent=2, ensure_ascii=False),
        "team-only/map.json": json.dumps(d.see_map(TEAM), indent=2, ensure_ascii=False),
    }
    for p, session in done:
        files[f"team-only/interview-{p['id']}.md"] = (
            f"# {p['name']}, {p['role']}\n\n{transcript_text(d.transcript(session, TEAM), p['name'].split()[0])}\n")
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8")
    print(f"AI used: {model.name}")
    for k, v in sample.score(d.see_map(TEAM), d.see_problems(TEAM)).items():
        print(f"{k.replace('_', ' ')}: {v if v else 'none'}")
    if args.claude:
        print(f"tokens: {model.usage}")
    print(f"wrote {len(files)} files to {out}")


def talk(args) -> None:  # pragma: no cover
    from .llm import ClaudeModel
    d = Discovery(SQLiteStore(":memory:"), "kaveri", ClaudeModel())
    d.set_company(sample.COMPANY, [{k: v for k, v in p.items() if k != "script"} for p in sample.PEOPLE], sample.HOURLY_COST)
    session, message = d.open_interview(args.who)
    print(message)
    while d.is_open(session):
        print("\n" + d.answer(session, input("\nyou> ")))
    print(json.dumps(d.write_record(session), indent=2, ensure_ascii=False))


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m devil_flow.discovery")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("demo", help="run the made-up company from interviews to a problem list")
    s.add_argument("--claude", action="store_true", help="use real Claude (needs a key and costs money)")
    s.add_argument("--out", default="demo_out")
    s.set_defaults(fn=demo)
    s = sub.add_parser("talk", help="be interviewed yourself (needs a Claude key)")
    s.add_argument("--as", dest="who", default="anita", choices=[x["id"] for x in sample.PEOPLE])
    s.set_defaults(fn=talk)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
