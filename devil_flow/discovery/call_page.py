"""The page behind an interview link: the person talks with the Interviewer here.

It works as a plain typed page. The booking setting ``voice`` makes it a spoken call:

  "sarvam"   the real one (sarvam.py). The browser records, this server has Sarvam turn it into text, the Interviewer
             answers, and Sarvam's voice reads the answer out. Needs SARVAM_API_KEY; without it the page stays typed.
  "browser"  for practice only: the browser's own voice. Chrome sends the sound to Google to turn it into text.

Opening the link does nothing by itself, because WhatsApp opens links to make previews. The interview starts when the
person presses Start.
"""
from __future__ import annotations

import base64
import html
import json
import os
import urllib.parse

from ..errors import StepError
from . import sarvam
from .booking import find_link
from .call_script import script
from .interviewer import InterviewClosed
from .service import Discovery

LANGUAGES = {"english": "en-IN", "hindi": "hi-IN", "telugu": "te-IN", "tamil": "ta-IN", "kannada": "kn-IN",
             "malayalam": "ml-IN", "marathi": "mr-IN", "bengali": "bn-IN", "gujarati": "gu-IN", "punjabi": "pa-IN"}

HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex",
           "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"}


def default_model():
    """Real Claude if this server has a key, else None: the page then says the interviewer isn't connected yet."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    from .llm import ClaudeModel
    return ClaudeModel()


def handle(engine, method: str, token: str, raw: bytes, wants_json: bool, model, speech=None, sent: str = "") -> tuple[int, str, str]:
    """``speech`` is the voice service, if there is one; ``sent`` is the content type of what came in.
    Returns (status, content type, body). 303 means: show this same address again."""
    found = find_link(engine, token)
    if not found:
        return _page(404, "This link is not valid", "Please open the newest link in your WhatsApp chat.")
    desk, booking_id = found
    b = desk.link_open(booking_id)
    if b is None:
        done = desk._by_id(booking_id)["status"] == "done"
        return _page(200 if done else 410, *(
            ("Your interview is finished", "Thank you for your time.") if done else
            ("This link has expired", "Send any message in your WhatsApp chat with us to get a new one.")))
    if model is None:
        return _page(503, "The interviewer isn't connected yet", "Please try again later. Your booking is safe.")
    d = Discovery(desk.store, desk.tenant, model, desk.clock)
    person = desk._person(b["person_id"])
    session = b["state"].get("session")
    lang = LANGUAGES.get(person.get("language", "English").lower(), "en-IN")
    voice = desk.settings.get("voice")
    if voice == "sarvam" and speech is None:
        voice = None  # no key: the page still works by typing
    if sent.startswith("audio/"):
        if method != "POST" or voice != "sarvam" or session is None or not d.is_open(session):
            return _json(409, problem="There is no call to listen to.")
        return _hear(desk, booking_id, speech, raw, lang)
    problem = ""
    if method == "POST":
        said = urllib.parse.parse_qs(raw.decode("utf-8", "replace")).get("said", [""])[0][:5000]
        try:
            if session is None:
                session = desk.session_started(booking_id, d.open_interview(person["id"], minutes=desk.minutes, spoken=bool(voice))[0])
            elif said.strip():
                d.answer(session, said)
        except InterviewClosed:
            pass
        except (StepError, RuntimeError) as e:
            print(f"interview {session}: {type(e).__name__}", flush=True)
            problem = "I didn't get that. Please send it once more."
        if session and not d.is_open(session):
            desk.finished(booking_id)
    message = d.last_message(session) if session else None
    is_open = session is None or d.is_open(session)
    if wants_json:
        audio = _speak(desk, booking_id, speech, message, lang) if voice == "sarvam" and message and not problem else None
        return _json(503 if problem else 200, text=message, open=is_open, problem=problem, audio=audio)
    if method == "POST" and not problem:
        return 303, "text/html", ""  # back to GET, so a refresh does not send the answer twice
    return _page(200, f"Hello {person['name'].split()[0]}", message, started=session is not None, problem=problem, voice=voice,
                 lang=lang, minutes=desk.minutes)


def _json(code: int, **what) -> tuple[int, str, str]:
    return code, "application/json", json.dumps(what)


# Every clip and every sentence costs money, and whoever holds a link can send them. An honest call stays far below this.
def _limits(desk) -> dict:
    return {"heard": desk.minutes * 60 * 2, "spoken": desk.minutes * 1500}  # seconds, characters


def _hear(desk, booking_id: str, speech, clip: bytes, lang: str) -> tuple[int, str, str]:
    try:
        seconds = sarvam.clip_seconds(clip)
    except ValueError as e:
        return _json(400, problem=str(e))
    if not desk.use_voice(booking_id, "heard", seconds, _limits(desk)["heard"]):
        return _json(429, problem="This call has run out of listening time, so please type.")
    try:
        return _json(200, heard=speech.hear(clip, lang))
    except sarvam.VoiceError as e:
        print(f"interview call: {e}", flush=True)
        return _json(503, problem="I could not hear that.")


def _speak(desk, booking_id: str, speech, text: str, lang: str) -> str | None:
    """The text as sound, in base64. None when that fails: the page shows the text anyway."""
    if not desk.use_voice(booking_id, "spoken", len(text), _limits(desk)["spoken"]):
        return None
    try:
        return base64.b64encode(speech.speak(text, lang)).decode()
    except sarvam.VoiceError as e:
        print(f"interview call: {e}", flush=True)
        return None


def _page(code: int, title: str, text: str | None, started: bool = False, problem: str = "", voice: str | None = None,
          lang: str = "en-IN", minutes: int = 0) -> tuple[int, str, str]:
    e = html.escape
    talk = ""
    if minutes:
        intro = f"This is a talk of about {minutes} minutes with an AI interviewer about how your work gets done. You can stop at any time."
        if voice == "sarvam":
            intro += (" It is a voice call, so allow the microphone when asked. Your voice is turned into text by Sarvam AI, "
                      "a speech service in India. We keep the text, not the recording. You can type instead at any time.")
        elif voice:
            intro += (" It speaks and listens through your browser, so allow the microphone when asked. Your browser may send the "
                      "sound to its maker (Google, for Chrome) to turn it into text.")
        label = "Or type your answer" if voice else "Your answer"
        answer = f"""<p{'' if started else ' hidden'}><label for=box>{label}</label>
