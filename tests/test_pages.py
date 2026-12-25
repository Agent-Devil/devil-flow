"""Lists that come one page at a time (http.get with `pages`)."""
import json
from email.message import Message
from urllib.parse import parse_qs, urlsplit

import pytest

from devil_flow import outgoing
from devil_flow.steps import core
from test_outgoing import last_error, run, sites  # noqa: F401 - sites is a fixture

ROWS = [{"id": i} for i in range(7)]


def paged(how, size=3):
    """A site that gives ROWS three at a time. `how(site path, rows, start of the next page or None)` -> (headers, answer)."""
    def reply(path):
        at = int(parse_qs(urlsplit(path).query).get("after", ["0"])[0])
        after = at + size if at + size < len(ROWS) else None
        headers, doc = how(path, ROWS[at:at + size], after)
        return 200, headers, json.dumps(doc).encode()
    return reply


def out(engine, cid):
    return engine.state(cid).outputs["s"]


def by_link(path, rows, after):
    return ({"Link": f'</x?after=0>; rel="previous", </x?a=1,2&after={after}>; rel="next"'} if after else {}), {"shop": {"orders": rows}, "n": 7}


def test_the_link_header_is_followed_to_the_end(engine, sites):
    a, _ = sites
    a.reply = paged(by_link)
    cid = run(engine, "http.get", {"url": a.url + "/x", "query": {"since": "2026-12-24T10:00+05:30"}, "auth_secret": "their_key",
                                   "pages": {"list": "shop.orders"}})
    assert out(engine, cid)["json"] == {"shop": {"orders": ROWS}, "n": 7} and out(engine, cid)["more"] is False
    assert [r[1] for r in a.got] == ["/x?since=2026-12-24T10%3A00%2B05%3A30", "/x?a=1,2&after=3", "/x?a=1,2&after=6"]
    assert all(r[2]["authorization"] == "Bearer very-secret-key" for r in a.got)


def test_an_answer_that_is_itself_the_list(engine, sites):
    a, _ = sites
    a.reply = paged(lambda path, rows, after: ({"Link": f"<?after={after}>; rel=next"} if after else {}, rows))
    assert out(engine, run(engine, "http.get", {"url": a.url + "/x", "pages": {"list": ""}}))["json"] == ROWS


def test_an_address_in_the_answer(engine, sites):
    a, _ = sites
    a.reply = paged(lambda path, rows, after: ({}, {"results": rows, "next": after and f"{a.url}/x?after={after}"}))
    assert out(engine, run(engine, "http.get", {"url": a.url + "/x", "pages": {"list": "results", "next": "next"}}))["json"]["results"] == ROWS


def test_a_mark_to_send_back(engine, sites):
    a, _ = sites
    a.reply = paged(lambda path, rows, after: ({}, {"data": rows, "meta": {"cursor": after or ""}}))
    cid = run(engine, "http.get", {"url": a.url + "/x?q=tea%20%26%20oil", "pages": {"list": "data", "next": "meta.cursor", "as": "after"}})
    assert out(engine, cid)["json"]["data"] == ROWS
    assert a.got[-1][1] == "/x?q=tea+%26+oil&after=6"  # one `after`, and the rest of the question kept


@pytest.mark.parametrize("how, says", [
    (lambda path, rows, after: ({"Link": '</x>; rel="next"'}, {"d": rows}), "in circles"),
    (lambda path, rows, after: ({"Link": '<http://other.example/x>; rel="next"'}, {"d": rows}), "another server"),
    (lambda path, rows, after: ({"Link": '</x?after=6>; rel="next"'}, {"d": rows} if "after" not in path else {"oops": 1}), "page 2 of the list has no list"),
    (lambda path, rows, after: ({"Link": f'</x?after={0 if "?" not in path else int(path.split("=")[1]) + 1}>; rel="next"'}, {"d": rows}), "more than 5 pages"),
])
def test_part_of_a_list_is_never_handed_on_as_the_whole(engine, sites, monkeypatch, how, says):
    monkeypatch.setattr(core, "MOST_PAGES", 5)
    a, _ = sites
    a.reply = paged(how)
    cid = run(engine, "http.get", {"url": a.url + "/x", "auth_secret": "their_key", "pages": {"list": "d"}})
    assert engine.case(cid)["status"] == "needs_human" and says in last_error(engine, cid)["error"]


