import base64
import json

import pytest
from test_api import call
from test_away import DAY, ask, publish, say, team, zero  # noqa: F401
from test_client_separation import A
from test_signin import base  # noqa: F401

from devil_flow import audit
from devil_flow.access import Users
from devil_flow.errors import AccessDenied, ApprovalError
from devil_flow.originals import BIGGEST, MANY
from devil_flow.security import new_master_key

JPEG = b"\xff\xd8\xff\xe0 a photo of the broken chair"
WORDS = "Namaste, one leg of my chair is broken. Lakshmi, 2nd floor"


def b64(data):
    return base64.b64encode(data).decode()


def everything(engine):
    return json.dumps({t: engine.store.all(f"SELECT * FROM {t}") for t in ("originals", "questions", "journal", "cases", "outbox", "tasks", "approvals")}, default=str)


@pytest.fixture
def cid(engine, team):  # noqa: F811
    zero(engine)
    return ask(engine, team)


def test_whoever_may_read_the_request_reads_it_and_the_record_has_none_of_it(engine, team, cid):  # noqa: F811
    first = team["imran"].add_original(cid, WORDS)
    engine.clock.advance(5)
    photo = team["ravi"].add_original(cid, "the leg", b64(JPEG))
    for who in ("imran", "ravi", "boss"):
        rows = team[who].originals.about(cid)
        assert [(r["id"], r["kind"], r["words"], r["by"]["id"]) for r in rows] == [(first, "words", WORDS, "imran"), (photo, "picture", "the leg", "ravi")]
        assert team[who].originals.file(photo) == (JPEG, "image/jpeg") and team[who].card(cid)["originals"] == 2
    for who in ("asha", "vik"):
        with pytest.raises(KeyError):
            team[who].originals.about(cid)
        with pytest.raises(KeyError):
            team[who].originals.file(photo)
    with pytest.raises(KeyError):
        team["asha"].add_original(cid, "x")
    with pytest.raises(AccessDenied):
        team["vik"].add_original(cid, "x")
    with pytest.raises(KeyError):
        team["imran"].originals.file(first)
    raw = everything(engine)
    assert "Namaste" not in raw and "the leg" not in raw and b64(JPEG)[:20] not in raw
    assert "Added a message" in team["boss"].audit(cid) and "Added a photo" in team["boss"].audit(cid)


def test_only_files_we_know(engine, team, cid):  # noqa: F811
    add = team["imran"].add_original
    for data, kind, mime in ((b"\x89PNG\r\n\x1a\n..", "picture", "image/png"), (b"RIFF1234WEBPVP8 ", "picture", "image/webp"), (b"RIFF1234WAVEfmt ", "sound", "audio/wav"),
                             (b"OggS....", "sound", "audio/ogg"), (b"\x1aE\xdf\xa3....", "sound", "audio/webm"), (b"\0\0\0 ftypM4A ....", "sound", "audio/mp4"),
                             (b"ID3....", "sound", "audio/mpeg"), (b"%PDF-1.7", "pdf", "application/pdf")):
        got = add(cid, None, b64(data))
        (row,) = [r for r in team["imran"].originals.about(cid) if r["id"] == got]
        assert (row["kind"], row["mime"], row["words"]) == (kind, mime, None)
    for bad in (b64(b"BEGIN:VCARD"), b64(b"<html><script>"), b64(b""), "not base64!", 5, ["x"], b64(b"%PDF-" + b"x" * BIGGEST)):
        with pytest.raises(ValueError):
            add(cid, None, bad)
    for bad in (None, "", "  ", 5, "x" * 4001):
        with pytest.raises(ValueError):
            add(cid, bad)
    for _ in range(MANY - 8):
        add(cid, "one more")
    with pytest.raises(ValueError, match="at most"):
        add(cid, "too many")


def test_who_may_erase_and_when(engine, team, cid):  # noqa: F811
    mine, photo = team["imran"].add_original(cid, WORDS), team["imran"].add_original(cid, "leg", b64(JPEG))
    with pytest.raises(AccessDenied, match="whoever added"):
        team["ravi"].originals.erase(mine)
    team["imran"].originals.erase(mine)
    team["imran"].originals.erase(mine)
    row = next(r for r in team["ravi"].originals.about(cid) if r["id"] == mine)
    assert (row["words"], row["erased_by"]["id"], row["may_erase"]) == (None, "imran", False)
    assert say(engine, "ravi", cid)["approved"]
    with pytest.raises(AccessDenied, match="only the owner"):  # the yes was for this photo
        team["imran"].originals.erase(photo)
    team["boss"].originals.erase(photo)
    with pytest.raises(KeyError, match="erased"):
        team["imran"].originals.file(photo)
    assert engine.store.all("SELECT words, content FROM originals WHERE words IS NOT NULL OR content IS NOT NULL") == []
    assert [e["actor"] for e in engine.journal(cid) if e["kind"] == "original_erased"] == ["imran", "boss"] and engine.verify_chain(cid)[0]


