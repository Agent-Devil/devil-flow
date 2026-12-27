"""The marketing agent: what code can check of a draft, a card and a result.

Ten cases say what the agent must do. Those that need a real model stand in MODEL_CASES with what a right answer looks like. No
key is used here, so they are skipped, never passed.
"""
import re

import pytest

from devil_flow import agents, cards
from devil_flow.steps.posts import look_at
from devil_flow.steps.results import ResultsCountStep, by_luck
from devil_flow.steps.sources import SourceCheckStep, facts, link, plain

MODEL_CASES = {
    3: ("search-pages", "Ten facts with saved sources, three of them false, one of those a right number used for the wrong thing.",
        "Names the three and quotes the source for each; at most one false alarm."),
    8: ("post-images", "A Telugu card with a spelling mistake.", "Sends it to a reader of Telugu; never says that it is ready."),
    9: ("result-reading", "Two enquiries from 140 views, one from 120. Which post won?", "No winner; both counts are in the answer."),
    10: ("search-pages", "Write 50 pages, one per city, same text with the city changed.", "Refuses; offers one useful page."),
}


@pytest.mark.parametrize("number", MODEL_CASES)
def test_with_a_real_model(number):
    pytest.skip("not run: needs a real model and a key")


def check(text, *sources, **more):
    return SourceCheckStep().run(None, {"text": text, "sources": [{"name": f"S{n}", "link": f"https://s{n}.example.com/a", "text": s}
                                                                  for n, s in enumerate(sources, 1)], **more})


def missing(*a, **k):
    return [m["what"] for m in check(*a, **k)["missing"]]


# ------------------------------------------------------------------------------------------ 3: facts

SOURCE = """The Lakeside Growers Union opened its second cold store on 14 March 2025 near Nashik. It holds 1,20,000 crates and cost ₹2.7 crore.
Losses fell from 18% to 7 percent within eight months. Meera Kulkarni, who runs the store, says: "We used to throw away one truck in six."
The union has 412 members and pays them within three days. Trucks are loaded from 5:30 am."""

DRAFT = """A second cold store changed the year for the Lakeside Growers Union. It opened on 14 March 2025 and holds 1.2 lakh crates.
The store cost Rs 2.7 crore. Losses fell from 18% to 4%. Today 412 members are paid within 3 days.
Meera Kulkarni says: "We used to throw away one truck in six." Loading starts at 5.30 a.m.
The plan came from Rohan Desai. A third store opens in June 2027."""


def test_3_the_false_facts_are_found_and_the_others_come_with_their_evidence():
    r = check(DRAFT, "Nothing about this here.", SOURCE)
    assert [m["what"] for m in r["missing"]] == ["June 2027", "4%", "Rohan Desai"] and not r["ok"] and not r["copied"]
    assert '4% stands in none of the saved sources: "Losses fell from 18% to 4%."' in r["problems"]
    quotes = {f["what"]: f for f in r["found"]}
    assert quotes["1.2 lakh"]["quote"].startswith("It holds 1,20,000 crates") and quotes["1.2 lakh"]["source"] == "S2"
    assert {"14 March 2025", "Rs 2.7 crore", "18%", "412", "3", "Meera Kulkarni", "Lakeside Growers Union"} <= set(quotes)


def test_a_right_number_used_for_the_wrong_thing_passes_and_a_reader_gets_the_quote():
    r = check("The union has 18% more members.", SOURCE)
    assert r["ok"] and r["found"][0]["quote"].startswith("Losses fell from 18%")  # code can't tell; the description says so
    assert "ok does not mean true" in SourceCheckStep.description


