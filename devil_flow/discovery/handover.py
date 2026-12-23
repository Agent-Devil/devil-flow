"""Moves the work from one agent to the next, so nobody has to carry it by hand.

    interview ends -> its record is written
    (our team looks at the records, then asks for the map and the problem list: ask_for_list)
    owner picks a problem -> the Architect starts on it
    the Architect has questions -> the wingman asks staff -> the answers go back, for as many rounds as it takes
    (a person on the company's list approves the draft: ArchitectDesk.approve)

Two steps stay with a person on purpose: staff are promised that the map is reviewed, and nothing goes live without approval.

It works only for clients that were set up with ``Handover.set_up``, because it calls Claude, which costs money. The
Architect waits until the client also has a company profile, which ``draft_profile`` prepares from the interviews. A step
that fails is tried again after 5 minutes, 15 minutes and 45 minutes. Then it waits for our team (``try_again``).
"""
from __future__ import annotations

import os

from ..architect.company import Company
from ..architect.core import Architect, job_from_brief
from ..architect.desk import ArchitectDesk
from ..engine import Engine
from ..store import loads
from .booking import Booking
from .profile import draft
from .service import Discovery, NotAllowed, Viewer

MINUTE = 60
TRIES = 4
BUSY = 60 * MINUTE  # a step another worker has started is left alone this long, in case that worker died
SETTLE = 10 * MINUTE  # people often add a line to their last answer
BY = "Devil.ai"  # who passed the answers on; no staff name is kept with them
_OVER = ("declined", "cannot_build", "failed_checks")
_STAGE = {"needs_answers": "questions", "ready_for_approval": "approval", "live": "live", "declined": "declined",
          "cannot_build": "cannot_build", "failed_checks": "failed_checks"}