<textarea id=box name=said rows=4{'' if voice else ' required'}></textarea></p>""" if started or voice else ""
        talk = f"""
<div id=said role=log aria-live=polite>{e(text or intro)}</div>
<p id=note role=status>{e(problem)}</p>
<form method=post id=f>{answer}
<button id=go>{'Send' if started else 'Start'}</button></form>"""
        if voice:
            talk += script(voice, lang, started)
    elif text:
        talk = f"<div id=said>{e(text)}</div>"
    return code, "text/html", f"""<!doctype html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>Devil.ai interview</title>
<style>:root{{color-scheme:light dark;--bg:#fff;--ink:#000;--gold:#d9a520}}
@media(prefers-color-scheme:dark){{:root{{--bg:#000;--ink:#fff}}}}
body{{background:var(--bg);color:var(--ink);font:18px/1.55 system-ui,sans-serif;max-width:36rem;margin:0 auto;padding:2rem 1.25rem}}
h1{{font-size:1.5rem;border-bottom:3px solid var(--gold);padding-bottom:.5rem}}
#said{{white-space:pre-wrap;margin:1.5rem 0}}#note{{min-height:1.6em}}
label{{display:block;margin-bottom:.4rem}}textarea{{width:100%;box-sizing:border-box;font:inherit;padding:.6rem;border:1px solid;
border-radius:.5rem;background:transparent;color:inherit}}
button{{font:inherit;font-weight:600;margin-top:.8rem;min-height:3rem;padding:.6rem 1.6rem;border:0;border-radius:.5rem;
background:var(--gold);color:#000}}button:disabled{{opacity:.6}}:focus-visible{{outline:3px solid var(--gold);outline-offset:3px}}</style>
<h1>{e(title)}</h1>{talk}</html>"""

