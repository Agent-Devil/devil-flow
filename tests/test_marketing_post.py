"""One post from the wish to the approved words (flows/marketing_post.json). The AI is a stand-in: these tests prove the way, not the writing."""
import json

import pytest
from test_generic_flows import PEOPLE, load

from devil_flow import asks
from devil_flow.flow import parse_flow
from devil_flow.security import sign
from devil_flow.steps import marketer as step

FACTS = ["The lift in block C stopped at 7 am.", "Nine people wrote about it."]
GOOD = "The lift in block C stopped at 7 am. Nine people wrote about it."
CONFIG = {"people": PEOPLE, "contacts": {"ops": "+910000000015"}, "marketing": {
    "account_owner": "brand_manager", "language_reader": "ravi", "company": {"about": "Repair requests in apartment buildings", "facts": ["We have no clients yet."]}}}


def said(outcome, **kw):
    return {"outcome": outcome, "why": "", "instead": [], "questions": [], "facts": [], "lines": [], "left_out": [], **kw}


def draft(text):
    return said("draft", lines=[{"text": text, "facts": [1, 2]}])


SHEET = said("facts", facts=[{"fact": FACTS[0], "quote": "stopped at 7 am"}, {"fact": FACTS[1], "quote": "nine people wrote"}])
ASK = said("questions", questions=["What happened last?", "When?"])
ANSWER = "The lift in block C stopped at 7 am and nine people wrote about it"


@pytest.fixture
def go(engine, monkeypatch):
    class Go:
        replies, seen = [], []

        def start(self, *replies, **trigger):
            self.replies, self.seen = list(replies), []
            engine.publish(load("marketing_post"))
            self.cid, _ = engine.start_case("marketing_post", {"post_id": "M-1", "job": "Write about lost requests", "submitted_by": "asha", **trigger},
                                            tenant="c", config=CONFIG)
            engine.run_until_idle()
            return self

        def do(self, at, who="brand_manager", **fields):
            engine.complete_human(self.cid, at, fields, actor=who)
            engine.run_until_idle()

        def waiting(self):
            return [t["step_id"] for t in engine.tasks(self.cid) if t["status"] == "waiting"]

        def told(self):
            return [m["body"]["text"] for m in engine.outbox() if m["body"]["kind"] == "notice"]

        def question(self):
            [a] = engine.approvals(self.cid, "pending")
            return a

        def shown(self):
            """What the owner reads with the question."""
            [m] = [m["body"]["text"] for m in engine.outbox() if m["body"]["kind"] == "approval_request"]
            return m

        def decide(self, what="approve", note=None):
            a = self.question()
            engine.decide(a["approval_id"], a["approver"], what, sign(a["approval_id"], what), note=note)
            engine.run_until_idle()

    g = Go()

    def claude(ctx, model, system, user, schema, max_tokens=0):
        g.seen.append(json.loads(user))
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(g.replies.pop(0))}]}
    monkeypatch.setattr(step, "call_claude", claude)
    g.engine = engine
    return g


def test_from_the_wish_to_the_approved_words(go):
    go.start(ASK, ASK, SHEET, draft(GOOD))
    go.do("interview", answer=ANSWER)
    go.do("interview_more", answer="On Monday")
    assert [s["questions_at_most"] for s in go.seen] == [4, 2, 0]
    assert go.waiting() == ["agree"]  # nothing is drafted before the sheet is agreed
    go.do("agree", facts="\n".join(FACTS))
    assert go.seen[-1]["facts"] == [{"n": 1, "text": FACTS[0]}, {"n": 2, "text": FACTS[1]}]
    assert go.question()["approver"] == "brand_manager" and GOOD in go.shown()
    assert go.told() == []
    go.decide()
    assert go.engine.case(go.cid)["status"] == "completed"
    [told] = go.told()
    assert GOOD in told and "Nothing was posted" in told
    assert go.engine.state(go.cid).outputs["ready"]["text"] == GOOD


def test_a_result_that_never_happened_is_refused_and_an_honest_topic_offered(go):
    go.start(said("refused", why="No client is known.", instead=["Our own test"]), job="How we saved a client 40%")
    assert go.engine.case(go.cid)["status"] == "completed" and go.engine.approvals(go.cid) == []
    assert "No client is known." in go.told()[0] and "Our own test" in go.told()[0]


