"""The page behind an interview link: the person talks with the Interviewer here.

It works as a plain typed page. When the booking settings say ``"voice": "browser"``, it becomes a spoken call that
uses the browser's own voice: it reads each question aloud, listens, and sends what it heard as text.

That voice is for practice only. In Chrome the browser sends the sound to Google to turn it into text, and its Indian
languages are uneven. The real voice service replaces the two functions marked VOICE below; nothing else changes.

Opening the link does nothing by itself, because WhatsApp opens links to make previews. The interview starts when the
person presses Start.
"""
from __future__ import annotations

import html
import json
import os
import urllib.parse

from ..errors import StepError
from .booking import find_link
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


def handle(engine, method: str, token: str, raw: bytes, wants_json: bool, model) -> tuple[int, str, str]:
    """Returns (status, content type, body). 303 means: show this same address again."""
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
    problem = ""
    if method == "POST":
        said = urllib.parse.parse_qs(raw.decode("utf-8", "replace")).get("said", [""])[0][:5000]
        try:
            if session is None:
                session = desk.session_started(booking_id, d.open_interview(person["id"], minutes=desk.minutes)[0])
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
        return (503 if problem else 200), "application/json", json.dumps({"text": message, "open": is_open, "problem": problem})
    if method == "POST" and not problem:
        return 303, "text/html", ""  # back to GET, so a refresh does not send the answer twice
    voice = desk.settings.get("voice") == "browser"
    return _page(200, f"Hello {person['name'].split()[0]}", message, started=session is not None, problem=problem, voice=voice,
                 lang=LANGUAGES.get(person.get("language", "English").lower(), "en-IN"), minutes=desk.minutes)


def _page(code: int, title: str, text: str | None, started: bool = False, problem: str = "", voice: bool = False,
          lang: str = "en-IN", minutes: int = 0) -> tuple[int, str, str]:
    e = html.escape
    talk = ""
    if minutes:
        intro = f"This is a talk of about {minutes} minutes with an AI interviewer about how your work gets done. You can stop at any time."
        if voice:
            intro += (" It speaks and listens through your browser, so allow the microphone when asked. Your browser may send the "
                      "sound to its maker (Google, for Chrome) to turn it into text.")
        talk = f"""
<div id=said role=log aria-live=polite>{e(text or intro)}</div>
<p id=note role=status>{e(problem)}</p>
<form method=post id=f>{'<label for=box>Your answer</label><textarea id=box name=said rows=4 required></textarea>' if started else ''}
<button id=go>{'Send' if started else 'Start'}</button></form>"""
        if voice:
            talk += _VOICE.replace("LANG", lang).replace("STARTED", "true" if started else "false")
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


# Without a microphone or speech support the typed form stays, so nobody is locked out.
_VOICE = """
<script>
(() => {
  const Ear = window.SpeechRecognition || window.webkitSpeechRecognition;
  const form = document.getElementById('f'), go = document.getElementById('go');
  const said = document.getElementById('said'), note = document.getElementById('note');
  let last = STARTED ? said.textContent : '', begun = STARTED, stopped = false, busy = false;
  if (!Ear || !window.speechSynthesis) { note.textContent = 'Voice does not work in this browser, so please type.'; return; }

  // VOICE: say the text, then call next
  function speak(text, next) {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'LANG'; u.onend = next; u.onerror = next;
    speechSynthesis.cancel(); speechSynthesis.speak(u);
  }
  // VOICE: listen until the person has been quiet for 2 seconds, then call heard(text)
  function listen(heard) {
    const ear = new Ear(); let words = '', quiet;
    ear.lang = 'LANG'; ear.continuous = true; ear.interimResults = true;
    ear.onresult = ev => {
      words = Array.from(ev.results, r => r[0].transcript).join(' ');
      note.textContent = words; clearTimeout(quiet); quiet = setTimeout(() => ear.stop(), 2000);
    };
    ear.onerror = ev => { if (ev.error === 'not-allowed') { stopped = true; note.textContent = 'The microphone is off, so please type.'; } };
    ear.onend = () => { clearTimeout(quiet); if (!stopped) heard(words.trim()); };
    ear.start();
  }

  function turn() {
    note.textContent = 'Speaking'; go.disabled = true;
    speak(last, () => hear(0));
  }
  function hear(silent) {
    note.textContent = 'Listening';
    listen(words => words ? send(words) : silent < 2 ? hear(silent + 1) : pause());
  }
  function pause() { go.disabled = false; go.textContent = 'Continue'; note.textContent = 'Paused. Press Continue when you are ready.'; }
  async function send(words) {
    if (busy) return; busy = true; note.textContent = 'Thinking';
    try {
      const r = await fetch(location.href, {method: 'POST', headers: {Accept: 'application/json'}, body: new URLSearchParams({said: words})});
      const a = await r.json(); busy = false;
      if (a.problem || !a.text) { last = a.problem || 'Something went wrong. Please try again.'; }
      else { last = a.text; said.textContent = a.text; begun = true; }
      if (a.open) turn(); else { form.remove(); note.textContent = ''; speak(last, () => {}); }
    } catch (e) { busy = false; pause(); note.textContent = 'The connection dropped. Press Continue to try again.'; }
  }
  if (begun) { document.getElementById('box').required = false; go.textContent = 'Continue'; }
  form.addEventListener('submit', ev => {
    const box = document.getElementById('box');
    ev.preventDefault(); stopped = false;
    if (box && box.value.trim()) { const t = box.value; box.value = ''; return send(t); }
    begun ? turn() : send('');
  });
})();
</script>"""