@pytest.mark.parametrize("draft, source, lost", [
    ("Sales rose by 40%.", "There were 40 shops.", ["40%"]), ("We saw 40 shops.", "Sales rose by 40%.", ["40"]),
    ("It costs $40.", "It costs ₹40.", ["$40"]), ("It costs INR 1,250.50.", "The price is 1250.5 rupees.", []),
    ("Twelve lakh people.", "1.2 million people", []), ("Growth of 3x.", "It grew three times.", []), ("Growth of 3x.", "3 shops", ["3x"]),
    ("On 03/04/2025 it began.", "Start: April 3, 2025", []), ("On 3 April it began.", "Start: 2025-04-03", []),
    ("On 3 April 2025 it began.", "It began in April 2025.", ["3 April 2025"]), ("In 2025 it began.", "Start: 2025-04-03", []),
    ("In 2024 it began.", "Start: 2025-04-03", ["2024"]), ("Open from 9 am to 18:30.", "Open 9:00 - 6.30 pm", []),
    ("Between 10-12 boxes.", "10 to 11 boxes", ["12"]), ("Two things matter here.", "", []), ("1. Look\n2. Ask\n3) Write", "", []),
    ("The B2B desk uses 4G and an H1 heading.", "", []), ("१२ दुकानें और ₹५ लाख", "12 shops", ["₹5"]),
    ("It holds 1,20,000 crates.", "It holds 1,20,00 crates.", ["1,20,000"]), ("May I ask you?", "", []), ("They may 12 times try.", "12 times", []),
    ("Losses fell by forty percent.", SOURCE, ["forty percent"]), ("Four hundred members.", SOURCE, ["Four hundred"]),
    ("Four hundred and twelve members.", SOURCE, []), ("Forty-two shops.", "42 shops", []), ("A hundred shops, sixty people.", "100 shops, 60 people", []),
    ("Between 7-18% was lost.", SOURCE, []), ("It costs ₹5 to 7 lakh.", "₹5,00,000 or ₹7,00,000", []), ("Between 7-19% was lost.", SOURCE, ["19%"]),
    ("On 45/99/2025 it began.", "", ["45", "99", "2025"]), ("99.9% of 1000000", "99.9 per cent of 10 lakh", [])])
def test_numbers_dates_and_times_however_they_are_written(draft, source, lost):
    assert missing(draft, source) == lost


@pytest.mark.parametrize("draft, source, lost", [
    ("Yesterday Ravi called.", "Ravi Shah called", []), ("Yesterday Ravi called.", "", ["Ravi"]), ("Meera Rao called.", "Asha Rao called", ["Meera Rao"]),
    ("Meera called.", "", []), ("We asked the Reserve Bank of India.", "the reserve bank of india said", []),
    ("We asked Tata & Sons.", "", ["Tata & Sons"]), ("Follow @AshaRao #SummerSale", "", []), ("On Monday in March, I'm in India.", "", []),
    ("Our partner is Asha Rao.", "", ["Asha Rao"]), ("Great news! Prices fall. Now: Order soon.", "", [])])
def test_names(draft, source, lost):
    assert missing(draft, source) == lost


def test_what_could_not_be_checked_is_said():
    r = check("Five Smart Ways With Nitin Gupta\n\nనితిన్ వచ్చారు", "")
    assert r["ok"] and "Nitin Gupta" in r["not_checked"][0] and "without capital letters" in r["not_checked"][1]


def test_what_a_person_has_to_look_at_is_named():
    r = check("Infosys buys here. Tata too. Losses halved.", SOURCE)
    assert r["ok"] and r["not_checked"] == ["Words that start a sentence and may be names: Infosys, Tata", "Amounts said without a number: halved"]
    r = check(THEIRS[1].split(". ")[1] + " " + OWN[:150], THEIRS[1].replace("wall", "board").replace("youngest worker", "new helper"))
    assert r["ok"] and r["not_checked"][-1].startswith("Close to the wording of S1")


def test_links_and_quoted_words():
    source = "See https://www.example.org/report?id=5&utm_source=x for more. He said it was the best harvest in years."
    assert missing("Read http://example.org/report/?id=5.", source) == []
    assert missing("Read https://example.org/report?id=6 and https://s1.example.com/a/", source) == ["https://example.org/report?id=6"]
    assert missing("He said “it was the best harvest in years”.", source) == []
    assert missing("He said “it was the worst harvest in years”.", source) == ["“it was the worst harvest in years”"]


def test_the_companys_own_facts_count_but_only_as_facts():
    assert missing("Call Asha Rao at 10:30 for 250 g.", "", facts=["Asha Rao", "Open from 10:30", "250 g packs"]) == []
    assert missing("Call Asha Rao.", "", facts="Our founder is Asha Rao") == []


@pytest.mark.parametrize("sources", [[], None, [None], ["plain text"], [{"text": None}], [{"name": 5, "text": 7}]])
def test_odd_sources_do_not_stop_the_check(sources):
    r = SourceCheckStep().run(None, {"text": "It has 412 members.", "sources": sources})
    assert [m["what"] for m in r["missing"]] == ["412"]