def test_a_banned_claim_or_a_made_up_number_never_reaches_the_owner(go):
    go.start(SHEET_WITHOUT_TALK, draft(GOOD + " Our clients love it."), draft(GOOD + " It took 45 minutes."))
    go.do("agree", facts="\n".join(FACTS))
    assert 'take out "Our clients"' in " ".join(go.seen[-1]["problems"]) and "Our clients" in go.seen[-1]["draft"]
    assert go.waiting() == ["edit"] and go.engine.approvals(go.cid) == []
    go.do("edit", text=GOOD + " Guaranteed.")
    assert go.engine.approvals(go.cid) == [] and "Guaranteed" in go.told()[0]


def test_what_the_owner_corrects_is_checked_and_then_approved(go):
    go.start(SHEET_WITHOUT_TALK, draft("Guaranteed."), draft("Guaranteed."))
    go.do("agree", facts="\n".join(FACTS))
    go.do("edit", text=FACTS[0])
    assert FACTS[0] in go.shown() and "Guaranteed" not in go.shown()
    go.decide("reject", note="Not now")
    assert "not approved" in go.told()[0] and "Not now" in go.told()[0]


@pytest.mark.parametrize("left", ["", " \n ", None])
def test_an_empty_fact_sheet_ends_with_a_word_to_who_asked(go, left):
    go.start(SHEET_WITHOUT_TALK)
    go.do("agree", facts=left)
    assert go.engine.case(go.cid)["status"] == "completed" and go.engine.approvals(go.cid) == []
    assert ["no fact was left" in t for t in go.told()] == [True]


def test_a_fact_only_the_owner_knows_is_named_in_the_question(go):
    go.start(SHEET_WITHOUT_TALK, draft("Guaranteed."), draft("Guaranteed."))
    go.do("agree", facts="\n".join(FACTS))
    go.do("edit", text=GOOD + " It was fixed in 45 minutes. Half of them wrote twice.")
    assert "No source for: 45. By approving you say that it is true." in go.shown() and "Code could not check:" in go.shown() and "half" in go.shown()
    go.decide()
    assert "45 minutes" in go.engine.state(go.cid).outputs["ready"]["text"]


def test_no_way_through_the_flow_ends_in_silence():
    """Every step that ends a case tells somebody."""
    d = load("marketing_post")
    ends = set(d["steps"]) - {e["from"] for e in d["edges"]}
    assert all(d["steps"][s]["type"] == "notify.message" for s in ends)
    for s in ("draft", "redraft"):
        assert {e["when"] for e in d["edges"] if e["from"] == s} == {f"={s}.outcome == 'draft'", f"={s}.outcome != 'draft'"}


@pytest.mark.parametrize("right", [True, False])
def test_a_text_in_an_indian_script_is_read_first(go, right):
    go.start(SHEET_WITHOUT_TALK, draft(GOOD + " लिफ्ट बंद थी"))
    go.do("agree", facts="\n".join(FACTS))
    assert go.waiting() == ["read"] and go.engine.approvals(go.cid) == []
    go.do("read", who="ravi", every_word_is_right=right, what_is_wrong="the second word")
    assert len(go.engine.approvals(go.cid, "pending")) == right
    assert right or "the second word" in go.told()[0]


def test_a_repeat_of_an_older_post_goes_back(go):
    go.start(SHEET_WITHOUT_TALK, draft(GOOD), draft("Here's why it matters. Who owns a request when the lift in block C stops? Nobody had decided."), older=[{"name": "post M-0", "text": GOOD}])
    go.do("agree", facts="\n".join(FACTS))
    assert "nearly the same as post M-0" in " ".join(go.seen[-1]["problems"]) and "Nobody had decided" in go.shown()
    assert """stock phrase: "Here's why\".""" in go.shown()  # the owner sees what code noticed, also on a phone


def test_the_screens_can_ask_for_every_answer():
    flow = parse_flow({**load("marketing_post"), "version": 1})
    got = {s: [(f["name"], f["kind"]) for f in asks.fields(flow, s) or []] for s in ("interview", "interview_more", "agree", "edit", "read")}
    assert [n for n, _ in got["interview"]] == ["answer"] and [n for n, _ in got["agree"]] == ["facts"] and [n for n, _ in got["edit"]] == ["text"]
    assert ("every_word_is_right", "yesno") in got["read"]


SHEET_WITHOUT_TALK = said("facts", facts=[{"fact": "No clients yet", "quote": "no clients yet"}])
