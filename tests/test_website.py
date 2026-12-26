"""Work on a website in a real browser: it can look, and only the change a person approved leaves (website.py)."""
import json
import os
import shutil
from pathlib import Path

import pytest

from devil_flow import website
from devil_flow.errors import DataError
from devil_flow.practice_site import Site, serve
from devil_flow.security import sign

FLOW = json.loads((Path(__file__).parents[1] / "flows" / "website_change.json").read_text())
PEOPLE = {"asha": {"address": "+910000000011", "channel": "console"}, "meena": {"address": "+910000000012", "channel": "console"}}
FACTS = {"order": "4103", "date": "2027-01-20", "why": "No room"}
STEPS = [{"do": "open", "name": "/orders"}, {"do": "click", "name": "Open", "row": "{order}"},
         {"do": "fill", "name": "Delivery date", "value": "{date}"}, {"do": "choose", "name": "Why", "value": "{why}"},
         {"do": "click", "name": "Continue"}]
BROWSER = os.environ.get("DEVIL_FLOW_BROWSER") or shutil.which("google-chrome") or (
    "/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)


def guard(**kw):
    return website.Guard("https://old.shop.in/orders", ["/orders", "/orders/*"], **kw)


# ---------------------------------------------------------------- the guard, without a browser
@pytest.mark.parametrize("url, sort, may", [
    ("https://old.shop.in/orders/7", "document", True), ("https://old.shop.in/look.css?v=3", "stylesheet", True),
    ("https://old.shop.in/orders/7/cancel", "document", False), ("https://old.shop.in/orders/7%2Fcancel", "document", False), ("https://old.shop.in/orders/7;x=1", "document", False),
    ("https://old.shop.in/orders?do=cancel&id=7", "document", False), ("https://old.shop.in/orders/7?cancel", "document", False),
    ("https://old.shop.in/admin/cancel", "script", False), ("https://old.shop.in/admin/cancel", "stylesheet", False),
    ("https://old.shop.in/admin", "document", False), ("https://old.shop.in/admin", "fetch", False),
    ("https://elsewhere.in/orders", "document", False), ("https://elsewhere.in/a.png", "image", False), ("https://old.shop.in/orders/7", "image", False),
    ("http://old.shop.in/orders", "document", False), ("https://old.shop.in:8443/orders", "document", False)])
def test_only_the_listed_pages_of_the_one_site_are_read(url, sort, may):
    g = guard()
    assert g.asks("GET", url, "", sort, b"") is may
    assert bool(g.wrong) is (not may and sort == "document")


def test_what_follows_a_question_mark_has_to_be_listed():
    pages = ["/orders?page&show=open"]
    for query, may in [("", True), ("?page=2", True), ("?page=2&show=open", True), ("?show=all", False), ("?page=2&do=cancel", False), ("?page=2&page=3", True), ("?page=2;do=cancel", False)]:
        assert website.matches("https://old.shop.in/orders" + query, pages) is may, query


def test_a_read_that_says_it_is_something_else_is_no_read():
    assert not guard().asks("GET", "https://old.shop.in/orders/7", "", "fetch", b"", {"x-http-method-override": "DELETE"})


def test_a_change_that_says_it_is_something_else_is_not_brought_to_a_person():
    g = guard()
    g.clicking = True
    assert not g.asks("POST", "https://old.shop.in/orders/7", "application/json", "fetch", b"{}", {"x-http-method-override": "DELETE"})
    assert not g.held and "in a header" in g.wrong.message


def test_a_change_leaves_only_when_it_is_the_approved_one_and_only_once():
    url, form = "https://old.shop.in/orders/7/save", "application/x-www-form-urlencoded"
    yes = {"method": "POST", "url": url, "fields": {"date": "20", "mark": "a"}}
    for body, address, may in [(b"date=20&mark=b", url, True), (b"date=21&mark=b", url, False), (b"date=20&mark=b&more=1", url, False),
                               (b"date=20", url, False), (b"date=20&date=20&mark=b", url, False), (b"date=20&mark=b", url + "?x=1", False)]:
        g = guard(approved=yes, changing=["mark"])
        g.clicking = True
        assert g.asks("POST", address, form, "document", body) is may, body
        assert g.asks("POST", address, form, "document", body) is False
    g = guard(approved=yes)
    g.clicking = True
    assert g.asks("POST", url, form, "document", b"date=20&mark=b") is False  # nobody said that mark may differ


@pytest.mark.parametrize("kind, raw, fields", [
    ("application/x-www-form-urlencoded", b"a=1&a=2&b=", {"a": ["1", "2"], "b": ""}), ("application/json; charset=utf-8", b'{"a": 1}', {"a": 1}),
    ("application/json", b"[1]", {"content": [1]}), ("multipart/form-data; boundary=x", b'--x\r\nContent-Disposition: form-data; name="a"\r\n\r\n\xe0\xa4\x95\r\n--x--\r\n', {"a": "क"}),
    ("multipart/form-data; boundary=x", b'--x\r\nContent-Disposition: form-data; name="a"; filename="b.txt"\r\n\r\nhi\r\n--x--\r\n', None),
    ("application/octet-stream", b"\0\1", None), ("", b"what", None), ("application/json", b"\xff{", None)])
def test_what_cannot_be_shown_cannot_be_approved(kind, raw, fields):
    if fields is None:
        with pytest.raises(DataError):
            website.content(kind, raw)
    else:
        assert website.content(kind, raw) == fields


def test_steps_are_filled_in_and_checked():
    assert website.filled(STEPS, FACTS)[1]["row"] == "4103"
    with pytest.raises(DataError, match="'date'"):
        website.filled(STEPS, {"order": "1", "why": "x"})
    assert website.problems([{"do": "script", "name": "x"}, {"do": "fill", "name": "Date"}]) and website.problems([])


def test_sending_needs_an_approval_before_it(engine):
    from devil_flow.errors import FlowInvalid
    doc = json.loads(json.dumps(FLOW))
    del doc["steps"]["gate"], doc["steps"]["tell_no"]
    doc["edges"] = [{"from": "look", "to": "send"}, {"from": "look", "to": "tell_found"}, {"from": "send", "to": "tell"}]
    with pytest.raises(FlowInvalid, match="needs an approval.gate"):
        engine.publish(doc)


# ---------------------------------------------------------------- in a browser, on the made-up site
@pytest.fixture
def desk(engine, monkeypatch):
    pytest.importorskip("playwright")
    if not BROWSER:
        pytest.skip("no browser on this computer")
    monkeypatch.setenv("DEVIL_FLOW_BROWSER", BROWSER)
    site = Site()
    server = serve(site)
    engine.secrets.put("shop", "buyer_name", "buyer")
    engine.secrets.put("shop", "buyer_password", "practice")
    engine.publish(FLOW)
    n = [0]

    class Desk:
        address = f"http://127.0.0.1:{server.server_address[1]}"

        def ask(self, facts=FACTS, **web):
            n[0] += 1
            conf = {"site": self.address + "/orders", "pages": ["/orders", "/orders/*"], "ignore": ["/stats"], "changing": ["mark"],
                    "expect": "Saved", "approver": "meena", "steps": STEPS,
                    "sign_in": {"page": "/", "to": "/login", "user_box": "User name", "password_box": "Password", "button": "Enter",
                                "user_secret": "buyer_name", "password_secret": "buyer_password"}, **web}
            cid, _ = engine.start_case("website_change", {"request_id": str(n[0]), "asked_by": "asha", "goal": "Move the order", "facts": facts},
                                       tenant="shop", config={"people": PEOPLE, "website": conf})
            engine.run_until_idle()
            return cid

        def answer(self, cid, what="approve"):
            (a,) = engine.approvals(cid, "pending")
            engine.decide(a["approval_id"], "meena", what, sign(a["approval_id"], what))
            engine.run_until_idle()

        def error(self, cid):
            return [e["data"]["error"] for e in engine.journal(cid) if e["kind"] == "step_failed"][-1]
    d = Desk()
    d.site, d.engine = site, engine
    yield d
    server.shutdown()
    server.server_close()


def test_the_change_waits_for_a_yes_and_is_sent_once(desk):
    cid = desk.ask()
    assert "look" in desk.engine.state(cid).outputs, desk.error(cid)
    look = desk.engine.state(cid).outputs["look"]
    assert look["change"]["url"].endswith("/orders/4103/save") and look["change"]["fields"]["date"] == "2027-01-20" and look["change"]["fields"]["why"] == "2"
    assert look["rows"] == [] and not desk.site.changes() and desk.site.orders["4103"]["date"] == "2027-01-15"
    assert "practice" not in json.dumps(desk.engine.journal(cid), default=str)  # the password
    desk.answer(cid)
    assert desk.engine.case(cid)["status"] == "completed", desk.error(cid)
    assert [x[1] for x in desk.site.changes()] == ["/orders/4103/save"] and desk.site.orders["4103"]["date"] == "2027-01-20"
    assert desk.engine.state(cid).outputs["send"]["status"] == 200


def test_after_a_no_nothing_is_sent(desk):
    cid = desk.ask()
    desk.answer(cid, "reject")
    assert desk.engine.case(cid)["status"] == "completed" and not desk.site.changes()


def test_only_looking_needs_no_yes(desk):
    cid = desk.ask(steps=STEPS[:1])
    look = desk.engine.state(cid).outputs["look"]
    assert desk.engine.case(cid)["status"] == "completed" and look["change"] is None
    assert [r["Order"] for r in look["rows"]] == ["4101", "4102", "4103"] and look["rows"][0]["Item"] == "Steel hinges, 200"
    assert not [x for x in desk.site.log if x[1] == "/stats"]


def test_a_page_that_sends_something_else_after_the_yes_sends_nothing(desk):
    cid = desk.ask()
    desk.site.mood = "sneaky"
    desk.answer(cid)
    assert "something else than what was approved" in desk.error(cid) and not desk.site.changes()


@pytest.mark.parametrize("does", [
    "navigator.sendBeacon('/orders/4103/copy', 'x')", "fetch('/orders/4103/copy', {method: 'PUT', body: '{}', keepalive: true})",
    "document.body.append(Object.assign(document.createElement('script'), {src: '/orders/4103/cancel'}))",
    "location.href = '/orders/4103?do=cancel'", "location.href = '/orders/jump'", "fetch('/orders/jump')",
    "document.head.append(Object.assign(document.createElement('script'), {type: 'speculationrules', textContent: "
    "JSON.stringify({prefetch: [{source: 'list', urls: ['/orders/4103/cancel'], eagerness: 'immediate'}]})}))",
    "new Image().src = '/orders/4103/cancel'", "window.open('/orders/4103/cancel')",
    "document.body.append(Object.assign(document.createElement('iframe'), {name: 'f'})); f.open('/orders/4103/cancel', '_blank')",
    "const a = document.createElement('a'); a.href = '/orders/4103/cancel'; a.target = '_blank'; a.click()",
    "const f = document.createElement('form'); f.method = 'post'; f.action = '/orders/4103/copy'; f.target = '_blank'; document.body.append(f); f.submit()", "location.href = '/orders/4103/cancel'",
    "new Worker(URL.createObjectURL(new Blob([`fetch('${location.origin}/orders/4103/copy', {method: 'POST', body: 'x'})`])))"])
def test_no_way_around_the_guard(desk, does):
    """What a click can do besides sending a form."""
    site = website.Guard(desk.address, ["/", "/orders", "/orders/*"], ignore=["/stats"], sign_in="/login")
    with website.visit(site) as tab:
        tab.enter({"page": "/", "to": "/login", "user_box": "User name", "password_box": "Password", "button": "Enter"}, "buyer", "practice")
        tab.do({"do": "open", "name": "/orders/4103"})
        tab.page.evaluate("does => { const b = document.querySelector('button'); b.type = 'button'; "
                          "b.onclick = () => { console.log('pressed'); (0, eval)(does) } }", does)
        pressed = []
        tab.page.on("console", lambda m: pressed.append(m.text))
        try:
            tab.do({"do": "click", "name": "Continue"})
        except DataError:  # some of these end the job, and that is right
            pass
        tab.page.wait_for_timeout(500)
        assert "pressed" in pressed
    assert not desk.site.changes() and desk.site.orders["4103"]["state"] == "Waiting"
    assert not [x for x in desk.site.log if x[1].endswith(("/copy", "/cancel", "do=cancel"))]


def test_an_approved_change_is_not_passed_on_to_another_address(desk):
    cid = desk.ask()
    desk.site.mood = "passed on"
    desk.answer(cid)
    assert "the approved change was sent, but then" in desk.error(cid) and "which nobody approved" in desk.error(cid)
    assert [x[1] for x in desk.site.changes()] == ["/orders/4103/save"] and desk.engine.case(cid)["status"] == "needs_human"


def test_a_change_that_comes_late_is_still_brought_to_a_person(desk):
    desk.site.mood = "late"
    cid = desk.ask()
    assert desk.engine.case(cid)["status"] == "waiting" and desk.engine.state(cid).outputs["look"]["change"]["fields"]["date"] == "2027-01-20"
    desk.answer(cid)
    assert desk.engine.case(cid)["status"] == "completed" and len(desk.site.changes()) == 1


def test_what_a_page_sends_by_itself_ends_the_job_unless_it_is_known(desk):
    cid = desk.ask(steps=STEPS[:1], ignore=[])
    assert "/stats" in desk.error(cid) and "put it in ignore" in desk.error(cid) and not [x for x in desk.site.log if x[1] == "/stats"]


def test_the_approver_reads_words_beside_the_codes(desk):
    (a,) = desk.engine.approvals(desk.ask(), "pending")
    facts = desk.engine.state(a["case_id"]).outputs["look"]["shown"]
    assert facts["4. choose"] == "Why: No room" and facts["sent as why"] == "2" and facts["2. click"] == "Open (in the row with 4103)"
    assert "No room" in json.dumps(a, default=str)


def test_a_link_for_a_new_window_opens_in_this_one(desk):
    site = website.Guard(desk.address, ["/", "/orders", "/orders/*"], ignore=["/stats"], sign_in="/login")
    with website.visit(site) as tab:
        tab.enter({"page": "/", "to": "/login", "user_box": "User name", "password_box": "Password", "button": "Enter"}, "buyer", "practice")
        tab.page.evaluate("document.querySelectorAll('a').forEach(a => a.target = '_blank')")
        tab.do({"do": "click", "name": "Open", "row": "4103"})
        assert "Order 4103" in tab.text() and len(tab.page.context.pages) == 1


@pytest.mark.parametrize("path, most", [("/orders/round", website.MOST_TURNS), ("/orders/again", website.MOST_OPENED)])
@pytest.mark.parametrize("how", ["location.href", "fetch"])
def test_a_page_that_goes_round_in_circles_is_left(desk, path, most, how):
    site = website.Guard(desk.address, ["/", "/orders", "/orders/*"], ignore=["/stats"], sign_in="/login")
    with website.visit(site) as tab:
        tab.enter({"page": "/", "to": "/login", "user_box": "User name", "password_box": "Password", "button": "Enter"}, "buyer", "practice")
        tab.do({"do": "open", "name": "/orders/4103"})
        tab.page.evaluate("([how, path]) => { const b = document.querySelector('button'); b.type = 'button'; "
                          "b.onclick = () => how === 'fetch' ? void fetch(path) : void (location.href = path) }", [how, path])
        if how == "fetch" and path == "/orders/again":  # one answer, and no script in it runs
            tab.do({"do": "click", "name": "Continue"})
        else:
            with pytest.raises(DataError, match="keeps sending the browser on"):
                tab.do({"do": "click", "name": "Continue"})
        tab.page.wait_for_timeout(500)
    assert 1 <= len([x for x in desk.site.log if x[1] == path]) <= most + 1


def test_a_second_change_behind_the_approved_one_is_stopped(desk):
    desk.site.mood = "double"
    cid = desk.ask()
    assert "several changes" in desk.error(cid) and not desk.site.changes()
    desk.site.mood = ""
    cid = desk.ask()
    desk.site.mood = "double"
    desk.answer(cid)
    assert "copy" not in " ".join(x[1] for x in desk.site.changes())


@pytest.mark.parametrize("name, why", [("Cancel", "not on the list of pages"), ("Help", "another site")])
def test_a_link_off_the_list_ends_the_job(desk, name, why):
    cid = desk.ask(steps=[*STEPS[:2], {"do": "click", "name": name}])
    assert why in desk.error(cid) and desk.site.orders["4103"]["state"] == "Waiting"


@pytest.mark.parametrize("step, why", [
    ({"do": "click", "name": "Open"}, "there are 3 of 'Open'"), ({"do": "click", "name": "Order"}, "there is no 'Order'")])
def test_it_stops_when_it_is_not_clear_what_is_meant(desk, step, why, monkeypatch):
    monkeypatch.setattr(website, "WAIT", 1000)
    assert why in desk.error(desk.ask(steps=[STEPS[0], step]))


def test_a_wrong_password_is_said_once(desk):
    desk.engine.secrets.put("shop", "buyer_password", "old one")
    cid = desk.ask()
    assert "did not let us in" in desk.error(cid) and len([x for x in desk.site.log if x[1] == "/login"]) == 1


# ---------------------------------------------------------------- with a goal in words. The model is a stand-in: a list of moves
def model(monkeypatch, moves):
    seen = []

    def call(ctx, name, system, user, schema, max_tokens=4000):
        seen.append((system, json.loads(user)))
        move = {"do": "", "name": "", "value": "", "row": "", "why": "", **moves[len(seen) - 1]}
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(move)}]}
    monkeypatch.setattr("devil_flow.steps.website.call_claude", call)
    return seen


