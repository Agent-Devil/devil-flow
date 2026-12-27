"""Web calls that flows make (outgoing.py)."""
import json
import threading
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from devil_flow import outgoing


class Site:
    """A web server that notes every request and answers with `reply`: (status, headers, body)."""

    def __init__(self):
        self.got, self.reply = [], (200, {}, b'{"ok": true}')
        site = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                site.got.append((self.command, self.path, {k.lower(): v for k, v in self.headers.items()}))
                status, headers, body = site.reply(self.path) if callable(site.reply) else site.reply
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
            do_POST = do_GET

            def log_message(self, *a):
                pass
        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"


@pytest.fixture
def sites():
    a, b = Site(), Site()
    yield a, b
    a.httpd.shutdown()
    b.httpd.shutdown()


def run(engine, method, params, key="1", secret="very-secret-key"):
    fid = f"t_{method[5:]}"
    engine.publish({"flow": fid, "case_key": "=trigger.id", "steps": {"s": {"type": method, "params": params}}})
    engine.secrets.put("c", "their_key", secret)
    cid, _ = engine.start_case(fid, {"id": key, "email": "asha+shop@example.com&admin=1#x"}, tenant="c")
    engine.run_until_idle()
    return cid


def last_error(engine, cid):
    return [e["data"] for e in engine.journal(cid) if e["kind"] in ("step_failed", "step_retry_scheduled")][-1]


@pytest.mark.parametrize("url", ["file:///etc/hostname", "ftp://127.0.0.1/x", "data:text/plain,hi", "/etc/hostname", "http://", "http://x:notaport/"])
def test_only_web_addresses(engine, url):
    cid = run(engine, "http.get", {"url": url})
    assert engine.case(cid)["status"] == "blocked" and "can't be used" in last_error(engine, cid)["error"]


@pytest.mark.parametrize("ip,bad", [("169.254.169.254", True), ("::ffff:169.254.169.254", True), ("fd00:ec2::254", True), ("fe80::1%eth0", True),
                                    ("10.0.0.5", False), ("127.0.0.1", False), ("93.184.216.34", False)])
def test_the_address_of_the_servers_own_keys(ip, bad, monkeypatch):
    monkeypatch.setenv("DEVIL_FLOW_PRIVATE_OK", "10.0.0.0/8, 127.0.0.1")
    class Sock:
        closed = False

        def getpeername(self):
            return (ip, 80)

        def close(self):
            self.closed = True
    s = Sock()
    if bad:
        with pytest.raises(outgoing.NotAllowed):
            outgoing._Trail().check(s)
    else:
        outgoing._Trail().check(s)
    assert s.closed is bad


class At:
    def __init__(self, ip):
        self.ip = ip

    def getpeername(self):
        return (self.ip, 80)

    def close(self):
        pass


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "::1", "fd12::1", "0.0.0.0"])
def test_a_site_outside_can_not_send_us_inside(ip, monkeypatch):
    monkeypatch.delenv("DEVIL_FLOW_PRIVATE_OK")
    with pytest.raises(outgoing.NotAllowed):
        outgoing._Trail().check(At(ip))
    monkeypatch.setenv("DEVIL_FLOW_PRIVATE_OK", ip)
    trail = outgoing._Trail()
    trail.check(At(ip))  # a client's own system, called on purpose
    trail.check(At("93.184.216.34"))
    with pytest.raises(outgoing.NotAllowed):
        trail.check(At(ip))
    monkeypatch.setenv("DEVIL_FLOW_ONLY_PUBLIC", "on")
    with pytest.raises(outgoing.NotAllowed):
        outgoing._Trail().check(At(ip))


def test_that_is_checked_on_a_real_redirect_through_a_name(sites, monkeypatch):
    """The first site counts as one on the internet; it sends us on to a name that leads inside."""
    a, b = sites
    a.reply = (302, {"Location": b.url.replace("127.0.0.1", "localhost") + "/admin"}, b"")
    real, seen = outgoing._Trail.check, []

    def check(self, sock, proxy=False):
        seen.append(1)
        if len(seen) == 1:
            self.began_outside = True
            return
        real(self, sock)
    monkeypatch.setattr(outgoing._Trail, "check", check)
    with pytest.raises(outgoing.NotAllowed):
        outgoing.call("GET", a.url, {}, None, 5)
    assert len(seen) == 2 and b.got == []


def test_the_check_is_made_before_anything_is_sent(engine, sites, monkeypatch):
    a, _ = sites
    monkeypatch.setattr(outgoing, "CLOUD_KEYS", {outgoing.ipaddress.ip_address("127.0.0.1")})
    cid = run(engine, "http.post", {"url": a.url, "json": {}})
    assert engine.case(cid)["status"] == "blocked" and a.got == []


