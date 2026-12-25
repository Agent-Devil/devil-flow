"""Callers who are slow, silent, gone or many (api.py)."""
import socket
import threading
import time

import pytest
from test_api import call, serve
from test_intake import site  # noqa: F401 - a fixture

from devil_flow import api as api_module
from devil_flow.api import Api, Server


def raw(base, data, hang_up=False, wait=10):
    """What the server answers to these bytes, and nothing more."""
    host, port = base.removeprefix("http://").split(":")
    with socket.create_connection((host, int(port)), timeout=wait) as s:
        s.sendall(data)
        if hang_up:
            s.shutdown(socket.SHUT_WR)
        got = b""
        while piece := s.recv(65536):
            got += piece
        return got.decode()


@pytest.fixture
def quick(monkeypatch, engine):
    monkeypatch.setattr(api_module, "SILENCE", 0.3)
    monkeypatch.setattr(api_module, "LONGEST_BODY", 0.8)
    srv, base = serve(Api(engine, token="t0ken").handler())
    yield base
    srv.shutdown()


def test_a_silent_caller_is_let_go(quick):
    assert raw(quick, b"") == ""
    assert raw(quick, b"POST /cases HTTP/1.1\r\nHost") == ""
    assert " 408 " in raw(quick, b"POST /cases HTTP/1.1\r\nContent-Length: 9\r\n\r\n{")


def test_a_body_that_drips_in_has_an_end(quick):
    host, port = quick.removeprefix("http://").split(":")
    with socket.create_connection((host, int(port)), timeout=5) as s:
        s.sendall(b"POST /cases HTTP/1.1\r\nContent-Length: 500\r\n\r\n")
        began = time.monotonic()
        try:
            while time.monotonic() - began < 5:
                s.sendall(b" ")
                time.sleep(0.1)
        except OSError:
            pass
        assert time.monotonic() - began < 4


def test_headers_that_drip_in_have_an_end(quick, monkeypatch):
    monkeypatch.setattr(api_module, "LONGEST_HEAD", 0.8)
    host, port = quick.removeprefix("http://").split(":")
    for start in (b"", b"GET /health HTTP/1.1\r\nX-Slow: "):
        with socket.create_connection((host, int(port)), timeout=5) as s:
            s.sendall(start)
            began = time.monotonic()
            try:
                while time.monotonic() - began < 5:
                    s.sendall(b"a")
                    time.sleep(0.1)
            except OSError:
                pass
            assert time.monotonic() - began < 3


def test_half_a_form_does_not_become_a_lead(site):  # noqa: F811
    engine, base, key, _ = site
    head = f"POST /intake HTTP/1.1\r\nAuthorization: {key['Authorization']}\r\nContent-Type: application/x-www-form-urlencoded\r\n"
    half = raw(base, f"{head}Content-Length: 40\r\n\r\nname=Meera&email=m@example.com".encode(), hang_up=True)
    assert " 400 " in half and "whole body" in half and engine.cases() == []
    assert " 200 " in raw(base, f"{head}Content-Length: 30\r\n\r\nname=Meera&email=m@example.com".encode()) and len(engine.cases()) == 1


def test_a_body_in_pieces_is_refused_with_the_reason(quick):
    got = raw(quick, b"POST /intake HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n")
    assert " 411 " in got or " 401 " in got  # without a key it doesn't get as far as the body
    assert "Content-Length" in raw(quick, b"POST /cases HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n").split("\r\n\r\n")[1]


def test_a_fault_of_ours_is_an_answer_too(quick, engine, monkeypatch, capsys):
    def broken(*a, **k):
        raise RuntimeError("the disk is full, says /srv/secret-place")
    monkeypatch.setattr(engine, "cases", broken)
    code, text = call(quick, "GET", "/cases", headers={"Authorization": "Bearer t0ken"})
    assert code == 500 and "our side" in text and "secret-place" not in text and "secret-place" in capsys.readouterr().err


@pytest.mark.parametrize("body", ["[]", "5", '"x"', "null"])
def test_a_body_that_is_no_object(quick, body):
    code, text = call(quick, "POST", "/cases", raw=body.encode(), headers={"Authorization": "Bearer t0ken"})
    assert code == 400 and "object" in text


def test_an_uptime_check_may_ask_for_the_head_only(quick):
    for path in ("/health", "/app"):
        got = raw(quick, f"HEAD {path} HTTP/1.1\r\n\r\n".encode())
        assert " 200 " in got and got.endswith("\r\n\r\n")


def test_many_callers_at_the_same_moment(engine):
    srv = Server(("127.0.0.1", 0), Api(engine, token="t0ken").handler())
    try:
        # nobody picks up yet, so they all have to fit into the queue
        waiting = [socket.create_connection(srv.server_address, timeout=2) for _ in range(60)]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        for s in waiting:
            s.sendall(b"GET /health HTTP/1.1\r\n\r\n")
        assert all(b" 200 " in s.recv(200) for s in waiting)
        for s in waiting:
            s.close()
    finally:
        srv.shutdown()
        srv.server_close()
