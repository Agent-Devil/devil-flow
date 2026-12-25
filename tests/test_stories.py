"""News from outside: only from a source we may use, nothing strange gets in, and nobody waits for a source."""
import http.server
import json
import time
from types import SimpleNamespace

import pytest

from devil_flow import AccessDenied, Users
from devil_flow.access import Session, User
from devil_flow.signin import SignIn
from devil_flow.stories import EVERY, KEPT, MOST, SOURCES, TOPICS, VARIABLE, Wire, _SameSite, read, topic_of
from test_api import serve

A = "kaveri"
PIB = SOURCES["pib"]


def feed(*items):
    return ("<?xml version='1.0' encoding='utf-8'?><rss version='2.0'><channel><title>PIB</title>" + "".join(
        f"<item><title>{t}</title><link>{u}</link>{f'<pubDate>{d}</pubDate>' if d else ''}</item>" for t, u, d in items) + "</channel></rss>").encode()


def page(n):
    return f"https://pib.gov.in/PressReleasePage.aspx?PRID={n}"


GOOD = feed(("GST collections rise in November", page(1), None), ("Railways open new freight corridor", page(2), None), ("Greetings to all citizens", page(3), None))


@pytest.fixture
def people(engine):
    users, out = Users(engine), {}
    for who, role, title in (("ravi", "manager", "Sales lead"), ("asha", "member", "Designer"), ("nila", "member", None), ("dev", "engineer", None)):
        out[who] = users.login(users.add(A, who, role))
        if title:
            SignIn(engine).call(A, who, who.title(), title)
    return out


def test_headlines_come_in_once_with_their_topic(engine, people, clock):
    wire = Wire(engine, ["pib"], fetch=lambda source: GOOD)
    assert (wire.once(), wire.once()) == (3, 0)
    got = people["nila"].stories.show()
    assert [(s["title"], s["topic"], s["why"]) for s in got["stories"]] == [
        ("GST collections rise in November", "Money and tax", None), ("Railways open new freight corridor", "Transport", None), ("Greetings to all citizens", None, None)]
    assert {s["source"] for s in got["stories"]} == {PIB["name"]} and got["stories"][0]["link"] == page(1)
    assert [s["title"] for s in people["nila"].stories.show("Transport")["stories"]] == ["Railways open new freight corridor"]
    clock.advance(KEPT + 1)
    Wire(engine, ["pib"], fetch=lambda source: feed()).once()
    assert people["nila"].stories.show()["stories"] == []


def test_topics_come_from_the_job_title_until_someone_chooses(engine, people):
    Wire(engine, ["pib"], fetch=lambda source: feed(("Railways open new corridor", page(1), None), ("Exports of spices grow", page(2), None))).once()
    first = people["ravi"].stories.show()
    assert (first["stories"][0]["title"], first["stories"][0]["why"], first["stories"][1]["why"]) == ("Exports of spices grow", "Because you are Sales lead", None)
    people["ravi"].stories.choose(["Transport"])
    then = people["ravi"].stories.show()
    assert (then["stories"][0]["title"], then["stories"][0]["why"]) == ("Railways open new corridor", "You chose Transport")
    assert [t["name"] for t in then["topics"] if t["chosen"]] == ["Transport"] and len(then["topics"]) == len(TOPICS)
    people["ravi"].stories.choose([])
    assert not any(t["chosen"] for t in people["ravi"].stories.show()["topics"])
    for bad in (None, "Transport", ["Gossip"], [["Transport"]], [1]):
        with pytest.raises(ValueError):
            people["ravi"].stories.choose(bad)
    with pytest.raises(ValueError):
        people["ravi"].stories.show("Gossip")
    with pytest.raises(AccessDenied):
        people["dev"].stories
    Users(engine).remove(A, "ravi")
    assert engine.store.all("SELECT * FROM story_topics") == []


def test_the_choice_is_only_ones_own(engine, people):
    people["ravi"].stories.choose(["Transport"])
    other = Users(engine).login(Users(engine).add("lotus", "ravi", "member"))
    assert not any(t["chosen"] for who in (other, people["asha"]) for t in who.stories.show()["topics"] if t["name"] == "Transport")


@pytest.mark.parametrize("title, link", [
    ("", page(1)), ("x" * 401, page(1)), ("Look", "https://bad.example/1"), ("Look", "javascript:alert(1)"), ("Look", "https://pib.gov.in.bad.example/1"),
    ("Look", "https://pib.gov.in@bad.example/1"), ("Look", "https://pib.gov.in/a b"), ("Tur\u202en", page(1))])
def test_strange_entries_are_passed_over(title, link):
    assert [s["title"] for s in read(PIB, feed((title, link, None), ("Good", page(2), None)))] == ["Good"]


