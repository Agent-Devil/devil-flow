"""Command line: python -m devil_flow.designer <command> ...

  check   read a finished design (a folder or an .html file) and list what is wrong with it. Free, no key needed
  make    have Claude design something from a brief, and save it in a folder. Needs a key and costs money
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..architect.brain import BrainError, ClaudeBrain
from . import look
from .checks import check_design, problems
from .studio import KINDS, Studio

_TEXT = {".html", ".htm", ".css", ".js", ".mjs", ".svg", ".json", ".txt"}


def _read(path: Path) -> tuple[dict[str, str], dict[str, bytes]]:
    """(the files made of text, the rest)"""
    root = path if path.is_dir() else path.parent
    found = sorted(p for p in root.rglob("*") if p.is_file()) if path.is_dir() else [path]
    text = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in found if p.suffix in _TEXT}
    return text, {p.relative_to(root).as_posix(): p.read_bytes() for p in found if p.suffix not in _TEXT}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="devil_flow.designer", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("design", type=Path)
    c.add_argument("--kind", choices=KINDS, default="page")
    c.add_argument("--facts", type=Path, help="text file with what the client really said, so that made-up numbers are found")
    m = sub.add_parser("make")
    m.add_argument("brief", type=Path, help="text file that says what is needed")
    m.add_argument("--kind", choices=KINDS, required=True)
    m.add_argument("--facts", type=Path)
    m.add_argument("--use", type=Path, help="folder with pictures and fonts it may use")
    m.add_argument("--out", type=Path, required=True, help="a new folder")
    a = ap.parse_args(argv)
    facts = a.facts.read_text(encoding="utf-8") if a.facts else ""

    if a.cmd == "check":
        text, _ = _read(a.design)
        found = check_design(text, a.kind, facts)
        for f in found:
            print(("FIX    " if f.level == "must" else "LOOK   ") + str(f))
        wrong = problems(found)
        print("Nothing wrong found by code. A person still has to look at it." if not wrong else f"{len(wrong)} to fix")
        return 1 if wrong else 0

    if a.out.exists() and any(a.out.iterdir()):
        print(f"{a.out} already has files in it; choose a new folder", file=sys.stderr)
        return 1
    given = {}
    if a.use:
        text, rest = _read(a.use)
        given = {**{k: v.encode() for k, v in text.items()}, **rest}
    try:
        d = Studio(ClaudeBrain(max_tokens=64000), look.look if look.available() else None).make(
            a.brief.read_text(encoding="utf-8"), a.kind, facts, given)
    except BrainError as e:
        print(e, file=sys.stderr)
        return 1
    if d["outcome"] == "questions":
        print("\n".join(["Before it can start:", *(f"- {q}" for q in d["questions"])]))
        return 0
    for name, body in {**given, **{k: v.encode() for k, v in d["files"].items()}}.items():
        p = a.out / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
    print(json.dumps({k: d[k] for k in ("outcome", "plan", "problems", "verdict", "invented", "not_checked", "attempts",
                                        "usage")}, indent=2, ensure_ascii=False))
    return 0 if d["outcome"] == "design" else 1


if __name__ == "__main__":
    sys.exit(main())
