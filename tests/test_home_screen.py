"""The start page, and the two requests everyone can send from it."""
import base64
import hashlib
import json
import re
import shutil
import subprocess
import urllib.request

import pytest

from devil_flow import home_screen
from devil_flow.access import Users
from devil_flow.api import Api
from devil_flow.demo import FORMS, Demo
from devil_flow.practice import PracticeServer

from test_api import call, serve


@pytest.fixture
def site():
    world = PracticeServer().start()
    said = []
    demo = Demo(world, say=lambda *text: said.append(" ".join(map(str, text))))
    keys = demo.keys()
    keys["other"] = Users(demo.engine).add("zenith", "asha", "owner")
    srv, base = serve(Api(demo.engine, token="t0ken").handler())
    as_ = {who: {"Authorization": f"Bearer {key}"} for who, key in keys.items()}

    def ask(who, door, **values):
        code, d = call(base, "POST", "/app/submit", {"door": door, "values": values}, headers=as_[who])
        demo.engine.run_until_idle()
        demo.messages.deliver()
        return code, d

    ask.owner = Users(demo.engine).add("kaveri", "kavya", "owner")
    ask.said = said  # every message that went out

    def see(who):
        code, d = call(base, "GET", "/app/data", headers=as_[who])
        assert code == 200
        return d

    def waiting(who):
        return see(who)["mine"]

    def answer(who, approval, yes, note=""):
        out = call(base, "POST", f"/approvals/{approval['approval_id']}/decide", {"decision": "approve" if yes else "reject", "note": note}, headers=as_[who])
        demo.engine.run_until_idle()
        demo.messages.deliver()
        return out

    yield base, ask, see, waiting, answer
    srv.shutdown()
    demo.close()
    world.stop()


def test_the_page_needs_no_login_holds_no_data_and_runs_only_its_own_code(site):
    base, *_ = site
    with urllib.request.urlopen(base + "/home") as r:
        page, headers = r.read().decode(), r.headers
    policy = headers["Content-Security-Policy"]
    for tag in ("script", "style"):
        body = re.search(rf"<{tag}>(.*?)</{tag}>", page, re.S)[1]
        assert "sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() in policy
    assert "font-src 'self'" in policy and "unsafe" not in policy
    assert "innerHTML" not in page and "kaveri" not in page


def test_its_typeface_is_served_and_nothing_else_from_that_folder(site):
    base, *_ = site
    asked_for = set(re.findall(r"url\((/home/[^)]+)\)", home_screen.PAGE))
    assert asked_for == set(home_screen.FONTS)
    for path in asked_for:
        with urllib.request.urlopen(base + path) as r:
            assert r.headers["Content-Type"] == "font/woff2" and r.read(4) == b"wOF2"
    for path in ("/home/home.js", "/home/../api.py", "/home/anek-LICENSE.txt"):
        assert call(base, "GET", path)[0] != 200


def test_a_leave_request_goes_to_the_lead_and_the_answer_comes_back(site):
    _, ask, see, waiting, answer = site
    assert ask("asha", "leave", first_day="2027-01-04", last_day="2027-01-05", reason="My sister's wedding")[0] in (200, 201)
    [a] = waiting("ravi")
    assert not waiting("marketing_head")
    assert answer("ravi", a, True, "Enjoy it")[0] == 200
    [mine] = [c for c in see("asha")["asked"] if c["flow"] == "leave_request"]
    assert mine["state"] == "approved" and mine["answer"]["by"]["id"] == "ravi" and mine["answer"]["note"] == "Enjoy it"


def test_colleagues_and_other_clients_see_nothing_of_a_leave_request(site):
    _, ask, see, *_ = site
    ask("asha", "leave", first_day="2027-01-04", last_day="2027-01-05", reason="My sister's wedding")
    for who in ("ops", "brand_manager", "marketing_head", "other"):
        assert "wedding" not in str(see(who)) and "2027-01-04" not in str(see(who))


@pytest.mark.parametrize("who, amount, decides", [("asha", "10,000", "ravi"), ("asha", "10,001", "marketing_head"),
                                                  ("ravi", "500", "marketing_head")])
