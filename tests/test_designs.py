"""The Design page: who may use it, what a start costs, what the model is told, and how a design is shown."""
import base64
import io
import json
import shutil
import subprocess
import urllib.error
import urllib.request
import zipfile

import pytest

from devil_flow import designs, home_screen
from devil_flow.access import Session, User
from devil_flow.api import Api
from devil_flow.architect.company import Company
from devil_flow.architect.core import Architect
from devil_flow.architect.desk import ArchitectDesk
from devil_flow.architect.render import to_markdown
from devil_flow.designer.checks import check_design, problems
from devil_flow.errors import AccessDenied
from devil_flow.practice_designer import QUESTION, PracticeStudio
from devil_flow.storage import FILES, FRESH, MB, NoRoom, Storage

from test_api import call, serve
from test_architect import PracticeBrain, company, profile, sample  # noqa: F401
from test_looks import png

BRIEF = "A page where people order lamps, for shops that buy ten or more at a time."


class Studio(PracticeStudio):
    """Remembers what it was told."""

    def __init__(self, outcome=None):
        self.told, self.outcome = [], outcome

    def make(self, brief, kind, facts="", files=None, answers=None, changes=None, last=None, masker=None):
        self.told.append({"brief": brief, "kind": kind, "facts": facts, "files": files, "answers": answers, "changes": changes, "last": last, "masker": masker})
        out = super().make(brief, kind, facts, files, answers, changes, last, masker)
        if self.outcome == "crash":
            raise RuntimeError("no connection")
        return {**out, "outcome": "failed", "problems": ["pale text"]} if self.outcome == "failed" else out


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")


def of(engine, who="kavya", role="owner", tenant="kaveri"):
    return Session(engine, User(tenant, who, role)).designs


def ready(engine, brief=BRIEF, **kw):
    id_ = of(engine).ask("page", brief, **kw)["id"]
    assert designs.tick(engine, PracticeStudio()) == 1
    return id_


# ---------------------------------------------------------------- the way of one design

def test_from_a_sentence_to_the_files(engine, on):
    mine, studio = of(engine), Studio()
    id_ = mine.ask("page", BRIEF, "Ten lamps cost 9,000 rupees")["id"]
    assert mine.show(id_)["status"] == "waiting" and mine.show(id_)["versions"] == []
    designs.tick(engine, studio)
    assert studio.told[0]["brief"] == BRIEF and "9,000" in studio.told[0]["facts"] and studio.told[0]["last"] is None
    with pytest.raises(ValueError, match="say yes"):
        mine.file(id_)
    mine.change(id_, "Make the button bigger")
    designs.tick(engine, studio)
    assert studio.told[1]["changes"] == ["Make the button bigger"] and "index.html" in studio.told[1]["last"]["files"]
    mine.change(id_, "Say it in Telugu too")
    designs.tick(engine, studio)
    assert studio.told[2]["changes"] == ["Make the button bigger", "Say it in Telugu too"]
    with pytest.raises(ValueError, match="newer version"):
        mine.approve(id_, 2)
    mine.approve(id_, 3)
    content, kind = mine.file(id_)
    assert kind == "application/zip" and b"Telugu" in zipfile.ZipFile(io.BytesIO(content)).read("index.html")
    assert [v["n"] for v in mine.show(id_)["versions"]] == [3, 2, 1]


def test_a_question_waits_for_a_person_and_an_empty_answer_leaves_it_to_the_designer(engine, on):
    mine, studio = of(engine), Studio()
    id_ = mine.ask("page", "A lamp page")["id"]
    designs.tick(engine, studio)
    assert mine.show(id_)["questions"] == [QUESTION] and designs.tick(engine, studio) == 0
    with pytest.raises(ValueError, match="every question"):
        mine.answer(id_, [])
    mine.answer(id_, [""])
    designs.tick(engine, studio)
    assert studio.told[1]["answers"] == [{"question": QUESTION, "answer": designs.YOU_DECIDE}] and mine.show(id_)["status"] == "ready"


@pytest.mark.parametrize("outcome, said", [("failed", "checks"), ("crash", "halfway")])
def test_a_change_that_fails_keeps_what_was_there_and_the_words(engine, on, outcome, said):
    mine, id_ = of(engine), ready(engine)
    mine.change(id_, "Make it blue")
    designs.tick(engine, Studio(outcome))
    x = mine.show(id_)
    assert (x["status"], x["version"], x["change"], x["changes"]) == ("ready", 1, "Make it blue", []) and said in x["trouble"]
    mine.approve(id_, 1)
    assert mine.show(id_)["trouble"] is None


