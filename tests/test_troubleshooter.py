"""Why a case stopped. The real Agent SDK and its own program run here; only the model is a stand-in that follows a script,
so these tests prove what may leave, what is refused and what is checked, and nothing about how well Claude finds a cause."""
import json
import os
import re
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from devil_flow import agent_run, agent_sdk, demo
from devil_flow.access import Users
from devil_flow.agent_run import Limits, Look, Run
from devil_flow.errors import AccessDenied, DataError, PermanentError, StepError, TransientError
from devil_flow.practice import PracticeServer
from devil_flow.privacy import Masker
from devil_flow.troubleshooter import Troubleshooter, describe, in_words, proven

pytest.importorskip("claude_agent_sdk")


@pytest.fixture(autouse=True)
def _on_the_sdk(monkeypatch):
    monkeypatch.setenv("DEVIL_AGENT_RUNNER", "sdk")  # the same agent in a room: test_agent_room_loop.py


HOUR = {"window": "2026-12-23T10", "since": "2026-12-23T10:00", "until": "2026-12-23T11:00"}
OTHER = {**HOUR, "window": "2026-12-23T11"}


class Model:
    """Speaks the Messages API and plays one move after the other: ("look", args) or a final answer as a dict."""

    def __init__(self, status=200):
        self.moves, self.requests, self.status = [], [], status
        model = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"] or 0)) or b"{}")
                if not self.path.split("?")[0].endswith("/messages"):
                    self.send_response(404)
                    self.end_headers()
                    return
                model.requests.append(body)
                if model.status != 200:
                    out = json.dumps({"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}).encode()
                    self.send_response(model.status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(out)))
                    self.end_headers()
                    self.wfile.write(out)
                    return
                done = sum(c.get("type") == "tool_result" for m in body["messages"] if isinstance(m["content"], list) for c in m["content"])
                move = model.moves[min(done, len(model.moves) - 1)]
                if callable(move):
                    move = move(body)
                name, args = ("StructuredOutput", move) if isinstance(move, dict) else move
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                n = len(model.requests)
                for kind, data in (
                        ("message_start", {"message": {"id": f"msg_{n}", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                                                       "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 1}}}),
                        ("content_block_start", {"index": 0, "content_block": {"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": {}}}),
                        ("content_block_delta", {"index": 0, "delta": {"type": "input_json_delta", "partial_json": json.dumps(args)}}),
                        ("content_block_stop", {"index": 0}),
                        ("message_delta", {"delta": {"stop_reason": "tool_use", "stop_sequence": None}, "usage": {"output_tokens": 50}}),
                        ("message_stop", {})):
                    self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n".encode())

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def sent(self) -> str:
        return json.dumps(self.requests, ensure_ascii=False)


@pytest.fixture
def model(monkeypatch):
    m = Model()
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", m.url)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-practice")
    monkeypatch.setenv("DEVIL_FLOW_TROUBLESHOOTER", "on")
    yield m
    m.httpd.shutdown()
    m.httpd.server_close()


@pytest.fixture
def world():
    srv = PracticeServer().start()
    yield srv
    srv.stop()


@pytest.fixture
def stopped(engine, world):
    """A sync that the warehouse refuses, because its key is no longer good."""
    demo.prepare(engine)
    engine.secrets.put(demo.TENANT, "warehouse_token", "bad")
    return start(engine, world)


def config(world):
    c = demo.config(world)
    c["people"]["ops"]["name"] = "Lakshmi Narayan"
    return {**c, "ai": {"troubleshoot": True}}


def start(engine, world, trigger=HOUR, **more):
    cid, _ = engine.start_case("data_sync", trigger, tenant=demo.TENANT, config={**config(world), **more})
    engine.run_until_idle()
    return cid


def session(engine, role="engineer", user="farah", tenant=demo.TENANT):
    users = Users(engine)
    return users.login(users.add(tenant, user, role))


def ts(engine, cid, **kw):
    s = session(engine, **kw)
    if s.user.role not in ("owner",):
        Users(engine).open_flow(demo.TENANT, "data_sync", s.user.user_id, by="devil.ai")
    return Troubleshooter(s, cid)


def answer(quote, look="history", found=True):
    return {"found": found, "cause": "The warehouse refuses our key.", "evidence": [{"look": look, "quote": quote}],
            "what_to_do": ["Put in a new key for the warehouse, then try the step again."]}


# ---------------------------------------------------------------------- for nothing

def test_what_costs_nothing_names_the_step_and_the_others(engine, world, stopped):
    start(engine, world, OTHER)
    known = ts(engine, stopped).known()
    (step,) = known["steps"]
    assert step["step"] == "load" and "401" in step["error"] and step["same_reason"] == 1
    assert "1 more stopped for the same reason" in in_words(known)


def test_a_case_that_did_not_stop(engine, world, model):
    demo.prepare(engine)
    t = ts(engine, start(engine, world))
    assert "Nothing has stopped" in in_words(t.known())
    with pytest.raises(ValueError):
        t.ask()
    assert not model.requests


# ---------------------------------------------------------------------- the agent

def test_it_looks_and_answers_with_proof(engine, stopped, model):
    error = ts(engine, stopped).known()["steps"][0]["error"]
    model.moves = [("mcp__looks__history", {}), ("mcp__looks__settings", {"step": "load"}), ("mcp__looks__systems", {}), ("mcp__looks__alike", {}),
                   answer(error)]
    before = engine.tasks(stopped), engine.case(stopped)["status"]
    got = ts(engine, stopped).ask()
    assert got["found"] and got["evidence"][0]["proven"] and got["cost_usd"] > 0
    assert (engine.tasks(stopped), engine.case(stopped)["status"]) == before
    results = [c for m in model.requests[-1]["messages"] if isinstance(m["content"], list) for c in m["content"] if c.get("type") == "tool_result"]
    assert len(results) == 4 and not any(r.get("is_error") for r in results)
    assert "Cause: The warehouse refuses our key." in in_words(ts(engine, stopped).known(), got)


def test_the_case_says_who_asked_and_what_it_cost(engine, stopped, model):
    model.moves = [("mcp__looks__history", {}), answer("nothing like this")]
    ts(engine, stopped).ask()
    asked, done = [e for e in engine.journal(stopped) if e["kind"] == "note"][-2:]
    assert asked["actor"] == done["actor"] == "farah"
    assert done["data"]["result"] == "answered" and done["data"]["cost_usd"] > 0 and "masked" in done["data"]
    assert engine.verify_chain(stopped)[0]


@pytest.mark.parametrize("quote, look", [("the moon was full that night", "history"), ("401", "history"), ("", "history"),
                                         ("step_failed", "settings"), ("step_failed", "history"), ('"what": "', "history"), ("2026-01-01 00:00:00 UTC", "history"),
                                         ("a number", "history"), ("1", "history")])
def test_a_quote_that_is_not_there_proves_nothing(engine, stopped, model, quote, look):
    model.moves = [("mcp__looks__history", {}), answer(quote, look)]
    got = ts(engine, stopped).ask()
    assert not got["found"] and not got["evidence"][0]["proven"]
    assert "NOT PROVEN" in in_words(ts(engine, stopped).known(), got) and "No proven cause" in in_words(ts(engine, stopped).known(), got)


def test_a_quote_counts_only_if_the_agent_was_shown_it(engine, stopped, model):
    model.moves = [answer(ts(engine, stopped).known()["steps"][0]["error"])]
    assert not ts(engine, stopped).ask()["found"]


@pytest.mark.parametrize("tool, args", [("Bash", {"command": "touch {}"}), ("Write", {"file_path": "{}", "content": "x"}), ("Read", {"file_path": "/etc/hostname"}),
                                        ("WebFetch", {"url": "https://example.com", "prompt": "x"}), ("mcp__looks__resolve", {})])
def test_every_other_tool_is_refused(engine, stopped, model, tmp_path, tool, args):
    left = tmp_path / "left"
    model.moves = [(tool, {k: v.format(left) for k, v in args.items()}), answer("x", found=False)]
    ts(engine, stopped).ask()
    (result,) = [c for c in (c for m in model.requests[-1]["messages"] if isinstance(m["content"], list) for c in m["content"]) if c.get("type") == "tool_result"]
    assert result["is_error"] and not left.exists()
    offered = {t["name"] for t in model.requests[0]["tools"]}
    assert {n for n in offered if n.startswith("mcp__")} == {f"mcp__looks__{n}" for n in ("history", "settings", "systems", "alike")}
    assert not offered & {"Bash", "Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch", "Agent", "Task", "Skill"}


# ---------------------------------------------------------------------- what leaves

def test_nothing_private_leaves_and_words_from_outside_stay_here(engine, stopped, model):
    with engine.store.tx():
        engine._append(stopped, "step_failed", "load", {"error": "refused for Lakshmi Narayan, call 98450 12345, key practice-shop_token",
                                                        "kind": "permanent", "body": {"customer_wrote": "my secret wedding plan"}})
    model.moves = [("mcp__looks__history", {}), ("mcp__looks__settings", {"step": "load"}), ("mcp__looks__alike", {}), answer("refused for")]
    ts(engine, stopped).ask()
    sent = model.sent()
    for private in ("Lakshmi", "98450", "practice-shop_token", "wedding", "sk-ant-practice"):
        assert private not in sent, private
    assert "[[PERSON_1_" in sent and "customer_wrote" in sent


@pytest.mark.parametrize("before", range(985, 1000))
def test_a_cut_never_leaves_half_a_private_detail(before):
    run = Run(Masker(["Lakshmi Narayan"], ["practice-key-0123456789"]))
    for private in ("practice-key-0123456789", "9845012345", "Lakshmi Narayan"):
        text, ok = run.show(Look("x", "", {}, lambda a: ["x" * (before - 1) + " " + private + " and more"]), {})
        assert ok and not any(private[:n] in text for n in range(4, len(private))) and text.count("[[") == text.count("]]")


@pytest.mark.parametrize("before", range(190, 200))
def test_what_was_cut_before_it_was_saved_leaves_no_half_number(before):
    from devil_flow.troubleshooter import _whole_words
    for number in ("9845012345", "98450 12345"):
        assert "984" not in _whole_words(f'HTTP 400: it says "{("x" * (before - 1) + " " + number)[:200].ljust(200, "0")}"')


def test_what_people_typed_is_described(engine, stopped, model):
    with engine.store.tx():
        for kind in ("cannot_do", "new_date", "step_waiting", "point_ticked", "step_resolved", "case_cancelled", "approval_given", "a_new_kind"):
            engine._append(stopped, kind, "load", {"note": "wedding of a cousin", "reason": "wedding of a cousin", "message": "wedding of a cousin"})
        engine._append(stopped, "step_succeeded", "fetch", {"output": {"Meera Joshi, 12 Lake Road": 3, "98450 12345": 1, "rooms": 2}})
    model.moves = [("mcp__looks__history", {}), answer("x", found=False)]
    ts(engine, stopped).ask()
    assert "a_new_kind" in model.sent() and "a key 2" in model.sent() and "rooms" in model.sent()
    for private in ("wedding", "Meera", "Lake Road", "98450"):
        assert private not in model.sent(), private


def test_one_person_keeps_one_stand_in_and_comes_back_in_the_answer(engine, stopped, model):
    with engine.store.tx():
        for _ in range(2):
            engine._append(stopped, "step_failed", "load", {"error": "Lakshmi Narayan has no right to write here", "kind": "permanent"})

    def quote_it(body):
        tokens = set(re.findall(r"\[\[PERSON_\d+_[0-9a-f]+\]\]", json.dumps(body["messages"])))  # the rules hold an example of one
        assert len(tokens) == 1
        return answer(f"{tokens.pop()} has no right to write here")

    model.moves = [("mcp__looks__history", {}), ("mcp__looks__alike", {}), quote_it]
    got = ts(engine, stopped).ask()
    assert got["found"] and got["evidence"][0]["quote"] == "Lakshmi Narayan has no right to write here"


def test_a_stand_in_is_turned_back_only_inside_our_code():
    asked = []
    run = Run(Masker(["Meera Rao"]))
    token = run.masker.text("Meera Rao")
    text, ok = run.show(Look("who", "", {"name": {"type": "string"}}, lambda a: asked.append(a["name"]) or {"found": a["name"]}), {"name": token})
    assert ok and asked == ["Meera Rao"] and "Meera" not in text and token in text


def test_a_value_known_by_its_field_stays_hidden_when_its_stand_in_comes_back():
    run = Run(Masker())
    values = {"address": "12 Lake Road", "person_name": "O'Neil (Jr.)", "account_number": 445566}
    text, _ = run.show(Look("first", "", {}, lambda a: {**values, "remark": "lives at 12 Lake Road"}), {})
    shown = json.loads(text)
    assert "Lake" not in text

    def refuse(a):
        raise ValueError(f"no step '{a['v']}'")

    for field, value in values.items():
        for look in (refuse, lambda a: {"found": a["v"]}, lambda a: [f"it is {a['v']}."], lambda a: {str(a["v"]): 1}):
            text, _ = run.show(Look("x", "", {}, look), {"v": shown[field]})
            assert str(value) not in text and shown[field] in text


def test_a_hidden_value_stays_hidden_in_capitals_too():
    run = Run(Masker())
    run.show(Look("first", "", {}, lambda a: {"address": "12 Lake Road", "person_name": "An"}), {})
    text, _ = run.show(Look("x", "", {}, lambda a: ["Sent to 12 LAKE ROAD", "sent to 12 lake road", "an order for An"]), {})
    assert "lake" not in text.lower() and "an order for [[" in text
    assert run.seen[-1][1] == ["Sent to 12 Lake Road", "sent to 12 Lake Road", "an order for An"]


def test_a_fault_in_a_look_says_nothing_about_the_data():
    def broken(a):
        raise RuntimeError("Meera's file")
    assert Run(Masker()).show(Look("x", "", {}, broken), {}) == ("not possible: RuntimeError", False)


@pytest.mark.skipif(sys.platform == "win32", reason="starts a shell script")
def test_what_the_sdks_program_sees_of_our_environment(tmp_path, monkeypatch):
    """The program is replaced by one that writes down its environment and its folder."""
    seen = tmp_path / "seen"
    fake = tmp_path / "program"
    fake.write_text(f"#!/bin/sh\nenv > {seen}\npwd > {seen}.folder\nexit 1\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(agent_sdk, "PROGRAM", str(fake))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-practice")
    for k in ("DEVIL_FLOW_DB", "DEVIL_FLOW_MASTER_KEY", "DEVIL_FLOW_API_TOKEN", "SARVAM_API_KEY", "AWS_SECRET_ACCESS_KEY", "SOMETHING_NEW"):
        monkeypatch.setenv(k, "must-not-be-seen")
    with pytest.raises(TransientError):
        agent_run.ask("s", "q", [], {"type": "object", "properties": {}, "required": []}, Run(Masker()))
    env = seen.read_text()
    assert "must-not-be-seen" not in env and os.environ["DEVIL_FLOW_MASTER_KEY"] not in env
    assert "ANTHROPIC_API_KEY=sk-ant-practice" in env
    folder = (tmp_path / "seen.folder").read_text().strip()
    assert f"HOME={folder}" in env and not os.path.exists(folder)


# ---------------------------------------------------------------------- who may ask

def test_only_who_may_fix_and_sees_the_whole_case(engine, stopped):
    for role, user in (("viewer", "a"), ("member", "b"), ("manager", "c")):
        with pytest.raises((AccessDenied, KeyError)):
            Troubleshooter(session(engine, role, user + "nna"), stopped)
    assert Troubleshooter(session(engine, "owner", "kavya"), stopped).known()["steps"]


def test_another_clients_case_does_not_exist_and_never_counts(engine, world, stopped):
    with pytest.raises(KeyError):
        Troubleshooter(session(engine, "owner", "zoya", tenant="other"), stopped)
    engine.secrets.put("other", "shop_token", "x")
    engine.secrets.put("other", "warehouse_token", "bad")
    engine.start_case("data_sync", HOUR, tenant="other", config=config(world))
    engine.run_until_idle()
    t = ts(engine, stopped)
    assert t.alike()["other_cases"] == [] and t.known()["steps"][0]["same_reason"] == 0


def test_the_model_is_asked_only_when_everybody_agreed(engine, world, stopped, model, monkeypatch):
    no = start(engine, world, OTHER, ai={"troubleshoot": "yes"})
    with pytest.raises(AccessDenied, match="has not agreed"):
        ts(engine, no).ask()
    monkeypatch.delenv("DEVIL_FLOW_TROUBLESHOOTER")
    with pytest.raises(AccessDenied, match="not switched on"):
        ts(engine, stopped).ask()
    monkeypatch.setenv("DEVIL_FLOW_TROUBLESHOOTER", "on")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(PermanentError, match="ANTHROPIC_API_KEY"):
        ts(engine, stopped).ask()
    assert not model.requests


# ---------------------------------------------------------------------- when it goes wrong

def test_it_stops_after_so_many_turns_and_the_case_knows_the_cost(engine, stopped, model):
    model.moves = [("mcp__looks__history", {})]
    with pytest.raises(DataError, match="3 turns"):
        ts(engine, stopped).ask(Limits(turns=3))
    done = [e for e in engine.journal(stopped) if e["kind"] == "note"][-1]["data"]
    assert done["result"] == "no answer after 3 turns" and done["cost_usd"] > 0


def test_it_stops_at_a_cost(engine, stopped, model):
    model.moves = [("mcp__looks__history", {})]
    with pytest.raises(DataError, match="dollars"):
        ts(engine, stopped).ask(Limits(usd=0.001))


def test_it_stops_at_a_time(engine, stopped, model):
    model.moves = [("mcp__looks__history", {})]
    with pytest.raises(TransientError, match="within"):
        ts(engine, stopped).ask(Limits(seconds=0.05))
    done = [e for e in engine.journal(stopped) if e["kind"] == "note"][-1]["data"]
    assert done["cost_usd"] == done["turns"] == "not known"


def test_a_refused_key_is_said_plainly(engine, stopped, model):
    model.status = 401
    with pytest.raises(StepError, match="401"):
        ts(engine, stopped).ask()


# ---------------------------------------------------------------------- small parts

def test_values_are_described_not_shown():
    assert describe({"status": 401, "name": "Meera", "n": 7, "zero": 0, "none": None, "rows": [{"a": ""}], "empty": []}) == {
        "status": 401, "name": "text, 5 letters", "n": "a number", "zero": 0, "none": None, "rows": {"list of": 1, "the first": {"a": "empty text"}},
        "empty": "list of 0"}


def test_settings_say_what_is_missing(engine, world, stopped):
    t = ts(engine, stopped)
    s = t.settings("load")
    assert s["its_key"] == "the key called warehouse_token is stored" and s["changes_something_outside"] is True
    assert any(r.startswith("config.warehouse.ingest_url is text") for r in s["reads"])
    assert "config.shop.next_page is missing" in t.settings("fetch")["reads"]
    assert proven("settings", "config.shop.next_page is missing", [("settings", t.settings("fetch"))])
    with pytest.raises(ValueError, match="The steps are"):
        t.settings("nope")


def test_only_spacing_may_differ_in_a_quote():
    seen = [("history", [{"error": 'the "shop"  said\nno to us'}])]
    assert proven("history", 'the "shop" said no', seen) and not proven("history", "the shop said no", seen)
    assert not proven("alike", 'the "shop" said no', seen) and not proven("history", "the shop", seen)
    short = [("settings", {"as_written": {"a": "GET", "b": "7", "c": "warehouse_token"}})]
    assert [proven("settings", q, short) for q in ("GET", "7", "", "warehouse_token")] == [False, False, False, True]


def test_the_command(engine, stopped, monkeypatch, capsys):
    from devil_flow import cli
    monkeypatch.setattr(cli, "_engine", lambda args: engine)
    users = Users(engine)
    monkeypatch.setenv("DEVIL_FLOW_TOKEN", users.add(demo.TENANT, "kavya", "owner"))
    cli.main(["why", stopped])
    assert "Stopped at load" in capsys.readouterr().out
    monkeypatch.setenv("DEVIL_FLOW_TOKEN", "dfu_wrong")
    with pytest.raises(SystemExit, match="not valid"):
        cli.main(["why", stopped])
