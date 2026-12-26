"""Work on a website that has no other way in: a real browser that can look, but can't change anything by itself.

What a button is called says little about what it does. So nothing here goes by names. Whatever a page wants to send
passes through `Guard`, and there it is the request that counts. The browser has no other way out:

* reading is allowed on the pages the job lists (`pages`), on that one site only. Old sites have links that change something by
  being opened, and nothing in such a request says so: the list is what keeps them out, so it has to be narrow
* a redirect is a new request and is asked about like any other
* a request that can change something is held back, and its exact content is what a person is asked about
* after the yes the same steps are done again, and one request may leave: the one that was approved, field for field

`Visit` is the browser. It finds things by the words a person sees, and stops when there are none or several.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import time
from contextlib import contextmanager
from email.parser import BytesParser
from email.policy import HTTP
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

from . import outgoing
from .errors import DataError, PermanentError, TransientError

DOES = {"open": ("name",), "fill": ("name", "value"), "choose": ("name", "value"), "tick": ("name",), "click": ("name",)}
KEYS = {"do", "name", "value", "row"}
PARTS = {"stylesheet": (".css",), "script": (".js", ".mjs")}  # what a page needs to work, when it is a file by its ending.
# The ending is all we go by: a site that does something at /admin/cancel/x.js would get that request.
SHOW = {"image", "font", "media", "manifest"}  # only for the eye, and an "image" can be any address: not loaded
OTHER_METHOD = ("x-http-method-override", "x-http-method", "x-method-override")  # a read that says it is something else
MOST_TURNS = 10  # redirects after one step, all together
MOST_OPENED = 30  # pages opened by one step, frames and pages that load themselves again included
MOST_TEXT = 20_000
WAIT = 10_000  # milliseconds for one thing on a page
LATE = 3  # seconds
READS = ("GET", "HEAD", "OPTIONS")


def problems(steps) -> list[str]:
    if not isinstance(steps, list) or not steps:
        return ["steps must be a list with at least one step"]
    out = []
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict) or s.get("do") not in DOES:
            out.append(f"step {i}: do must be one of {', '.join(DOES)}")
            continue
        out += [f"step {i}: {s['do']} needs {k}" for k in DOES[s["do"]] if s.get(k) in (None, "")]
        out += [f"step {i}: unknown key '{k}'" for k in s if k not in KEYS]
    return out


def filled(steps: list, facts: dict) -> list[dict]:
    """The steps with {date} replaced by facts["date"], and so on."""
    def put(m):
        if facts.get(m[1]) in (None, ""):
            raise DataError(f"the steps need '{m[1]}', which was not given", not_applied=True)
        return str(facts[m[1]])
    if wrong := problems(steps):
        raise DataError("the steps can't be used: " + "; ".join(wrong), not_applied=True)
    return [{k: v if k == "do" else re.sub(r"\{(\w+)\}", put, str(v)) for k, v in s.items()} for s in steps]


def shown(steps: list, change: dict | None) -> dict:
    """For the approver: what was done, in the words of the page, and then what would be sent. Codes and words stand side by side."""
    out = {}
    for i, s in enumerate(steps, 1):
        row = f" (in the row with {s['row']})" if s.get("row") else ""
        out[f"{i}. {s['do']}"] = s["name"] + row + (f": {s['value']}" if s.get("value") else "")
    return {**out, **{f"sent as {k}": v for k, v in (change or {}).get("fields", {}).items()}}


def content(kind: str, raw: bytes) -> dict:
    """The fields of a request. What can't be shown to a person can't be approved either, so that is an error."""
    kind = (kind or "").strip()
    plain = kind.partition(";")[0].strip().lower()
    if not raw:
        return {}
    try:
        if plain == "application/x-www-form-urlencoded":
            pairs = parse_qsl(raw.decode(), keep_blank_values=True, strict_parsing=True)
        elif plain == "application/json" or plain.endswith("+json"):
            got = json.loads(raw)
            return got if isinstance(got, dict) else {"content": got}
        elif plain == "multipart/form-data":
            parts = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + raw)
            if not parts.is_multipart() or any(p.get_filename() is not None for p in parts.iter_parts()):
                raise ValueError("a file")
            pairs = [(p.get_param("name", header="content-disposition"), (p.get_payload(decode=True) or b"").decode()) for p in parts.iter_parts()]
        else:
            raise ValueError(plain or "no kind")
    except ValueError:
        raise DataError("the page wants to send something that can't be shown to a person, such as a file", not_applied=True) from None
    out: dict = {}
    for k, v in pairs:
        out[k] = v if k not in out else [*(out[k] if isinstance(out[k], list) else [out[k]]), v]
    return out


def _parts(path: str) -> list[str] | None:
    """The path in its parts, as the site will read them. None when that isn't certain."""
    parts = [unquote(x) for x in path.split("/")]
    return None if any(x in (".", "..") or re.search(r"[/\\;%\x00-\x1f]", x) for x in parts) else parts