def test_the_amount_decides_who_answers_and_never_the_one_who_asks(site, who, amount, decides):
    _, ask, _, waiting, _ = site
    ask(who, "spend", what="A new weighing scale", amount=amount)
    for person in {"asha", "ravi", "marketing_head", "brand_manager", "ops"}:
        assert len(waiting(person)) == (person == decides)


def test_whoever_reads_the_question_elsewhere_sees_the_amount(site):
    _, ask, _, waiting, _ = site
    ask("asha", "spend", what="Forty chairs", amount="9000")
    assert "9,000" in waiting("ravi")[0]["message"]


def test_a_no_without_a_reason_says_so(site):
    _, ask, _, waiting, answer = site
    ask("asha", "spend", what="Forty chairs", amount="9000")
    answer("ravi", waiting("ravi")[0], False)
    assert any("no reason given" in text for text in ask.said)


def test_messages_about_leave_say_that_something_waits_and_nothing_more(site):
    _, ask, _, waiting, answer = site
    ask("asha", "leave", first_day="2027-01-04", last_day="2027-01-05", reason="My sister's wedding")
    answer("ravi", waiting("ravi")[0], False, "Too many are away")
    assert any("private request" in text for text in ask.said)
    for word in ("wedding", "2027", "Too many"):
        assert not any(word in text for text in ask.said)


def test_a_refused_request_comes_back_with_its_reason(site):
    _, ask, see, waiting, answer = site
    ask("asha", "spend", what="Forty chairs", amount="9000")
    answer("ravi", waiting("ravi")[0], False, "Ask again in January")
    [mine] = [c for c in see("asha")["asked"] if c["flow"] == "spend_request"]
    assert mine["state"] == "refused" and mine["answer"]["note"] == "Ask again in January"


@pytest.mark.parametrize("door, values", [("leave", {"first_day": "2027-01-05", "last_day": "2027-01-04"}),
                                          ("leave", {"first_day": "tomorrow", "last_day": "2027-01-04"}),
                                          ("spend", {"what": "Chairs", "amount": "about 9000"})])
def test_an_unclear_request_is_refused_and_starts_nothing(site, door, values):
    _, ask, see, *_ = site
    assert ask("asha", door, **values)[0] == 400
    assert not [c for c in see("asha")["asked"] if c["flow"] == FORMS[door]["flow"]]


def test_every_list_the_page_asks_for_is_there(site):
    """The page's code isn't run here. This finds a route that was renamed under it."""
    base, *_ = site
    asked_for = set(re.findall(r"call\('GET', '(/[^']+)'\)", home_screen.SCRIPT))
    assert {"/app/data", "/me", "/joining", "/people", "/devices", "/colleagues", "/away", "/day-sheet"} <= asked_for
    key = site[1].owner
    for path in asked_for:
        assert call(base, "GET", path, headers={"Authorization": f"Bearer {key}"})[0] == 200, path


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_only_the_key_that_ended_is_forgotten():
    """An old tab must not throw away a newer sign-in, and being refused at the wall code ends no sign-in."""
    door = "".join((home_screen.WEB / f"{name}.js").read_text(encoding="utf-8") for name in ("door", "personal"))
    code = """
const store = () => { const m = new Map(); return {getItem: k => m.has(k) ? m.get(k) : null, setItem: (k, v) => m.set(k, v), removeItem: k => m.delete(k)}; };
var sessionStorage = store(), localStorage = store(), key = '', clearOut = () => {};
""" + door + """
const both = () => [sessionStorage.getItem('key'), localStorage.getItem('key'), sessionStorage.getItem('asked')], seen = [];
keep('old'); localStorage.setItem('key', 'new'); forget('old'); seen.push(both());
sessionStorage.setItem('asked', '1'); notAsking(); seen.push(both());
keep('shared', true); seen.push(both());
forget('shared'); seen.push(both());
console.log(JSON.stringify(seen));
"""
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert json.loads(out.stdout) == [[None, "new", None], [None, "new", None], ["shared", None, None], [None, None, None]], out.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_personal_side_kept_on_the_phone_is_not_for_whoever_comes_for_one_shift():
    web = {name: (home_screen.WEB / f"{name}.js").read_text(encoding="utf-8") for name in ("door", "personal", "home")}
    leave = re.search(r"^function leave.*$", web["home"], re.M)[0]
    code = """
const store = () => { const m = new Map(); return {getItem: k => m.has(k) ? m.get(k) : null, setItem: (k, v) => m.set(k, v), removeItem: k => m.delete(k)}; };
var sessionStorage = store(), localStorage = store(), key = '', ownLook = {}, clearOut = () => {}, draw = () => {}, say = () => {};
""" + web["door"] + web["personal"] + leave + """
const seen = [], see = () => seen.push([ownKey, localStorage.getItem('personal'), sessionStorage.getItem('personal')]);
keep('asha'); keepOwn('A'); sharing.words = 'half written'; see();
leave(''); see();                       // Asha keeps it open on her phone
keep('ravi', true); see();              // Ravi, for one shift
keepOwn('R'); see();                    // starts one of his own
leave(''); see();
keep('asha'); see(); dropOwn(); see();  // Asha is back, and closes it
seen.push(sharing.words);
console.log(JSON.stringify(seen));
"""
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert json.loads(out.stdout or "null") == [["A", "A", None], ["A", "A", None], ["", "A", None], ["R", "A", "R"], ["A", "A", None], ["A", "A", None], ["", None, None], ""], out.stderr

