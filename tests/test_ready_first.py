"""http.post: asking before sending, and what the other system says when it refuses."""
import base64
import json
import random
from urllib.parse import quote

import pytest

from devil_flow.security import scrub
from test_outgoing import last_error, run, sites  # noqa: F401 - sites is a fixture

LOOK = {"field": "state", "done": ["OUT"], "not_done": ["READY"], "wait": ["BUSY"], "first": True}


def send(engine, site, look, state, **more):
    posts = []

    def reply(path):
        if path == "/look":
            return state if isinstance(state, tuple) else (200, {}, json.dumps({"state": state, "about": "colour is wrong"}).encode())
        posts.append(path)
        return 200, {}, b'{"id": 1}'
    site.reply = reply
    cid = run(engine, "http.post", {"url": site.url + "/send", "json": {}, "check_done": {**LOOK, "url": site.url + "/look", **look}, **more})
    return cid, posts


def intents(engine, cid):
    return engine.store.one("SELECT COUNT(*) AS n FROM effects WHERE status = 'intent' AND case_id = ?", (cid,))["n"]


@pytest.mark.parametrize("state, status, sent", [("READY", "completed", 1), ("OUT", "completed", 0), ("BUSY", "running", 0), ("ODD", "needs_human", 0),
                                                 (["x"], "needs_human", 0), (None, "needs_human", 0)])
def test_it_is_sent_only_when_ready(engine, sites, state, status, sent):
    cid, posts = send(engine, sites[0], {}, state)
    assert (engine.case(cid)["status"], len(posts), intents(engine, cid)) == (status, sent, 0)


def test_the_person_reads_what_to_do(engine, sites):
    cid, posts = send(engine, sites[0], {"failed": {"BROKEN": "Paint it again"}, "why": "about"}, "BROKEN")
    assert last_error(engine, cid)["error"] == 'Paint it again (it says "colour is wrong")' and posts == []


@pytest.mark.parametrize("answer, status", [((503, {}, b""), "running"), ((404, {}, b""), "needs_human"), ((401, {}, b""), "blocked")])
def test_when_asking_fails_nothing_was_sent_and_nobody_has_to_check(engine, sites, answer, status):
    cid, posts = send(engine, sites[0], {}, answer)
    assert (engine.case(cid)["status"], posts, intents(engine, cid)) == (status, [], 0)


@pytest.mark.parametrize("look, says", [({"not_done": []}, "needs not_done"), ({"failed": ["X"]}, "must be like"), ({"failed": {"X": "y"}, "first": False}, "needs first")])
def test_a_wrong_setting_is_refused(engine, sites, look, says):
    with pytest.raises(Exception, match=says):
        send(engine, sites[0], look, "READY")


@pytest.mark.parametrize("code, body, error", [
    (400, {"error": {"message": "Invalid parameter", "error_user_msg": "The \"picture\" is too large"}}, """HTTP 400: it says "The 'picture' is too large\""""),
    (422, {"message": "email asha@example.com is taken, call +91 98480 12345"}, 'HTTP 422: it says "email (left out) is taken, call (left out)"'),
    (404, {"error": "no such\n list"}, 'HTTP 404: it says "no such list"'),
    (400, {"error": {"message": "very-secret-key is wrong"}}, 'HTTP 400: it says "*** is wrong"'),
    (400, ["odd"], "HTTP 400"), (400, {"error": {"code": 7}}, "HTTP 400"),
])
def test_the_other_systems_reason_is_in_the_error(engine, sites, code, body, error):
    sites[0].reply = (code, {}, json.dumps(body).encode())
    cid = run(engine, "http.post", {"url": sites[0].url + "/x", "json": {}, "auth_secret": "their_key"})
    assert last_error(engine, cid)["error"] == error and engine.case(cid)["status"] == "needs_human"


def a_key(length):
    return "EAAG" + base64.b64encode(random.Random(1).randbytes(400)).decode()[:length - 4]  # letters, digits, + and /


def shows(text, key):
    return any(key[i:i + 12] in text for i in range(len(key) - 12))


@pytest.mark.parametrize("answer", ['{"error": {"message": "Malformed access token %s"}}', "Malformed access token %s"])
def test_no_part_of_a_key_is_kept(engine, sites, answer):
    key = a_key(240)
    sites[0].reply = (400, {}, (answer % key).encode())
    cid = run(engine, "http.post", {"url": sites[0].url + "/x", "json": {}, "auth_secret": "their_key"}, secret=key)
    kept = json.dumps([engine.journal(cid), engine.outbox()], default=str)
    assert "Malformed access token" in kept and not shows(kept, key)


@pytest.mark.parametrize("length", [60, 200, 240, 420])
def test_a_key_is_known_whole_in_pieces_and_in_other_spellings(length):
    key = a_key(length)
    for back in (key, key[:150] + "...", "..." + key[-40:], key.replace("/", "\\/"), quote(key, safe=""), quote(key, safe="")[:-7], json.dumps(key)):
        assert not shows(scrub(f"bad token {back} (190)", {key}), key), back


def test_a_page_instead_of_json_gives_no_reason(engine, sites):
    sites[0].reply = (400, {}, b"<html>Bad Request</html>")
    assert last_error(engine, run(engine, "http.get", {"url": sites[0].url + "/x"}))["error"] == "HTTP 400"


def test_a_refusal_that_will_pass_is_tried_again(engine, sites):
    sites[0].reply = (400, {}, b'{"error": {"message": "try later", "is_transient": true}}')
    assert engine.case(run(engine, "http.get", {"url": sites[0].url + "/x"}))["status"] == "running"


def test_blanking_leaves_other_text_alone():
    key = a_key(60)
    other = {"text": f"key {key[:30]} and {key[-25:]}, not {key[:19]} or EAAG", "n": [1, None, "fine"]}
    assert scrub(other, {key, "short-one"}) == {"text": f"key *** and ***, not {key[:19]} or EAAG", "n": [1, None, "fine"]}
    lines = "-----BEGIN PRIVATE KEY-----\nabc def\nghi jkl\nmno\n-----END PRIVATE KEY-----"
    assert scrub(f"bad key: {lines[:50]} (cut)", {lines}) == "bad key: *** (cut)"