def matches(url: str, pages, query: bool = True) -> bool:
    """Is this address on the list? `*` stands for one part of a path, never for several. What follows a `?` has to be on
    the list as well: "/orders?page&sort" allows these two names with any value, "/orders?show=open" only that value."""
    at = urlsplit(url)
    parts, asked = _parts(at.path or "/"), parse_qsl(at.query, keep_blank_values=True)
    if parts is None or ";" in at.query or at.query and not asked:  # some sites read ; as &
        return False
    for line in pages:
        path, _, names = line.partition("?")
        may = [n.partition("=") for n in names.split("&") if n]
        want = path.split("/")
        if len(want) == len(parts) and all(map(fnmatch.fnmatchcase, parts, want)) and (
                not query or all(any(k == n and (not eq or v == only) for n, eq, only in may) for k, v in asked)):
            return True
    return False


class Guard:
    """Decides about every request of the browser. `approved` is the one change that may leave, once."""

    def __init__(self, site: str, pages, approved: dict | None = None, changing=(), ignore=(), sign_in: str | None = None):
        outgoing.usable(site)
        self.site, self.pages, self.approved = site, list(pages), approved
        self.changing, self.ignore, self.sign_in = set(changing), list(ignore), sign_in
        self.clicking = self.signing_in = self.sent = False
        self.held: list[dict] = []    # changes a click asked for
        self.kept_in: list[str] = []  # everything else that was stopped
        self.wrong: DataError | None = None
        self.step()

    def asks(self, method: str, url: str, kind: str, sort: str, raw: bytes, headers=()) -> bool:
        """May this request leave?"""
        if self.wrong:
            return False  # the job is over
        path = urlsplit(url).path or "/"
        if sort in SHOW and method in READS:
            return False
        if not outgoing.same_place(url, self.site):
            return self._stop(method, url, sort == "document", "it is on another site")
        if method in READS and not any(h in OTHER_METHOD for h in headers):
            if path.lower().endswith(PARTS.get(sort, ())) or matches(url, self.pages):
                return True
            return self._stop(method, url, sort == "document", "it is not on the list of pages for this job")
        if self.signing_in and method == "POST" and path == self.sign_in:
            return True
        if matches(url, self.ignore, query=False):
            return self._stop(method, url, False, "")
        if not self.clicking:
            return self._stop(method, url, True, "the page wanted to send that by itself, and it was stopped. If it is harmless, put it in ignore")
        if any(h in OTHER_METHOD for h in headers):
            return self._stop(method, url, True, "the change says in a header that it is another kind, which the approver would not see")
        try:
            change = {"method": method, "url": url, "fields": content(kind, raw)}
        except DataError as e:
            self.wrong = e
            return False
        if self.approved and not self.sent and self._same(change):
            self.sent = True
            return True
        self.held.append(change)
        return False

    def _stop(self, method, url, stops_job, why) -> bool:
        self.kept_in.append(f"{method} {outgoing.shown(url)}")
        if stops_job:
            self.wrong = self.wrong or DataError(("the approved change was sent, but then " if self.sent else "") +
                                                 f"the website led to {outgoing.shown(url)}; {why}", not_applied=not self.sent)
        return False

    def goes_on(self, method: str, status: int, url: str, sort: str) -> bool:
        """The site answered with a redirect to `url`. May that be followed?"""
        if method not in READS and status in (307, 308):  # these mean: send the same again, over there
            return self._stop(method, url, True, "it wanted the change sent there as well, which nobody approved")
        return self.asks("GET", url, "", sort, b"")

    def _same(self, change: dict) -> bool:
        def bare(c):
            return c["method"], c["url"], {k: v for k, v in c["fields"].items() if k not in self.changing}
        return bare(change) == bare(self.approved) and set(change["fields"]) == set(self.approved["fields"])

    def step(self) -> None:
        """A new step begins, and the counting with it."""
        self.turns = self.opened = 0

    def circles(self, url: str) -> bool:
        if self.turns <= MOST_TURNS and self.opened <= MOST_OPENED:
            return False
        self._stop("GET", url, True, "it keeps sending the browser on")
        return True

    def check(self) -> None:
        if self.wrong:
            raise self.wrong