@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_network_holds_only_what_the_lists_hold():
    """The picture at the top of the Work page: rooms with something new are lit, and only a question has a name on it."""
    code = (home_screen.WEB / "network.js").read_text(encoding="utf-8") + """
const room = (name, unread) => ({name, unread}), names = (web, lit) => web.nodes.filter(n => n.name && Boolean(n.lit) === lit).map(n => n.name).sort();
const one = workWeb([{name: 'Kaveri', rooms: [room('Notices', 0), room('Shop floor', 2)]}], [{name: ''}, {name: 'Asha'}]);
const two = workWeb([{name: 'Kaveri', rooms: [room('Notices', 0)]}, {name: 'Buyers', rooms: [room('Vizag', 1)]}], []);
const many = workWeb(Array.from({length: 40}, (_, i) => ({name: 's' + i, rooms: Array.from({length: 90}, (_, j) => room('r' + j, 1))})), Array(500).fill({name: ''}));
const joined = web => web.nodes.every((n, i) => !i || web.links.some(l => l[1] === i)) && web.nodes.every(n => n.p.every(Number.isFinite));
console.log(JSON.stringify([names(one, true), names(one, false), one.nodes.filter(n => n.lit).length, names(two, true), names(two, false), many.nodes.length < 90, [one, two, many, workWeb([], [])].every(joined)]));
"""
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60)
    assert json.loads(out.stdout or "null") == [["Asha", "Shop floor"], ["Notices"], 3, ["Vizag"], ["Buyers", "Kaveri", "Notices"], True, True], out.stderr