def test_what_broke_off_is_never_paid_for_again_by_itself(engine, clock, on):
    mine = of(engine)
    id_ = mine.ask("page", BRIEF)["id"]

    class Dies(Studio):
        def make(self, *a, **kw):
            raise SystemExit

    with pytest.raises(SystemExit):
        designs.tick(engine, Dies())
    assert mine.show(id_)["status"] == "making" and designs.tick(engine, Studio()) == 0
    clock.advance(designs.BUSY + 1)
    assert designs.tick(engine, Studio()) == 0 and mine.show(id_)["status"] == "failed"
    mine.start(id_)
    assert designs.tick(engine, Studio()) == 1 and mine.show(id_)["status"] == "ready"


def test_a_result_that_comes_after_it_was_given_up_changes_nothing(engine, clock, on):
    mine = of(engine)
    id_ = mine.ask("page", BRIEF)["id"]

    class Slow(Studio):
        def make(self, *a, **kw):
            clock.advance(designs.BUSY + 1)
            designs.tick(engine, Studio())  # another worker comes by
            return super().make(*a, **kw)

    designs.tick(engine, Slow())
    assert mine.show(id_)["status"] == "failed" and mine.show(id_)["version"] == 0


# ---------------------------------------------------------------- money

def test_a_client_has_a_limit_and_failures_and_changes_count(engine, clock, on, monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_DESIGNS_A_MONTH", "2")
    mine, id_ = of(engine), ready(engine)
    mine.change(id_, "Bigger")
    assert mine.list()["left"] == 0  # one that waits counts already
    designs.tick(engine, Studio("failed"))
    for attempt in (lambda: mine.ask("page", BRIEF), lambda: mine.change(id_, "Bigger")):
        with pytest.raises(ValueError, match="all 2 designs"):
            attempt()
    assert mine.show(id_)["status"] == "ready"
    assert of(engine, tenant="zenith").list()["left"] == 2
    clock.advance(designs.MONTH + 1)
    assert mine.list()["left"] == 2


def test_designs_count_as_files_and_a_full_database_starts_none(engine, clock, on, monkeypatch):
    before = engine.storage.measure()["files"]
    id_ = ready(engine)
    kept = engine.store.one("SELECT LENGTH(files) AS n FROM design_versions")["n"]
    assert engine.storage.measure()["files"] - before >= kept
    engine.storage.limit = 1000 * MB
    monkeypatch.setattr(Storage, "measure", lambda self: {"total": 0, "files": int(FILES * 1000 * MB)})
    clock.advance(FRESH)
    mine = of(engine)
    for start in (lambda: mine.ask("page", BRIEF), lambda: mine.change(id_, "Bigger")):
        with pytest.raises(NoRoom):  # before anything is paid for
            start()
    assert mine.show(id_)["status"] == "ready"
    mine.approve(id_, 1)  # a yes always goes on


def test_the_same_form_sent_twice_is_made_once(engine, on):
    mine = of(engine)
    assert mine.ask("page", BRIEF, None, "abc") == mine.ask("page", BRIEF, None, "abc")
    assert len(mine.list()["items"]) == 1 and designs.tick(engine, Studio()) == 1


def test_without_a_key_nothing_can_be_started(engine, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert of(engine).list()["on"] is False and designs.claude_studio() is None
    with pytest.raises(ValueError, match="not switched on"):
        of(engine).ask("page", BRIEF)


# ---------------------------------------------------------------- who

@pytest.mark.parametrize("role", ["viewer", "member", "engineer"])
def test_only_the_owner_and_managers(engine, role):
    with pytest.raises(AccessDenied):
        of(engine, role=role)


def test_another_client_finds_nothing(engine, on):
    id_, other = ready(engine), of(engine, tenant="zenith")
    assert other.list()["items"] == []
    for attempt in (lambda: other.show(id_), lambda: other.file(id_), lambda: other.approve(id_, 1), lambda: other.remove(id_)):
        with pytest.raises(KeyError):
            attempt()


# ---------------------------------------------------------------- what the model is told

def test_the_designer_knows_the_company_and_reads_no_names_or_passwords(engine, on, profile):  # noqa: F811
    from devil_flow.discovery.handover import Handover
    Handover(engine, "kaveri").set_up(profile)
    engine.secrets.put("kaveri", "shop_token", "hunter2-hunter2")
    name = "Lakshmi Iyer"
    engine.store.run("INSERT INTO profiles (tenant, user_id, name, title) VALUES ('kaveri', 'lakshmi', ?, NULL)", (name,))
    Session(engine, User("kaveri", "kavya", "owner")).looks.save_company({"colour": "#1f66e0", "logo": base64.b64encode(png()).decode()})
    studio = Studio()
    of(engine).ask("page", BRIEF, f"Ask {name}. Token hunter2-hunter2")
    designs.tick(engine, studio)
    [t] = studio.told
    assert profile["name"] in t["facts"] and "#1f66e0" in t["facts"] and t["files"]["logo.png"].startswith(b"\x89PNG")
    hidden = t["masker"].text(t["facts"])
    assert name in t["facts"] and name not in hidden and "hunter2" not in hidden


# ---------------------------------------------------------------- from the Architect

def test_an_approved_automation_brings_its_screens_and_starts_none(engine, on, company):  # noqa: F811
    j = sample("marketing_post")
    reply = {**j["replies"][-1], "designs": [{"kind": "screen", "what": "Posts of this week", "brief": "The brand manager opens it on Monday to see what goes out."}]}
    desk = ArchitectDesk(engine, Architect(PracticeBrain([*j["replies"][:-1], reply])))
    p = desk.ask("kaveri", j["job"], company, "asha", answers=j["answers"])
    assert "Posts of this week" in to_markdown(p["design"], company) and of(engine).list()["items"] == []
    engine.secrets.put("kaveri", "instagram_token", "x")
    desk.approve("kaveri", p["proposal_id"], p["fingerprint"], company, "farhan")
    mine, studio = of(engine), Studio()
    [x] = mine.list()["items"]
    assert x["status"] == "wanted" and x["title"] == "Posts of this week" and x["for"] and designs.tick(engine, studio) == 0
    mine.start(x["id"])
    designs.tick(engine, studio)
    assert studio.told[0]["kind"] == "screen" and p["design"]["summary"] in studio.told[0]["facts"] and "Instagram" in studio.told[0]["facts"]


# ---------------------------------------------------------------- looking at it, over HTTP

@pytest.fixture
def site(engine, on):
    from devil_flow.access import Users
    keys = {who: Users(engine).add("kaveri", who, role) for who, role in (("kavya", "owner"), ("asha", "member"))}
    srv, base = serve(Api(engine, token="t0ken").handler())
    yield base, {who: {"Authorization": f"Bearer {k}"} for who, k in keys.items()}
    srv.shutdown()


def test_the_page_asks_shows_and_takes_the_files(site, engine):
    base, as_ = site
    assert call(base, "GET", "/designs", headers=as_["asha"])[0] == 403
    code, made = call(base, "POST", "/designs", {"kind": "page", "brief": BRIEF, "send_id": "1"}, headers=as_["kavya"])
    assert code == 201
    designs.tick(engine, PracticeStudio())
    x = call(base, "GET", f"/designs/{made['id']}", headers=as_["kavya"])[1]
    with urllib.request.urlopen(base + x["versions"][0]["see"]) as r:
        page, policy = r.read().decode(), r.headers["Content-Security-Policy"]
    assert "order lamps" in page and policy.startswith("sandbox allow-scripts;") and "connect-src 'none'" in policy and "allow-same-origin" not in policy
    assert call(base, "POST", f"/designs/{made['id']}/approve", {"version": 1}, headers=as_["kavya"])[0] == 200
    with urllib.request.urlopen(urllib.request.Request(base + f"/designs/{made['id']}/file", headers=as_["kavya"])) as r:
        assert r.headers["Content-Type"] == "application/zip" and "attachment" in r.headers["Content-Disposition"]
    assert call(base, "POST", f"/designs/{made['id']}/nothing", {}, headers=as_["kavya"])[0] == 404


def test_an_address_works_for_an_hour_and_only_as_it_was_given(site, engine, clock):
    base, id_ = site[0], ready(engine)
    good = of(engine).show(id_)["versions"][0]["see"]

    def code(path):
        try:
            with urllib.request.urlopen(base + path) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    assert code(good) == 200
    for bad in (good.replace("kaveri", "zenith"), good.replace("~1~", "~2~"), good.replace("index.html", "../store.py"), good.replace("index.html", "other.html"), good[:-14] + "0/index.html"):
        assert code(bad) == 404
    clock.advance(designs.SEEN_FOR + 5)
    assert code(good) == 404


def test_what_a_person_typed_is_text_in_the_practice_design(engine, on):
    id_ = ready(engine, "<script>alert(1)</script> a page where people order lamps for their shop")
    files = designs._version(engine.for_tenant("kaveri").store, "kaveri", id_, 1)["files"]
    assert "<script>alert" not in files["index.html"]


@pytest.mark.parametrize("kind", designs.KINDS)
def test_the_practice_design_passes_our_own_checks(kind):
    assert problems(check_design(PracticeStudio().make(BRIEF, kind)["files"], kind, BRIEF)) == []


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_list_puts_what_needs_a_person_first():
    code = """
const el = (tag, cls, ...c) => ({tag, cls, c: c.filter(Boolean)}), button = (cls, f, ...c) => ({c}), line = (title, text) => title + ': ' + text;
""" + (home_screen.WEB / "designs.js").read_text(encoding="utf-8") + """
const x = (title, status, f) => ({id: title, title, status, for: f});
console.log(JSON.stringify([designsPart(null), designsPart({on: false, left: 1, items: []}), designsPart({on: true, left: 0, items: [x('A', 'approved'), x('B', 'ready', 'Leads')]})]));"""
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    nothing, off, two = json.loads(out.stdout)
    assert nothing is None and off is None and json.dumps(two).index("B: Ready to look at, for Leads") < json.dumps(two).index("A: Approved") and "used up" in json.dumps(two)