def test_the_whole_list_has_a_limit_too(engine, sites, monkeypatch):
    monkeypatch.setattr(outgoing, "BIGGEST", 60)  # one page of these is smaller
    a, _ = sites
    a.reply = paged(lambda path, rows, after: ({"Link": f'</x?after={after}>; rel="next"'} if after else {}, rows))
    cid = run(engine, "http.get", {"url": a.url + "/x", "pages": {"list": ""}})
    assert "the list is larger" in last_error(engine, cid)["error"]


def test_a_mark_without_its_name_is_explained(engine, sites):
    a, _ = sites
    a.reply = paged(lambda path, rows, after: ({}, {"d": rows, "next": "abc"}))
    assert "pages.as" in last_error(engine, run(engine, "http.get", {"url": a.url + "/x", "pages": {"list": "d", "next": "next"}}))["error"]


def test_a_page_that_fails_is_tried_again_and_nothing_is_missing(engine, sites, clock):
    a, _ = sites
    good, bad = paged(by_link), [1]
    a.reply = lambda path: (503, {}, b"") if "after=3" in path and bad and bad.pop() else good(path)
    cid = run(engine, "http.get", {"url": a.url + "/x", "pages": {"list": "shop.orders"}})
    clock.advance(3600)
    engine.run_until_idle()
    assert out(engine, cid)["json"]["shop"]["orders"] == ROWS


@pytest.mark.parametrize("asked, waits", [({"Retry-After": "2"}, [2.0, 2.0]), ({}, [2.0, 2.0]), ({"Retry-After": "60"}, [])])
def test_a_list_that_is_slowed_down_goes_on_from_the_same_page(engine, sites, monkeypatch, asked, waits):
    a, _ = sites
    good, slow, slept = paged(by_link), [1, 1], []
    monkeypatch.setattr(core.time, "sleep", slept.append)
    a.reply = lambda path: (429, asked, b"") if "after=3" in path and slow and slow.pop() else good(path)
    cid = run(engine, "http.get", {"url": a.url + "/x", "pages": {"list": "shop.orders"}})
    assert slept == waits
    if waits:
        assert out(engine, cid)["json"]["shop"]["orders"] == ROWS and [r[1][-1] for r in a.got] == ["x", "3", "3", "3", "6"]
    else:  # too long to hold a worker: the step comes back later
        assert engine.case(cid)["status"] == "running" and len(a.got) == 2


def test_waiting_between_pages_has_an_end(engine, sites, monkeypatch):
    a, _ = sites
    good, slept = paged(by_link), []
    monkeypatch.setattr(core.time, "sleep", slept.append)
    a.reply = lambda path: (429, {}, b"") if "after=3" in path else good(path)
    cid = run(engine, "http.get", {"url": a.url + "/x", "pages": {"list": "shop.orders"}})
    assert sum(slept) == core.ALL_WAITS and engine.case(cid)["status"] == "running"


def test_without_pages_the_flow_can_see_that_there_is_more(engine, sites):
    a, _ = sites
    a.reply = paged(by_link)
    o = out(engine, run(engine, "http.get", {"url": a.url + "/x"}))
    assert o["more"] is True and o["json"]["shop"]["orders"] == ROWS[:3]


@pytest.mark.parametrize("pages, says", [({}, "needs list"), ({"list": "a", "page": 1}, "unknown key 'page'"), ({"list": "a", "as": "c"}, "needs pages.next")])
def test_a_wrong_setting_is_refused_before_the_flow_runs(engine, pages, says):
    with pytest.raises(Exception, match=says):
        run(engine, "http.get", {"url": "http://x.example/", "pages": pages})


def test_https_is_not_given_up_for_the_next_page():
    assert outgoing.kept_safe("http://a.example/x?p=2", "https://a.example/x") == "https://a.example/x?p=2"
    assert outgoing.kept_safe("http://b.example/x", "https://a.example/x") == "http://b.example/x"  # refused as another server
    assert not outgoing.same_place("http://a.example/x", "https://a.example/x")


@pytest.mark.parametrize("value, want", [
    ('<https://a.example/x?p=2>; rel="next"', "https://a.example/x?p=2"),
    ('<https://a.example/x?p=1>; rel="prev", <https://a.example/x?p=3>; title="a, b; rel=last"; rel="next"', "https://a.example/x?p=3"),
    ('<https://a.example/x?p=9>; rel="last"', None),
    ('<p2>; REL=Next', "https://a.example/p2"),
    ('<https://a.example/x>; title="rel=next"', None),
    ("nonsense", None),
])
def test_reading_the_link_header(value, want):
    m = Message()
    m["Link"] = value
    assert outgoing.next_page("https://a.example/x", m) == want
