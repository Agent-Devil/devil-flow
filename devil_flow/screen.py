"""The screen a client's people open on a phone or laptop: what waits for them, what is stuck, what is finished.

  GET /app         the page. It holds no data, so it needs no login
  GET /app/data    what the page shows, for the logged-in person's own client (access.py)

Decisions go through the ordinary route, POST /approvals/{id}/decide, so the screen has no power of its own.
The page shows any flow, not just bills: the words come from the approval request.

There is no password or one-time code yet. A person pastes the access key made by `python -m devil_flow user add`;
the browser keeps it until the tab is closed.
"""
from __future__ import annotations

import base64
import hashlib

from .store import loads

RECENT = 20      # finished cases shown
MAX_CASES = 100  # cases looked at for each status


def _approval_card(r: dict) -> dict:
    return {"message": r["request"].get("message") or "Approval", "facts": r["request"].get("facts") or {}}


def _stuck(session, case: dict) -> list[dict]:
    """Steps of one case that wait for a person other than through an approval."""
    eng = session.engine_for("look")
    out = []
    events = None
    for t in eng.tasks(case["case_id"]):
        if t["status"] not in ("waiting", "needs_human", "blocked"):
            continue
        events = events if events is not None else eng.journal(case["case_id"])
        last = next((e["data"] for e in reversed(events) if e["step_id"] == t["step_id"]
                     and e["kind"] in ("step_waiting", "step_failed", "approval_requested")), {})
        if t["status"] == "waiting" and "assignee" not in last:
            continue  # an approval (shown in its own list) or an outside system
        out.append({"case_id": case["case_id"], "step": t["step_id"], "since": case["updated_at"],
                    "title": last.get("title") or f"{case['flow_id'].replace('_', ' ')}: {t['step_id'].replace('_', ' ')}",
                    "with": last.get("assignee"), "why": last.get("error") or _instructions(eng, case["case_id"], t["step_id"])})
    return out


def _instructions(eng, case_id: str, step_id: str) -> str:
    """The words the person was sent with their task."""
    for r in eng.store.all("SELECT body FROM outbox WHERE case_id = ? AND tenant = ? ORDER BY created_at DESC", (case_id, eng.tenant)):
        body = loads(r["body"])
        if body.get("kind") == "human_task" and body.get("step") == step_id:
            return body.get("text") or ""
    return ""


def data(session) -> dict:
    """Everything the page shows. The session keeps it inside the person's own client."""
    rows = session.approvals()
    by_case: dict[str, list[dict]] = {}
    for r in rows:
        by_case.setdefault(r["case_id"], []).append(r)

    mine, others = [], []
    for case_id, rs in by_case.items():
        pending = [r for r in rs if r["status"] == "pending"]
        if not pending:
            continue
        own = next((r for r in pending if r["mine"]), None)
        card = {**_approval_card(own or pending[0]), "case_id": case_id, "deadline": (own or pending[0])["deadline"],
                "needed": pending[0]["request"].get("quorum", 1),
                "approved_by": [r["approver"] for r in rs if r["status"] == "approved" and r["step_id"] == pending[0]["step_id"]],
                "waiting_for": [r["approver"] for r in pending if r is not own]}
        if own:
            mine.append({**card, "approval_id": own["approval_id"]})
        else:
            others.append(card)

    stuck = []
    for status in ("blocked", "needs_human", "waiting"):
        for c in session.engine_for("look").cases(status, limit=MAX_CASES):
            stuck += _stuck(session, c)

    done = []
    for c in session.engine_for("look").cases("completed", limit=RECENT):
        rs = [r for r in by_case.get(c["case_id"], []) if r["status"] in ("approved", "rejected")]
        no = next((r for r in rs if r["status"] == "rejected"), None)
        card = _approval_card(rs[-1]) if rs else {"message": c["flow_id"].replace("_", " "), "facts": {}}
        done.append({**card, "case_id": c["case_id"], "at": c["updated_at"], "note": no["note"] if no else None,
                     "result": "rejected" if no else "approved" if rs else "finished",
                     "by": [no["approver"]] if no else [r["approver"] for r in rs]})
    working = len(session.engine_for("look").cases("running", limit=MAX_CASES))
    return {"me": {"tenant": session.user.tenant, "user_id": session.user.user_id, "can_approve": session.can("approve")},
            "mine": mine, "others": others, "stuck": stuck, "done": done, "working": working}