def test_the_owner_erases_all_of_it(engine, team, cid):  # noqa: F811
    team["imran"].add_original(cid, WORDS)
    asked = team["ravi"].questions.ask(cid, "imran", "Which leg, Lakshmi's left?")
    done = team["ravi"].questions.ask(cid, "imran", "And the floor?")
    team["imran"].questions.answer(done, "The second")
    for who in ("imran", "ravi"):
        with pytest.raises(AccessDenied):
            team[who].originals.erase_all(cid)
    assert team["boss"].originals.erase_all(cid) == 3 and team["boss"].originals.erase_all(cid) == 0
    assert {(q["id"], q["words"], q["answer"], q["state"]) for q in team["ravi"].questions.about(cid)} == {(asked, None, None, "withdrawn"), (done, None, None, "answered")}
    raw = everything(engine)
    assert "Lakshmi" not in raw and "The second" not in raw and "floor?" not in raw


def test_people_take_back_their_own_words(engine, team, cid):  # noqa: F811
    q = team["ravi"].questions.ask(cid, "imran", "Which leg?")
    team["imran"].questions.answer(q, "The left")
    with pytest.raises(AccessDenied):
        team["boss"].questions.erase(q)
    team["imran"].questions.erase(q)
    (row,) = team["ravi"].questions.about(cid)
    assert (row["words"], row["answer"]) == ("Which leg?", None)
    team["ravi"].questions.erase(q)
    open_one = team["ravi"].questions.ask(cid, "imran", "Still there?")
    team["ravi"].questions.erase(open_one)
    assert team["imran"].questions.open()["for_me"] == [] and "Which leg" not in everything(engine)


def test_what_an_approver_went_by_stays(engine, team, cid):  # noqa: F811
    imran, ravi = team["imran"], team["ravi"]
    q = ravi.questions.ask(cid, "imran", "Did you get two other prices?")
    imran.questions.answer(q, "Yes, two")
    small = imran.add_original(cid, "Bill A 100")
    aid = engine.approvals(cid)[0]["approval_id"]
    imran.originals.erase(small)
    large = imran.add_original(cid, "Bill B 90000")
    for seen in ([small], [], [small, large], "x", [5]):
        with pytest.raises(ApprovalError, match="Look again"):
            ravi.decide(aid, "approve", seen=seen)
    assert ravi.decide(aid, "approve", seen=[large])["approved"]
    (yes,) = [e for e in engine.journal(cid) if e["kind"] == "approval_given"]
    assert yes["data"]["originals"] == [large]
    for who, act in ((imran, lambda: imran.questions.erase(q)), (ravi, lambda: ravi.questions.erase(q)), (imran, lambda: imran.originals.erase(large))):
        with pytest.raises(AccessDenied, match="only the owner"):
            act()
    assert ravi.questions.about(cid)[0]["answer"] == "Yes, two" and team["boss"].originals.erase_all(cid) == 2


def test_kept_while_the_work_is_open_then_90_days_or_fewer(engine, team, cid):  # noqa: F811
    team["imran"].add_original(cid, WORDS)
    still = ask(engine, team)
    team["imran"].add_original(still, WORDS)
    say(engine, "ravi", cid)
    left = lambda c: engine.store.one("SELECT COUNT(words) AS n FROM originals WHERE case_id = ?", (c,))["n"]  # noqa: E731
    engine.clock.advance(89 * DAY)
    engine.tick()
    assert left(cid) == 1
    engine.clock.advance(1.1 * DAY)
    engine.tick()
    assert left(cid) == 0 and left(still) == 1
    (row,) = team["imran"].originals.about(cid)
    assert row["erased_at"] and row["erased_by"] is None
    third = ask(engine, team)
    team["imran"].add_original(third, WORDS)
    say(engine, "ravi", third)
    for bad in (0, 91, True, "7", None, 1.5):
        with pytest.raises(ValueError):
            team["boss"].keep(bad)
    with pytest.raises(AccessDenied):
        team["ravi"].keep(7)
    engine.clock.advance(8 * DAY)
    with pytest.raises(AccessDenied):
        team["ravi"].keep_preview(7)
    assert (team["boss"].keep_preview(7), team["boss"].keep_preview(9)) == (1, 0)
    engine.clock.advance(-7.9 * DAY)
    team["boss"].keep(30)
    team["boss"].keep(7)
    assert team["imran"].kept_days() == 7
    engine.clock.advance(7.1 * DAY)
    engine.tick()
    assert left(third) == 0