def test_a_login_key_does_not_follow_a_redirect_to_a_stranger(engine, sites):
    a, b = sites
    a.reply = (302, {"Location": b.url + "/x"}, b"")
    cid = run(engine, "http.get", {"url": a.url, "auth_secret": "their_key", "headers": {"X-Api-Key": "another-key"}})
    assert engine.state(cid).outputs["s"]["json"] == {"ok": True}
    assert a.got[0][2]["authorization"] == "Bearer very-secret-key"
    assert "secret" not in json.dumps(b.got) and "another-key" not in json.dumps(b.got)


def test_a_redirect_on_the_same_host_keeps_it(engine, sites):
    a, _ = sites
    a.reply = lambda path: (200, {}, b"{}") if path == "/new" else (301, {"Location": "/new"}, b"")
    run(engine, "http.get", {"url": a.url + "/old", "auth_secret": "their_key"})
    assert a.got[1][1] == "/new" and a.got[1][2]["authorization"] == "Bearer very-secret-key"


@pytest.mark.parametrize("old,new,keeps", [("http://a.in/x", "https://a.in/x", True), ("https://a.in/x", "https://a.in:8443/x", False),
                                           ("https://a.in/x", "https://b.in/x", False), ("http://a.in:8080/", "https://a.in/", False)])
def test_who_counts_as_the_same(old, new, keeps):
    req = outgoing.urllib.request.Request(old, headers={"Authorization": "k", "Accept": "j"})
    got = outgoing._Redirect().redirect_request(req, None, 302, "", {}, new)
    assert ("Authorization" in got.headers) is keeps and got.headers["Accept"] == "j"


def test_no_redirect_out_of_encryption():
    req = outgoing.urllib.request.Request("https://a.in/")
    with pytest.raises(outgoing.NotAllowed):
        outgoing._Redirect().redirect_request(req, None, 302, "", {}, "http://a.in/")


@pytest.mark.parametrize("code,may_repeat", [(301, True), (307, True), (308, True), (302, False), (303, False)])
def test_a_redirected_write_is_not_called_done(engine, sites, code, may_repeat):
    a, b = sites
    a.reply = (code, {"Location": b.url + "/x"}, b"")
    cid = run(engine, "http.post", {"url": a.url, "json": {"order": 1}})
    assert engine.case(cid)["status"] == "needs_human" and b.got == []
    assert b.url in last_error(engine, cid)["error"]
    left = [e["status"] for e in engine.store.all("SELECT status FROM effects WHERE case_id = ?", (cid,))]
    assert left == ([] if may_repeat else ["intent"])  # after 302 and 303 only a person can tell


def test_no_key_from_an_address_in_the_error_text(engine, sites):
    a, _ = sites
    a.reply = (302, {"Location": "https://me:pw-secret@b.in/x/@y?token=q-secret#f-secret"}, b"")
    moved = last_error(engine, run(engine, "http.post", {"url": a.url, "json": {}}))["error"]
    gone = last_error(engine, run(engine, "http.get", {"url": "http://127.0.0.1:1/x?key=q-secret"}))["error"]
    assert "https://b.in/x/@y?..." in moved and "http://127.0.0.1:1/x?..." in gone
    assert "secret" not in moved + gone


def test_values_from_outside_stay_values(engine, sites):
    a, _ = sites
    run(engine, "http.get", {"url": a.url + "/contacts?limit=1", "query": {"email": "=trigger.email", "none": None, "tag": ["a", "b"]}})
    assert a.got[0][1] == "/contacts?limit=1&email=asha%2Bshop%40example.com%26admin%3D1%23x&tag=a&tag=b"


def test_an_answer_that_is_too_big(engine, sites, monkeypatch):
    a, _ = sites
    monkeypatch.setattr(outgoing, "BIGGEST", 1000)
    a.reply = (200, {}, b"x" * 1001)
    assert engine.case(run(engine, "http.get", {"url": a.url}))["status"] == "needs_human"
    assert engine.case(run(engine, "http.post", {"url": a.url, "json": {}}))["status"] == "completed"  # the write did happen
    a.reply = (200, {}, b"x" * 1000)
    assert engine.case(run(engine, "http.get", {"url": a.url}, "2"))["status"] == "completed"


def test_it_waits_as_long_as_it_is_asked_to(engine, clock, sites):
    a, _ = sites
    a.reply = (429, {"Retry-After": "120"}, b"")
    cid = run(engine, "http.get", {"url": a.url})
    a.reply = (200, {}, b"{}")
    clock.advance(119)
    engine.run_until_idle()
    assert len(a.got) == 1
    clock.advance(7)
    engine.run_until_idle()
    assert len(a.got) == 2 and engine.case(cid)["status"] == "completed"


@pytest.mark.parametrize("raw,wait", [("30", 30), ("999999", 3600), (formatdate(1090, usegmt=True), 90), (formatdate(900, usegmt=True), 0),
                                      ("soon", None), ("-5", None), ("", None), ("1.5", None)])
def test_reading_retry_after(raw, wait):
    assert outgoing.wait_asked({"Retry-After": raw}, 1000) == wait