def _template(code: str):
    out = subprocess.run(["node", "-e", (home_screen.WEB / "template.js").read_text(encoding="utf-8") + code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_any_colour_gives_words_that_can_be_read():
    """The ready-made colours and whatever someone picks: words, links, numbers on the buttons and white on a full button."""
    bad = _template("""
const picked = ['#000000', '#ffffff', '#ffff00', '#00ff00', '#0000ff', '#ff00ff', '#808080', '#010203', '#fefefe'];
for (let i = 0; i < 1500; i++) picked.push(toHex([i * 97 % 256, i * 57 % 256, i * 31 % 256]));
const bad = [];
for (const c of [...Object.keys(COLOURS), ...picked]) for (const dark of [true, false]) {
  const [a, b, ink, page, fill] = coloursOf(c, dark), words = mixed(page, ink, .76), least = Math.min(contrast(words, page), contrast(b, dark ? DARK_WORDS : WHITE), contrast(fill, WHITE), contrast(mixed(fill, b, WASHED), WHITE), contrast(dark ? mixed(a, ink, .45) : fill, page));
  if (![a, b, ink, page, fill].flat().every(v => Number.isInteger(v) && v >= 0 && v < 256) || !(least >= 4.4) || contrast(a, page) < 3) bad.push([c, dark, least]);
}
console.log(JSON.stringify(bad));""")
    assert bad == []


def test_the_company_sets_the_template_and_each_person_their_own_view():
    tabs, plain, own, closed, odd, personal, kept = _template("""
const company = {style: 'signal', colour: 'emerald', tabs: ['news', 'chats', 'analytics', 'organisation'], own_colours: true}, mine = {style: 'core', colour: '#aabbcc', light: 'dark'};
const pick = l => [l.style, l.colour, l.light];
console.log(JSON.stringify([worn('work', company, mine).tabs, pick(worn('work', {}, {})), pick(worn('work', company, mine)), pick(worn('work', {...company, own_colours: false}, mine)),
  worn('work', {style: 'x', light: 7, tabs: ['chats', 'chats', 'news', 'news'], hide: 'all', first: 'status'}, {motion: null}), [...pick(worn('personal', company, {})), worn('personal', company, {}).tabs],
  differs(worn('work', company, mine), worn('work', company, {}))]));""")
    assert tabs == ["news", "chats", "analytics", "organisation"] and plain == ["network", "ocean", "auto"]
    assert own == ["core", "#aabbcc", "dark"] and closed == ["signal", "emerald", "dark"], "the company may keep style and colour to itself"
    assert (odd["style"], odd["light"], odd["first"], odd["motion"], odd["hide"], len(set(odd["tabs"]))) == ("network", "auto", "work", "full", [], 4)
    assert personal == ["network", "violet", "auto", ["talk", "status", "share", "friends"]], "nothing of the company reaches the Personal side"
    assert kept == {"style": "core", "colour": "#aabbcc", "light": "dark"}, "what someone didn't choose keeps following the company"


def _web(names: str, before: str, after: str):
    """Runs parts of the page in node, with `before` standing in for the browser and the parts left out."""
    web = "".join((home_screen.WEB / f"{name}.js").read_text(encoding="utf-8") for name in names.split())
    out = subprocess.run(["node", "-e", before + web + after], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_job_that_comes_back_is_said_in_plain_words():
    said = _web("jobs", "", """
const o = [{week: [0]}, {week: [0, 2, 4]}, {week: [0, 1, 2, 3, 4, 5, 6]}, {month: 1}, {month: 2}, {month: 3}, {month: 11}, {month: 12}, {month: 22}, {month: 31}];
console.log(JSON.stringify([o.map(oftenText), [0, 60, 719, 720, 1080, 1439].map(m => minuteText(m).replace('\\u00a0', ' ')), onClock(545)]));""")
    assert said[0] == ["every Monday", "every Monday, Wednesday and Friday", "every day"] + [f"on the {n} of every month" for n in ("1st", "2nd", "3rd", "11th", "12th", "22nd")] + ["on the last day of every month"]
    assert said[1:] == [["12 am", "1 am", "11:59 am", "12 pm", "6 pm", "11:59 pm"], "09:05"]


COUNTER = """
const store = () => { const m = new Map(); return {getItem: k => m.has(k) ? m.get(k) : null, setItem: (k, v) => m.set(k, v), removeItem: k => m.delete(k), all: () => [...m]}; };
var sessionStorage = store(), localStorage = store(), key = '', time = 1e12, said = [], asked = [], ended = [], room = null, view = '', half = 0, shown = '', drawnDay = '', looks = null, clearOut = () => {}, draw = () => {}, load = async () => {}, scrollTo = () => {}, say = t => { if (t) said.push(t); };
var document = {hidden: false, addEventListener: () => {}}, $ = () => ({open: false}), setInterval = () => {}, knock = async () => ({place: 'Counter 1', people: [], quiet_seconds: 180}), call = async (m, p) => { asked.push(p); }, fetch = async (p, o) => { ended.push([p, o.headers.Authorization]); };
Date.now = () => time;
localStorage.setItem('place', 'P');
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_turn_on_a_shared_phone_ends_by_itself_and_leaves_nothing_behind():
    kept, quiet, warned, over = _web("counter", COUNTER, """
(async () => {
  place = {place: 'Counter 1', people: [], quiet_seconds: 180};
  await begin('T');
  const kept = [inTurn(), localStorage.all(), sessionStorage.all()];
  for (let i = 0; i < 150; i++) { time += 1000; turnClock(); }
  const quiet = [asked.length, said.length];
  time += 14500; turnClock(); turnClock(); touch();             // the clock may skip a second, and says it once
  for (let i = 0; i < 100; i++) { time += 1000; turnClock(); }
  const warned = [said.length, asked.length, inTurn()];
  for (let i = 0; i < 81; i++) { time += 1000; turnClock(); }
  console.log(JSON.stringify([kept, quiet, warned, [said.length, said.at(-1), key, inTurn(), ended, localStorage.all()]]));
})();""")
    assert kept == [True, [["place", "P"]], []], "the turn's key is only in the page's memory"
    assert quiet == [0, 0], "nothing is asked for in quiet minutes, so the server's clock runs out too"
    assert warned == [1, 1, True], "a touch keeps the turn, here and on the server"
    assert over == [3, "Closed, because nobody touched the phone.", "", False, [["/sign-out", "Bearer T"]], [["place", "P"]]]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_job_says_what_is_missing_and_a_late_answer_undoes_no_tick():
    said, asks, kept = _web("proof", "", """
const p = (done, photo, photos = [], without = null) => ({points: done.map((d, i) => ({n: i + 1, done: d})), photo, photos, without});
const said = [null, p([true, false, false], true), p([true, false], false), p([true], true), p([true], true, ['org_1']), p([], true, [], {id: 'imran'}), p([true], false)].map(x => missing(x)), settled = p([true, false], false); settled.points[1].not_needed = 'Sunday'; said.push(missing(settled));
const card = () => ({stuck: [{case_id: 'c', step: 'do', proof: p([false, false], false)}, {case_id: 'd', step: 'do'}]}), late = card(), later = card();
ticks.set('/cases/c/steps/do/2', {at: 100, now: {done: true}});
keepTicks(late, 90); keepTicks(later, 110);
const slow = card(); ticks.set('/cases/c/steps/do/1', {at: Infinity, now: {done: true}}); sent.set('org_1', {step: '/cases/c/steps/do', at: 100}); keepTicks(slow, 90);
const gone = card(); keepTicks(gone, 110); said.push(missing(p([], true), true), slow.stuck[0].proof.photos.join(), gone.stuck[0].proof.photos.join());
console.log(JSON.stringify([said, [{points: ['a']}, {points: ['a', 'b'], photo: true}, {points: [], photo: true}, {}].map(asksFor), [late, later, slow].map(d => d.stuck[0].proof.points.map(x => x.done))]));""")
    assert said == ["", "First tick what is done, or say why it doesn't apply. 2 points are left.", "First tick what is done, or say why it doesn't apply. 1 point is left.", "Add a photo first.", "", "", "", "", "The photo is still on its way.", "org_1", ""]
    assert asks == ["1 point to tick", "2 points to tick and a photo", "a photo", ""]
    assert kept == [[False, True], [False, False], [True, True]], "only an answer asked for before the tick is out of date"


def test_no_two_parts_of_the_page_use_the_same_name():
    """They share one scope, where a second function of a name silently replaces the first."""
    names = re.findall(r"^(?:async )?(?:function|const|let) (\w+)", home_screen.SCRIPT, re.M)
    assert len(names) > 100 and [n for n in set(names) if names.count(n) > 1] == []


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_found_place_opens_only_what_there_is_a_page_for():
    lines = _web("find", """
const ICONS = {}, STATES = {waiting: 'Waiting for an answer'}, words = k => k.replace('_', ' '), who = p => p.id, niceDates = t => t, dayName = () => 'Today', clock = () => '9 am';
""", """
const now = {mine: [], stuck: [], asked: [{case_id: 'c1'}], lessons: {items: [{id: 'l1'}]}};
const at = Date.now() / 1000, all = [{kind: 'message', id: 'm', room: {id: 'r', name: 'Shop'}, n: 3, by: {id: 'ravi'}, at, words: 'Code?', next: [{n: 4, by: {id: 'hr'}, at, words: '4711'}]},
  {kind: 'lesson', id: 'l1', title: 'Till'}, {kind: 'lesson', id: 'gone', title: 'Old'}, {kind: 'request', case_id: 'c1', title: 'Leave', state: 'waiting', at}, {kind: 'request', case_id: 'c2', title: null, state: 'odd_state', at}];
console.log(JSON.stringify(all.map(p => { const [where, what, more, open] = placeOf(p); return [where, what, more.at(-1) || '', Boolean(open)]; })));""")
    assert lines == [["Shop", "Code?", "Then hr: 4711", True], ["Lesson", "Till", "", True], ["Lesson", "Old", "", False],
                     ["Request", "Leave", "Waiting for an answer, asked 9 am", True], ["Request", "A request", "odd state, asked 9 am", False]]