def test_a_headline_is_kept_exactly_and_links_are_made_safe():
    (a, b) = read(PIB, feed(("Micro &amp;amp; small  firms: &lt;b&gt;new&lt;/b&gt; portal", "http://www.pib.gov.in/x?PRID=5&amp;reg=3", "Thu, 24 Dec 2026 10:00:00 +0530"),
                            ("Second", "/PressReleasePage.aspx?PRID=6", "not a date")))
    assert (a["title"], a["link"], a["at"]) == ("Micro & small firms: <b>new</b> portal", "https://www.pib.gov.in/x?PRID=5&reg=3", 1798086600.0)
    assert (b["link"], b["at"]) == ("https://www.pib.gov.in/PressReleasePage.aspx?PRID=6", None)
    assert len(read(PIB, feed(*[(f"Story {i}", page(i), None) for i in range(MOST + 5)]))) == MOST


def _down(source):
    raise TimeoutError("too slow")


@pytest.mark.parametrize("fetch", [_down, lambda s: b"<html>not a feed", lambda s: b"", lambda s: b"<!DOCTYPE x [<!ENTITY a 'b'>]><rss/>",
                                   lambda s: "<!DOCTYPE x [<!ENTITY a 'b'>]><rss/>".encode("utf-16")])
def test_a_source_that_fails_adds_nothing_and_breaks_nothing(engine, people, fetch):
    Wire(engine, ["pib"], fetch=lambda source: GOOD).once()
    assert Wire(engine, ["pib"], fetch=fetch).once() == 0
    assert len(people["ravi"].stories.show()["stories"]) == 3


def test_no_source_is_asked_unless_it_is_named(engine, monkeypatch, capsys):
    monkeypatch.delenv(VARIABLE, raising=False)
    assert Wire.from_env(engine) is None
    monkeypatch.setenv(VARIABLE, "PIB, gossip")
    assert Wire.from_env(engine).names == ["pib"] and "gossip" in capsys.readouterr().out and EVERY >= 3600


def test_a_redirect_to_another_site_is_not_followed():
    import urllib.request

    class Away(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/secret")
            self.end_headers()

        def log_message(self, *a):
            pass
    srv, base = serve(Away)
    try:
        with pytest.raises(ValueError, match="somewhere else"):
            urllib.request.build_opener(urllib.request.ProxyHandler({}), _SameSite("pib.gov.in")).open(base, timeout=5)
    finally:
        srv.shutdown()


@pytest.mark.parametrize("headline, topic", [("Bank credit to MSMEs", "Money and tax"), ("A bankrupt idea", None), ("AI for railways: digital signals", "Technology")])
def test_topics_need_whole_words(headline, topic):
    assert topic_of(headline) == topic


def test_the_made_up_company_has_five_weeks_behind_it_and_news_that_says_it_is_made_up(monkeypatch):
    # always at noon in India: the demo skips its short waits, so just before midnight it would already be tomorrow
    real, noon = time.time, 86400 / 4 + 1800
    shift = noon - real() % 86400
    monkeypatch.setattr("devil_flow.demo.time", SimpleNamespace(time=lambda: real() + shift, sleep=time.sleep))
    from devil_flow.demo import PEOPLE, TENANT, Demo
    from devil_flow.practice import PracticeServer
    world = PracticeServer().start()
    demo = Demo(world, say=lambda text: None)
    try:
        demo.live_five_weeks()
        assert demo.clock.skipped == 0
        demo.play()
        demo.open_flows()
        demo.fill_rooms()
        owner = Session(demo.engine, User(TENANT, "kavya", PEOPLE["kavya"]))
        days = owner.days.show()
        everyone = days["teams"][0]
        assert sum(d > 0 for d in everyone["due"]) >= 25 and sum(everyone["due"][:-1]) == sum(everyone["done"])
        assert [(t["name"], t["people"], t["due"] is None) for t in days["teams"]] == [("Everyone", 9, False), ("Leads", 4, False), ("Marketing", 4, False)]
        assert any(a > b for a, b in zip(everyone["due"], everyone["done"])) and sum(days["me"]["due"]) > 5
        assert not [t for t in demo.engine.store.all("SELECT t.status FROM tasks t JOIN cases c ON c.case_id = t.case_id WHERE c.flow_id = 'daily_job'") if t["status"] != "done"]
        assert all(demo.engine.verify_chain(c["case_id"])[0] for c in demo.engine.cases())
        news = Session(demo.engine, User(TENANT, "ravi", "manager")).stories.show()["stories"]
        assert len(news) == 8 and all(s["title"].startswith("Made up: ") and s["source"] == "Made-up news" for s in news) and "example.com" in json.dumps(news)
    finally:
        demo.close()
        world.stop()