def test_a_private_request_and_someone_who_only_did_a_step(engine, team):  # noqa: F811
    engine.publish({"flow": "ask", "private": True, "steps": {"t": {"type": "human.task", "params": {"title": "Pay it", "assignee": "raju"}}}})
    cid = ask(engine, team)
    team["imran"].add_original(cid, "for the hospital")
    assert team["raju"].originals.about(cid) == [] and team["raju"].card(cid)["originals"] == 0
    with pytest.raises(KeyError):
        team["raju"].add_original(cid, "x")
    engine.publish({"flow": "ask", "steps": {"t": {"type": "human.task", "params": {"title": "Fix it", "assignee": "raju"}},
                                             "u": {"type": "human.task", "needs": ["t"], "params": {"title": "Bill it", "assignee": "asha"}}}})
    cid = ask(engine, team)
    engine.clock.advance(60)
    team["imran"].add_original(cid, "the address")
    assert len(team["raju"].originals.about(cid)) == 1  # it is with them now
    team["raju"].finish_task(cid, "t", {})
    engine.run_until_idle()
    engine.clock.advance(60)
    team["imran"].add_original(cid, "for the bill")
    assert len(team["raju"].originals.about(cid)) == 0 and len(team["asha"].originals.about(cid)) == 2


def test_another_client_and_a_new_master_key(engine, team, cid, monkeypatch):  # noqa: F811
    import os
    photo = team["imran"].add_original(cid, "leg", b64(JPEG))
    stranger = Users(engine).login(Users(engine).add("sharma", "boss", "owner"))
    for act in (lambda: stranger.originals.about(cid), lambda: stranger.originals.file(photo), lambda: stranger.originals.erase(photo),
                lambda: stranger.originals.erase_all(cid), lambda: stranger.add_original(cid, "x")):
        with pytest.raises(Exception) as e:
            act()
        assert type(e.value).__name__ in ("KeyError", "TenantBreach", "AccessDenied")
    monkeypatch.setenv("DEVIL_FLOW_OLD_MASTER_KEYS", os.environ["DEVIL_FLOW_MASTER_KEY"])
    monkeypatch.setenv("DEVIL_FLOW_MASTER_KEY", new_master_key())
    assert engine.secrets.rotate() >= 1
    monkeypatch.delenv("DEVIL_FLOW_OLD_MASTER_KEYS")
    assert team["ravi"].originals.file(photo) == (JPEG, "image/jpeg") and team["ravi"].originals.about(cid)[0]["words"] == "leg"
    assert "Erased" not in audit.report(engine, cid)


def test_what_is_erased_during_a_change_of_the_master_key_stays_erased(engine, team, cid, monkeypatch):  # noqa: F811
    import threading
    import time

    from devil_flow import originals
    photo, really, workers = team["imran"].add_original(cid, "leg", b64(JPEG)), originals._bytes, []

    def slowly(*a):
        if not workers:
            workers.append(threading.Thread(target=team["imran"].originals.erase, args=(photo,)))
            workers[0].start()
            time.sleep(0.7)
        return really(*a)
    monkeypatch.setattr(originals, "_bytes", slowly)
    engine.secrets.rotate()
    workers[0].join()
    row = engine.store.one("SELECT words, content, erased_at FROM originals WHERE original_id = ?", (photo,))
    assert row["erased_at"] and row["words"] is None and row["content"] is None


def test_over_http(engine, team, cid, base):  # noqa: F811
    import urllib.request
    imran, boss = ({"Authorization": f"Bearer {Users(engine).add(A, w, r)}"} for w, r in (("imran", "member"), ("boss", "owner")))
    code, made = call(base, "POST", f"/cases/{cid}/originals", {"words": "leg", "content": b64(JPEG)}, imran)
    assert code == 201
    got = call(base, "GET", f"/cases/{cid}/originals", headers=imran)[1]
    assert got["kept_days"] == 90 and got["originals"][0]["may_erase"] is True
    with urllib.request.urlopen(urllib.request.Request(f"{base}/originals/{made['id']}", headers=imran)) as r:
        assert r.read() == JPEG and r.headers["Content-Type"] == "image/jpeg" and r.headers["Cache-Control"] == "no-store"
        assert r.headers["X-Content-Type-Options"] == "nosniff" and "sandbox" in r.headers["Content-Security-Policy"]
    assert call(base, "GET", f"/originals/{made['id']}")[0] == 401
    assert call(base, "POST", "/keeping", {"days": 30}, imran)[0] == 403
    assert call(base, "POST", "/keeping/preview", {"days": 30}, boss) == (200, {"requests": 0})
    assert call(base, "POST", "/keeping", {"days": 30}, boss) == (200, {"kept_days": 30})
    assert call(base, "POST", f"/originals/{made['id']}/erase", {}, imran)[0] == 200
    assert call(base, "GET", f"/originals/{made['id']}", headers=imran)[0] == 400
    assert call(base, "POST", f"/cases/{cid}/erase", {}, imran)[0] == 403
    assert call(base, "POST", f"/cases/{cid}/erase", {}, boss) == (200, {"erased": 0})
