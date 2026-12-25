"""The start page of the social app: one thing to do next, and a way to ask for something.

  GET /home                 the page. It holds no data, so it needs no login
  GET /home/{name}.woff2    its typeface

It shows what `/app/data` gives (screen.py) and answers through the ordinary routes: /app/submit for a form,
/approvals/{id}/decide for a yes or no, /cases/{id}/steps/{step}/finish for a finished task. So it has no power of its
own, and a person sees nothing here that `/app` would not show them. `/app` stays as the full list.

Coming in works on this page too: with a code for this phone, or with the code on the wall and a number (signin.py).

The top of the page is a live network: this person, their servers and rooms, and what waits for them (web/network.js works
it out, web/look.js draws it). The phone draws it from what the page already holds, so there are no picture files.

The style and the scripts are files in devil_flow/web, put into the page as it is sent. The page's policy allows exactly
those, so nothing a client typed can run here.
"""
from __future__ import annotations

from pathlib import Path

from .screen import page_headers, send

WEB = Path(__file__).parent / "web"
STYLE = (WEB / "home.css").read_text(encoding="utf-8")
SCRIPT = "\n".join((WEB / f"{name}.js").read_text(encoding="utf-8") for name in ("template", "network", "home", "look", "lock", "door", "people", "day", "talk", "days", "rooms", "find", "lessons", "designs", "stories", "personal", "custom", "jobs", "proof", "morning", "counter", "start"))

PAGE = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Your work</title><style>{STYLE}</style></head><body><div id="next" class="other-side" hidden></div><canvas id="air" aria-hidden="true"></canvas><main>
<header><img id="logo" alt="" hidden><div class="where"><small id="company" hidden></small><h1 id="title">Your work</h1></div><button id="cross" class="link" hidden>Personal</button><button id="leave" class="link" hidden>Sign out</button></header>
<div id="door" hidden></div><form id="login" hidden><label>Your code<input id="key" autocomplete="off" autocapitalize="none" spellcheck="false" required></label>
<p class="mute">Scan the code you were shown, or type it here. An access key works too.</p><button class="btn main">Open</button></form>
<div id="view" hidden></div><noscript>This page needs JavaScript.</noscript></main>
<div id="say" role="status"></div><dialog id="sheet"></dialog>
<nav id="nav" aria-label="Main" hidden><div id="tabs"></div></nav><script>{SCRIPT}</script></body></html>"""

HEADERS = page_headers(STYLE, SCRIPT, fonts=True, files=True, frames=True)
FONTS = {f"/home/{f.name}": f.read_bytes() for f in WEB.glob("*.woff2")}


def send_page(handler) -> None:
    send(handler, PAGE.encode(), HEADERS)


def send_font(handler, path: str) -> None:
    send(handler, FONTS[path], {"Content-Type": "font/woff2", "X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=2592000"})
