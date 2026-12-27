"""Regression tests for the topic filter. No live model or customer data."""
import pytest

from devil_flow import marketer


def suggest(sources, *, approved=("One owner",), message="One owner"):
    class PreparedAnswer:
        def ask(self, task, system, payload, schema):
            assert task == "topics"
            return {"topics": [{
                "topic": "Unassigned calls", "reader": "office manager",
                "problem": "missed calls", "next_step": "check the rota",
                "adds": "a sample rota", "key_message": message,
                "finds": [{"find": i, "quote": "missed calls"}
                          for i in range(1, len(sources) + 1)]
            }], "dropped": []}
    return marketer.topics(PreparedAnswer(), {"key_messages": list(approved)},
                           [{"source": s, "text": "missed calls"} for s in sources])


@pytest.mark.parametrize("blank", ["", "   ", None])
def test_unnamed_evidence_cannot_raise_confidence(blank):
    result = suggest(["Buyer A", "Buyer B", blank])
    assert result["topics"][0]["confidence"] == "medium"
    assert [q["find"] for q in result["topics"][0]["finds"]] == [1, 2]


def test_only_unnamed_evidence_needs_a_source():
    result = suggest([" "])
    assert not result["topics"] and "source" in result["dropped"][0]


@pytest.mark.parametrize("approved,message", [
    (["One owner"], "Get rich"), ([], "One owner"), (["  "], "")
])
def test_missing_or_unapproved_message_is_not_used(approved, message):
    result = suggest(["Buyer A"], approved=approved, message=message)
    assert not result["topics"] and "message" in result["dropped"][0]


def test_match_ignores_case_and_spacing_but_returns_company_copy():
    result = suggest([" Buyer A", "buyer   a"], message=" ONE  OWNER ")
    assert result["topics"][0]["confidence"] == "low"
    assert result["topics"][0]["key_message"] == "One owner"