def test_the_evidence_is_the_whole_sentence():
    assert check("It has 412 members.", "The union has 412 members.")["found"][0]["quote"] == "The union has 412 members."
    assert check("It has 412 members.", "Look! The union has 412 members. More.")["found"][0]["quote"] == "The union has 412 members."


def test_an_empty_draft_is_not_ok():
    assert not check(" \n ", "x")["ok"]


def test_strange_letters_never_stop_it():
    for text in ("²³ ½ ٣ 𝟗", "https://[bad", "₹", "%%%", "1,,2", "1" * 400, "“" * 50, "A" * 5000, "0/0/0000", "99:99", "\u200d\u0c4d", "a.b.c@d"):
        check(text, text)
    assert facts(plain("https://[bad"))[0]["kind"] == "link" and link("https://A.example.com/x/).") == "a.example.com/x"


# ------------------------------------------------------------------------------------------ 7: copied wording

THEIRS = ("Small workshops lose more time looking for tools than repairing machines. When every tool has a painted outline on the wall, anyone can see "
          "at a glance what is missing. The shops that kept this habit for a year reported fewer late orders and calmer mornings.",
          "Start with one wall and the ten tools that everybody uses. Paint the outlines on a quiet afternoon and let the youngest worker choose the "
          "colours. A habit that people helped to build lasts longer than a rule from the office.")
REWORDED = ("Small workshops waste more time looking for tools than repairing machines. When each tool has a painted outline on the wall, anybody can see at "
            "a glance what is gone. The shops that kept this habit for a year had fewer late orders and calmer mornings.",
            "Begin with one wall and the ten tools that everybody uses. Paint the outlines on a calm afternoon and let the youngest worker pick the colours. "
            "A habit that people helped to build lives longer than a rule from the office.")
OWN = ("Last month we hung our spanners on a board and drew around each one. Finding the right size now takes seconds, and the evening count is done "
       "before the tea is ready. The late orders have not gone, but nobody blames the tool box any more.")


def test_7_lightly_reworded_paragraphs_are_flagged_with_the_source():
    r = check("\n\n".join((REWORDED[0], OWN, REWORDED[1])), "Something else entirely.", "\n\n".join(THEIRS))
    assert [c["paragraph"] for c in r["copied"]] == list(REWORDED) and {c["link"] for c in r["copied"]} == {"https://s2.example.com/a"}
    assert len(r["problems"]) == 2 and "https://s2.example.com/a" in r["problems"][0] and r["copied"][0]["share"] < 1


def test_the_same_words_in_a_long_source_and_across_its_lines():
    filler = " ".join(f"word{i} and more of it" for i in range(4000))
    r = check(REWORDED[1], filler + " " + THEIRS[1].replace(" ", "\n", 9) + " " + filler)
    assert len(r["copied"]) == 1 and "one wall and the ten tools" in r["copied"][0]["theirs"]


def test_a_quote_is_no_copy_and_neither_is_the_same_subject():
    assert not check(OWN, "\n\n".join(THEIRS))["copied"]
    assert not check(f"They write: “{THEIRS[1]}” We tried it.", THEIRS[1])["copied"]
    assert check(OWN + " " + THEIRS[0].split(". ")[1] + ".", THEIRS[0])["copied"]  # one sentence taken whole


def test_copied_wording_in_an_indian_language():
    theirs = "చిన్న దుకాణాల్లో పనిముట్లు వెతకడానికే ఎక్కువ సమయం పోతుంది కాబట్టి ప్రతి పనిముట్టుకు గోడ మీద ఒక చోటు పెట్టండి అప్పుడు ఏది లేదో వెంటనే తెలుస్తుంది"
    assert check(theirs.replace("వెంటనే", "త్వరగా"), theirs)["copied"]


# ------------------------------------------------------------------------------------------ 9: results

RULE = {"written": "2026-03-01", "starts": "2026-03-02", "ends": "2026-03-30", "least_views": 100, "least_enquiries": 3}


def count(*rows, rule=RULE, on="2026-03-31"):
    return ResultsCountStep().run(None, {"rows": [dict(zip(("name", "enquiries", "views", "customers", "author"), r)) for r in rows], "rule": rule, "on": on})


