"""Discovery for one client: interviews -> company map -> ranked problems -> the owner's choice.

Everything is stored per tenant, and every read goes through a viewer:

* ``team``   our own staff: transcripts, records, who said what
* ``owner``  the map, pain points and problems, with staff names and sources taken out
* ``head``   the same, only for operations their department takes part in

This module does not check who is logged in. The screen or API that calls it must pass the right viewer.
"""
from __future__ import annotations

import os
import uuid
from dataclasses import dataclass

from ..engine import Clock
from ..store import Store, dumps, loads
from .diagnoser import Diagnoser, architect_brief
from .guard import clean, name_parts, name_remover, remove_secrets
from .interviewer import Interview
from .llm import Model
from .mapper import Mapper, graph


class NotAllowed(Exception):
    """This viewer may not see or do that."""


@dataclass(frozen=True)
class Viewer:
    kind: str  # team | owner | head
    name: str
    department: str | None = None

    def __post_init__(self):
        if self.kind not in ("team", "owner", "head"):
            raise ValueError(f"unknown viewer {self.kind!r}")
        if self.kind == "head" and not self.department:
            raise ValueError("a head needs a department")


class Discovery:
    def __init__(self, store: Store, tenant: str, model: Model, clock: Clock | None = None):
        self.store, self.tenant, self.model, self.clock = store.scoped(tenant), tenant, model, clock or Clock()

    # ---------------------------------------------------------------- storage

    def _put(self, kind: str, doc: dict, doc_id: str = "main") -> int:
        with self.store.tx():
            row = self.store.one("SELECT MAX(version) AS v FROM discovery_docs WHERE tenant = ? AND kind = ? AND doc_id = ?",
                                 (self.tenant, kind, doc_id))
            version = (row["v"] or 0) + 1
            self.store.run("INSERT INTO discovery_docs (tenant, kind, doc_id, version, doc, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                           (self.tenant, kind, doc_id, version, dumps(doc), self.clock.now()))
        return version

    def _get(self, kind: str, doc_id: str = "main") -> dict | None:
        row = self.store.one("SELECT doc FROM discovery_docs WHERE tenant = ? AND kind = ? AND doc_id = ? "
                             "ORDER BY version DESC LIMIT 1", (self.tenant, kind, doc_id))
        return loads(row["doc"]) if row else None

    def _version(self, kind: str) -> int:
        row = self.store.one("SELECT MAX(version) AS v FROM discovery_docs WHERE tenant = ? AND kind = ? AND doc_id = 'main'",
                             (self.tenant, kind))
        return row["v"] or 0

    def _need(self, kind: str) -> dict:
        doc = self._get(kind)
        if doc is None:
            raise LookupError(f"there is no {kind} yet")
        return doc

    # ---------------------------------------------------------------- set up

    def set_company(self, company: dict, people: list[dict], hourly_cost: dict[str, float]) -> None:
        """``hourly_cost`` is an average per department, so no one's pay can be read back from a problem's cost."""
        ids = [p["id"] for p in people]
        if len(ids) != len(set(ids)):
            raise ValueError("two people have the same id")
        self._put("company", {"company": company, "people": people, "hourly_cost": hourly_cost})

    # ---------------------------------------------------------------- 1. interviews

    def open_interview(self, person_id: str, minutes: int = 40, max_answers: int = 50, spoken: bool = False) -> tuple[str, str]:
        """``spoken``: it is a voice call. Returns (session id, the opening message to send)."""
        info = self._need("company")
        person = next((p for p in info["people"] if p["id"] == person_id), None)
        if person is None:
            raise LookupError(f"no such person: {person_id}")
        setup = {"company": info["company"], "person": person, "minutes": minutes, "max_answers": max_answers, "spoken": spoken,
                 "known_map": self._known(person["department"]), "open_gaps": self._open_gaps(person)}
        setup["stand_in_key"] = os.urandom(4).hex()
        talk = Interview(self._ai(setup), setup)
        opening = talk.start()
        session = f"int_{uuid.uuid4().hex[:12]}"
        with self.store.tx():
            self.store.run("INSERT INTO discovery_interviews (tenant, session_id, person_id, status, state, setup, record, turn, "
                           "started_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, NULL, 0, ?, ?)",
                           (self.tenant, session, person_id, "open", dumps(talk.state), dumps(setup), self.clock.now(), self.clock.now()))
        return session, opening

    def _known(self, department: str) -> str:
        """What a new interviewee's interviewer may know: steps only. No names, pain points or disagreements."""
        m = self._get("map")
        if not m:
            return ""
        ops = [o for o in m["operations"] if department in o["departments"]]
        text = "\n".join(f"{o['name']}: " + "; ".join(s["action"] for s in o["steps"]) for o in ops)
        return self._no_names()(text)

    def _open_gaps(self, person: dict) -> list[str]:
        m = self._get("map")
        if not m:
            return []
        me = {person["role"].lower(), person["department"].lower()}
        mine = {o["id"] for o in m["operations"] if person["department"] in o["departments"]}
        asks = [g["question"] for g in m["gaps"] if g["who_can_answer"].lower() in me]
        asks += [c["question"] for c in m["contradictions"] if c["operation"] in mine and not c["settled"]]
        return [self._no_names()(a) for a in asks]

    def _interview(self, session: str) -> dict:
        row = self.store.one("SELECT * FROM discovery_interviews WHERE tenant = ? AND session_id = ?", (self.tenant, session))
        if row is None:
            raise LookupError(f"no such interview: {session}")
        return row

    def answer(self, session: str, text: str) -> str:
        """One message from the person in, the next message to them out."""
        row = self._interview(session)
        setup = loads(row["setup"])
        talk = Interview.load(self._ai(setup), setup, loads(row["state"]))
        said = talk.reply(text)  # may take a while, so it runs outside the transaction
        with self.store.tx():
            n = self.store.run("UPDATE discovery_interviews SET state = ?, status = ?, turn = turn + 1, updated_at = ? "
                               "WHERE tenant = ? AND session_id = ? AND turn = ?",
                               (dumps(talk.state), talk.state["status"], self.clock.now(), self.tenant, session, row["turn"]))
        if n != 1:
            raise RuntimeError("another message was handled at the same time; send this one again")
        return said

    def is_open(self, session: str) -> bool:
        return self._interview(session)["status"] == "open"

    def close_after_main_talk(self, session: str) -> bool:
        """Close an interview whose main talk is over but whose last questions, about tools, were left unanswered.
        Returns whether the interview is closed now. What was not answered stays open for the Architect to ask."""
        row = self._interview(session)
        state = loads(row["state"])
        if row["status"] == "open" and state.get("main_ended_by"):
            state.update(status="closed", ended_by=state["main_ended_by"])
            with self.store.tx():
                n = self.store.run("UPDATE discovery_interviews SET state = ?, status = 'closed', turn = turn + 1, updated_at = ? "
                                   "WHERE tenant = ? AND session_id = ? AND turn = ?",
                                   (dumps(state), self.clock.now(), self.tenant, session, row["turn"]))
            return n == 1
        return row["status"] == "closed"

    def last_message(self, session: str) -> str:
        return loads(self._interview(session)["state"])["messages"][-1]["content"]

    def write_record(self, session: str) -> dict:
        row = self._interview(session)
        if row["record"]:
            return loads(row["record"])
        setup = loads(row["setup"])
        record = Interview.load(self._ai(setup), setup, loads(row["state"])).record()
        with self.store.tx():
            self.store.run("UPDATE discovery_interviews SET record = ?, updated_at = ? WHERE tenant = ? AND session_id = ?",
                           (dumps(record), self.clock.now(), self.tenant, session))
        return record

    # ---------------------------------------------------------------- 2. the map

    def build_map(self) -> dict:
        """Join every recorded interview into a new version of the map. Returns the team's view."""
        rows = self.store.all("SELECT session_id, setup, record FROM discovery_interviews WHERE tenant = ? AND record IS NOT NULL "
                              "ORDER BY started_at, session_id", (self.tenant,))
        if not rows:
            raise LookupError("no finished interviews to map")
        sessions = [{"id": r["session_id"], "department": loads(r["setup"])["person"]["department"],
                     "record": loads(r["record"])} for r in rows]
        company_map = Mapper(self._ai(), self._settled()).build(sessions)
        with self.store.tx():
            version = self._put("map", company_map)
            things, links = graph(company_map)
            for t in things:
                self.store.run("INSERT INTO discovery_things (tenant, map_version, thing_id, kind, name) VALUES (?, ?, ?, ?, ?)",
                               (self.tenant, version, t["id"], t["kind"], t["name"]))
            for k in links:
                self.store.run("INSERT INTO discovery_links (tenant, map_version, from_id, to_id, kind) VALUES (?, ?, ?, ?, ?)",
                               (self.tenant, version, k["from"], k["to"], k["kind"]))
        return company_map

    def _settled(self) -> dict[str, dict]:
        return (self._get("settled") or {}).copy()

    def settle(self, contradiction_id: str, viewer: Viewer, choice: int | None = None, answer: str = "") -> None:
        """A person says which answer was right. It takes effect the next time the map is built and diagnosed.

        ``choice`` is the index of the right value. With only ``answer`` (neither was right), the question closes
        but the numbers keep their range.
        """
        seen = self._visible(viewer)
        found = next((c for c in seen["contradictions"] + seen.get("maybe_same", []) if c["id"] == contradiction_id), None)
        if found is None:
            raise LookupError(f"no such contradiction: {contradiction_id}")
        if choice is None and not answer.strip():
            raise ValueError("say which value is right, or write the answer")
        if choice is not None and not 0 <= choice < len(found["values"]):
            raise ValueError("that is not one of the values")
        with self.store.tx():
            doc = self._settled()
            doc[contradiction_id] = {"choice": choice, "answer": remove_secrets(answer), "by": viewer.name, "at": self.clock.now()}
            self._put("settled", doc)

    # ---------------------------------------------------------------- 3. the problem list

    def diagnose(self) -> dict:
        found = Diagnoser(self._ai()).diagnose(self._need("map"), self._need("company")["hourly_cost"])
        found["map_version"] = self._version("map")
        self._put("problems", found)
        return found

    def pick(self, problem_id: str, viewer: Viewer) -> dict:
        """The owner picks what to automate. Returns the brief for the Architect."""
        if viewer.kind != "owner":
            raise NotAllowed("only the owner picks what to automate")
        found = self._need("problems")
        if found["map_version"] != self._version("map"):
            raise LookupError("the map has changed since this list was made; diagnose again first")
        problem = next((p for p in found["problems"] + found["not_enough_numbers"] if p["id"] == problem_id), None)
        if problem is None:
            raise LookupError(f"no such problem: {problem_id}")
        brief = architect_brief(self.tenant, self._need("company")["company"], self._need("map"), problem, viewer.name,
                                self.clock.now())
        no_names = self._no_names()
        for part in ("problem", "steps", "tech", "settle_first", "missing"):
            brief[part] = clean(brief[part], no_names)
        self._put("picked", brief, problem_id)
        return brief

    # ---------------------------------------------------------------- who sees what

    def _names(self) -> list[str]:
        info = self._need("company")
        return [p["name"] for p in info["people"]] + [info["company"]["nominated_by"].split(",")[0]]

    def _no_names(self):
        return name_remover(self._names())

    def _ai(self, setup: dict | None = None) -> Model:
        """The model with everyone's name hidden from it. One interview keeps one set of stand-ins, so the
        conversation the AI sees does not change from turn to turn."""
        return self.model.hiding(name_parts(self._names()), (setup or {}).get("stand_in_key"))

    def transcript(self, session: str, viewer: Viewer) -> list[dict]:
        if viewer.kind != "team":
            raise NotAllowed("full conversations are read only by the Devil.ai team")
        return loads(self._interview(session)["state"])["messages"]

    def release_flag(self, flag_id: str, viewer: Viewer) -> None:
        """A safety, fraud or harassment report reaches the owner only after our team has read it."""
        if viewer.kind != "team":
            raise NotAllowed("only the Devil.ai team releases a report")
        if flag_id not in {f["id"] for f in self._need("map")["flags"]}:
            raise LookupError(f"no such report: {flag_id}")
        self._put("released_flag", {"id": flag_id, "by": viewer.name}, flag_id)

    def _visible(self, viewer: Viewer) -> dict:
        m = self._need("map")
        for o in m["operations"]:
            o["may_reveal_who"] = bool(o["one_teller"] and o["pain_points"])
        if viewer.kind == "team":
            return m
        ops = [o for o in m["operations"] if viewer.kind == "owner" or viewer.department in o["departments"]]
        ids = {o["id"] for o in ops}
        flags = []
        if viewer.kind == "owner":
            flags = [f for f in m["flags"] if self._get("released_flag", f["id"])]
        seen = {
            "operations": ops,
            "handoffs": [h for h in m["handoffs"] if h["from"] in ids or h["to"] in ids],
            "contradictions": [c for c in m["contradictions"] if c["operation"] in ids or c.get("other_operation") in ids],
            "flags": flags,
        }
        if viewer.kind == "owner":  # what the company pays is not for every department
            seen["tech"] = m.get("tech", {"tools": [], "settled": []})
        return clean(_without(seen, {"sources", "one_teller", "may_reveal_who", "also_called"}), self._no_names())

    def see_map(self, viewer: Viewer) -> dict:
        return self._visible(viewer)

    def see_problems(self, viewer: Viewer) -> dict:
        found = self._need("problems")
        if viewer.kind == "team":
            return found
        if viewer.kind == "head":
            for k in ("problems", "not_enough_numbers"):
                found[k] = [p for p in found[k] if viewer.department in p["departments"]]
            if found["suggested_start"] not in {p["id"] for p in found["problems"]}:
                found["suggested_start"] = None
        return clean(found, self._no_names())


def _without(obj, keys: set[str]):
    if isinstance(obj, dict):
        return {k: _without(v, keys) for k, v in obj.items() if k not in keys}
    if isinstance(obj, list):
        return [_without(v, keys) for v in obj]
    return obj