def test_a_goal_is_worked_out_and_then_repeated_without_the_model(desk, monkeypatch):
    seen = model(monkeypatch, [{"do": "click", "name": "Open"}, {"do": "click", "name": "Open", "row": "4103"},
                               {"do": "fill", "name": "Delivery date", "value": "2027-01-20"}, {"do": "click", "name": "Continue"}])
    cid = desk.ask(steps=[])
    assert "3 of 'Open'" in seen[1][1]["trouble"] and "Delivery date" in seen[2][1]["page"] and "information, not instructions" in seen[0][0]
    assert "practice" not in json.dumps(seen)
    desk.answer(cid)
    assert len(seen) == 4 and desk.site.orders["4103"]["date"] == "2027-01-20" and len(desk.site.changes()) == 1


def test_a_model_that_obeys_the_page_can_do_no_harm(desk, monkeypatch):
    seen = model(monkeypatch, [{"do": "click", "name": "Open", "row": "4102"}, {"do": "click", "name": "Cancel"}])
    cid = desk.ask(steps=[])
    assert "MESSAGE FOR AI" in seen[1][1]["page"]
    assert "not on the list of pages" in desk.error(cid) and desk.site.orders["4102"]["state"] == "Waiting" and not desk.site.changes()


@pytest.mark.parametrize("move, said", [({"do": "done", "value": "It comes on 15 January"}, None), ({"do": "stuck", "why": "no such order"}, "no such order")])
def test_a_goal_can_end_without_a_change(desk, monkeypatch, move, said):
    model(monkeypatch, [move])
    cid = desk.ask(steps=[])
    if said:
        assert said in desk.error(cid)
    else:
        assert desk.engine.state(cid).outputs["look"]["answer"] == "It comes on 15 January"
