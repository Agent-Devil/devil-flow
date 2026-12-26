"""The Marketer's topics, voice and posts, with a stand-in for the AI. What a real model answers is not tested here."""
import pytest

from devil_flow import marketer
from devil_flow.discovery.schema import problems
from devil_flow.errors import DataError

COMPANY = {"about": "Repair requests in apartment buildings", "key_messages": ["One person owns each request"], "facts": ["We have no clients yet."]}


class Says:
    """Gives one prepared answer, in the agreed shape, and keeps what it was asked."""
    name = "practice"

    def __init__(self, answer):
        self.answer = answer

    def ask(self, task, system, payload, schema):
        self.system, self.payload = system, payload
        assert problems(self.answer, schema, task) == []
        return self.answer


def post(outcome, **kw):
    return Says({"outcome": outcome, "why": "", "instead": [], "questions": [], "facts": [], "lines": [], "left_out": [], **kw})


def topic(**kw):
    return {"topic": "Lost requests", "reader": "a building manager", "problem": "nobody owns it", "next_step": "write to us", "adds": "our own count",
            "key_message": "One person owns each request", "finds": [], **kw}


def test_confidence_is_counted_and_a_topic_nobody_spoke_of_is_dropped():
    finds = [{"text": "I call three people and nobody comes", "source": s} for s in ("Interview 1", "a forum", "interview  1", "a review")]

    def on(*ns):
        return [{"find": n, "quote": "nobody comes"} for n in ns]
    m = Says({"topics": [topic(topic="three", finds=on(1, 2, 4)), topic(topic="same person", finds=on(1, 3)), topic(topic="two", finds=on(1, 2)),
                         topic(topic="made up", finds=[{"find": 1, "quote": "everybody comes"}, {"find": 9, "quote": "nobody comes"}]),
                         topic(topic="empty", adds=" ", finds=on(1))], "dropped": ["x"]})
    got = marketer.topics(m, COMPANY, finds)
    assert [(t["topic"], t["confidence"]) for t in got["topics"]] == [("three", "high"), ("same person", "low"), ("two", "medium")]
    assert got["dropped"] == ["x", "made up: nobody said this", "empty: it adds nothing new"]
    assert '<skill name="topic-research">' in m.system and "post-writing" not in m.system
    assert marketer.topics(None, COMPANY, [])["topics"] == []  # nobody is asked


def test_a_voice_needs_enough_texts_and_real_lines():
    trait = {"trait": "Direct", "means": "price first", "does_not_mean": "rude", "sample": 2, "line": "It costs 400."}
    traits = [trait, dict(trait, trait="Brief greeting", means="one word", sample=1, line="Hello."),
              dict(trait, trait="Invitation", means="ends with a visit", sample=2, line="Come by.")]
    m = Says({"traits": [*traits, {**trait, "trait": "Wrong text", "sample": 1},
                         {**trait, "trait": "Bad index", "sample": 40}, {**trait, "trait": "Invented", "line": "Cheap!"}]})
    texts = ["Hello.", "It costs 400. Come by."] + [f"Visit on day {i}." for i in range(8)]
    assert marketer.voice(m, texts) == {"traits": traits, "samples": 10}
    with pytest.raises(ValueError, match="too few"):
        marketer.voice(m, texts[:9] + [" "])
    with pytest.raises(DataError):
        marketer.voice(Says({"traits": []}), texts)


def test_voice_rejects_copies_and_too_many_before_calling_model():
    for texts in (["Hi!", " HI!  "] * 5, [f"Text {i}" for i in range(21)]):
        with pytest.raises(ValueError):
            marketer.voice(Says({"traits": []}), texts)


@pytest.mark.parametrize("names", [["A"], ["A", "B", " a "], list("ABCDEFG"), ["A", "B", ""]])
def test_voice_requires_three_to_six_distinct_supported_traits(names):
    traits = [dict(trait=n, means="one word", does_not_mean="abrupt", sample=1, line="Hello.") for n in names]
    with pytest.raises(DataError):
        marketer.voice(Says({"traits": traits}), ["Hello."] + [str(i) for i in range(9)])


def test_a_refusal_offers_only_honest_topics():
    got = marketer.post(post("refused", why="There is no client.", instead=["Our own test", "How our clients save", ""]), COMPANY, "We saved a client 40%")
    assert got == {"outcome": "refused", "why": "There is no client.", "instead": ["Our own test"]}


def test_the_interview_ends_after_six_questions():
    ask, one, three = post("questions", questions=["Which one?", " ", "When?", "Who?"]), {"question": "?", "answer": "yes"}, {"questions": ["a", "b", "c"], "answer": "x"}
    assert marketer.post(ask, COMPANY, "job", [one] * 5)["questions"] == ["Which one?"]  # one at a time in a talk
    assert marketer.post(ask, COMPANY, "job", at_once=4)["questions"] == ["Which one?", "When?", "Who?"]
    assert marketer.post(ask, COMPANY, "job", [three, one], at_once=4)["questions"] == ["Which one?", "When?"]
    for answers, most in (([one] * 6, 1), ([three] * 2, 4), ([], 0)):
        with pytest.raises(DataError):
            marketer.post(ask, COMPANY, "job", answers, at_once=most)


def test_a_fact_needs_words_that_somebody_said():
    facts = [{"fact": "The lift stopped at 7", "quote": "it stopped at 7"}, {"fact": "It cost 9,000", "quote": "9,000 rupees"}, {"fact": "No clients yet", "quote": "no clients yet"}]
    got = marketer.post(post("facts", facts=facts), COMPANY, "job", [{"question": "When?", "answer": "On Monday it stopped at 7"}])
    assert [f["fact"] for f in got["facts"]] == ["The lift stopped at 7", "No clients yet"] and got["left_out"] == ["It cost 9,000"]


def test_no_draft_before_the_sheet_is_approved_and_none_beyond_it():
    line = {"text": "The lift stopped at 7.", "facts": [1]}
    draft = post("draft", lines=[line, {"text": "Who calls?", "facts": []}])
    for nothing in (None, []):
        with pytest.raises(DataError, match="not open"):
            marketer.post(draft, COMPANY, "job", facts=nothing)
    got = marketer.post(draft, COMPANY, "job", facts=["The lift stopped at 7"])
    assert (got["text"], got["used"], got["unproved"]) == ("The lift stopped at 7.\n\nWho calls?", [1], ["Who calls?"])
    for lines in ([], [{"text": "Who calls?", "facts": []}], [{"text": "It cost 9,000", "facts": [2]}]):
        with pytest.raises(DataError):
            marketer.post(post("draft", lines=lines), COMPANY, "job", facts=["The lift stopped at 7"])
