"""Where an agent's step has got to, kept in our own database so that a restart or a wait of days loses nothing.

One row for each step, sealed for exactly this client, case and step: a row copied elsewhere can't be opened there. It holds
what the model was told and said (masked), the stand-ins with the private details, and the money. It goes when the step ends.
"""
from __future__ import annotations

import json

from .errors import DataError
from .security import seal, unseal

FORM = 1  # raise it when agent_graph.py asks, saves or goes on in another way. Jobs that wait then stop for a person


def _info(tenant: str, case_id: str, step_id: str) -> str:
    return f"agent place|{tenant}|{case_id}|{step_id}"


def read(ctx) -> dict | None:
    row = ctx.engine.store.one("SELECT * FROM agent_places WHERE case_id = ? AND step_id = ?", (ctx.case_id, ctx.step_id))
    if row is None:
        return None
    data = unseal(_info(ctx.tenant, ctx.case_id, ctx.step_id), row["sealed"])
    if data is None:
        raise DataError("where the agent had got to can't be read any more. Cancel this and start it again, or finish it by hand")
    place = json.loads(data)
    if place["form"] != FORM:
        raise DataError("this was begun with an earlier version of the agent and can't go on with this one. Cancel it and start it again, "
                        "or finish it by hand")
    return place


def write(ctx, place: dict) -> None:
    """Only while the step is still ours: a worker that was given up must not save over its successor's place."""
    sealed = seal(_info(ctx.tenant, ctx.case_id, ctx.step_id), json.dumps(place, allow_nan=False).encode())
    eng = ctx.engine
    with eng.store.tx():
        eng._owned({"case_id": ctx.case_id, "step_id": ctx.step_id, "attempt": ctx.attempt})
        eng.store.run("INSERT INTO agent_places (tenant, case_id, step_id, sealed, saved_at) VALUES (?, ?, ?, ?, ?) "
                      "ON CONFLICT (case_id, step_id) DO UPDATE SET sealed = excluded.sealed, saved_at = excluded.saved_at",
                      (ctx.tenant, ctx.case_id, ctx.step_id, sealed, eng.clock.now()))


def seal_again(store) -> int:
    """After a change of the master key."""
    rows = store.all(store.lock_row_sql("SELECT * FROM agent_places"))
    n = 0
    for r in rows:
        info = _info(r["tenant"], r["case_id"], r["step_id"])
        data = unseal(info, r["sealed"])
        if data is not None:  # one that no key opens stops its own step, not the change of the key
            store.run("UPDATE agent_places SET sealed = ? WHERE case_id = ? AND step_id = ?", (seal(info, data), r["case_id"], r["step_id"]))
            n += 1
    return n
