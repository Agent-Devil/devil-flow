"""Keys that run out and are fetched again by themselves (renewed.py), and the way each system wants its key (auth_as)."""
import base64
import json
import threading
import time
from urllib.parse import parse_qs

import pytest
from test_outgoing import last_error, run, sites  # noqa: F401 - sites is a fixture

from devil_flow import Engine
from devil_flow.renewed import current


class Accounts:
    """A system that gives keys for an hour, and an API that takes only the newest one."""

    def __init__(self, turning=False):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.given, self.calls, self.seen, self.no, self.turning, self.slow = 0, [], [], None, turning, 0
        me = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
                me.calls.append(form)
                time.sleep(me.slow)
                if me.no:
                    return self.out(*me.no)
                if me.turning and form["refresh_token"] != me.refresh:
                    return self.out(400, {"error": "invalid_grant", "you_sent": form["refresh_token"]})
                me.given += 1
                me.refresh = f"refresh-token-{me.given}"
                self.out(200, {"access_token": me.key, "expires_in": 3600, "token_type": "Bearer", **({"refresh_token": me.refresh} if me.turning else {})})

            def do_GET(self):
                got = self.headers.get("Authorization") or self.headers.get("X-Shopify-Access-Token")
                me.seen.append(got)
                ok = got in (f"Bearer {me.key}", me.key)
                self.out(200 if ok else 401, {"rows": [1], "you_sent": got})

            def out(self, code, body):
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def log_message(self, *a):
                pass
        self.refresh = "refresh-token-0"
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"

    @property
    def key(self):
        return f"key-of-the-hour-{self.given}"

    def recipe(self, **more):
        return json.dumps({"renew_at": self.url + "/token", "send": {"grant_type": "refresh_token", "client_id": "app-1", "client_secret": "app-password",
                                                                     "refresh_token": "refresh-token-0", **more}})


@pytest.fixture
def accounts():
    a = Accounts()
    yield a
    a.httpd.shutdown()


@pytest.fixture
def turning():
    a = Accounts(turning=True)
    yield a
    a.httpd.shutdown()


def get(engine, a, key):
    return run(engine, "http.get", {"url": a.url + "/x", "auth_secret": "k"}, key)


def test_the_key_is_fetched_kept_and_fetched_again_before_it_runs_out(engine, clock, accounts):
    engine.secrets.put("c", "k", accounts.recipe())
    for n in range(3):
        assert engine.case(get(engine, accounts, str(n)))["status"] == "completed"
    assert len(accounts.calls) == 1 and accounts.calls[0]["client_secret"] == "app-password"
    clock.advance(3500)  # 100 seconds left
    assert engine.case(get(engine, accounts, "late"))["status"] == "completed"
    assert len(accounts.calls) == 2 and accounts.seen[-1] == "Bearer key-of-the-hour-2"


def test_a_new_refresh_token_replaces_the_old_one(engine, clock, turning):
    engine.secrets.put("c", "k", turning.recipe())
    for n in range(4):
        assert engine.case(get(engine, turning, str(n)))["status"] == "completed"
        clock.advance(4000)
    assert [c["refresh_token"] for c in turning.calls] == [f"refresh-token-{n}" for n in range(4)]


def test_many_workers_fetch_it_once(tmp_path, turning):
    turning.slow = 0.5
    from devil_flow import SQLiteStore
    engine = Engine(SQLiteStore(str(tmp_path / "k.db")))
    engine.secrets.put("c", "k", turning.recipe())
    got, broken = [], []

    def one():
        try:
            got.append(current(engine.secrets, "c", "k")[0])
        except Exception as e:  # noqa: BLE001
            broken.append(e)
    all_ = [threading.Thread(target=one) for _ in range(8)]
    [t.start() for t in all_]
    [t.join() for t in all_]
    assert broken == [] and set(got) == {"key-of-the-hour-1"} and len(got) == 8 and len(turning.calls) == 1


