"""Messages that don't get through the first time (delivery.py)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from devil_flow import TenantBreach
from devil_flow.channels import Dispatcher
from devil_flow.delivery import ACCOUNT_FOR, CHAT_FOR, HOLD, TRIES, Deliveries
from devil_flow.security import sign
from test_ready_first import a_key

T = "brand"
PEOPLE = {"kiran": {"address": "+919800000012", "channel": "whatsapp"}, "asha": {"address": "+919800000011", "channel": "whatsapp"}}
FLOW = {"flow": "ok_to_post", "case_key": "=trigger.id", "steps": {
    "gate": {"type": "approval.gate", "params": {"message": "Post this?", "policy": {"bands": [{"up_to": None, "approvers": ["kiran"]}]},
                                                 "timeout_hours": 48}}}}


class Meta:
    """A WhatsApp that answers what the test says: "ok", an (http status, code) pair, or "hang up"."""

    def __init__(self):
        self.answers, self.got, self.words = [], [], "no"
        meta = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                meta.got.append(body)
                a = meta.answers.pop(0) if meta.answers else "ok"
                if a == "hang up":
                    self.close_connection = True
                    return
                status, answer = (200, {"messages": [{"id": f"wamid.{len(meta.got)}"}]}) if a == "ok" else (a[0], {"error": {"message": meta.words, "code": a[1], "fbtrace_id": f"A{len(meta.got)}"}})
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(answer).encode())

            def log_message(self, *a):
                pass
        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"


@pytest.fixture
def meta():
    m = Meta()
    yield m
    m.httpd.shutdown()


@pytest.fixture
def case(engine, meta):
    engine.publish(FLOW)
    engine.secrets.put(T, "whatsapp_token", "wa-token")
    cid, _ = engine.start_case("ok_to_post", {"id": "1"}, tenant=T, config={
        "people": PEOPLE, "contacts": {"ops": "desk"}, "whatsapp": {"phone_number_id": "77", "api_base": meta.url}})
    engine.run_until_idle()
    return cid


def send(engine):
    return Dispatcher(engine, printer=lambda *_: None).deliver()


def report(ref, code=131026, status="failed", their_id="wamid.x"):
    return {"entry": [{"changes": [{"field": "messages", "value": {"statuses": [{
        "id": their_id, "status": status, "recipient_id": "919800000012", "biz_opaque_callback_data": ref,
        "errors": [{"code": code, "title": "t", "error_data": {"details": "Message undeliverable."}}]}]}}]}]}


def status(engine, cid):
    return [(m["status"], m["channel"]) for m in engine.store.all("SELECT * FROM outbox WHERE case_id = ? ORDER BY created_at", (cid,))]


@pytest.mark.parametrize("trouble", ["hang up", (500, 131000), (503, 2), (429, 130429), (400, 131056)])
def test_an_approval_request_survives_an_outage(engine, clock, meta, case, trouble):
    meta.answers = [trouble, trouble]
    assert send(engine) == {"sent": 0, "failed": 1}
    assert send(engine) == {"sent": 0, "failed": 0}  # not at once
    clock.advance(31)
    assert send(engine)["failed"] == 1
    clock.advance(31)
    assert send(engine) == {"sent": 0, "failed": 0}  # the second wait is longer
    clock.advance(31)
    assert send(engine)["sent"] == 1
    assert len(meta.got) == 3 and status(engine, case) == [("sent", "whatsapp")]
    assert engine.verify_chain(case)[0]


@pytest.mark.parametrize("trouble", [(400, 131026), (400, 131047), (400, 100)])
def test_a_lasting_reason_is_told_at_once_and_sent_again_by_hand(engine, clock, meta, case, trouble):
    meta.answers = [trouble]
    assert send(engine)["failed"] == 1
    (alert,) = engine.outbox()
    assert alert["recipient"] == "desk" and "did not arrive" in alert["body"]["text"] and "Post this" not in alert["body"]["text"]
    assert [e["data"]["to"] for e in engine.journal(case) if e["kind"] == "message_failed"] == ["+919800000012"]
    clock.advance(999999 / 10)
    send(engine)
    assert len(meta.got) == 1
    post = Deliveries(engine)
    assert [p["status"] for p in post.problems(T)] == ["failed"] and post.problems("other") == []
    assert post.resend("other") == 0 and post.resend(T) == 1 and post.resend(T) == 0
    assert send(engine)["sent"] == 1 and len(meta.got) == 2 and post.problems() == []


@pytest.mark.parametrize("length", [60, 240, 420])
@pytest.mark.parametrize("trouble", [(401, 190), (400, 100), (500, 131000)])
def test_no_part_of_the_whatsapp_key_is_kept_or_told(engine, meta, case, trouble, length, capsys):
    key = a_key(length)
    engine.secrets.put(T, "whatsapp_token", key)
    meta.words, meta.answers = f"Malformed access token {key}", [trouble]
    assert send(engine)["failed"] == 1
    kept = json.dumps([engine.store.all("SELECT * FROM outbox"), engine.outbox(), engine.journal(case), capsys.readouterr()], default=str)
    assert "Malformed access token" in kept and not any(key[i:i + 12] in kept for i in range(length - 12))


def test_it_gives_up_in_the_end_and_says_so_once(engine, clock, meta, case):
    meta.answers = [(500, 131000)] * 99
    for _ in range(40):
        send(engine)
        clock.advance(1800)
    assert len(meta.got) == TRIES
    assert len([e for e in engine.journal(case) if e["kind"] == "message_failed"]) == 1
    assert Deliveries(engine).resend(T) == 1  # it gets as many tries again
    for _ in range(40):
        send(engine)
        clock.advance(1800)
    assert len(meta.got) == 2 * TRIES


def test_ops_out_of_reach_makes_no_storm(engine, clock, meta, case):
    engine.store.run("UPDATE cases SET config = REPLACE(config, '\"desk\"', '\"+910\"')")
    engine.store.run("UPDATE cases SET config = REPLACE(config, '\"contacts\"', '\"channels\":{\"ops\":\"whatsapp\"},\"contacts\"')")
    meta.answers = [(400, 100)] * 99
    for _ in range(5):
        send(engine)
        clock.advance(4000)
    assert len(meta.got) == 2  # the request, and one try to tell ops


def test_no_reminder_of_what_is_already_answered(engine, clock, meta, case):
    meta.answers = [(500, 131000)]
    send(engine)
    (a,) = engine.approvals(case)
    engine.decide(a["approval_id"], "kiran", "approve", sign(a["approval_id"], "approve"))
    clock.advance(60)
    assert send(engine) == {"sent": 0, "failed": 0} and len(meta.got) == 1
    assert ("dropped", "whatsapp") in status(engine, case)


def test_two_senders_send_once(engine, clock, meta, case):
    a, b = Deliveries(engine), Deliveries(engine)
    (m,), (same,) = a.due(10), b.due(10)
    turn = a.take(m)
    assert turn and b.take(same) is None
    a.sent(m, turn)
    clock.advance(HOLD + 1)
    assert b.take(same) is None and b.due(10) == []  # also with a list made before it went out


def test_a_sender_that_died_leaves_the_message_to_others(engine, clock, meta, case):
    post = Deliveries(engine)
    post.take(post.due(10)[0])
    assert send(engine)["sent"] == 0
    clock.advance(HOLD + 1)
    assert send(engine)["sent"] == 1


def test_meta_reports_later_that_it_did_not_arrive(engine, clock, meta, case):
    send(engine)
    ref, post = meta.got[0]["biz_opaque_callback_data"], Deliveries(engine)
    assert post.reports(report(ref, status="delivered")) == 0
    assert post.reports(report(ref)) == 1 and post.reports(report(ref)) == 0  # Meta may say it twice
    assert ("failed", "whatsapp") in status(engine, case) and engine.outbox()[0]["recipient"] == "desk"
    assert "131026" in [e["data"]["error"] for e in engine.journal(case) if e["kind"] == "message_failed"][0]


def test_a_passing_reason_in_a_report_means_another_try(engine, clock, meta, case):
    send(engine)
    post, first = Deliveries(engine), meta.got[0]["biz_opaque_callback_data"]
    assert post.reports(report(first, 131000)) == 1
    clock.advance(31)
    assert send(engine)["sent"] == 1
    assert meta.got[1]["biz_opaque_callback_data"] != first
    assert post.reports(report(first, 131026)) == 0  # about the first try, long over
    assert status(engine, case) == [("sent", "whatsapp")]


def test_a_report_with_only_metas_own_id(engine, meta, case):
    send(engine)
    post = Deliveries(engine)
    assert post.reports(report(None, their_id="wamid.other")) == 0
    assert post.reports(report(None, their_id="wamid.1")) == 1 and post.reports(report(None, their_id="wamid.1")) == 0


def test_a_report_that_is_faster_than_our_own_note(engine, clock, meta, case):
    post = Deliveries(engine)
    (m,) = post.due(10)
    turn = post.take(m)
    post.reports(report(turn.ref))
    post.sent(m, turn)
    assert ("failed", "whatsapp") in status(engine, case)


@pytest.mark.parametrize("junk", [{}, {"entry": [{}]}, report(None), report("x"), report("msg_nope.1"), report("a.b.c"),
                                  {"entry": [{"changes": [{"value": {"statuses": [{"status": "failed"}]}}]}]}])
def test_junk_reports_change_nothing(engine, meta, case, junk):
    assert Deliveries(engine).reports(junk) == 0


def test_a_booking_chat_stays_in_order_and_is_not_sent_hours_late(engine, clock, meta):
    engine.secrets.put(T, "whatsapp_token", "wa-token")
    via = {"phone_number_id": "77", "api_base": meta.url}
    for text in ("When suits you?", "Booked for 4 pm"):
        engine.enqueue_message(None, "whatsapp", "+911", {"text": text, "via": via, "kind": "booking"}, tenant=T)
        clock.advance(1)
    engine.enqueue_message(None, "whatsapp", "+912", {"text": "Hello", "via": via, "kind": "booking"}, tenant=T)
    meta.answers = [(500, 131000)]
    assert send(engine) == {"sent": 1, "failed": 1}  # someone else's message does not wait
    clock.advance(31)
    send(engine)
    assert [g["text"]["body"] for g in meta.got] == ["When suits you?", "Hello", "When suits you?", "Booked for 4 pm"]
    engine.enqueue_message(None, "whatsapp", "+911", {"text": "It's time", "via": via, "kind": "booking"}, tenant=T)
    meta.answers = [(500, 131000)] * 99
    for _ in range(12):
        send(engine)
        clock.advance(CHAT_FOR / 3)
    (p,) = Deliveries(engine).problems(T)
    assert p["status"] == "failed" and p["tries"] < TRIES


def test_messages_for_an_offline_bridge_hold_up_nobody(engine):
    for _ in range(5):
        engine.enqueue_message(None, "tally_bridge", T, {"xml": "x"}, tenant=T)
    engine.enqueue_message(None, "console", "asha", {"text": "hi"}, tenant=T)
    assert Dispatcher(engine, printer=lambda *_: None).deliver(limit=3) == {"sent": 1, "failed": 0}


def test_only_the_sender_for_all_clients(engine):
    with pytest.raises(TenantBreach):
        Deliveries(engine.for_tenant(T))


def test_a_notice_without_a_case_is_tried_as_long_as_any_other(engine, clock, meta):
    """Such as "a new phone was signed in as you": it is no chat, it still matters later."""
    engine.secrets.put(T, "whatsapp_token", "wa-token")
    engine.enqueue_message(None, "whatsapp", "+911", {"text": "A new phone was signed in as you", "kind": "notice",
                                                      "via": {"phone_number_id": "77", "api_base": meta.url}}, tenant=T)
    meta.answers = [(500, 131000)] * 6
    for _ in range(9):
        send(engine)
        clock.advance(CHAT_FOR)
    assert len(meta.got) == 7 and Deliveries(engine).problems(T) == []


@pytest.mark.parametrize("handed_on", [True, False])
def test_a_task_that_was_handed_on_goes_to_the_new_person_only(engine, clock, meta, handed_on):
    engine.publish({"flow": "do", "case_key": "=trigger.id", "steps": {"t": {"type": "human.task", "params": {"assignee": "kiran", "title": "Call them"}}}})
    engine.secrets.put(T, "whatsapp_token", "wa-token")
    cid, _ = engine.start_case("do", {"id": "1"}, tenant=T, config={"people": PEOPLE, "whatsapp": {"phone_number_id": "77", "api_base": meta.url}})
    engine.run_until_idle()
    meta.answers = [(500, 131000)]
    send(engine)
    if handed_on:
        engine.for_tenant(T)._duties().hand_on(cid, "t", "kiran", "asha")
    clock.advance(60)
    send(engine)
    assert [g["to"][-2:] for g in meta.got] == ["12", "11" if handed_on else "12"]


@pytest.mark.parametrize("trouble", [(401, 190), (403, 10), (400, 131042), (400, 368), (401, None)])
def test_a_message_waits_until_the_account_is_in_order(engine, clock, meta, case, trouble, capsys):
    engine.enqueue_message(case, "whatsapp", "+913", {"kind": "alert", "text": "x"})
    meta.answers = [trouble] * 50
    for _ in range(25):  # over four hours, longer than TRIES would last
        send(engine)
        clock.advance(601)
    said = capsys.readouterr().out
    assert said.count("no whatsapp message gets out") == 1 and T in said  # our team hears it once
    assert [p["status"] for p in Deliveries(engine).problems(T)] == ["pending"] * 2
    assert Deliveries(engine).resend(T) == 2  # the key is new: not in ten minutes but now
    meta.answers = []
    assert send(engine)["sent"] == 2 and Deliveries(engine).problems() == []


def test_but_not_for_ever(engine, clock, meta, case):
    meta.answers = [(401, 190)] * 9
    for _ in range(4):
        send(engine)
        clock.advance(ACCOUNT_FOR / 2)
    assert ("failed", "whatsapp") in status(engine, case) and ("sent", "console") in status(engine, case)  # ops heard


def test_not_set_up_waits_too(engine, clock, meta, case):
    key = engine.secrets.get(T, "whatsapp_token")
    engine.store.run("DELETE FROM secrets")
    assert send(engine)["failed"] == 1 and meta.got == []
    engine.secrets.put(T, "whatsapp_token", key)
    clock.advance(601)
    assert send(engine)["sent"] == 1


def test_a_long_chat_with_a_dead_number_holds_up_nobody(engine, clock, meta):
    engine.secrets.put(T, "whatsapp_token", "wa-token")
    via = {"phone_number_id": "77", "api_base": meta.url}
    for i in range(130):
        engine.enqueue_message(None, "whatsapp", "+911", {"text": str(i), "via": via, "kind": "booking"}, tenant=T)
        clock.advance(0.01)
    engine.enqueue_message(None, "console", "asha", {"text": "hi"}, tenant="other")
    meta.answers = [(500, 131000)] * 999
    send(engine)
    send(engine)
    assert [m for m in engine.outbox() if m["tenant"] == "other"] == [] and len(meta.got) == 1


# ------------------------------------------------------------------ the whole of what somebody says yes to

CAPTION = "First line of the caption\n\nSecond line\twith a gap    here. " + "word " * 300 + "#LAST"
PICTURE = "https://cdn.example.com/p.jpg"


def question(meta, text=CAPTION, template=None, picture=PICTURE):
    from devil_flow.channels import WhatsAppCloud
    WhatsAppCloud("tok", "1", template, base_url=meta.url).send("+919800000012", {
        "kind": "approval_request", "approval_id": "apr_1", "text": text, "approve": {"sig": "a"}, "reject": {"sig": "b"},
        **({"picture": picture} if picture else {})}, "ref-1")
    return meta.got


def test_the_approver_gets_the_picture_and_all_of_the_text(meta):
    shown, words, ask = question(meta)
    assert shown["type"] == "image" and shown["image"] == {"link": PICTURE}
    assert words["text"]["body"] == CAPTION  # all of it
    body = ask["interactive"]["body"]["text"]
    assert len(body) <= 1024 and body.startswith("First line") and "message before this one" in body
    assert body.endswith(f"Picture: {PICTURE}")  # should WhatsApp take the picture and fail to fetch it later
    assert ask["biz_opaque_callback_data"] == "ref-1" and "biz_opaque_callback_data" not in shown  # reports are about the question


def test_a_short_question_stays_one_message(meta):
    (ask,) = question(meta, "Post this?", picture=None)
    assert ask["interactive"]["body"]["text"] == "Post this?"


def test_a_picture_whatsapp_does_not_take_is_named_instead(meta):
    meta.answers = [(400, 100)]
    _, ask = question(meta, "Post this?")
    assert PICTURE in ask["interactive"]["body"]["text"]


def test_in_a_template_it_is_one_line_and_a_cut_is_said(meta):
    (ask,) = question(meta, template="ask")
    value = ask["template"]["components"][0]["parameters"][0]["text"]
    assert len(value) <= 1000 and "\n" not in value and "\t" not in value and "  " not in value
    assert value.startswith("First line of the caption / Second line with a gap here.")
    assert "open the app to read all of it before you answer" in value and value.endswith(PICTURE)


def test_a_private_question_shows_no_picture(engine):
    from devil_flow.answers import quiet
    assert "picture" not in quiet({"kind": "approval_request", "text": "x", "approval_id": "apr_1", "picture": PICTURE})


def test_all_pictures_of_a_post_are_shown(meta):
    more = [PICTURE, "https://cdn.example.com/q.jpg"]
    *shown, ask = question(meta, "Post this?", picture=more)
    assert [m["image"]["link"] for m in shown] == more and ask["type"] == "interactive"
    assert ask["interactive"]["body"]["text"] == f"Post this?\n\nPicture: {PICTURE} (and 1 more)"
    meta.got.clear()
    (ask,) = question(meta, "Post this?", template="ask", picture=more)
    assert ask["template"]["components"][0]["parameters"][0]["text"] == f"Post this? Picture: {PICTURE} (and 1 more, see the app)"


def test_a_link_too_long_for_a_template_is_not_cut():
    from devil_flow.channels import VALUE, WhatsAppCloud
    wa = WhatsAppCloud("t", "1", approval_template="ask")
    body = {"kind": "approval_request", "approval_id": "a", "text": "Diwali post. " * 200, "picture": "https://example.com/" + "x" * 990,
            "approve": {"sig": "y"}, "reject": {"sig": "n"}}
    text = wa.build("+919800000001", body)["template"]["components"][0]["parameters"][0]["text"]
    assert len(text) <= VALUE and "xxx" not in text and "read all of it before you answer" in text and text.endswith("The picture is in the app.")


def test_a_link_with_no_room_in_the_question_goes_before_it(meta):
    long = "https://cdn.example.com/" + "x" * 1000
    _, words, ask = question(meta, "Post this?", picture=long)
    assert words["text"]["body"] == f"Post this?\n\nPicture: {long}" and ask["interactive"]["body"]["text"] == "Post this?"


def test_a_later_picture_that_is_refused_is_named(meta):
    meta.answers = ["ok", (400, 100)]
    *_, ask = question(meta, "Post this?", picture=[PICTURE, "https://cdn.example.com/q.jpg"])
    assert ask["interactive"]["body"]["text"].endswith("(and 1 more)\nPicture: https://cdn.example.com/q.jpg")


def test_a_later_try_goes_on_where_the_last_one_stopped(meta):
    from devil_flow.channels import SendError
    more = [PICTURE, "https://cdn.example.com/q.jpg", "https://cdn.example.com/r.jpg"]
    meta.answers = ["ok", (400, 100), (503, 2)]
    with pytest.raises(SendError):
        question(meta, "Post these?", picture=more)
    meta.answers = ["ok", (503, 2)]
    with pytest.raises(SendError):
        question(meta, "Post these?", picture=more)
    question(meta, "Post these?", picture=more)
    assert [m["image"]["link"][-5:] if m["type"] == "image" else "ask" for m in meta.got] == ["p.jpg", "q.jpg", "r.jpg", "r.jpg", "ask", "ask"]
    assert meta.got[-1]["interactive"]["body"]["text"].endswith("Picture: https://cdn.example.com/q.jpg")  # the refused one is still named
    meta.got.clear()
    question(meta, "Post these?", picture=more)  # a reminder shows them again
    assert len(meta.got) == 4