# What a page wants to open in a new window opens in this one.
ONE_WINDOW = """(() => {
  window.open = url => { if (url) location.href = url; return null; };
  const here = e => { const t = e.target.closest ? e.target.closest('a, area, form') : null; if (t && t.target) t.target = '_self'; };
  for (const what of ['click', 'submit']) addEventListener(what, here, true);
  const send = HTMLFormElement.prototype.submit;
  HTMLFormElement.prototype.submit = function () { this.target = '_self'; send.call(this); };
})()"""


class Visit:
    def __init__(self, page, guard: Guard):
        self.page, self.guard, self.said, self.answer = page, guard, [], None
        self.busy, self.moving, self.last = 0, False, time.monotonic()  # requests under way, a redirect to follow, the last sign of life

    # ---------------------------------------------------------------- finding, by what a person sees
    def _one(self, found, what: str):
        try:
            found.first.wait_for(state="visible", timeout=WAIT)
        except Exception:  # noqa: BLE001 - Playwright's own timeout class is only there when it is installed
            self.guard.check()
            raise DataError(f"there is no {what} on the page", not_applied=not self.guard.sent) from None
        seen = [x for x in found.all() if x.is_visible()]
        if len(seen) != 1:
            raise DataError(f"there are {len(seen)} of {what} on the page; say in which row", not_applied=not self.guard.sent)
        return seen[0]

    def _place(self, row: str | None):
        return self._one(self.page.get_by_role("row").filter(has_text=row), f"row with '{row}'") if row else self.page

    def do(self, step: dict) -> None:
        wrong = problems([step])
        if wrong:
            raise DataError("; ".join(wrong), not_applied=not self.guard.sent)
        self.guard.clicking = False
        self.guard.check()
        self.guard.step()
        what, name, value = step["do"], str(step["name"]), step.get("value")
        if what == "open":
            self.open(name)
            return
        place = self._place(step.get("row"))
        if what == "click":
            either = place.get_by_role("button", name=name, exact=True).or_(place.get_by_role("link", name=name, exact=True))
            it = self._one(either, f"'{name}' to click")
            self.guard.clicking = True  # up to the next step: a page can take its time
            it.click(timeout=WAIT, no_wait_after=True)
            self._settle()
        else:
            it = self._one(place.get_by_label(name, exact=True), f"box '{name}'")
            if (it.get_attribute("type") or "").lower() in ("password", "file"):
                raise DataError(f"'{name}' is for a password or a file, and those are not filled in by a step", not_applied=not self.guard.sent)
            if what == "fill":
                it.fill(str(value), timeout=WAIT)
            elif what == "choose":
                it.select_option(label=str(value), timeout=WAIT)
            else:
                it.check(timeout=WAIT)
        self.guard.check()

    def open(self, where: str) -> None:
        try:
            self.page.goto(urljoin(self.guard.site, where), wait_until="commit", timeout=3 * WAIT)
        except Exception as e:  # noqa: BLE001
            self.guard.check()
            raise TransientError(f"the website did not open: {str(e).splitlines()[0][:200]}", not_applied=not self.guard.sent) from None
        self._settle()
        self.guard.check()

    def _settle(self) -> None:
        """Until the page has been quiet for half a second."""
        end = time.monotonic() + 3 * WAIT / 1000
        self.last = time.monotonic()
        while time.monotonic() < end and (self.busy or self.moving or time.monotonic() - self.last < 0.5):
            self.page.wait_for_timeout(50)
        try:
            self.page.wait_for_load_state("load", timeout=WAIT)
        except Exception:  # noqa: BLE001 - some pages never finish
            pass

    def linger(self) -> None:
        """After a click that asked for no change: give the page time, since it may come late."""
        end = time.monotonic() + LATE
        while self.guard.clicking and not (self.guard.held or self.guard.sent or self.guard.wrong) and time.monotonic() < end:
            self.page.wait_for_timeout(50)
        self._settle()
        self.guard.check()

    def enter(self, sign_in: dict, user: str, password: str) -> None:
        """Our code signs in; the password is never part of the steps, and no model sees it."""
        self.open(sign_in["page"])
        self._one(self.page.get_by_label(sign_in["user_box"], exact=True), "box for the name").fill(user)
        self._one(self.page.get_by_label(sign_in["password_box"], exact=True), "box for the password").fill(password)
        self.guard.step()
        self.guard.signing_in = True
        try:
            self._one(self.page.get_by_role("button", name=sign_in["button"], exact=True), "button to sign in").click(no_wait_after=True)
            self._settle()
        finally:
            self.guard.signing_in = False
        self.guard.check()
        if self.page.locator("input[type=password]").count():
            raise PermanentError("the website did not let us in: check the name and password", not_applied=True)

    # ---------------------------------------------------------------- reading
    def text(self) -> str:
        return self.page.locator("body").inner_text(timeout=WAIT)[:MOST_TEXT]

    def outline(self) -> str:
        """The page as names and kinds of things, which is what a model gets. A password box shows only its name."""
        return self.page.locator("body").aria_snapshot(timeout=WAIT)[:MOST_TEXT]

    def rows(self) -> list[dict]:
        """The first table with headings, one record for each line."""
        return self.page.evaluate("""() => { for (const t of document.querySelectorAll('table')) {
            const all = [...t.rows], said = c => c.innerText.trim(), top = all[0] && [...all[0].cells];
            if (!top || !top.every(c => c.tagName === 'TH')) continue;
            return all.slice(1).map(r => Object.fromEntries([...r.cells].map((c, i) => [top[i] ? said(top[i]) : String(i + 1), said(c)])));
        } return []; }""")


