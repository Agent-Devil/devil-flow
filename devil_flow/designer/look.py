"""Opens a design in a real browser and takes pictures of it, for the critic and for a person.

Optional: needs ``pip install playwright`` and a Chromium. Without them ``available()`` is False and the Designer says that
nobody has looked at the result.

A design is code that a model wrote, so it is opened with nothing to reach: every address outside the design is refused,
and the browser itself can find no other computer.
"""
from __future__ import annotations

import base64
import mimetypes
import posixpath
from importlib.util import find_spec
from urllib.parse import unquote, urlsplit

SIZES = {"page": [(1280, 800), (390, 844)], "screen": [(1440, 860), (390, 844)]}
# buttons and links smaller than WCAG 2.2 allows. A link inside a sentence, and a field drawn by the browser, may be smaller
_SMALL = """() => [...document.querySelectorAll('a[href], button, [role=button], summary')].filter(e => {
  const r = e.getBoundingClientRect(), inText = getComputedStyle(e).display === 'inline' && e.closest('p, li, td, label, dd');
  return r.width > 1 && r.height > 1 && !inText && (r.width < 24 || r.height < 24)
}).slice(0, 5).map(e => { const r = e.getBoundingClientRect();
  return [(e.getAttribute('aria-label') || e.textContent).trim().slice(0, 40), Math.round(r.width), Math.round(r.height)] })"""
_HOME = "http://design.invalid/"  # .invalid never leads anywhere
# how far down the page each picture is taken
_STOPS = {"page": (0, 0.34, 0.67, 1), "screen": (0,)}


def available() -> bool:
    return find_spec("playwright") is not None


def look(files: dict[str, str | bytes], kind: str = "page", start: str | None = None) -> dict:
    """{"pictures": [{"name", "media_type", "data"}], "problems": [plain sentences]}. ``data`` is base64."""
    from playwright.sync_api import sync_playwright

    start = start or next(n for n in files if n.endswith((".html", ".htm")))
    pictures: list[dict] = []
    problems: list[str] = []

    def note(text: str) -> None:
        if text not in problems and len(problems) < 12:
            problems.append(text)

    def answer(route):
        url = route.request.url
        if not url.startswith(_HOME):
            note(f"the design asks for something outside itself: {url[:100]}")
            return route.abort()
        name = posixpath.normpath(unquote(urlsplit(url).path).lstrip("/"))
        if name not in files:
            if name != "favicon.ico":
                note(f"the design asks for a file that is not there: {name}")
            return route.fulfill(status=404, body="")
        body = files[name]
        return route.fulfill(body=body.encode() if isinstance(body, str) else body,
                             content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND"])
        try:
            for width, height in SIZES[kind]:
                size = f"{width}x{height}"
                context = browser.new_context(viewport={"width": width, "height": height}, service_workers="block")
                context.route("**/*", answer)
                page = context.new_page()
                page.on("pageerror", lambda e, size=size: note(f"the code stops with an error at {size}: {str(e)[:200]}"))
                page.goto(_HOME + start, wait_until="load", timeout=20_000)
                page.wait_for_timeout(700)
                wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                if wide > 1:
                    note(f"at {size} the page is {wide} px too wide and scrolls sideways")
                if width < 500:
                    for name, w, h in page.evaluate(_SMALL):
                        note(f"at {size} {name!r} is {w} x {h} px, too small for a finger (24 at least, 44 is better)")
                for part in _STOPS[kind]:
                    page.evaluate("f => scrollTo({top: f * (document.documentElement.scrollHeight - innerHeight), "
                                  "behavior: 'instant'})", part)
                    page.wait_for_timeout(300)
                    shot = page.screenshot(type="jpeg", quality=80)
                    pictures.append({"name": f"{size} at {part:.0%}", "media_type": "image/jpeg",
                                     "data": base64.b64encode(shot).decode()})
                context.close()
        finally:
            browser.close()
    return {"pictures": pictures, "problems": problems}