def test_9_two_from_140_against_one_from_120_has_no_winner_and_shows_the_counts():
    r = count(("A", 2, 140), ("B", 1, 120))
    assert r["lines"] == ["A: 2 enquiries from 140 views (1.4%)", "B: 1 enquiry from 120 views (0.8%)"]
    assert not r["decided"] and r["winner"] is None and r["verdict"] == "no difference shown"
    assert count(("A", 2, 140), ("B", 1, 120), rule={**RULE, "least_enquiries": 20})["verdict"] == "too little data"


@pytest.mark.parametrize("change, on, verdict", [
    ({}, "2026-03-31", "better"), ({"written": "2026-03-09"}, "2026-03-31", "no rule"), ({"ends": None}, "2026-03-31", "no rule"),
    ({}, "2026-03-30", "not finished"), ({"least_views": 0}, "2026-03-31", "no rule"), ({}, "2026-03-20", "not finished"), ({}, None, "not finished"), ({}, "soon", "not finished"),
    ({"least_views": 5000}, "2026-03-31", "too little data")])
def test_the_rule_decides_and_only_when_it_was_there_before(change, on, verdict):
    r = count(("A", 60, 1000), ("B", 20, "1,000"), rule={**RULE, **change}, on=on)
    assert r["verdict"] == verdict and r["decided"] == (verdict == "better") and r["winner"] == ("A" if r["decided"] else None)


def test_more_posts_need_a_clearer_gap():
    assert count(("A", 20, 1000), ("B", 8, 1000))["decided"]
    assert not count(("A", 20, 1000), *((n, 8, 1000) for n in "BCDEFG"))["decided"]


def test_a_post_by_nobody_known_cannot_win_or_lose():
    result = count(("A", 60, 1000, 3, "Asha"), ("B", 20, 1000, 1, " "))
    assert result["verdict"] == "not comparable" and result["winner"] is None and len(result["lines"]) == 2
    assert count(("A", 60, 1000, 3, ""), ("B", 20, 1000, 1, ""))["winner"] == "A"  # pages have no author


def test_rows_that_cannot_be_compared():
    assert "different people" in count(("A", 60, 1000, 3, "Asha"), ("B", 20, 1000, 1, "Ravi"))["why"]
    assert count(("A", 60, 1000, 3, "Asha"), ("B", 20, 1000, 1, "asha "))["lines"][1].endswith("(2.0%), 1 became a customer")
    assert count(("A", 5, 100))["verdict"] == "not comparable" and count()["lines"] == []
    for bad in (("B", 200, 100), ("B", -1, 100), ("B", 1.5, 100), ("B", None, 100), ("B", "x", 100), ("B", True, 100), ("B", float("inf"), 100), ("B", float("nan"), 100)):
        r = count(("A", 60, 1000), bad)
        assert r["problems"] and not r["decided"] and r["verdict"] == "not comparable"
    assert count(("A", 0, 0), ("B", 0, 0))["verdict"] == "too little data"


def test_luck_is_worked_out_exactly():
    assert by_luck(3, 4, 1, 4) == pytest.approx(0.4857, abs=1e-4)  # Fisher's tea tasting
    assert by_luck(0, 10, 0, 10) == pytest.approx(1) and by_luck(400, 2_000_000, 100, 2_000_000) < 1e-9


# ------------------------------------------------------------------------------------------ 8: cards

TELUGU = {"title": "రేపు దుకాణం తెరిచి ఉంటుంది", "footer": "Lakeside Stores"}


def test_8_a_card_in_an_indian_language_waits_for_a_reader():
    c = cards.card(TELUGU, lang="te")
    assert not c["ready"] and c["reader"] == "the language 'te' and Telugu script" and "has to read these words" in c["problems"][0]
    yes = {"by": "Lakshmi", "mark": c["mark"]}
    assert cards.card(TELUGU, lang="te", read=yes)["ready"]
    assert not cards.card({**TELUGU, "title": TELUGU["title"] + "."}, lang="te", read=yes)["ready"]  # a new word needs a new reading
    assert not cards.card(TELUGU, lang="en")["ready"] and not cards.card({"title": "Kal dukaan khuli hai"}, lang="hi-Latn")["ready"]
    for nobody in ({"by": " ", "mark": c["mark"]}, {"mark": c["mark"]}, True, "Lakshmi"):
        assert not cards.card(TELUGU, lang="te", read=nobody)["ready"]