@contextmanager
def visit(guard: Guard):
    """A fresh browser that knows nobody: no saved sign-ins, and gone afterwards."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise PermanentError("this server has no browser; websites are worked on a server of their own (pip install devil-flow[website])", not_applied=True) from None
    own = os.environ.get("DEVIL_FLOW_BROWSER")
    with sync_playwright() as p:
        try:
            # The browser itself has no way out: its proxy is a closed door. Only what `route` below fetches for it arrives, so a
            # request that never comes past the guard (a new window, a page loaded ahead) gets nowhere either.
            browser = p.chromium.launch(executable_path=own or None, args=["--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>",
                                                                           "--block-new-web-contents"])
        except Error as e:
            raise PermanentError(f"the browser does not start: {str(e).splitlines()[0][:200]}", not_applied=True) from None
        try:
            context = browser.new_context(service_workers="block", accept_downloads=False, locale="en-IN")
            tab = Visit(context.new_page(), guard)

            def route(r):
                tab.busy += 1
                try:
                    answer(r)
                except Error:  # no connection, or the page is gone
                    try:
                        r.abort()
                    except Error:
                        pass
                finally:
                    tab.busy -= 1
                    tab.last = time.monotonic()

            def answer(r):
                """Fetches for the browser, so that it never follows a redirect on its own."""
                q, first = r.request, True
                method, url, sort = q.method, q.url, q.resource_type
                if sort == "document":
                    tab.moving = False
                    guard.opened += 1
                    if guard.circles(url):
                        r.abort()
                        return
                if not guard.asks(method, url, q.headers.get("content-type", ""), sort, q.post_data_buffer or b"", q.headers):
                    r.abort()
                    return
                while True:
                    got = r.fetch(max_redirects=0, timeout=3 * WAIT) if first else r.fetch(url=url, method="GET", post_data=b"", max_redirects=0, timeout=3 * WAIT)
                    if method not in READS and guard.sent and tab.answer is None:
                        tab.answer = got.status
                    on = got.headers.get("location")
                    if got.status not in (301, 302, 303, 307, 308) or not on:
                        r.fulfill(response=got)
                        return
                    url = urljoin(url, on)
                    guard.turns += 1
                    if guard.circles(url) or not guard.goes_on(method, got.status, url, sort):
                        break
                    if sort == "document":  # the browser goes there itself, so that the page knows its own address
                        tab.moving = True
                        r.fulfill(status=200, content_type="text/html", body=f"<script>location.replace({json.dumps(url).replace('<', chr(92) + 'u003c')})</script>")
                        return
                    method, first = "GET", False
                r.abort()

            def dialog(d):
                tab.said.append(re.sub(r"\s+", " ", d.message)[:300])
                d.accept() if d.type in ("alert", "confirm", "beforeunload") else d.dismiss()

            def newer(page):  # a link that opens a tab of its own
                page.on("dialog", dialog)
                tab.page = page
            context.add_init_script(ONE_WINDOW)
            context.route("**/*", route)
            context.route_web_socket("**/*", lambda ws: ws.close())
            tab.page.on("dialog", dialog)
            context.on("page", newer)
            yield tab
        except Error as e:
            raise TransientError(f"the browser stopped: {str(e).splitlines()[0][:200]}", not_applied=not guard.sent) from None
        finally:
            browser.close()