STYLE = """
:root{color-scheme:light dark;--bg:#fff;--card:#fffdf7;--ink:#1d1a12;--soft:#685f4a;--line:#e6dcc0;--go:#80600a;--go-ink:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#0b0a08;--card:#16140f;--ink:#f4eedd;--soft:#b3a98f;--line:#3a3322;--go:#e0b84f;--go-ink:#1a1405}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:44rem;margin:0 auto;padding:1rem 1rem 4rem}
header{display:flex;justify-content:space-between;align-items:center;gap:1rem;padding:.5rem 0 1rem}
h1{font-size:1.35rem;margin:0}h2{font-size:1.05rem;margin:2rem 0 .6rem}h3{font-size:1.05rem;margin:0;overflow-wrap:anywhere}
p{margin:.35rem 0}.soft{color:var(--soft);font-size:.9rem;overflow-wrap:anywhere}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:1rem;margin:0 0 .75rem}
dl{display:grid;grid-template-columns:minmax(6rem,auto) 1fr;gap:.2rem 1rem;margin:.75rem 0;font-size:.95rem}
dt{color:var(--soft)}dd{margin:0;overflow-wrap:anywhere}
.row{display:flex;flex-wrap:wrap;gap:.6rem;margin-top:.8rem}
button{font:inherit;font-weight:600;min-height:44px;padding:.5rem 1.1rem;border-radius:8px;border:1px solid var(--line);background:transparent;color:var(--ink);cursor:pointer}
button.go{background:var(--go);border-color:var(--go);color:var(--go-ink)}button.no{border-color:currentColor}a{color:var(--go)}
button:disabled{opacity:.55;cursor:default}
:focus-visible{outline:3px solid var(--go);outline-offset:2px}
label{display:block;margin:.8rem 0 .3rem}
input,textarea{font:inherit;width:100%;padding:.6rem;border:1px solid var(--soft);border-radius:8px;background:var(--bg);color:var(--ink)}
.bad{font-weight:600}
summary{cursor:pointer;min-height:32px}
[hidden]{display:none!important}
"""