def test_nobody_there_means_not_done(engine):
    """A refused connection is certain: the write did not happen, so it is tried again without asking a person."""
    cid = run(engine, "http.post", {"url": "http://127.0.0.1:1/", "json": {}})
    assert engine.case(cid)["status"] == "running"
    assert engine.store.all("SELECT status FROM effects WHERE case_id = ?", (cid,)) == []


def test_an_answer_that_breaks_off_or_drips(sites, monkeypatch):
    a, _ = sites
    a.reply = (200, {"Content-Length": "50"}, b"half")
    with pytest.raises(ConnectionError):
        outgoing.call("GET", a.url, {}, None, 5)
    a.reply = (200, {}, b"x" * 300_000)
    assert len(outgoing.call("GET", a.url, {}, None, 5)[1]) == 300_000
    ticks = iter([0, 1, 999])
    monkeypatch.setattr(outgoing.time, "monotonic", lambda: next(ticks, 999))
    with pytest.raises(TimeoutError):
        outgoing.call("GET", a.url, {}, None, 5)


@pytest.mark.parametrize("url", ["http://" + "a" * 70 + ".in/a.jpg", "https://a..in/x", "https://" + "फ" * 80 + ".in/"])
def test_a_host_that_nobody_can_look_up_is_refused_with_a_sentence(url):
    with pytest.raises(outgoing.NotAllowed, match="name of the site"):
        outgoing.usable(url)


@pytest.fixture
def forwarding(monkeypatch):
    """A proxy that answers for everybody else, on a private address like every company's."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.path.encode())

        def do_CONNECT(self):
            self.send_response(502)
            self.end_headers()

        def log_message(self, *a):
            pass
    httpd = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "no_proxy", "NO_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("http_proxy", f"127.0.0.1:{httpd.server_port}")
    yield httpd
    httpd.shutdown()


@pytest.mark.parametrize("on", ["public", "env"])
def test_a_proxy_does_not_open_the_private_addresses(forwarding, monkeypatch, on):
    if on == "env":
        monkeypatch.setenv("DEVIL_FLOW_ONLY_PUBLIC", "on")
    # over the proxy: it decides itself where it may go
    assert outgoing.fetch("GET", "http://shop.in/a.jpg", {}, None, 5, public=on == "public")[2] == b"http://shop.in/a.jpg"
    # no_proxy lets this one go direct, so we look
    inside = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    monkeypatch.setenv("no_proxy", "localhost,127.0.0.1")
    with pytest.raises(outgoing.NotAllowed, match="private network"):
        outgoing.fetch("GET", f"http://127.0.0.1:{inside.server_port}/", {}, None, 5, public=on == "public")
    inside.server_close()


# ------------------------------------------------------------------ a write whose answer waits at another host (Google Apps Script)

@pytest.fixture
def script(sites):
    """What a sheet's script does: it takes the write, and the answer is to be fetched somewhere else."""
    a, b = sites
    there = b.url.replace("127.0.0.1", "localhost") + "/echo?once=1"
    a.reply = (302, {"Location": there}, b"")
    b.reply = (200, {}, b'{"ok": true}')
    return a, b


POST = {"json": {"id": 1}, "auth_secret": "their_key", "accepted": {"field": "ok", "values": [True], "why": "error"}}


def test_the_answer_is_fetched_where_the_flow_says(engine, script):
    a, b = script
    cid = run(engine, "http.post", {**POST, "url": a.url, "answer_from": "localhost"})
    assert engine.case(cid)["status"] == "completed" and engine.state(cid).outputs["s"]["json"] == {"ok": True}
    assert len(a.got) == 1 and [g[:2] for g in b.got] == [("GET", "/echo?once=1")]
    assert "very-secret-key" not in str(b.got[0][2]) and "idempotency-key" not in b.got[0][2]


def test_a_refusal_from_there_is_seen(engine, script):
    a, b = script
    b.reply = (200, {}, b'{"ok": false, "error": "no such sheet"}')
    cid = run(engine, "http.post", {**POST, "url": a.url, "answer_from": "localhost"})
    assert engine.case(cid)["status"] == "needs_human" and "no such sheet" in last_error(engine, cid)["error"]


def test_being_sent_to_another_host_is_not_an_answer(engine, script):
    a, b = script  # a login page, say: nothing was written
    cid = run(engine, "http.post", {**POST, "url": a.url, "answer_from": "script.googleusercontent.com"})
    assert engine.case(cid)["status"] == "needs_human" and b.got == [] and "has moved to" in last_error(engine, cid)["error"]


def test_an_answer_that_cannot_be_fetched_is_never_a_second_write(engine, script):
    a, b = script
    b.reply = (500, {}, b"")
    cid = run(engine, "http.post", {**POST, "url": a.url, "answer_from": "localhost"})
    assert len(a.got) == 1 and engine.case(cid)["status"] == "needs_human"
    assert "its answer could not be fetched from localhost (HTTP 500)" in str([e["data"] for e in engine.journal(cid)])