class Handover:
    def __init__(self, engine: Engine, tenant: str, model=None, brain=None):
        """``model`` writes the records and ``brain`` drafts the flows. Without one, its steps wait."""
        self.engine, self.tenant, self.model, self.brain = engine, tenant, model, brain
        self.booking = Booking(engine, tenant)
        self.wingman = self.booking.wingman
        self.discovery = Discovery(engine.store, tenant, model, engine.clock)
        self.store, self.clock = self.discovery.store, engine.clock
        self.desk = ArchitectDesk(engine, Architect(brain))

    # ---------------------------------------------------------------- what our team does

    def set_up(self, profile: dict | None = None) -> None:
        """Turn this on for the client. ``profile`` is the company file the Architect works from (see architect/company.py).
        Without one the interviews are written up and the problem list can be made; the Architect waits."""
        if profile is None:
            profile = self._profile()
        else:
            Company(profile, self.engine.registry)  # refuses a wrong one
        self.discovery._put("handover", {"profile": profile})

    def draft_profile(self) -> tuple[dict, list[str]]:
        """(a company profile filled in from the interviews, what a person still has to add). Nothing is saved: our team
        completes it and hands it to ``set_up``. What is in the current profile stays."""
        d = self.discovery
        return draft(d._need("company"), d._need("map"), d._no_names(), self._profile())

    def _profile(self) -> dict | None:
        return (self.discovery._get("handover") or {}).get("profile")

    def company(self) -> Company:
        return Company(self.discovery._need("handover")["profile"], self.engine.registry)

    def try_again(self, job: str) -> None:
        """Start a stuck step again. ``job`` is the name ``progress`` gives it."""
        if not self.discovery._get("handover_job", job):
            raise LookupError(f"no such step: {job}")
        self.discovery._put("handover_job", {"tries": 0, "next_at": 0}, job)

    def ask_for_list(self, by: str) -> None:
        """Have the worker build the map and the problem list from every record there is now. It takes a few minutes."""
        self.discovery._need("handover")
        if not any(r["written"] for r in self._interviews()):
            raise LookupError("no interview has been written up yet")
        if self.list_wanted() and not (self.discovery._get("handover_job", "list") or {}).get("stuck"):
            return  # already on its way
        self.discovery._put("list_wanted", {"by": by, "wanted": True, "at": self.clock.now()})
        self.discovery._put("handover_job", {"tries": 0, "next_at": 0}, "list")

    def list_wanted(self) -> bool:
        return bool((self.discovery._get("list_wanted") or {}).get("wanted"))

    # ---------------------------------------------------------------- one round, called by the worker

    def run(self) -> int:
        """Do everything that is ready. Returns how many steps were done."""
        done = 0
        if self.model:
            for r in self._interviews():
                if r["status"] == "closed" and not r["written"]:
                    done += self._try(f"record:{r['session_id']}", self.discovery.write_record, r["session_id"])
            if self.list_wanted():
                done += self._try("list", self._make_list)
        if self.brain and self._profile():
            for problem_id, brief in self._picked().items():
                p = self._proposal(problem_id)
                if p is None:
                    done += self._try(f"draft:{problem_id}", self._ask, problem_id, brief)
                elif p["status"] == "needs_answers":
                    rows = self._questions(p, problem_id)
                    if all(r["status"] == "answered" and r["updated_at"] <= self.clock.now() - SETTLE for r in rows):
                        done += self._try(self._round(p), self._answer, p)
        return done

    def _make_list(self) -> None:
        self.discovery.build_map()
        self.discovery.diagnose()
        self.discovery._put("list_wanted", {"wanted": False})

    def _ask(self, problem_id: str, brief: dict) -> None:
        job, settle_first = job_from_brief(brief)
        p = self.desk.ask(self.tenant, job, self.company(), brief["chosen_by"], settle_first, tech=brief["tech"], source=problem_id)
        if p["status"] == "needs_answers":
            self._questions(p, problem_id)

    def _answer(self, p: dict) -> None:
        asked = [q["question"] for q in p["design"]["questions"]]
        if set(asked) <= {a["question"] for a in p["answers"]}:
            raise Stuck("the Architect asked only what was already answered")
        p = self.desk.answer(self.tenant, p["proposal_id"], self.wingman.answers(p["proposal_id"], asked), self.company(), BY)
        if p["status"] == "needs_answers":
            self._questions(p, p["source"])

    def _questions(self, p: dict, problem_id: str) -> list[dict]:
        """This round's questions, sent out if they were not yet."""
        asked = {q["question"] for q in p["design"]["questions"]}
        return [r for r in self.wingman.for_proposal(p, problem_id) if r["question"] in asked]

    # ---------------------------------------------------------------- trying, and trying again

    def _try(self, job: str, work, *args) -> int:
        with self.booking._locked():  # the claim is saved before the slow call, so two workers never do the same step
            state = self.discovery._get("handover_job", job) or {"tries": 0, "next_at": 0}
            if state.get("stuck") or state["next_at"] > self.clock.now():
                return 0
            tries = state["tries"] + 1
            self.discovery._put("handover_job", {"tries": tries, "next_at": self.clock.now() + BUSY}, job)
        try:
            work(*args)
            self.discovery._put("handover_job", {"tries": 0, "next_at": 0}, job)
            return 1
        except Exception as e:  # noqa: BLE001 - one step that fails must not hold up the others
            stuck = tries >= TRIES or isinstance(e, Stuck)
            self.discovery._put("handover_job", {"tries": tries, "next_at": self.clock.now() + 5 * MINUTE * 3 ** (tries - 1),
                                                 "stuck": stuck, "error": str(e)[:300] or type(e).__name__}, job)
            print(f"handover {self.tenant} {job}: {type(e).__name__}", flush=True)  # the text may hold a client's data
            return 0

    @staticmethod
    def _round(p: dict) -> str:
        return f"answers:{p['proposal_id']}:{len(p['events'])}"

    # ---------------------------------------------------------------- where things stand

    def progress(self, viewer: Viewer) -> dict:
        """From the end of the interviews to a running flow. For who is booked or stuck before that, see Booking.overview.

        {"interviews": {finished, records_written}, "map": {made, new_records}, "problems": {made, up_to_date},
         "picked": [{problem_id, name, stage, proposal_id, flow, cases, questions_open}]}

        stage: drafting, questions, approval, live, declined, cannot_build, failed_checks or stuck.
        Our team also gets "stuck" ([{job, error}] for ``try_again``), "profile" (whether the Architect has the company
        profile it needs) and each picked problem's "questions".
        """
        if viewer.kind == "head":
            raise NotAllowed("department heads do not see this")
        team = viewer.kind == "team"
        talks = [r for r in self._interviews() if r["status"] == "closed"]
        made = self.store.one("SELECT MAX(created_at) AS t FROM discovery_docs WHERE tenant = ? AND kind = 'map'", (self.tenant,))["t"]
        found = self.discovery._get("problems")
        stuck = {r["doc_id"]: r["doc"]["error"] for r in self._docs("handover_job") if r["doc"].get("stuck")}
        out = {
            "interviews": {"finished": len(talks), "records_written": sum(r["written"] for r in talks)},
            "map": {"made": made is not None, "new_records": sum(r["written"] and (made is None or r["updated_at"] > made) for r in talks)},
            "problems": {"made": found is not None,
                         "up_to_date": found is not None and found["map_version"] == self.discovery._version("map")},
            "picked": [self._stands(problem_id, brief, stuck, team) for problem_id, brief in self._picked().items()],
        }
        if team:
            out["stuck"] = [{"job": j, "error": e} for j, e in stuck.items()]
            out["profile"] = bool(self._profile())
        return out

    def _stands(self, problem_id: str, brief: dict, stuck: dict[str, str], team: bool) -> dict:
        p = self._proposal(problem_id)
        out = {"problem_id": problem_id, "name": brief["problem"]["name"], "stage": "drafting",
               "proposal_id": p and p["proposal_id"], "flow": None, "cases": 0, "questions_open": 0}
        rows = []
        if p:
            out["stage"] = _STAGE[p["status"]]
            asked = {q["question"] for q in p["design"]["questions"]} if p["status"] == "needs_answers" else set()
            rows = [r for r in self.wingman.questions(p["proposal_id"]) if r["question"] in asked]
            out["questions_open"] = sum(r["status"] != "answered" for r in rows)
            if p["status"] == "live":
                out["flow"] = p["published"]["flow"]
                out["cases"] = self.store.one("SELECT COUNT(*) AS n FROM cases WHERE tenant = ? AND flow_id = ?",
                                              (self.tenant, out["flow"]))["n"]
        if (self._round(p) if p else f"draft:{problem_id}") in stuck:
            out["stage"] = "stuck"
        if team:
            out["questions"] = [{k: r[k] for k in ("question_id", "question", "status", "person_id", "why")} for r in rows]
        return out

    def _interviews(self) -> list[dict]:
        return [{**r, "written": bool(r["written"])} for r in self.store.all(
            "SELECT session_id, status, updated_at, CASE WHEN record IS NULL THEN 0 ELSE 1 END AS written "
            "FROM discovery_interviews WHERE tenant = ? ORDER BY started_at, session_id", (self.tenant,))]

    def _docs(self, kind: str) -> list[dict]:
        """The newest version of every document of one kind, in the order they were first made."""
        newest: dict[str, dict] = {}
        for r in self.store.all("SELECT doc_id, doc FROM discovery_docs WHERE tenant = ? AND kind = ? ORDER BY created_at, version",
                                (self.tenant, kind)):
            newest[r["doc_id"]] = r
        return [{"doc_id": k, "doc": loads(r["doc"])} for k, r in newest.items()]

    def _picked(self) -> dict[str, dict]:
        return {r["doc_id"]: r["doc"] for r in self._docs("picked")}

    def _proposal(self, problem_id: str) -> dict | None:
        """The newest proposal for a picked problem. One that is over does not count once the owner has picked again."""
        p = next((p for p in self.desk.list(self.tenant) if p.get("source") == problem_id), None)
        if p and p["status"] in _OVER and self._picked()[problem_id]["chosen_at"] > p["events"][-1]["at"]:
            return None
        return p


class Stuck(Exception):
    """Trying again would not help; a person has to look."""


# -------------------------------------------------------------------- the worker's side

def tick(engine: Engine, model, brain) -> int:
    """One round for every client that was set up."""
    done = 0
    for r in engine.store.all("SELECT DISTINCT tenant FROM discovery_docs WHERE kind = 'handover'"):
        try:
            done += Handover(engine, r["tenant"], model, brain).run()
        except Exception as e:  # noqa: BLE001 - one client's problem must not hold up the others
            print(f"handover {r['tenant']}: {type(e).__name__}", flush=True)
    return done


def claude() -> tuple | None:
    """(model, brain) with real Claude if this server has a key, else None: then nothing is handed over."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    from ..architect.brain import ClaudeBrain
    from .llm import ClaudeModel
    return ClaudeModel(), ClaudeBrain()
