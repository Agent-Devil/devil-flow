"""The desk: saves each proposal, and publishes a draft only when a named person approves exactly what they saw."""
from __future__ import annotations

import datetime as dt
import hashlib
import uuid

from .. import designs
from ..flow import canonical
from ..learning import ReleaseBlocked, release
from ..store import SHARED, dumps, loads
from ..tech import open_questions
from .company import Company
from .core import Architect, inspect
from .render import step_lines

# outcome of a design -> status of the proposal
STATUS = {"questions": "needs_answers", "cannot_build": "cannot_build", "draft": "ready_for_approval",
          "failed": "failed_checks"}
REMEMBER = 180 * 86400  # answers about the company's tools are used again for this long; tools and prices change


class DeskError(ValueError):
    """The action is not allowed; the message says why in plain words."""


def fingerprint(flow: dict) -> str:
    return hashlib.sha256(canonical(flow).encode()).hexdigest()[:16]


class ArchitectDesk:
    def __init__(self, engine, architect: Architect):
        self.engine = engine
        self.architect = architect

    # ------------------------------------------------------------------------------------ making proposals

    def ask(self, tenant: str, job: str, company: Company, by: str, settle_first: list[str] | None = None,
            answers: list[dict] | None = None, tech: dict | None = None, source: str | None = None) -> dict:
        """tech: what the interviews found out about the company's tools (``brief["tech"]`` from the Diagnoser).
        source: what the job came from, such as the id of the problem the owner picked."""
        now = self.engine.clock.now()
        answers = [*(answers or []), *self._known(tenant, company.tech if tech is None else tech, answers or [])]
        p = {"proposal_id": f"prop_{uuid.uuid4().hex[:16]}", "tenant": tenant, "job": job, "asked_by": by, "source": source,
             "settle_first": settle_first or [], "answers": answers, "tech": tech, "feedback": [], "events": [], "created_at": now}
        return self._design(p, company, "asked", by, last=None)

    def _known(self, tenant: str, tech: dict, given: list[dict]) -> list[dict]:
        """Answers this client already gave about its tools for an earlier job, so nobody is asked the same thing twice.
        Only the fixed questions about tech, never one about the work itself. The newest answer wins, and it says when it
        was given, so the Architect and the person reading the draft can see that it is not fresh."""
        wanted = {q["question"] for q in open_questions(tech)} - {a["question"] for a in given}
        oldest, out = _day(self.engine.clock.now() - REMEMBER), {}
        for p in self.list(tenant) if wanted else []:  # newest first
            for a in reversed(p["answers"]):
                q, when = a["question"], a.get("said_on") or _day(p["created_at"])
                if q in wanted and q not in out and when >= oldest and _is_answer(a.get("answer")):
                    out[q] = {"question": q, "answer": a["answer"], "said_on": when}
        return list(out.values())

    def answer(self, tenant: str, proposal_id: str, answers: list[dict], company: Company, by: str) -> dict:
        """answers: [{question, answer}] for the questions the proposal asked."""
        p = self._open(tenant, proposal_id, {"needs_answers"})
        asked = {q["question"] for q in p["design"]["questions"]}
        for a in answers:
            if a["question"] not in asked:
                raise DeskError(f"this question was not asked: {a['question']}")
        p["answers"] += [{"question": a["question"], "answer": a["answer"]} for a in answers]
        return self._design(p, company, "answered", by, last=None)

    def revise(self, tenant: str, proposal_id: str, change: str, company: Company, by: str) -> dict:
        """Ask for a change in plain words. The draft is redone and checked again from the start."""
        p = self._open(tenant, proposal_id, {"ready_for_approval", "failed_checks", "cannot_build"})
        p["feedback"].append(change)
        return self._design(p, company, "asked for a change", by, last=p["design"]["reply"])

    def _design(self, p: dict, company: Company, what: str, by: str, last: dict | None) -> dict:
        d = self.architect.design(p["job"], company, p["answers"], p["feedback"], last, p["settle_first"],
                                  prefix=p["tenant"], secrets=self.engine.secrets.values(p["tenant"]), tech=p.get("tech"))
        if d["outcome"] == "draft":
            d["flow"]["flow"] = self._free_id(p["tenant"], d["flow"]["flow"])
        p["design"] = d
        p["status"] = STATUS[d["outcome"]]
        p["fingerprint"] = fingerprint(d["flow"]) if d["outcome"] == "draft" else None
        p["setup_needed"] = company.setup_needed(set(d["uses"]), self.engine.secrets.names(p["tenant"]))
        return self._save(p, what, by)

    def _free_id(self, tenant: str, flow_id: str) -> str:
        """Never the id of a flow this client can already run: a draft must not replace something running."""
        n, candidate = 1, flow_id
        while self.engine.store.scoped(tenant).one(
                "SELECT 1 AS x FROM flows WHERE flow_id = ? AND tenant IN (?, ?)", (candidate, tenant, SHARED)):
            n += 1
            candidate = f"{flow_id[:44]}_{n}"
        return candidate

    # ------------------------------------------------------------------------------------ deciding

    def approve(self, tenant: str, proposal_id: str, seen: str, company: Company, by: str, note: str = "") -> dict:
        """Publish the draft as this client's own private flow. ``seen`` is the fingerprint of the draft the person looked at.

        The caller must already know that ``by`` is who they say they are (login is the app's job).
        """
        p = self._open(tenant, proposal_id, {"ready_for_approval"})
        if by not in company.go_live_approvers:
            raise DeskError(f"{by} may not approve flows; ask {' or '.join(company.go_live_approvers)}")
        if by == p["asked_by"]:
            raise DeskError("the person who asked for a flow cannot also approve it; ask someone else on the list")
        flow, d = p["design"]["flow"], p["design"]
        if seen != fingerprint(flow):
            raise DeskError("the draft changed after you opened it; look at it again before approving")
        needed = company.setup_needed(set(d["uses"]), self.engine.secrets.names(tenant))
        if needed:
            raise DeskError("not connected yet: " + "; ".join(needed))
        # the step library or the company may have changed since the draft was made
        problems = inspect(flow, company, d["trigger_example"], d["person_enters"])["problems"]
        if problems:
            raise DeskError("the draft no longer passes the checks: " + "; ".join(problems))
        own = self.engine.for_tenant(tenant)
        with own.store.tx():
            if self._free_id(tenant, flow["flow"]) != flow["flow"]:
                raise DeskError("another flow with this name went live meanwhile; ask for the draft again")
            try:
                fid, version = release(own, flow, by=by)
            except ReleaseBlocked as e:
                raise DeskError("it gets past corrections wrong: " + "; ".join(e.problems)) from e
            p["status"], p["published"], p["setup_needed"] = "live", {"flow": fid, "version": version}, []
            designs.want(own, p, step_lines(flow, company), by)
            return self._save(p, "approved" + (f": {note}" if note else ""), by)

    def decline(self, tenant: str, proposal_id: str, by: str, reason: str) -> dict:
        p = self._open(tenant, proposal_id, set(STATUS.values()))
        p["status"] = "declined"
        return self._save(p, f"declined: {reason}", by)

    # ------------------------------------------------------------------------------------ storage

    def get(self, tenant: str, proposal_id: str) -> dict:
        row = self.engine.store.scoped(tenant).one(
            "SELECT status, body FROM architect_proposals WHERE tenant = ? AND proposal_id = ?", (tenant, proposal_id))
        if row is None:
            raise DeskError("no such proposal")
        return loads(row["body"])

    def list(self, tenant: str, status: str | None = None) -> list[dict]:
        sql, params = "SELECT body FROM architect_proposals WHERE tenant = ?", (tenant,)
        if status:
            sql, params = sql + " AND status = ?", params + (status,)
        return [loads(r["body"]) for r in self.engine.store.scoped(tenant).all(sql + " ORDER BY created_at DESC", params)]

    def _open(self, tenant, proposal_id, allowed: set[str]) -> dict:
        p = self.get(tenant, proposal_id)
        if p["status"] not in allowed:
            raise DeskError(f"this proposal is '{p['status']}', so that is not possible now")
        return p

    def _save(self, p: dict, what: str, by: str) -> dict:
        now = self.engine.clock.now()
        p["events"].append({"at": now, "by": by, "what": what, "status": p["status"]})
        store = self.engine.store.scoped(p["tenant"])
        with store.tx():
            n = store.run("UPDATE architect_proposals SET status = ?, body = ?, updated_at = ? "
                          "WHERE tenant = ? AND proposal_id = ?",
                          (p["status"], dumps(p), now, p["tenant"], p["proposal_id"]))
            if not n:
                store.run("INSERT INTO architect_proposals (proposal_id, tenant, status, body, created_at, updated_at) "
                          "VALUES (?, ?, ?, ?, ?, ?)",
                          (p["proposal_id"], p["tenant"], p["status"], dumps(p), p["created_at"], now))
        return p


def _day(at: float) -> str:
    return dt.datetime.fromtimestamp(at, dt.timezone.utc).date().isoformat()


def _is_answer(text) -> bool:
    """Someone else may know what one person did not, so "I don't know" is not kept."""
    said = " ".join(str(text or "").lower().replace("\u2019", "'").split()).strip(" .!")
    return bool(said) and not said.startswith(("i don't know", "i dont know", "don't know", "dont know", "not sure", "no idea"))
