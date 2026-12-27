"""Steps that stopped for the same reason, sent off again in one go.

A wrong key stops every case that needs it. Somebody puts the right key in, and then has to press "Try again" on each
of 200 cards. Here those cards are one group: the same flow, the same step, the same error.

Left out are steps that may already have changed something outside. For each of those a person must look first
(engine.resolve with confirm_effect or clear_effect). Steps that pay money are left out too: those go one by one.
"""
from __future__ import annotations

import hashlib
import re

from .store import loads

MOST = 1000  # steps in one go; the answer says how many are left


def _alike(error: str) -> str:
    """The error without what differs from case to case: numbers, ids, and what stands in quotes."""
    text = re.sub(r"'[^']*'|\"[^\"]*\"", "'…'", error)
    return re.sub(r"\S*\d\S*", lambda m: m.group() if re.fullmatch(r"[45]\d\d[:;,.]?", m.group()) else "#", text)


def groups(engine, may=None) -> list[dict]:
    """[{group, flow, step, error, count, since, steps: [(case_id, step_id)]}], the largest first.
    `may(case_ids)` gives those of the cases the asker may work on; None: all of them."""
    rows = engine.store.all(
        "SELECT t.case_id, t.step_id, c.flow_id, c.flow_tenant, c.version, j.ts, j.kind, j.data FROM tasks t "
        "JOIN cases c ON c.case_id = t.case_id "
        "JOIN journal j ON j.case_id = t.case_id AND j.n = "
        "(SELECT MAX(k.n) FROM journal k WHERE k.case_id = t.case_id AND k.step_id = t.step_id AND k.kind IN ('step_failed', 'approval_timed_out')) "
        "WHERE t.tenant = ? AND t.status IN ('needs_human', 'blocked') AND NOT EXISTS "
        "(SELECT 1 FROM effects e WHERE e.case_id = t.case_id AND e.step_id = t.step_id AND e.status = 'intent') "
        "ORDER BY j.ts, t.case_id, t.step_id", (engine.tenant,))
    pays: dict[tuple, bool] = {}  # by version: a step that pays today may have been something else before
    for r in rows:
        key = r["flow_tenant"], r["flow_id"], r["version"], r["step_id"]
        if key not in pays:
            st = engine.registry.get(engine._stored_flow(*key[:3]).steps[r["step_id"]].type)
            pays[key] = st is None or st.side_effect == "money"
    rows = [r for r in rows if r["kind"] == "step_failed" and not pays[r["flow_tenant"], r["flow_id"], r["version"], r["step_id"]]]
    if may is not None:
        allowed = may([r["case_id"] for r in rows])
        rows = [r for r in rows if r["case_id"] in allowed]
    found: dict[str, dict] = {}
    for r in rows:
        error = str(loads(r["data"]).get("error") or "")
        key = hashlib.sha256("\n".join((r["flow_id"], r["step_id"], _alike(error))).encode()).hexdigest()[:16]
        g = found.setdefault(key, {"group": key, "flow": r["flow_id"], "step": r["step_id"], "error": error, "count": 0, "since": r["ts"], "steps": []})
        g["count"] += 1
        g["steps"].append((r["case_id"], r["step_id"]))
    return sorted(found.values(), key=lambda g: (-g["count"], g["since"]))


def retry(engine, group: str, actor: str, note: str, may=None) -> dict:
    """Send all steps of this group off again -> {sent, left}. Each case's own record says who did it and why."""
    if not (note or "").strip():
        raise ValueError("a note is required: what was fixed?")
    g = next((g for g in groups(engine, may) if g["group"] == group), None)
    if g is None:
        raise ValueError("nothing is stopped for this reason any more")
    sent = 0
    for case_id, step_id in g["steps"][:MOST]:
        try:
            engine.resolve(case_id, step_id, "retry", actor, note=note)
            sent += 1
        except ValueError:
            pass  # somebody was faster with this one
    return {"sent": sent, "left": max(0, g["count"] - MOST)}
