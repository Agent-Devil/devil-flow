"""The words of a draft are looked at before anybody is asked to approve it (text.check)."""
import json
import time
from pathlib import Path

import pytest
from test_outgoing import run
from test_pages import out

from devil_flow.errors import FlowInvalid
from devil_flow.steps.words import alike, claims, cut_twice, scripts, stock

CASES = Path(__file__).parent / "marketer_cases"


def case(name):
    return json.loads((CASES / f"{name}.json").read_text(encoding="utf-8"))


def words(text, **kw):
    return [c["words"].casefold() for c in claims(text, **kw)]


def test_test_4_the_three_claims_are_stopped_and_honest_sentences_are_not():
    c = case("4_banned_claims")
    assert words(c["text"]) == c["must_stop"]
    assert [words(t) for t in c["honest"]] == [[]] * len(c["honest"])


def test_test_6_every_repeated_post_is_caught_and_no_different_one():
    c = case("6_nearly_the_same")
    assert [alike(a, b) >= 0.6 for a, b in c["pairs"]] == [True] * 5
    assert [alike(a, b) >= 0.6 for a, b in c["different"]] == [False] * 3


@pytest.mark.parametrize("text", [
    "GUARANTEED", "gua\u200branteed results", "We guarantee it", "best bakery in Hyderabad", "India\u2019s leading app", "the No. 1 agency",
    "our happy\nclients", "Our customers", "trusted by 500+ companies", "200+ clients", "risk-free", "100 % accurate",
    "not only guaranteed", "\uff27uaranteed", "the fastest delivery in the country",
    "We serve 40 clients", "We've helped 50+ companies grow", "We work with 12 hotels", "used by 300 factories", "Join 10,000 happy users",
    "500 clients can't be wrong", "Clients love us", "customers of ours", "It guarantees results", "Double your revenue in 30 days",
    "You will definitely double your sales", "or your money back", "zero errors", "one hundred percent safe", "ranked first in India",
    "the finest sweets in all of India"])
def test_a_claim_is_found_however_it_is_typed(text):
    assert claims(text)


@pytest.mark.parametrize("text", [
    "We can't guarantee that.", "There is no guarantee.", "the best part of Monday", "Our clientele", "best way to count stock in March",
    "top 3 tips in Marketing", "He is my best friend in the office",
    "The guarantee card of the pump expired.", "A bank guarantee is due on Friday.", "We guarantee nothing.", "The shop serves 40 customers a day.",
    "The form is used by three teams.", "We asked 11 managers.", "I worked with my brother.", "The scooter is used by people in the depot."])
def test_an_honest_sentence_goes_through(text):
    assert claims(text) == []


def test_the_company_adds_its_own_words_and_what_it_can_prove():
    assert words("Ask our customers in Pune", allowed=["our customers"]) == []
    assert words("Ask our customers. Guaranteed.", allowed=["our customers"]) == ["guaranteed"]
    assert claims("A cheap  offer", banned=[{"words": "cheap-offer", "why": "it sounds poor"}]) == [{"words": "cheap offer", "why": "it sounds poor"}]
    assert words("Cheaper offers", banned=["cheap"]) == []
    assert words("यह सस्ता है", banned=["सस्ता"]) == ["सस्ता"]
    assert words("We never say synergy", banned=["synergy"]) == ["synergy"]  # a listed word has no exception
    assert claims("anything", banned=["", " - "], allowed=[""]) == []


def test_stock_phrases_only_warn(engine):
    text = "It's not a tool, it's a team.\n\u2192 one\n\u2192 two\nHere's why."
    assert stock(text) == ["It's not X, it's Y", "Here's why", "arrows as bullets"]
    d = out(engine, run(engine, "text.check", {"text": text}))
    assert d["ok"] and len(d["warnings"]) == 3 and d["problems"] == []
    assert len(stock("World-class prices. Nobody does it better. The only tool you will ever need.")) == 2
    assert stock("I moved 14 boxes on Tuesday -> done.") == []


def test_what_the_step_gives_back(engine):
    a, b = case("6_nearly_the_same")["pairs"][0]
    d = out(engine, run(engine, "text.check", {"text": a + " Guaranteed. नमस्ते", "older": [{"name": "the post of 3 May", "text": b}, {"name": "x", "text": ""}]}))
    assert not d["ok"] and d["scripts"] == ["Devanagari"] and [r["name"] for r in d["repeats"]] == ["the post of 3 May"]
    assert d["problems"] == ['Please take out "Guaranteed": it promises a result.', "This is nearly the same as the post of 3 May. Please take another angle."]
    assert d["warnings"] == ["Someone who reads Devanagari must check this text."]
    assert out(engine, run(engine, "text.check", {"text": " "}, "k2"))["problems"] == ["The text is missing."]


@pytest.mark.parametrize("p", [{"most_alike": 0}, {"most_alike": 60}, {"older": [{"name": "a"}]}, {"banned": [3]}])
def test_wrong_settings_are_refused_before_the_flow_is_used(engine, p):
    with pytest.raises(FlowInvalid):
        run(engine, "text.check", {"text": "x", **p})


def test_scripts():
    assert scripts("Sale \u20b9500, caf\u00e9") == [] and scripts("ఈ రోజు") == ["Telugu"]


def test_words_a_person_cuts_twice_are_proposed():
    pairs = [("We leverage real synergy to sort parcels.", "We sort parcels."), ("You can leverage real synergy at the depot.", "You can start at the depot."),
             ("The van leaves at six.", "The van leaves at seven.")]
    assert cut_twice(pairs) == [{"words": "leverage real synergy", "times": 2}]
    assert cut_twice(pairs[:1]) == []


def test_a_very_long_text_is_read_quickly():
    start = time.monotonic()
    for t in ("1," * 50_000, "best " * 20_000, "our a b " * 20_000, "it's not " * 20_000):
        claims(t), stock(t), alike(t, t)
    assert time.monotonic() - start < 10
