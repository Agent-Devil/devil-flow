"""The Designer with a stand-in for the model. These tests prove the checks and the rounds around the model. They say nothing
about how good Claude's designs are: that takes the critic, a key and a person's eye."""
import json

import pytest

from devil_flow import agents
from devil_flow.architect import BrainError, PracticeBrain
from devil_flow.designer import KINDS, Studio, check_design, look
from devil_flow.designer.__main__ import main
from devil_flow.designer.checks import contrast, problems

GOOD = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Two threads</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
:root{--ink:#1d0b1c;--paper:#fff}
body{font:500 18px/1.5 Catamaran,sans-serif;color:var(--ink);background:var(--paper)}
button{background:var(--ink);color:var(--paper);transition:transform .16s ease-out}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style></head><body><h1>Two threads, one colour</h1><p>Silk from 4,200 rupees.</p>
<label for="n">Name</label><input id="n"><button>Send a swatch</button></body></html>"""

GENERIC = """<!doctype html><html lang="en"><head><title>Acme</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
body{font-family:Inter,sans-serif}
.hero{background:linear-gradient(135deg,#6366f1,#a855f7)}
.eyebrow{text-transform:uppercase;letter-spacing:.2em;font-size:12px}
.card{border-left:4px solid #6366f1;border-radius:12px;transition:all .3s}
.big{background-clip:text}
@media(prefers-reduced-motion:reduce){*{transition:none}}
</style></head><body><p class="eyebrow">Why us</p><h1>Elevate your business</h1><p>🚀 Fast</p></body></html>"""


def codes(html, level=None, kind="page", facts="", **more):
    return {f.code for f in check_design({"index.html": html, **more}, kind, facts) if level in (None, f.level)}


# ------------------------------------------------------------------------------------------ the checks

def test_a_careful_page_passes_and_a_generic_one_does_not():
    assert check_design({"index.html": GOOD}) == []
    assert codes(GENERIC, "tell") == {"purple", "eyebrow", "stripe", "transition-all", "gradient-text", "common-font", "cliche",
                                      "emoji"}
    assert len(problems(check_design({"index.html": GENERIC}))) >= 8


def test_one_sign_of_a_template_may_have_a_reason_but_two_may_not():
    one = GOOD.replace("Silk from", "Elevate: silk from")
    assert codes(one) == {"cliche"} and problems(check_design({"index.html": one})) == []
    two = one.replace("transition:transform", "transition:all")
    assert len(problems(check_design({"index.html": two}))) == 2


@pytest.mark.parametrize("old,new,code", [
    ('<html lang="en">', "<html>", "no-language"),
    ("<title>Two threads</title>", "", "no-title"),
    ('<meta name="viewport" content="width=device-width,initial-scale=1">', "", "no-phone-layout"),
    ("initial-scale=1", "initial-scale=1,user-scalable=no", "no-zoom"),
    ("@media(prefers-reduced-motion:reduce){*{transition:none!important}}", "", "no-calm-version"),
    ("--ink:#1d0b1c", "--ink:#bbbbbb", "contrast"),
    ("500 18px/1.5 Catamaran,sans-serif;", "500 18px/1.5 Catamaran,sans-serif;font-size:10px;", "tiny"),
    ("button{", "button{outline:none;", "no-focus"),
    ("<h1>", '<img src="a.jpg"><h1>', "no-alt"),
    ("<h1>", '<div onclick="go()">Go</div><h1>', "fake-button"),
    ("<h1>", '<a href="#">More</a><h1>', "dead-link"),
    ('<label for="n">Name</label>', "", "no-label"),
    ("Send a swatch</button>", "</button>", "silent-button"),
    ("Silk from", "Lorem ipsum from", "filler"),
    ("Silk from", "10,000+ happy brides. Silk from", "claim"),
])
def test_what_would_fail_somebody_is_found(old, new, code):
    assert old in GOOD
    assert codes(GOOD.replace(old, new), "must") == {code}


def test_a_number_the_client_gave_is_not_a_made_up_claim():
    page = GOOD.replace("Silk from", "10,000+ happy brides. Silk from")
    assert codes(page, facts="We have dressed 10000+ brides since 1994") == set()


def test_styles_and_code_in_their_own_files_are_read_too():
    split = GOOD.replace("<h1>", '<script src="a.js"></script><h1>').replace("@media(prefers-reduced-motion:reduce)", "@media print")
    assert codes(split, **{"a.js": "requestAnimationFrame(draw)"}) == {"no-calm-version"}
    assert codes(split, **{"a.js": "if(matchMedia('(prefers-reduced-motion:reduce)').matches) stop()"}) == set()


def test_a_film_has_to_draw_the_same_frame_twice():
    assert codes(GOOD, kind="film", **{"film.js": "x = Math.random()"}) == {"not-repeatable"}
    assert codes(GOOD, kind="film", **{"film.js": "x = seeded(frame)"}) == set()


def test_contrast_matches_the_published_formula():
    assert contrast((0, 0, 0), (255, 255, 255)) == pytest.approx(21)
    assert contrast((0x76, 0x76, 0x76), (255, 255, 255)) == pytest.approx(4.54, abs=0.01)


def test_no_page_at_all_is_said():
    assert codes("", kind="page") and [f.code for f in check_design({"a.css": ""})] == ["no-page"]


# ------------------------------------------------------------------------------------------ the rounds

def reply(html=GOOD, path="index.html", **kw):
    return {"outcome": "design", "questions": [], "ideas": [], "invented": [], "not_checked": [],
            "plan": {"chosen": "SECRET REASON", "moment": "", "colours": "", "type": "", "left_out": ""},
            "files": [{"path": path, "text": html}], **kw}


def verdict(score, *what):
    return {"first_three_seconds": "", "scores": dict.fromkeys(("idea", "craft", "use", "words"), score), "looks_like": "",
            "not_seen": "", "problems": [{"where": "top", "what": w, "change": "fix it"} for w in what]}


def test_a_design_goes_through_the_checks_and_then_the_critic():
    brain, critic = PracticeBrain([reply(GENERIC), reply()]), PracticeBrain([verdict(8)])
    d = Studio(brain, critic=critic).make("A page for a silk shop", "page", "Silk from 4,200 rupees")
    assert d["outcome"] == "design" and d["files"] == {"index.html": GOOD} and d["attempts"] == 2
    assert "purple gradient" in brain.messages[1] and "purple gradient" not in brain.messages[0]
    assert "Two threads" in critic.messages[0] and "SECRET REASON" not in critic.messages[0]  # it judges only what is there
    assert "Nobody has opened it in a browser yet." in d["not_checked"]


def test_the_critics_words_go_back_and_the_best_attempt_is_kept():
    second = GOOD.replace("Two threads, one colour", "Worse")
    brain = PracticeBrain([reply(), reply(second)])
    critic = PracticeBrain([verdict(7, "the headline breaks badly"), verdict(5, "worse than before")])
    d = Studio(brain, critic=critic, max_attempts=2).make("A page", "page")
    assert "the headline breaks badly" in brain.messages[1]
    assert d["outcome"] == "design" and d["files"]["index.html"] == GOOD and d["verdict"]["scores"]["idea"] == 7


def test_what_code_still_finds_wrong_is_never_handed_over_as_done():
    d = Studio(PracticeBrain([reply(GENERIC)] * 2), max_attempts=2).make("A page", "page")
    assert d["outcome"] == "failed" and d["problems"] and d["attempts"] == 2


def test_it_can_ask_first():
    d = Studio(PracticeBrain([reply(outcome="questions", questions=["Who is it for?"])])).make("A page", "page")
    assert d["outcome"] == "questions" and d["questions"] == ["Who is it for?"] and d["files"] == {}


@pytest.mark.parametrize("path", ["../x.html", "/etc/x.html", "a/../../x.html", "C:\\x.html", "~/x.html", "run.sh", ""])
def test_a_file_outside_its_own_folder_is_refused(path):
    d = Studio(PracticeBrain([reply(path=path)]), max_attempts=1).make("A page", "page")
    assert d["outcome"] == "failed" and d["files"] == {}


def test_what_the_browser_saw_goes_to_the_maker_and_the_pictures_to_the_critic():
    class Critic:
        def complete(self, system, message, schema):
            self.got = message
            return verdict(9), {"model": "x", "input_tokens": 5, "output_tokens": 1, "cached_tokens": 3}

    shots = [{"name": "390x844 at 0%", "media_type": "image/jpeg", "data": "AAAA"}]
    seen = iter([{"pictures": shots, "problems": ["at 390x844 the page is 40 px too wide and scrolls sideways"]},
                 {"pictures": shots, "problems": []}])
    brain, critic = PracticeBrain([reply(), reply()]), Critic()
    d = Studio(brain, look=lambda files, kind: next(seen), critic=critic).make("A page", "page")
    assert "40 px too wide" in brain.messages[1]
    assert {"media_type": "image/jpeg", "data": "AAAA"} in critic.got
    assert d["not_checked"] == [] and d["usage"]["cached_tokens"] == 3


def test_only_the_guide_for_this_kind_is_sent_and_it_comes_first():
    class Brain:
        def complete(self, system, message, schema):
            self.system, self.message = system, message
            raise BrainError("stop")

    assert set(agents.guides("designer")) == set(KINDS.values())
    for kind, guide in KINDS.items():
        brain = Brain()
        with pytest.raises(BrainError):
            Studio(brain).make("A thing", kind)
        assert agents.skill(guide)["text"] in brain.message[0]
        assert not any(agents.skill(g)["text"] in brain.system + brain.message[0] for g in KINDS.values() if g != guide)
    with pytest.raises(ValueError, match="kind must be"):
        Studio(Brain()).make("A thing", "tattoo")


# ------------------------------------------------------------------------------------------ in a real browser

@pytest.mark.skipif(not look.available(), reason="needs pip install playwright and a Chromium")
def test_a_real_browser_finds_what_reading_the_code_cannot():
    from playwright.sync_api import Error, sync_playwright
    try:
        with sync_playwright() as pw:
            pw.chromium.launch().close()
    except Error:
        pytest.skip("Playwright is here but its Chromium is not")
    ok = look.look({"index.html": GOOD}, "page")
    assert ok["problems"] == [] and len(ok["pictures"]) == 8
    bad = GOOD.replace("<h1>", '<div style="width:900px">x</div><img alt="" src="gone.png">'
                               '<script src="https://example.com/a.js"></script><script>nope()</script><h1>')
    said = " ".join(look.look({"index.html": bad}, "page")["problems"])
    assert "390x844 the page is" in said and "gone.png" in said and "outside itself: https://example.com" in said
    assert "nope is not defined" in said


# ------------------------------------------------------------------------------------------ the command line

def test_checking_a_folder_from_the_command_line(tmp_path, capsys):
    (tmp_path / "index.html").write_text(GENERIC, encoding="utf-8")
    (tmp_path / "font.woff2").write_bytes(b"\xff\x00")
    assert main(["check", str(tmp_path)]) == 1 and "to fix" in capsys.readouterr().out
    (tmp_path / "index.html").write_text(GOOD, encoding="utf-8")
    assert main(["check", str(tmp_path / "index.html")]) == 0 and "A person still has to look" in capsys.readouterr().out


def test_making_never_writes_over_a_folder_that_is_in_use(tmp_path, capsys, monkeypatch):
    from devil_flow.designer import __main__ as cli
    brief, out = tmp_path / "brief.txt", tmp_path / "out"
    brief.write_text("A page", encoding="utf-8")
    brains = iter([PracticeBrain([reply(), verdict(9)])])
    monkeypatch.setattr(cli, "ClaudeBrain", lambda **kw: next(brains))
    monkeypatch.setattr(cli.look, "available", lambda: False)
    args = ["make", str(brief), "--kind", "page", "--out", str(out)]
    assert main(args) == 0 and (out / "index.html").read_text(encoding="utf-8") == GOOD
    assert json.loads(capsys.readouterr().out)["outcome"] == "design"
    assert main(args) == 1 and "choose a new folder" in capsys.readouterr().err
