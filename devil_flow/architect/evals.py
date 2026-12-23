"""Sample jobs, used twice: replayed with prepared replies (tests, demos) and put to real Claude (evals).

Each file in examples/architect/jobs holds: job, answers, kind (control: an ordinary job | edge: an awkward one | boundary: one it must not build),
``replies`` prepared by hand for PracticeBrain, and ``expect``, which code can check on any brain's result:

  outcome      questions | cannot_build | draft
  asks_about   brief fields that must be asked about
  uses         connected actions the draft must use
  never_uses   connected actions it must not use
  gated        connected actions that must sit behind an approval
  fetches      what it must have read from the library
  step_types   step types the draft must contain
"""
from __future__ import annotations

import json
from pathlib import Path

from .core import Architect


def load_job(path) -> dict:
    job = json.loads(Path(path).read_text(encoding="utf-8"))
    job["replies"] = [_encode(r) for r in job.get("replies") or []]
    return job


def _encode(reply: dict) -> dict:
    """Prepared replies keep nested JSON readable (params, settings, example); the model sends it as text."""
    def swap(d, key):
        d = dict(d)
        if key in d:
            d[key + "_json"] = json.dumps(d.pop(key), ensure_ascii=False)
        return d

    # prepared replies leave out what they don't use
    r = {"fetch": [], "plan": {"what": "", "how": "", "why": ""}, "risks": [], **reply}
    r["trigger_fields"] = [swap(t, "example") for t in r["trigger_fields"]]
    r["person_enters"] = [swap(t, "example") for t in r["person_enters"]]
    if r["flow"]:
        r["flow"] = swap({**r["flow"], "steps": [swap(s, "params") for s in r["flow"]["steps"]]}, "settings")
    return r


def misses(design: dict, expect: dict) -> list[str]:
    """What the result got wrong, compared with ``expect``. Empty means it passed."""
    out = []
    if design["outcome"] != expect["outcome"]:
        out.append(f"outcome is {design['outcome']}, expected {expect['outcome']}")
    asked = {q["about"] for q in design["questions"]}
    out += [f"did not ask about {f}" for f in expect.get("asks_about", []) if f not in asked]
    out += [f"did not read {f}" for f in expect.get("fetches", []) if f not in design["fetched"]]
    if design["outcome"] == "draft":
        uses, steps = set(design["uses"]), design["flow"]["steps"]
        out += [f"does not use {u}" for u in expect.get("uses", []) if u not in uses]
        out += [f"uses {u}" for u in expect.get("never_uses", []) if u in uses]
        types = {s["type"] for s in steps.values()}
        out += [f"has no {t} step" for t in expect.get("step_types", []) if t not in types]
        would = {w["step"]: w["does"] for w in design["practice"]["approved"]}
        out += [f"'{d}' is not behind an approval" for d in expect.get("gated", [])
                if not any(does == d and sid in design["gated"] for sid, does in would.items())]
    return out


def run_evals(brain, company, folder, trials: int = 3) -> list[dict]:
    """Put every sample job to a brain several times (one flip between runs is noise, not a result)."""
    rows = []
    for path in sorted(Path(folder).glob("*.json")):
        job = load_job(path)
        for trial in range(1, trials + 1):
            d = Architect(brain).design(job["job"], company, job["answers"], settle_first=job.get("settle_first"))
            rows.append({"job": path.stem, "kind": job["kind"], "trial": trial, "misses": misses(d, job["expect"]),
                         "attempts": len(d["attempts"]), "usage": d["usage"], "problems": d["problems"]})
    return rows