def test_a_new_master_key_does_not_bring_an_old_refresh_token_back(engine, turning, monkeypatch):
    secrets, workers = engine.secrets, []
    secrets.put("c", "k", turning.recipe())
    really = secrets._open

    def slowly(*a):
        if not workers:  # rotate has read the secrets, and now a worker gets a new token
            workers.append(threading.Thread(target=current, args=(secrets, "c", "k")))
            workers[0].start()
            time.sleep(0.7)
        return really(*a)
    monkeypatch.setattr(secrets, "_open", slowly)
    secrets.rotate()
    workers[0].join()
    assert json.loads(secrets.get("c", "k"))["send"]["refresh_token"] == turning.refresh == "refresh-token-1"


def test_an_answer_that_drips_in_ends_before_another_worker_may_try(monkeypatch):
    import socket

    from devil_flow import outgoing, renewed
    assert renewed.ANSWER + 30 < renewed.FETCHING
    with socket.create_server(("127.0.0.1", 0)) as server:
        def drip():
            sock, _ = server.accept()
            with sock:
                sock.recv(5000)
                sock.sendall(b"HTTP/1.0 200 OK\r\n\r\n")
                try:
                    for _ in range(60):
                        sock.sendall(b" ")
                        time.sleep(0.1)
                except OSError:
                    pass
        threading.Thread(target=drip, daemon=True).start()
        began = time.monotonic()
        with pytest.raises(TimeoutError):
            outgoing.call("GET", f"http://127.0.0.1:{server.getsockname()[1]}", {}, None, 5, longest=1)
        assert time.monotonic() - began < 3


def test_a_worker_that_died_while_fetching_holds_nobody_up_for_long(engine, clock, accounts):
    engine.secrets.put("c", "k", accounts.recipe())
    with engine.secrets.held("c", "k") as (value, write):
        write(json.dumps({**json.loads(value), "busy_until": clock.now() + 90}))
    clock.advance(91)
    assert engine.case(get(engine, accounts, "1"))["status"] == "completed"


def test_a_key_that_was_ended_early_is_fetched_again_once(engine, clock, accounts):
    engine.secrets.put("c", "k", accounts.recipe())
    get(engine, accounts, "1")
    clock.advance(600)
    accounts.given += 1  # somebody else fetched one, which ended ours
    cid = get(engine, accounts, "2")
    assert engine.case(cid)["status"] == "running" and "ran out early" in json.dumps(engine.journal(cid))
    clock.advance(60)
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed" and len(accounts.calls) == 2


def test_a_fresh_key_that_is_refused_goes_to_a_person(engine, accounts):
    accounts.no = (200, {"access_token": "not-the-right-one", "expires_in": 3600})
    engine.secrets.put("c", "k", accounts.recipe())
    cid = get(engine, accounts, "1")
    assert engine.case(cid)["status"] == "blocked" and "401" in last_error(engine, cid)["error"] and len(accounts.calls) == 1


@pytest.mark.parametrize("no", [(400, {"error": "invalid_grant", "you_sent": "refresh-token-0 app-password"}), (200, {"error": "invalid_code", "you_sent": "app-password"}),
                                (200, []), (200, {"access_token": ""})])
def test_access_that_was_taken_back_goes_to_a_person(engine, accounts, no):
    accounts.no = no
    engine.secrets.put("c", "k", accounts.recipe())
    cid = get(engine, accounts, "1")
    assert engine.case(cid)["status"] == "blocked" and "could not renew the key 'k'" in last_error(engine, cid)["error"]
    told = json.dumps([engine.journal(cid), engine.outbox()])
    assert "app-password" not in told and "refresh-token-0" not in told