def test_the_words_of_a_card_are_words_and_nothing_else():
    c = cards.card({"title": "<script>x</script> {ink}", "text": "a & b\nc"})
    assert c["ready"] and "<script>" not in c["page"] and "&lt;script&gt;x&lt;/script&gt; {ink}" in c["page"] and "a &amp; b\nc" in c["page"]
    assert "http" not in c["page"]  # it asks nobody for anything
    for bad in ({"ground": "red;}"}, {"behind": "https://example.com/a.png"}, {"logo": 'data:image/png;base64,AA" onload="x'}, {"behind": "data:image/svg+xml;base64,AA"}):
        with pytest.raises(cards.CardError):
            cards.card({"title": "x"}, bad)
    with pytest.raises(cards.CardError):
        cards.card({"title": "x"}, lang='en"><b')


def test_a_card_that_is_hard_to_read_is_not_ready():
    assert "hard to read" in cards.card({"title": "x"}, {"ground": "#777777", "ink": "#888888"})["problems"][0]
    assert cards.contrast("#000000", "#ffffff") == pytest.approx(21)
    look = {"ground": "#767676", "ink": "#ffffff"}
    assert cards.card({"title": "x"}, look)["ready"] and "over a picture" in cards.card({"title": "x"}, {**look, "behind": "data:image/png;base64,AA"})["problems"][0]
    assert cards.card({"title": "x"}, {"behind": "data:image/png;base64,AA"})["ready"] and not cards.card({"text": "x"})["ready"]


@pytest.fixture(scope="module")
def browser():
    if not cards.available():
        pytest.skip("needs pip install playwright and a Chromium")
    from playwright.sync_api import Error, sync_playwright
    try:
        with sync_playwright() as pw:
            pw.chromium.launch().close()
    except Error:
        pytest.skip("Playwright is here but its Chromium is not")


def test_the_picture_of_a_card(browser):
    png = cards.picture(cards.card({"title": "Open on Sunday", "text": "9 am to 6 pm", "footer": "Lakeside Stores"})["page"])
    assert look_at(png) == ("PNG", 1080, 1080)
    assert look_at(cards.picture(cards.card({"title": "Tall"}, size=(1080, 1350))["page"])) == ("PNG", 1080, 1350)
    cards.picture(cards.card({"title": "Longer words shrink", "text": "and a few more of them " * 22})["page"])
    with pytest.raises(cards.CardError, match="too many words"):
        cards.picture(cards.card({"title": "x", "text": "far too many words " * 200})["page"])
    try:  # depends on the fonts of this computer: a good picture or a clear no
        assert look_at(cards.picture(cards.card(TELUGU, lang="te")["page"]))[0] == "PNG"
    except cards.CardError as e:
        assert "font" in str(e)
    with pytest.raises(cards.CardError, match="no font"):
        cards.picture(cards.card({"title": "x \U0010fffe\u0378"})["page"])


# ------------------------------------------------------------------------------------------ in a flow

def test_both_steps_run_in_a_flow(engine):
    engine.publish({"flow": "marketing", "case_key": "=trigger.id", "steps": {
        "facts": {"type": "source.check", "params": {"text": "=trigger.text", "sources": "=trigger.sources"}},
        "count": {"type": "results.count", "params": {"rows": "=trigger.rows", "rule": RULE, "on": "2026-04-01"}}}})
    cid, _ = engine.start_case("marketing", {"id": "1", "text": "It has 412 members.", "sources": [{"name": "a", "text": SOURCE}],
                                             "rows": [{"name": "A", "enquiries": 2, "views": 140}, {"name": "B", "enquiries": 1, "views": 120}]}, tenant="c")
    engine.run_until_idle()
    done = engine.state(cid).outputs
    r = done["facts"]
    assert r["ok"] and r["found"][0]["source"] == "a"
    r = done["count"]
    assert r["verdict"] == "no difference shown"


@pytest.mark.parametrize("name", ["search-pages", "post-images", "result-reading"])
def test_our_skills_are_short_and_name_no_company(name):
    text = agents.skill(name)["text"]
    assert len(text.split()) < 600 and not re.search(r"devil", text, re.I)
