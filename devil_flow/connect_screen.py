"""The part of the screen where our engineer connects an approved flow to what starts it.

  GET  /app/data            "company.running": the flows that went live from a design, and what starts each one
  POST /app/connect/web     entries from the client's website (intake.py). The answer holds the key, shown once
  POST /app/connect/people  a form on this screen for the client's staff (intake.py)
  POST /app/connect/timer   every so many minutes (schedule.py)

The fields come from the design: the name, the meaning and an example value of everything the flow starts from. The
settings a case runs with come from the company profile, never from the page.
"""
from __future__ import annotations

import re

from .architect.company import Company
from .architect.core import Architect
from .architect.desk import ArchitectDesk
from .discovery.service import Discovery
from .intake import KINDS, _doors
from .schedule import Timers

WINDOW = {"window", "since", "until"}  # what a timer gives a flow (schedule.py)
WAYS = {"web": "website", "people": "staff"}


def data(session) -> list[dict]:
    """For our engineer only: each live flow, how it is started now and how it could be."""
    if not session.can("build"):
        return []
    engine, tenant = session.engine_for("build"), session.user.tenant
    out = []
    for p in ArchitectDesk(engine, Architect(None)).list(tenant, "live"):
        flow_id = p["published"]["flow"]
        out.append({"proposal_id": p["proposal_id"], "title": p["design"]["flow"].get("name") or flow_id.replace("_", " "),
                    "started_by": started_by(engine, tenant, flow_id), **_ways(p["design"])})
    return out


def started_by(engine, tenant: str, flow_id: str) -> list[str]:
    out = [{"web": "The website", "people": "A form for staff"}[d["doc"]["kind"]]
           for d in _doors(engine.store, tenant) if d["doc"]["flow"] == flow_id]
    return out + [f"A timer, every {t['every_s'] // 60} minutes" + ("" if t["active"] else " (paused)")
                  for t in Timers(engine).list(tenant) if t["flow_id"] == flow_id]


def _ways(design: dict) -> dict:
    """{"ways": [...], "fields": [...], "id_field": ...}, or {"ways": [], "why": ...} if a person has to write code."""
    example, meaning = design["trigger_example"], {t["name"]: t["meaning"] for t in design["trigger_fields"]}  # in the design's order
    if set(example) <= WINDOW:
        return {"ways": ["timer"], "fields": [], "id_field": None}
    key = re.fullmatch(r"=\s*trigger\.([a-z][a-z0-9_]*)", design["flow"]["case_key"])
    if not key:
        return {"ways": [], "why": "one entry is recognised by more than a single number, so it has to be connected in code"}
    fields = [{"name": k, "label": meaning[k] or k.replace("_", " "), "kind": _kind(k, v)}
              for k, v in ((k, example[k]) for k in meaning if k in example) if k != key[1]]
    odd = [f["label"] for f in fields if f["kind"] is None]
    if odd or not fields:
        return {"ways": [], "why": f"a form cannot send this: {', '.join(odd)}" if odd else "it starts from nothing a form could send"}
    return {"ways": ["web", "people"], "fields": fields, "id_field": key[1]}


def _kind(name: str, example) -> str | None:
    if isinstance(example, bool) or not isinstance(example, (str, int, float)):
        return None
    if not isinstance(example, str):
        return "number"
    if re.fullmatch(r"[^@\s]+@[^@\s]+", example):
        return "email"
    if example.startswith("https://"):
        return "url"
    if re.fullmatch(r"\+?[\d\s()-]{10,20}", example) and re.search("phone|mobile|whatsapp|contact", name):
        return "phone"
    return "long" if len(example) > 60 or re.search("message|note|text|caption|description|details|comment", name) else "text"


def act(session, way: str, body: dict) -> dict:
    engine, tenant = session.engine_for("build"), session.user.tenant
    p = ArchitectDesk(engine, Architect(None)).get(tenant, str(body.get("proposal_id")))
    if p["status"] != "live":
        raise ValueError("this flow is not live")
    flow_id, can = p["published"]["flow"], _ways(p["design"])
    if way not in can["ways"]:
        raise ValueError(can.get("why") or "this flow cannot be started that way")
    config = Company(Discovery(engine.store, tenant, None, engine.clock)._need("handover")["profile"], engine.registry).runtime_config()
    if way == "timer":
        minutes = body.get("every_minutes")
        if not isinstance(minutes, (int, float)) or minutes != int(minutes) or not 5 <= minutes <= 7 * 1440:
            raise ValueError("choose a whole number of minutes, from 5 to 10080 (a week)")
        Timers(engine).add(tenant, flow_id, int(minutes), config=config)
        return {"ok": True}
    title = str(body.get("title") or "").strip()[:80]
    if not title:
        raise ValueError("give the form a title")
    optional = body.get("optional") or []
    if not isinstance(optional, list) or set(optional) - {f["name"] for f in can["fields"]}:
        raise ValueError("optional must name fields of this flow")
    door = {"kind": way, "flow": flow_id, "title": title, "id_field": can["id_field"], "id_prefix": "WEB" if way == "web" else "FORM",
            "fields": [{**f, "max": KINDS[f["kind"]], "required": f["name"] not in optional} for f in can["fields"]], "config": config}
    key = session.add_door(f"{flow_id[:30].rstrip('_')}-{WAYS[way]}", door)
    return {"ok": True, "key": key, "fields": [f["name"] for f in can["fields"]]}