def test_when_the_accounts_server_is_away_the_step_waits_and_a_write_is_no_case_for_a_person(engine, clock, accounts):
    accounts.no = (503, {})
    engine.secrets.put("c", "k", accounts.recipe())
    cid = run(engine, "http.post", {"url": accounts.url + "/x", "json": {}, "auth_secret": "k"})
    assert engine.case(cid)["status"] == "running"
    accounts.no = None
    clock.advance(120)
    engine.run_until_idle()
    assert engine.case(cid)["status"] == "completed"


def test_nothing_of_it_is_seen(engine, accounts):
    engine.secrets.put("c", "k", accounts.recipe())
    cid = get(engine, accounts, "1")  # the API repeats the key it got
    engine.run_until_idle()
    assert "key-of-the-hour" not in json.dumps(engine.journal(cid))
    assert set(engine.secrets.values("c")) >= {"key-of-the-hour-1", "app-password", "refresh-token-0"}


@pytest.mark.parametrize("change, said", [({"renew_at": "http://accounts.example/x"}, "https"), ({"renew_at": "file:///etc"}, "can't be used"), ({"send": {}}, "send must"),
                                          ({"send": {"grant_type": "refresh_token", "client_secret": ""}}, "send must")])
def test_a_recipe_with_a_mistake_is_not_stored(engine, accounts, change, said):
    with pytest.raises(ValueError, match=said):
        engine.secrets.put("c", "k", json.dumps({**json.loads(accounts.recipe()), **change}))
    assert engine.secrets.names("c") == []


def test_other_secrets_stay_as_they_are(engine):
    for value in ("plain-key-123", '{"type": "service_account"}', "{not json"):
        engine.secrets.put("c", "k", value)
        assert current(engine.secrets, "c", "k") == (value, {value}) and engine.secrets.values("c") == [value]
    assert current(engine.secrets, "c", "none") is None


@pytest.mark.parametrize("how, header, value", [
    (None, "authorization", "Bearer user:pa55word"), ("X-Shopify-Access-Token: {key}", "x-shopify-access-token", "user:pa55word"),
    ("Authorization: Zoho-oauthtoken {key}", "authorization", "Zoho-oauthtoken user:pa55word"),
    ("basic", "authorization", "Basic " + base64.b64encode(b"user:pa55word").decode())])
def test_each_system_gets_its_key_its_own_way(engine, sites, how, header, value):  # noqa: F811
    a, _ = sites
    a.reply = lambda path: (200, {}, json.dumps({"you_sent": a.got[-1][2].get(header)}).encode())
    engine.secrets.put("c", "k", "user:pa55word")
    cid = run(engine, "http.get", {"url": a.url, "auth_secret": "k", **({"auth_as": how} if how else {})})
    assert a.got[0][2][header] == value and "pa55word" not in json.dumps(engine.journal(cid)) and value not in json.dumps(engine.journal(cid))
    assert header == "authorization" or "authorization" not in a.got[0][2]


@pytest.mark.parametrize("how", ["X-Key", "{key}", "X-Key: none", "X Key: {key}", "X-Key: {key}\r\nX-Other: 1"])
def test_a_way_that_makes_no_sense_is_not_published(engine, how):
    with pytest.raises(Exception, match="auth_as"):
        run(engine, "http.get", {"url": "https://x.example", "auth_secret": "k", "auth_as": how})


def test_a_key_with_a_line_break(engine):
    engine.secrets.put("c", "k", "abcdef\nX-Admin: 1")
    cid = run(engine, "http.get", {"url": "https://x.example", "auth_secret": "k"})
    assert "line break" in last_error(engine, cid)["error"]


def test_a_recipe_from_a_file_with_several_lines(tmp_path, accounts, monkeypatch):
    import io

    from devil_flow import cli
    from devil_flow.store import open_store
    db = f"sqlite:///{tmp_path}/r.db"
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(json.loads(accounts.recipe()), indent=2) + "\n"))
    cli.main(["--db", db, "secret", "c", "k"])
    assert current(Engine(open_store(db)).secrets, "c", "k")[0] == "key-of-the-hour-1"
