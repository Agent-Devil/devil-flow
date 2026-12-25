"""The host stops us at every deploy (SIGTERM). What is running is finished, nothing new is begun."""
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from devil_flow import Engine, FunctionStep
from devil_flow.channels import Dispatcher
from devil_flow.cli import Worker
from devil_flow.store import open_store

FLOW = {"flow": "two", "case_key": "=trigger.id", "steps": {
    "first": {"type": "http.post", "params": {"url": "=trigger.url", "json": {"n": 1}}},
    "second": {"type": "http.post", "params": {"url": "=trigger.url", "json": {"n": 2}}}},
    "edges": [{"from": "first", "to": "second"}]}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Slow:
    """Another system that takes its time to answer."""

    def __init__(self, seconds):
        self.began, self.answered = threading.Event(), 0
        slow = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                slow.began.set()
                time.sleep(seconds)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")
                slow.answered += 1

            def log_message(self, *a):
                pass
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/"


@pytest.fixture
def slow():
    s = Slow(1.5)
    yield s
    s.httpd.shutdown()


def begin(db, *command):
    env = {**os.environ, "DEVIL_FLOW_DB": db, "DEVIL_FLOW_API_TOKEN": "t0ken", "PYTHONUNBUFFERED": "1", "no_proxy": "*"}
    return subprocess.Popen([sys.executable, "-m", "devil_flow", *command], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


@pytest.mark.skipif(os.name == "nt", reason="Windows has no SIGTERM")
@pytest.mark.parametrize("command", [("serve", "--with-worker", "--poll", "0.1"), ("work", "--forever", "--poll", "0.1")])
def test_the_running_step_is_finished_and_no_other_begun(tmp_path, slow, command):
    db = f"sqlite:///{tmp_path}/x.db"
    engine = Engine(open_store(db))
    engine.publish(FLOW)
    cid, _ = engine.start_case("two", {"id": "1", "url": slow.url})
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    p = begin(db, *command, *(("--port", str(port), "--host", "127.0.0.1") if command[0] == "serve" else ()))
    try:
        assert slow.began.wait(20)
        p.send_signal(signal.SIGTERM)
        if command[0] == "serve":  # callers are still answered while the step runs
            time.sleep(0.3)
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/health", timeout=5) as r:
                assert r.status == 200
        out, _ = p.communicate(timeout=20)
    finally:
        p.kill()
    assert p.returncode == 0 and "finishing" in out and "Traceback" not in out
    assert slow.answered == 1
    assert {t["step_id"]: t["status"] for t in engine.tasks(cid)} == {"first": "done", "second": "ready"}


@pytest.mark.skipif(os.name == "nt", reason="Windows has no SIGTERM")
def test_a_second_signal_ends_it_at_once(tmp_path):
    slow = Slow(30)
    db = f"sqlite:///{tmp_path}/x.db"
    engine = Engine(open_store(db))
    engine.publish(FLOW)
    engine.start_case("two", {"id": "1", "url": slow.url})
    p = begin(db, "work", "--forever", "--poll", "0.1")
    try:
        assert slow.began.wait(20)
        p.send_signal(signal.SIGTERM)
        assert "finishing" in p.stdout.readline()
        p.send_signal(signal.SIGTERM)
        assert p.wait(5) == 1
    finally:
        p.kill()
        p.stdout.close()
        slow.httpd.shutdown()


def test_an_engine_that_leaves_takes_nothing(engine, registry):
    registry.add(FunctionStep(name="x.last", fn=lambda ctx, p: ctx.engine.leaving.set() or {}, side_effect="pure"))
    engine.publish({"flow": "f", "case_key": "=trigger.id", "steps": {"a": {"type": "x.last"}, "b": {"type": "core.set"}, "c": {
        "type": "notify.message", "params": {"to": "ravi", "text": "hello"}}}, "edges": [{"from": "a", "to": "b"}]})
    for n in range(2):
        engine.start_case("f", {"id": str(n)}, config={"people": {"ravi": {"address": "ravi", "channel": "console"}}})
    assert engine.run_until_idle() < 6 and engine.claim() is None
    assert Dispatcher(engine).deliver() == {"sent": 0, "failed": 0}
    engine.leaving.clear()
    engine.run_until_idle()
    engine.leaving.clear()
    engine.run_until_idle()
    assert all(c["status"] == "completed" for c in engine.cases())


def test_a_worker_that_waits_leaves_at_once(tmp_path):
    w = Worker(f"sqlite:///{tmp_path}/w.db", poll=60)
    t = threading.Thread(target=w.loop, daemon=True)
    t.start()
    time.sleep(0.5)
    w.stop()
    assert w.gone.wait(5)


def test_a_signal_is_heard_while_the_main_thread_is_busy():
    """Python runs its handlers in the main thread only. One that waits in a call outside Python may not hear a signal
    before that call ends, so here it is made deaf on purpose."""
    code = ("import signal, sys, threading, time; from devil_flow import cli; cli._on_stop(lambda: print('left', flush=True));"
            "threading.Thread(target=time.sleep, args=(30,), daemon=True).start();"
            "signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGTERM]); print('ready', flush=True); time.sleep(30)")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline() == "ready\n"
        p.send_signal(signal.SIGTERM)
        assert "finishing" in p.stdout.readline() and p.stdout.readline() == "left\n"
        p.send_signal(signal.SIGTERM)
        assert p.wait(5) == 1
    finally:
        p.kill()
        p.stdout.close()