SCRIPT = """
'use strict';
const $ = id => document.getElementById(id);
let key = sessionStorage.getItem('key') || '', busy = false, last = '';
function el(tag, text, cls) { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; }
const names = a => a.map(x => x.replace(/_/g, ' ')).join(' and ');
const words = k => { const t = k.replace(/_/g, ' ').replace(/\\b(gstin|gst|tds|id)\\b/g, x => x.toUpperCase()).replace('tally', 'Tally'); return t[0].toUpperCase() + t.slice(1); };
const dates = t => String(t).replace(/\\b\\d{4}-\\d\\d-\\d\\d\\b/g, d => { const x = new Date(d + 'T00:00:00'); return isNaN(x) ? d : x.toLocaleDateString('en-IN', {day: 'numeric', month: 'short', year: 'numeric'}); });
const when = s => new Date(s * 1000).toLocaleString('en-IN', {day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'});

async function call(method, path, body) {
  const r = await fetch(path, {method, headers: {Authorization: 'Bearer ' + key, 'Content-Type': 'application/json'}, body: body && JSON.stringify(body)});
  const out = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(out.error || 'Something went wrong.'); e.status = r.status; throw e; }
  return out;
}
function say(text, bad) { $('status').textContent = text; $('status').className = bad ? 'bad' : ''; }
function show(v) {
  const dd = el('dd');
  if (typeof v === 'string' && /^https:\\/\\/\\S+$/.test(v)) {
    const a = el('a', v); a.href = v; a.target = '_blank'; a.rel = 'noopener noreferrer'; dd.append(a);
  } else dd.textContent = plain(v);
  return dd;
}
function plain(v) {
  if (typeof v === 'number') return v.toLocaleString('en-IN');
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (typeof v === 'object') return JSON.stringify(v);
  const id = /^[0-9a-f]{24,}$/.test(v);  // a machine's own reference: the start is enough to recognise it
  return id ? v.slice(0, 10) + '…' : dates(v);
}
function facts(f) {
  const dl = el('dl');
  for (const [k, v] of Object.entries(f)) if (v !== null && v !== '' && !(k === 'amount' && v === 0)) dl.append(el('dt', words(k)), show(v));
  return dl;
}
function card(item) { const c = el('article', null, 'card'); c.append(el('h3', dates(item.message || item.title))); return c; }

function mineCard(a) {
  const c = card(a);
  c.append(facts(a.facts));
  if (a.approved_by.length) c.append(el('p', 'Already approved by ' + names(a.approved_by) + '.', 'soft'));
  if (a.needed > 1) c.append(el('p', a.needed + ' approvals needed.' + (a.waiting_for.length ? ' Also asked: ' + names(a.waiting_for) + '.' : ''), 'soft'));
  c.append(el('p', 'Answer by ' + when(a.deadline), 'soft'));
  const row = el('div', null, 'row'), yes = el('button', 'Approve', 'go'), no = el('button', 'Reject', 'no');
  row.append(yes, no); c.append(row);
  const ask = decision => {
    busy = true; row.hidden = true;
    const form = el('form'), id = 'note-' + a.approval_id, label = el('label', decision === 'reject' ? 'Why are you rejecting it?' : 'Note (optional)');
    const note = el('textarea'); note.id = id; note.rows = 2; note.required = decision === 'reject'; label.htmlFor = id;
    const send = el('button', decision === 'reject' ? 'Confirm reject' : 'Confirm approve', decision === 'reject' ? 'no' : 'go');
    const back = el('button', 'Go back'); back.type = 'button';
    const buttons = el('div', null, 'row'); buttons.append(send, back);
    form.append(label, note, buttons); c.append(form); note.focus();
    const close = () => { form.remove(); row.hidden = false; busy = false; };
    back.onclick = () => { close(); (decision === 'reject' ? no : yes).focus(); };
    form.onsubmit = async e => {
      e.preventDefault();
      if (decision === 'reject' && !note.value.trim()) { say('Write a reason first.', true); return; }
      send.disabled = back.disabled = true;
      try {
        const r = await call('POST', '/approvals/' + a.approval_id + '/decide', {decision, note: note.value.trim() || null});
        busy = false; await load(true);
        say(decision === 'reject' ? 'Rejected.' : r.pending ? 'Your approval is saved. One more person still has to approve.' : 'Approved.');
        $('status').focus();
      } catch (err) {
        busy = false;
        if (err.status) await load(true); else { send.disabled = back.disabled = false; busy = true; }
        say(err.status ? err.message : 'No connection. Your answer may not be saved. Check before trying again.', true);
      }
    };
  };
  yes.onclick = () => ask('approve'); no.onclick = () => ask('reject');
  return c;
}
function othersCard(a) { const c = card(a); c.append(el('p', 'Waiting for ' + names(a.waiting_for) + '.', 'soft'), more(a)); return c; }
function more(a) { const d = el('details'); d.append(el('summary', 'Details', 'soft'), facts(a.facts)); return d; }
function stuckCard(s) {
  const c = card(s);
  if (s.why) c.append(el('p', s.why));
  c.append(el('p', (s.with ? 'With ' + s.with.replace(/_/g, ' ') : 'Needs a person to fix it') + ' since ' + when(s.since), 'soft'));
  return c;
}
function doneCard(d) {
  const c = card(d), by = d.by.length ? ' by ' + names(d.by) : '';
  c.append(el('p', words(d.result) + by + ', ' + when(d.at), d.result === 'rejected' ? 'bad' : 'soft'));
  if (d.note) c.append(el('p', 'Reason: ' + d.note));
  if (Object.keys(d.facts).length) c.append(more(d));
  return c;
}
function fill(id, items, make, empty) {
  const box = $(id); box.replaceChildren(...(items.length ? items.map(make) : [el('p', empty, 'soft')]));
  $(id + '-n').textContent = items.length;
}
async function load(force) {
  if (busy && !force) return;
  let d;
  try { d = await call('GET', '/app/data'); }
  catch (e) {
    if (e.status === 401) { out(); say('That access key is wrong or has expired.', true); }
    else say(e.status ? e.message : 'No connection. This page may be out of date.', true);
    return;
  }
  if (busy && !force) return;
  $('login').hidden = true; $('app').hidden = false; $('leave').hidden = false;
  if ($('status').className === 'bad' && !force) say('');
  const text = JSON.stringify(d);
  if (text === last && !force) return;
  last = text;
  $('who').textContent = names([d.me.user_id]) + ' at ' + d.me.tenant;
  fill('mine', d.mine, mineCard, d.me.can_approve ? 'Nothing is waiting for you.' : 'Your role can look but not approve.');
  fill('others', d.others, othersCard, 'Nothing is waiting for anyone else.');
  fill('stuck', d.stuck, stuckCard, 'Nothing is stuck.');
  fill('done', d.done, doneCard, 'Nothing has finished yet.');
  $('working').textContent = d.working ? d.working + ' in progress now.' : '';
}
function out() { key = ''; last = ''; busy = false; sessionStorage.removeItem('key'); $('login').hidden = false; $('app').hidden = true; $('leave').hidden = true; $('who').textContent = ''; for (const i of ['mine', 'others', 'stuck', 'done']) $(i).replaceChildren(); }
$('login').onsubmit = e => { e.preventDefault(); key = $('key').value.trim(); $('key').value = ''; sessionStorage.setItem('key', key); say(''); load(true); };
$('leave').onclick = () => { out(); say('You are signed out.'); };
if (key) load(true); else $('login').hidden = false;
setInterval(() => { if (key && !document.hidden) load(); }, 15000);
"""


