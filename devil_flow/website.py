"""Work on a website that has no other way in: a real browser that can look, but can't change anything by itself.

What a button is called says little about what it does. So nothing here goes by names. Whatever a page wants to send
passes through `Guard`, and there it is the request that counts:

* reading is allowed on the pages the job lists (`pages`), on that one site only
* a request that can change something is held back, and its exact content is what a person is asked about
* after the yes the same steps are done again, and one request may leave: the one that was approved, field for field

`Visit` is the browser. It finds things by the words a person sees, and stops when there are none or several.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
from contextlib import contextmanager
from email.parser import BytesParser
from email.policy import HTTP
from urllib.parse import parse_qsl, urljoin, urlsplit

from . import outgoing
from .errors import DataError, PermanentError, TransientError

DOES = {"open": ("name",), "fill": ("name", "value"), "choose": ("name", "value"), "tick": ("name",), "click": ("name",)}
KEYS = {"do", "name", "value", "row"}
PARTS = {"stylesheet", "script"}  # what a page needs to work, and is no page itself
SHOW = {"image", "font", "media", "manifest"}  # only for the eye, and an "image" can be any address: not loaded
MOST_TEXT = 20_000
WAIT = 10_000  # milliseconds for one thing on a page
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


def matches(path: str, pages) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in pages)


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

    def asks(self, method: str, url: str, kind: str, sort: str, raw: bytes) -> bool:
        """May this request leave?"""
        path = urlsplit(url).path or "/"
        if sort in SHOW and method in READS:
            return False
        if not outgoing.same_place(url, self.site):
            return self._stop(method, url, sort == "document", "it is on another site")
        if method in READS:
            if sort in PARTS or matches(path, self.pages):
                return True
            return self._stop(method, url, sort == "document", "it is not on the list of pages for this job")
        if self.signing_in and method == "POST" and path == self.sign_in:
            return True
        if matches(path, self.ignore) or not self.clicking:
            return self._stop(method, url, False, "")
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
            self.wrong = self.wrong or DataError(f"the website led to {outgoing.shown(url)}; {why}", not_applied=not self.sent)
        return False

    def _same(self, change: dict) -> bool:
        def bare(c):
            return c["method"], c["url"], {k: v for k, v in c["fields"].items() if k not in self.changing}
        return bare(change) == bare(self.approved) and set(change["fields"]) == set(self.approved["fields"])

    def check(self) -> None:
        if self.wrong:
            raise self.wrong


class Visit:
    def __init__(self, page, guard: Guard):
        self.page, self.guard, self.said, self.answer = page, guard, [], None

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
        what, name, value = step["do"], str(step["name"]), step.get("value")
        if what == "open":
            self.open(name)
            return
        place = self._place(step.get("row"))
        if what == "click":
            either = place.get_by_role("button", name=name, exact=True).or_(place.get_by_role("link", name=name, exact=True))
            it = self._one(either, f"'{name}' to click")
            self.guard.clicking = True
            try:
                it.click(timeout=WAIT, no_wait_after=True)
                self._settle()
            finally:
                self.guard.clicking = False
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
            self.page.goto(urljoin(self.guard.site, where), wait_until="load", timeout=3 * WAIT)
        except Exception as e:  # noqa: BLE001
            self.guard.check()
            raise TransientError(f"the website did not open: {str(e).splitlines()[0][:200]}", not_applied=not self.guard.sent) from None
        self._settle()
        self.guard.check()

    def _settle(self) -> None:
        self.page.wait_for_timeout(300)  # a click can start its request a moment later
        try:
            self.page.wait_for_load_state("networkidle", timeout=WAIT)
        except Exception:  # noqa: BLE001 - some pages never fall silent
            pass

    def enter(self, sign_in: dict, user: str, password: str) -> None:
        """Our code signs in; the password is never part of the steps, and no model sees it."""
        self.open(sign_in["page"])
        self._one(self.page.get_by_label(sign_in["user_box"], exact=True), "box for the name").fill(user)
        self._one(self.page.get_by_label(sign_in["password_box"], exact=True), "box for the password").fill(password)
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
    host = urlsplit(guard.site).hostname
    own = os.environ.get("DEVIL_FLOW_BROWSER")
    with sync_playwright() as p:
        try:
            # every other name leads nowhere, also for what the guard doesn't get to see, such as the second half of a redirect
            browser = p.chromium.launch(executable_path=own or None, args=[f"--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE {host}", "--no-proxy-server"])
        except Error as e:
            raise PermanentError(f"the browser does not start: {str(e).splitlines()[0][:200]}", not_applied=True) from None
        try:
            context = browser.new_context(service_workers="block", accept_downloads=False, locale="en-IN")
            tab = Visit(context.new_page(), guard)

            def route(r):
                q = r.request
                if guard.asks(q.method, q.url, q.headers.get("content-type", ""), q.resource_type, q.post_data_buffer or b""):
                    r.continue_()
                else:
                    r.abort()

            def dialog(d):
                tab.said.append(re.sub(r"\s+", " ", d.message)[:300])
                d.accept() if d.type in ("alert", "confirm", "beforeunload") else d.dismiss()

            def answered(a):
                if guard.sent and tab.answer is None and a.request.method not in READS:
                    tab.answer = a.status

            def newer(page):  # a link that opens a tab of its own
                page.on("dialog", dialog)
                page.on("response", answered)
                tab.page = page
            context.route("**/*", route)
            context.route_web_socket("**/*", lambda ws: ws.close())
            tab.page.on("dialog", dialog)
            tab.page.on("response", answered)
            context.on("page", newer)
            yield tab
        except Error as e:
            raise TransientError(f"the browser stopped: {str(e).splitlines()[0][:200]}", not_applied=not guard.sent) from None
        finally:
            browser.close()