def _section(id_: str, title: str) -> str:
    return f'<section aria-labelledby="{id_}-h"><h2 id="{id_}-h">{title} (<span id="{id_}-n">0</span>)</h2><div id="{id_}"></div></section>'


PAGE = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Approvals</title><style>{STYLE}</style></head><body><main>
<header><div><h1>Approvals</h1><div id="who" class="soft"></div></div><button id="leave" hidden>Sign out</button></header>
<p id="status" role="status" tabindex="-1"></p>
<form id="login" class="card" hidden><label for="key">Your access key</label>
<input id="key" type="password" autocomplete="off" required><p class="soft">You get this key from the person who set up your account.</p>
<div class="row"><button class="go">Open</button></div></form>
<div id="app" hidden>{_section("mine", "Waiting for you")}{_section("stuck", "Needs checking")}{_section("others", "Waiting for others")}{_section("done", "Recently finished")}
<p id="working" class="soft"></p></div>
<noscript>This page needs JavaScript.</noscript></main><script>{SCRIPT}</script></body></html>"""


def _sha(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Content-Security-Policy": f"default-src 'none'; style-src {_sha(STYLE)}; script-src {_sha(SCRIPT)}; connect-src 'self'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def send_page(handler) -> None:
    body = PAGE.encode()
    handler.send_response(200)
    for k, v in {**HEADERS, "Content-Length": str(len(body))}.items():
        handler.send_header(k, v)
    handler.end_headers()
    handler.wfile.write(body)
