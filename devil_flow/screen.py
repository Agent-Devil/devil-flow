"""The screen a client's people open on a phone or laptop: what waits for them, what is stuck, what is finished.

  GET /app         the page. It holds no data, so it needs no login
  GET /app/data    what the page shows, for the logged-in person's own client (access.py)
  POST /app/submit a form the client's people can fill in to start work (intake.py)
  POST /app/design/...  read a finished design and approve or decline it (design_screen.py)
  POST /app/connect/... our engineer connects a live flow to what starts it (connect_screen.py)
  POST /app/company/... the owner's pick and our team's steps while a client is being set up (company_screen.py)

Answers go through the ordinary routes (/approvals/{id}/decide, /cases/{id}/steps/{step}/finish and /resolve), so
the screen has no power of its own.
The page shows any flow, not just bills: the words come from the approval request.

There is no password or one-time code yet. A person pastes the access key made by `python -m devil_flow user add`;
the browser keeps it until the tab is closed.
"""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

from . import asks, company_screen, design_screen, intake, points
from .duties import Duties
from .sight import ASKER, OPEN, plain
from .store import loads

RECENT = 20      # finished cases shown
MAX_CASES = 100  # cases looked at for each list, oldest first; `more` says how many were left out


def _approval_card(r: dict) -> dict:
    return {"message": r["request"].get("message") or "Approval", "facts": r["request"].get("facts") or {},
            "line": r["request"].get("line"), "failed": r["request"].get("failed") or [], "lock": r["request"].get("lock") is True}


def _stuck(session, case: dict, level: str) -> list[dict]:
    """Steps of one case that wait for a person other than through an approval, and what this person can do about it.
    Someone who does not see the whole case gets only the steps given to them."""
    eng = session.engine_for("look")
    reads = session.sight.may_read_request(case["case_id"], level)
    out = []
    events = None
    duties = Duties(eng).of(case["case_id"])
    for t in eng.tasks(case["case_id"]):
        if t["status"] not in ("waiting", "needs_human", "blocked"):
            continue
        events = events if events is not None else eng.journal(case["case_id"])
        last = next((e["data"] for e in reversed(events) if e["step_id"] == t["step_id"]
                     and e["kind"] in ("step_waiting", "step_failed", "approval_requested")), {})
        if t["status"] == "waiting" and "assignee" not in last:
            continue  # an approval (shown in its own list) or an outside system
        if level != "full" and (t["status"] != "waiting" or last["assignee"] != session.user.user_id):
            continue
        sent = task_message(eng, case["case_id"], t["step_id"])
        item = {"case_id": case["case_id"], "step": t["step_id"], "since": case["updated_at"],
                "title": last.get("title") or f"{case['flow_id'].replace('_', ' ')}: {t['step_id'].replace('_', ' ')}",
                "with": last.get("assignee"), "mine": last.get("assignee") == session.user.user_id,
                "why": last.get("error") or sent.get("text") or "", "facts": plain(eng.case(case["case_id"])["trigger"]) if reads else {}}
        flow = eng._case_flow(case["case_id"])
        shown = points.proof(eng, case["case_id"], t["step_id"], events)
        if shown:
            item["proof"] = shown
        if reads:  # for whoever has the last look: what was ticked and shown in the steps before
            earlier = [points.proof(eng, case["case_id"], s, events) for s in dict.fromkeys(e["step_id"] for e in events if e["kind"] == "step_succeeded")]
            item["proofs"] = [p for p in earlier if p]
        duty = duties.get((t["step_id"], last.get("assignee"))) or {}
        item.update(due=duty.get("due_at"), cannot=bool(duty.get("cannot")))
        if t["status"] == "waiting" and (item["mine"] or (session.can("fix") and level == "full")) and session.can("finish_task"):
            asked = asks.fields(flow, t["step_id"], sent.get("data"))
            item["finish"] = {"fields": asked, "simple": asked is not asks.TOO_COMPLEX}
        elif t["status"] != "waiting" and session.can("fix"):
            item["fix"] = _fix(eng, flow, case["case_id"], t["step_id"])
        out.append(item)
    return out


def _fix(eng, flow, case_id: str, step_id: str) -> dict:
    """The safe ways out of a stuck step. `unsure`: it may already have changed something outside, so a person must
    look there first. `can_confirm`: nothing later needs the outside system's own answer, so "it worked" is enough."""
    unsure = eng.store.one("SELECT COUNT(*) AS n FROM effects WHERE case_id = ? AND step_id = ? AND status = 'intent'",
                           (case_id, step_id))["n"] > 0
    return {"unsure": unsure, "can_confirm": asks.fields(flow, step_id) == [],
            "approval": flow.steps[step_id].type == "approval.gate"}


def _together(session, stuck: list[dict]) -> list[dict]:
    """Two or more steps that stopped for the same reason: one card, and one "try again" for all (together.py). Each of
    their own cards is marked with the group, so that the page can keep it inside that one."""
    if not session.can("fix"):
        return []
    found = [g for g in session.stopped_steps() if g["count"] > 1]
    group_of = {step: g["group"] for g in found for step in g["steps"]}
    for s in stuck:
        s["group"] = group_of.get((s["case_id"], s["step"]))
    return [{k: g[k] for k in ("group", "flow", "step", "error", "count", "since")} for g in found]


def task_message(eng, case_id: str, step_id: str) -> dict:
    """What the person was sent with their task."""
    for r in eng.store.all("SELECT body FROM outbox WHERE case_id = ? AND tenant = ? ORDER BY created_at DESC", (case_id, eng.tenant)):
        body = loads(r["body"])
        if body.get("kind") == "human_task" and body.get("step") == step_id and not body.get("reminder"):
            return body
    return {}


def data(session) -> dict:
    """Everything the page shows. The session keeps it inside the person's own client and to what they may see."""
    sight = session.sight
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
                "for": (own or pending[0])["request"].get("for"), "needed": pending[0]["request"].get("quorum", 1),
                "approved_by": [r["approver"] for r in rs if r["status"] == "approved" and r["step_id"] == pending[0]["step_id"]],
                "waiting_for": [r["approver"] for r in pending if r is not own]}
        if own:
            mine.append({**card, "approval_id": own["approval_id"]})
        else:
            others.append(card)

    # this person's own tasks are looked up by name, so a long queue of other work cannot push them out
    held = {c["case_id"]: c for c in sight.cases("waiting", limit=MAX_CASES, parts=("does",), oldest_first=True)}
    for status in ("blocked", "needs_human", "waiting"):
        held.update((c["case_id"], c) for c in sight.cases(status, limit=MAX_CASES, oldest_first=True))
    levels = sight.levels(held)
    stuck = [s for cid, c in held.items() if cid in levels for s in _stuck(session, c, levels[cid])]

    stuck.sort(key=lambda s: not s["mine"])  # this person's own first; the rest keep their order
    together = _together(session, stuck)

    done = []
    for c in sight.cases("completed", limit=RECENT):
        rs = [r for r in by_case.get(c["case_id"], []) if r["status"] in ("approved", "rejected")]
        no = next((r for r in rs if r["status"] == "rejected"), None)
        card = _approval_card(rs[-1]) if rs else {"message": sight.title(c["case_id"]), "facts": {}}
        done.append({**card, "case_id": c["case_id"], "at": c["updated_at"], "note": no["note"] if no else None,
                     "result": "rejected" if no else "approved" if rs else "finished",
                     "by": [no["approver"]] if no else [r["approver"] for r in rs]})
    asked = [sight.card(c["case_id"]) for c in sight.cases(OPEN, limit=RECENT, parts=ASKER, oldest_first=True)]
    more = {"stuck": sight.count(("blocked", "needs_human", "waiting")) - len(held), "asked": sight.count(OPEN, parts=ASKER) - len(asked)}
    asked += [sight.card(c["case_id"]) for c in sight.cases(("completed", "cancelled"), limit=RECENT, parts=ASKER)]
    working = sight.count("running")
    return {"me": {"tenant": session.user.tenant, "user_id": session.user.user_id, "can_approve": session.can("approve")},
            "locks": session.locks()["locks"] if session.can("approve") else [], "lock_waits": session.locks()["waits"] if session.can("approve") else None,
            "forms": intake.forms(session), "mine": mine, "others": others, "stuck": stuck, "together": together, "done": done, "working": working,
            "asked": asked, "more": more,
            "company": company_screen.data(session), "designs": design_screen.data(session)}


STYLE = """
:root{color-scheme:light dark;--bg:#fff;--card:#fffdf7;--ink:#1d1a12;--soft:#685f4a;--line:#e6dcc0;--go:#80600a;--go-ink:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#0b0a08;--card:#16140f;--ink:#f4eedd;--soft:#b3a98f;--line:#3a3322;--go:#e0b84f;--go-ink:#1a1405}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:44rem;margin:0 auto;padding:1rem 1rem 4rem}
header{display:flex;justify-content:space-between;align-items:center;gap:1rem;padding:.5rem 0 1rem}
h1{font-size:1.35rem;margin:0}h2{font-size:1.05rem;margin:2rem 0 .6rem}h3{font-size:1.05rem;margin:0;overflow-wrap:anywhere}h4{font-size:1rem;margin:1rem 0 0}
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
input,textarea,select{font:inherit;width:100%;padding:.6rem;border:1px solid var(--soft);border-radius:8px;background:var(--bg);color:var(--ink)}
.bad{font-weight:600}
#status{overflow-wrap:anywhere}
.part{margin:1.4rem 0 .6rem;color:var(--soft)}.tag{color:var(--go);font-weight:600;font-size:.9rem}
ol,ul{margin:.3rem 0;padding-left:1.3rem}li{overflow-wrap:anywhere}
.people{list-style:none;padding:0 1rem}.people li{padding:.7rem 0;border-top:1px solid var(--line)}.people li:first-child{border:0}.people span{display:block}
summary{cursor:pointer;min-height:32px}
[hidden]{display:none!important}
"""

SCRIPT = """
'use strict';
""" + (Path(__file__).parent / "web" / "lock.js").read_text(encoding="utf-8") + """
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

let lockWaits = 86400, locks = [];  // this person's phone locks
function setUpLock(c) {
  const soon = locks[0], row = el('div', null, 'row'), b = el('button', "Set up this phone's lock", 'go');
  c.append(el('p', soon ? "A yes to this needs your phone's lock. Yours counts from " + when(soon.counts_from) + '. Until then somebody else has to say yes.' : "A yes to this needs your phone's lock: your fingerprint, face or PIN. A new lock counts " + (lockWaits < 3600 ? 'after a minute, because this company is made up' : 'after a day, so that nobody can make one in your name unseen') + ". Until then somebody else has to say yes.", 'soft'));
  if (soon) return;
  if (!phoneLock.can()) { c.append(el('p', 'This browser can not use the lock. Try the browser of your phone.', 'soft')); return; }
  b.onclick = async () => {
    b.disabled = true; busy = true;
    try { await call('POST', '/locks', await phoneLock.make(await call('POST', '/locks/new', {}))); busy = false; await load(true); say('Set up. It counts ' + (lockWaits < 3600 ? 'after a minute.' : 'from tomorrow.')); }
    catch (err) { busy = false; b.disabled = false; say(err.status ? err.message : 'The lock was not set up. Please try again.', true); }
  };
  row.append(b); c.append(row);
}
function mineCard(a) {
  const c = card(a);
  if (a.line) c.append(el('p', dates(a.line)));
  for (const f of a.failed) c.append(el('p', 'Failed check: ' + f, 'failed'));
  c.append(facts(a.facts));
  if (a.approved_by.length) c.append(el('p', 'Already approved by ' + names(a.approved_by) + '.', 'soft'));
  if (a.needed > 1) c.append(el('p', a.needed + ' approvals needed.' + (a.waiting_for.length ? ' Also asked: ' + names(a.waiting_for) + '.' : ''), 'soft'));
  c.append(el('p', 'Answer by ' + when(a.deadline), 'soft'));
  const row = el('div', null, 'row'), yes = el('button', 'Approve', 'go'), no = el('button', 'Reject', 'no');
  const ready = !a.lock || locks.some(k => k.counts);
  row.append(...(ready ? [yes, no] : [no]));
  if (!ready) setUpLock(c);
  c.append(row);
  const ask = decision => {
    busy = true; row.hidden = true;
    const form = el('form'), id = 'note-' + a.approval_id, label = el('label', decision === 'reject' ? 'Why are you rejecting it?' : a.failed.length ? 'A check failed. Why is it all right?' : 'Note (optional)');
    const note = el('textarea'); note.id = id; note.rows = 2; note.required = decision === 'reject' || a.failed.length > 0; label.htmlFor = id;
    const send = el('button', decision === 'reject' ? 'Confirm reject' : 'Confirm approve', decision === 'reject' ? 'no' : 'go');
    const back = el('button', 'Go back'); back.type = 'button';
    const buttons = el('div', null, 'row'); buttons.append(send, back);
    form.append(label, note, buttons); c.append(form); note.focus();
    const close = () => { form.remove(); row.hidden = false; busy = false; };
    back.onclick = () => { close(); (decision === 'reject' ? no : yes).focus(); };
    form.onsubmit = async e => {
      e.preventDefault();
      if (note.required && !note.value.trim()) { say('Write a reason first.', true); return; }
      send.disabled = back.disabled = true;
      let lock;
      if (a.lock && decision === 'approve') {
        try { lock = await phoneLock.answer(await call('POST', '/locks/question', {approval_id: a.approval_id})); }
        catch (err) { send.disabled = back.disabled = false; say(err.status ? err.message : "Nothing was sent, because your phone's lock did not open.", true); return; }
      }
      try {
        const r = await call('POST', '/approvals/' + a.approval_id + '/decide', {decision, note: note.value.trim() || null, lock});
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
function othersCard(a) { const c = card(a); c.append(el('p', 'Waiting for ' + names(a.waiting_for) + '.', 'soft')); if (Object.keys(a.facts).length) c.append(more(a)); return c; }
function more(a) { const d = el('details'); d.append(el('summary', 'Details', 'soft'), facts(a.facts)); return d; }
function stuckCard(s) {
  const c = card(s);
  if (s.why) c.append(el('p', s.why));
  c.append(el('p', (s.mine ? 'With you' : s.with ? 'With ' + s.with.replace(/_/g, ' ') : 'Needs a person to fix it') + ' since ' + when(s.since), 'soft'));
  if (Object.keys(s.facts).length) c.append(more(s));
  const at = '/cases/' + s.case_id + '/steps/' + s.step;
  if (s.finish && !s.finish.simple) c.append(el('p', 'This one needs a longer answer than this page can take. Ask your Devil.ai engineer.', 'soft'));
  else if (s.finish) actions(c, [{label: s.finish.fields.length ? 'Finish' : 'Mark as done', go: true, fields: s.finish.fields.map(f => ({...f, label: words(f.name)})),
    send: v => call('POST', at + '/finish', {output: v}), done: 'Saved.'}]);
  if (s.fix) {
    const why = [{name: 'note', label: 'What did you check or change?', kind: 'long', required: true}];
    const act = (label, action, help, done, go) => ({label, go, help, fields: why, send: v => call('POST', at + '/resolve', {action, note: v.note}), done});
    if (s.fix.unsure) {
      c.append(el('p', 'It may already have gone through. Look in the other system before you choose.', 'bad'));
      if (!s.fix.can_confirm) c.append(el('p', 'If it did go through, ask your Devil.ai engineer to record it. Do not send it again.', 'soft'));
      actions(c, [...(s.fix.can_confirm ? [act('It went through', 'confirm_effect', 'The work carries on from here. Nothing is sent again.', 'Recorded.', true)] : []),
        act('It did not, send it again', 'clear_effect', 'Only choose this if you looked and it is not there. Otherwise it happens twice.', 'Trying again.')]);
    } else actions(c, [act(s.fix.approval ? 'Ask for approval again' : 'Try again', 'retry', 'Use this once the cause is fixed.', 'Trying again.', true),
      act('Skip this step', 'skip', 'The steps that depend on it will not run.', 'Skipped.')]);
  }
  return c;
}
function togetherCard(g, own) {
  const c = card({message: words(g.flow) + ': ' + g.step.replace(/_/g, ' ')});
  c.append(el('p', g.count + ' stopped here for the same reason.', 'bad'), el('p', g.error), el('p', 'The first one on ' + when(g.since), 'soft'));
  actions(c, [{label: 'Try all ' + g.count + ' again', go: true, help: 'Use this once the cause is fixed. Your note goes into the record of each one.', fields: [{name: 'note', label: 'What did you fix?', kind: 'long', required: true}],
    send: v => call('POST', '/stopped/' + g.group + '/retry', {note: v.note}), done: r => 'Trying ' + r.sent + ' again.' + (r.left ? ' ' + r.left + ' are left. Press the button once more for those.' : '')}]);
  if (own.length) { const d = el('details'); d.append(el('summary', own.length < g.count ? 'One by one (the first ' + own.length + ')' : 'One by one', 'soft'), ...own.map(stuckCard)); c.append(d); }
  return c;
}
function stuckOnes(d) {
  const alone = d.stuck.filter(s => !s.group), n = alone.length + d.together.reduce((a, g) => a + g.count, 0);
  fill('stuck', [...alone.filter(s => s.mine).map(stuckCard), ...d.together.map(g => togetherCard(g, d.stuck.filter(s => s.group === g.group))), ...alone.filter(s => !s.mine).map(stuckCard)], x => x, 'No tasks, and nothing is stuck.');
  $('stuck-n').textContent = n;
}
function field(f, id) {
  const box = el('div'), label = el('label', f.label + (f.required ? '' : ' (optional)'));
  let input;
  if (f.kind === 'yesno') { input = el('select'); for (const [v, t] of [['', 'Choose'], ['yes', 'Yes'], ['no', 'No']]) { const o = el('option', t); o.value = v; input.append(o); } }
  else if (f.kind === 'choice') { input = el('select'); for (const t of ['', ...f.options]) { const o = el('option', t || 'Choose'); o.value = t; input.append(o); } }
  else if (f.kind === 'number') { input = el('input'); input.type = 'number'; input.step = 'any'; }
  else if (f.kind === 'long' || f.kind === 'text' && (f.max || 999) > 300) { input = el('textarea'); input.rows = 3; }
  else { input = el('input'); input.type = {email: 'email', url: 'url', phone: 'tel', date: 'date'}[f.kind] || 'text'; }
  if (f.max) input.maxLength = f.max;
  if (f.value !== null && f.value !== undefined) input.value = f.kind === 'yesno' ? (f.value ? 'yes' : 'no') : f.value;
  input.id = id; input.required = f.required; label.htmlFor = id;
  box.append(label, input);
  const read = () => { const v = input.value.trim(); return v === '' ? undefined : f.kind === 'number' ? Number(v) : f.kind === 'yesno' ? v === 'yes' : v; };
  return {box, input, read, name: f.name, label: f.label, required: f.required};
}
let ids = 0;
function actions(c, list) {
  const row = el('div', null, 'row'); c.append(row);
  for (const a of list) {
    const b = el('button', a.label, a.go ? 'go' : ''); row.append(b);
    b.onclick = () => {
      busy = true; row.hidden = true;
      const form = el('form'), inputs = a.fields.map(f => field(f, 'f' + ++ids));
      const send = el('button', a.fields.length ? 'Send' : 'Confirm', 'go'), back = el('button', 'Go back'), buttons = el('div', null, 'row'), wrong = el('p', '', 'bad');
      back.type = 'button'; wrong.setAttribute('role', 'alert'); form.noValidate = true; buttons.append(send, back);
      form.append(el('h4', a.label)); if (a.help) form.append(el('p', a.help, 'soft'));
      form.append(...inputs.map(i => i.box), wrong, buttons); c.append(form); (inputs[0] ? inputs[0].input : send).focus();
      form.oninput = () => { wrong.textContent = ''; };
      const once = crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(36).slice(2);
      back.onclick = () => { form.remove(); row.hidden = false; busy = false; b.focus(); };
      form.onsubmit = async e => {
        e.preventDefault();
        const v = {}, missing = [];
        for (const i of inputs) { const x = i.read(); if (x !== undefined) v[i.name] = x; else if (i.required) missing.push(i); }
        if (missing.length) { wrong.textContent = 'Fill in: ' + missing.map(i => i.label).join(', ') + '.'; missing[0].input.focus(); return; }
        send.disabled = back.disabled = true; wrong.textContent = '';
        try { const r = await a.send(v, once); busy = false; await load(true); say(typeof a.done === 'function' ? a.done(r) : a.done); $('status').focus(); }
        catch (err) {
          send.disabled = back.disabled = false;
          wrong.textContent = err.status ? err.message : 'No connection. ' + (a.safe ? 'Press Send again, it will not be sent twice.' : 'It may not be saved. Go back and check before trying again.');
        }
      };
    };
  }
}
function newForms(forms) {
  const box = $('new'); box.replaceChildren(); box.hidden = !forms.length;
  if (forms.length) actions(box, forms.map(f => ({label: f.title, fields: f.fields, safe: true, done: 'Sent. It shows up below in a moment.',
    send: (v, once) => call('POST', '/app/submit', {door: f.door, values: v, submission_id: once})})));
}
function doneCard(d) {
  const c = card(d), by = d.by.length ? ' by ' + names(d.by) : '';
  c.append(el('p', words(d.result) + by + ', ' + when(d.at), d.result === 'rejected' ? 'bad' : 'soft'));
  if (d.note) c.append(el('p', 'Reason: ' + d.note));
  if (Object.keys(d.facts).length) c.append(more(d));
  return c;
}
function bullets(c, title, items, ordered) {
  if (!items.length) return;
  const list = el(ordered ? 'ol' : 'ul'); list.append(...items.map(t => el('li', dates(t)))); c.append(el('h4', title), list);
}
function designCard(d) {
  const c = card({message: d.title}), rest = el('details');
  c.append(el('p', d.summary), el('p', 'Asked for by ' + names([d.asked_by]) + '.', 'soft'));
  bullets(c, 'What it does each time', d.steps, true);
  bullets(c, 'Know this first', d.risks.concat(d.check));
  bullets(c, 'Pages and screens it needs. Once this is live, the Designer can make them', d.designs);
  rest.append(el('summary', 'Test run and details', 'soft'));
  bullets(rest, d.asks ? 'In a test run, if approved, it would' : 'In a test run it would', d.practice);
  bullets(rest, 'If refused, it would', d.refused);
  bullets(rest, 'Not tried in the test run', d.not_tried);
  bullets(rest, 'It starts from', d.starts_from);
  bullets(rest, 'We assumed', d.assumed);
  c.append(rest);
  bullets(c, 'Not connected yet, so it cannot go live', d.connect_first);
  if (d.own) { c.append(el('p', 'You asked for this one, so someone else has to approve it.', 'soft')); return c; }
  const send = (what, v) => call('POST', '/app/design/' + what, {proposal_id: d.proposal_id, seen: d.seen, note: v.note});
  actions(c, [...(d.connect_first.length ? [] : [{label: 'Let it go live', go: true, fields: [], help: 'From now on it may do what is listed above for real.', send: v => send('approve', v), done: 'Approved. It is live.'}]),
    {label: 'Turn it down', fields: [{name: 'note', label: 'What is wrong with it?', kind: 'long', required: true}], send: v => send('decline', v), done: 'Turned down.'}]);
  return c;
}
function designs(list) { const box = $('designs'); box.hidden = !list.length; box.replaceChildren(...(list.length ? [el('h2', 'New automations to approve (' + list.length + ')'), ...list.map(designCard)] : [])); }
const post = (what, body) => () => call('POST', '/app/company/' + what, body);
const stages = {drafting: () => 'Devil.ai is designing it.', questions: p => p.questions_open ? 'Waiting for ' + p.questions_open + (p.questions_open > 1 ? ' answers' : ' answer') + ' about how the work is done.' : 'The answers are in. Devil.ai is working on them.',
  approval: p => p.waits_for.length ? 'The design is ready and waits for ' + p.waits_for.map(x => names([x])).join(' or ') + ' to approve it. Nothing runs before that.' : 'The design is ready, but nobody can approve it: whoever asked for it may not, and nobody else is on the list.', live: p => !p.connected ? 'Approved. Our team is connecting what starts it.' : 'Running. ' + (p.cases ? 'Used ' + p.cases + (p.cases > 1 ? ' times' : ' time') + ' so far.' : 'Not used yet.'),
  declined: () => 'The design was turned down.', cannot_build: () => 'It cannot be built with the tools the company has now.', failed_checks: () => 'The design did not pass our checks.', stuck: () => 'Held up. Devil.ai is looking at it.'};
function part(box, title, items) { if (items.length) box.append(el('h3', title, 'part'), ...items); }
function problemCard(p, co) {
  const c = card({message: p.name});
  if (p.suggested) c.append(el('p', 'We suggest starting here', 'tag'));
  c.append(el('p', p.sum));
  for (const s of p.says) c.append(el('p', '\u201c' + s + '\u201d', 'soft'));
  c.append(more(p));
  if (p.taken) c.append(el('p', 'Being worked on.', 'soft'));
  else if (!co.team && co.up_to_date) actions(c, [{label: 'Fix this one', go: true, fields: [], help: 'Devil.ai starts designing it and may ask your staff a few questions. Nothing runs until the design is approved.', send: post('pick', {problem_id: p.id}), done: 'Picked. Devil.ai is starting on it.'}]);
  return c;
}
function pickedCard(p, co) {
  const c = card({message: p.name});
  c.append(el('p', stages[p.stage](p)));
  for (const q of p.questions || []) {
    if (q.status === 'answered') continue;
    c.append(el('h4', q.question));
    if (q.status !== 'team') { c.append(el('p', 'With staff now.', 'soft')); continue; }
    if (q.why) c.append(el('p', 'It came to us: ' + q.why + '.', 'soft'));
    actions(c, [{label: 'Answer it', go: true, fields: [{name: 'answer', label: 'Answer', kind: 'long', required: true}], send: v => call('POST', '/app/company/answer', {question_id: q.question_id, answer: v.answer}), done: 'Saved. It goes into the design in about ten minutes.'}]);
  }
  return c;
}
function runningCard(r) {
  const c = card({message: r.title}), at = way => v => call('POST', '/app/connect/' + way, {proposal_id: r.proposal_id, ...v});
  c.append(el('p', r.started_by.length ? 'Started by: ' + r.started_by.join(', ') + '.' : 'Nothing starts it yet.', r.started_by.length ? 'soft' : 'bad'));
  if (r.why) c.append(el('p', 'It cannot be connected here: ' + r.why + '.', 'soft'));
  const form = way => {
    const ask = r.fields || [], first = [{name: 'title', label: way === 'web' ? 'Name of the website form' : 'Name staff see on the button', kind: 'text', max: 80, required: true, value: r.title},
      {name: 'made_up_id', label: 'May we make this up? ' + r.id.label + '. Say No if it is a real number, such as an order number.', kind: 'yesno', required: true}];
    return {fields: first.concat(ask.map(f => ({name: 'always_' + f.name, label: 'Is it always filled in? ' + f.label, kind: 'yesno', required: true, value: true}))),
      send: v => at(way)({title: v.title, made_up_id: v.made_up_id, optional: ask.filter(f => !v['always_' + f.name]).map(f => f.name)})};
  };
  const ways = {web: () => ({label: 'Connect the website', help: 'You get a key for the website. It is shown once.', ...form('web'), done: x => x.key ? 'Connected. Have the website send ' + x.fields.join(', ') + ' to ' + location.origin + '/intake with this key, shown only now: ' + x.key : 'Changed. The website keeps its key.'}),
    people: () => ({label: 'Add a form for staff', help: 'It shows up at the top of this screen for the company\u2019s staff.', ...form('people'), done: 'Added.'}),
timer: () => ({label: r.has_timer ? 'Change the times' : 'Start it on a timer', help: 'Once a day is 1440 minutes. Each run starts five minutes late, so that late entries are counted.' + (r.has_timer ? ' If the new times start later than the next run, the time in between is left out.' : ''),
      fields: [{name: 'every_minutes', label: 'Every how many minutes?', kind: 'number', required: true, value: 1440}, {name: 'at', label: r.has_timer ? 'Next run at (India time)' : 'First run at (India time)', kind: 'text', max: 5, required: true, value: '07:00'}], send: at('timer'),
      done: x => 'The timer covers everything from ' + when(x.from) + '.' + (x.left_out_from ? ' Left out: ' + when(x.left_out_from) + ' to ' + when(x.from) + '.' : '')}),
    settings: () => ({label: 'Use the newest company settings', fields: [], help: 'The times stay as they are.', send: at('timer'), done: 'Updated. The times are the same as before.'})};
  if (r.ways.length) actions(c, (r.has_timer ? ['settings'] : []).concat(r.ways).map((w, i) => ({go: !i && !r.started_by.length, ...ways[w]()})));
  return c;
}
function listCard(co) {
  const c = el('article', null, 'card'), i = co.interviews, waiting = i.finished - i.records_written, list = [];
  c.append(el('p', i.finished + ' finished, ' + i.records_written + ' written up.' + (waiting ? ' The rest follow by themselves.' : '')));
  if (!co.ready) c.append(el('p', 'The automatic steps are off for this client, so no list can be made yet.', 'bad'));
  else if (co.ignored) c.append(el('p', 'The problem list was asked for, but nothing has started on it. The worker may be off, or the server may have no Claude key.', 'bad'));
  else if (co.making) c.append(el('p', 'The problem list is being made. This takes a few minutes.'));
  else if (i.records_written) {
    if (co.problems.length && !co.up_to_date) c.append(el('p', 'The problem list is out of date, so the owner cannot pick from it.', 'bad'));
    else if (co.problems.length) c.append(el('p', co.new_records ? co.new_records + ' written up since the list was made.' : 'The list covers every interview so far.', 'soft'));
    const again = co.problems.length > 0, fresh = again && co.up_to_date;
    if (fresh && !co.shown) list.push({label: 'Show the list to the owner', go: true, fields: [], help: 'Staff were promised that a person reads this first. Read every problem below, and check that nothing in it points to one person.', send: post('show_list', {version: co.version}), done: 'The owner can see the list now.'});
    if (!fresh || co.new_records) list.push({label: again ? 'Make the list again' : 'Make the problem list', go: !fresh, fields: [], help: again ? 'The owner will not see the new list until you have read it.' : 'It uses every interview written up so far. The owner sees nothing until you have read it.', send: post('make_list', {}), done: 'Started. It takes a few minutes.'});
  }
  if (co.shown) c.append(el('p', 'The owner can see the list.', 'soft'));
  if (co.ready && !co.profile) c.append(el('p', 'The company profile is not filled in yet. The owner can pick a problem, but the design waits for the profile.', co.picked.length ? 'bad' : 'soft'));
  if (list.length) actions(c, list);
  return c;
}
function personRow(p) {
  const li = el('li'), t = el('span', p.status + (p.time ? ': ' + p.time : '') + (p.why ? ': ' + p.why : ''), p.help ? 'bad' : 'soft');
  li.append(el('strong', p.name), t);
  if (p.last_words) li.append(el('span', 'Last message: \u201c' + p.last_words + '\u201d', 'soft'));
  if (p.send_error) li.append(el('span', 'A message did not arrive: ' + p.send_error, 'bad'));
  return li;
}
function company(co) {
  const box = $('company'); box.replaceChildren(); box.hidden = !co;
  if (!co) return;
  if (co.team) {
    box.append(el('h2', 'Setting up this company'));
    part(box, 'Held up', co.stuck.map(s => { const c = card({message: s.what}); c.append(el('p', s.error)); actions(c, [{label: 'Try again', go: true, fields: [], help: 'Use this once the cause is fixed.', send: post('try_again', {job: s.job}), done: 'Trying again.'}]); return c; }));
    part(box, 'Interviews', [listCard(co)]);
    if (co.people.length) { const ul = el('ul', null, 'card people'); ul.append(...co.people.map(personRow)); box.append(ul); }
    part(box, 'Picked by the owner', co.picked.map(p => pickedCard(p, co)));
    part(box, 'Live automations', co.running.map(runningCard));
    if (co.running.length) box.append(el('p', 'After a change in the company profile, connect again so that new cases use it.', 'soft'));
    if (co.care.length) { const c = el('article', null, 'card'); c.append(...co.care.map(t => el('p', t))); part(box, 'Look at this first', [c]); }
    part(box, 'Problem list', co.problems.map(p => problemCard(p, co)));
    return;
  }
  box.append(el('h2', 'What Devil.ai found'));
  part(box, 'What you picked', co.picked.map(p => pickedCard(p, co)));
  if (co.problems.length) {
    if (!co.up_to_date) box.append(el('p', 'We are updating this list with new interviews. You can pick again when it is ready.'));
    part(box, 'What costs the most', [el('p', 'These are estimates from what your staff told us. Pick the one to fix first.', 'soft'), ...co.problems.map(p => problemCard(p, co))]);
  } else box.append(el('p', (co.people.agreed ? co.people.finished + ' of ' + co.people.agreed + ' interviews finished. ' : '') + 'The list of problems shows up here once our team has checked it.', 'soft'));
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
  locks = d.locks; lockWaits = d.lock_waits;
  newForms(d.forms);
  fill('mine', d.mine, mineCard, d.me.can_approve ? 'Nothing to approve.' : 'Your role can look but not approve.');
  fill('others', d.others, othersCard, 'Nothing is waiting for anyone else.');
  stuckOnes(d);
  fill('done', d.done, doneCard, 'Nothing has finished yet.');
  designs(d.designs);
  company(d.company);
  $('working').textContent = d.working ? d.working + ' in progress now.' : '';
}
function out() { for (const store of [sessionStorage, localStorage]) if (store.getItem('key') === key) store.removeItem('key'); key = ''; last = ''; busy = false; $('login').hidden = false; $('app').hidden = true; $('leave').hidden = true; $('who').textContent = ''; for (const i of ['new', 'mine', 'others', 'stuck', 'done', 'company', 'designs']) $(i).replaceChildren(); }
$('login').onsubmit = e => { e.preventDefault(); key = $('key').value.trim(); $('key').value = ''; sessionStorage.setItem('key', key); say(''); load(true); };
$('leave').onclick = async () => {  // the start page has the same sign-in, so it ends on the server and in both places here
  try { await call('POST', '/sign-out', {}); } catch (err) { if (![400, 401].includes(err.status)) { say(err.status ? err.message : 'No connection. You are still signed in.', true); return; } }
  out(); say('You are signed out.');
};
if (key) load(true); else $('login').hidden = false;
setInterval(() => { if (key && !document.hidden) load(); }, 15000);
"""


def _section(id_: str, title: str) -> str:
    return f'<section aria-labelledby="{id_}-h"><h2 id="{id_}-h">{title} (<span id="{id_}-n">0</span>)</h2><div id="{id_}"></div></section>'


PAGE = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Your work</title><style>{STYLE}</style></head><body><main>
<header><div><h1>Your work</h1><div id="who" class="soft"></div></div><button id="leave" hidden>Sign out</button></header>
<p id="status" role="status" tabindex="-1"></p>
<form id="login" class="card" hidden><label for="key">Your access key</label>
<input id="key" type="password" autocomplete="off" required><p class="soft">You get this key from the person who set up your account.</p>
<div class="row"><button class="go">Open</button></div></form>
<div id="app" hidden><div id="new"></div><section id="designs" hidden></section>{_section("mine", "To approve")}{_section("stuck", "Tasks and problems")}{_section("others", "Waiting for others")}<section id="company" hidden></section>{_section("done", "Recently finished")}
<p id="working" class="soft"></p></div>
<noscript>This page needs JavaScript.</noscript></main><script>{SCRIPT}</script></body></html>"""


def _sha(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


def page_headers(style: str, script: str, fonts: bool = False, files: bool = False, frames: bool = False) -> dict:
    """For a page that may run exactly this style and script, and talk only to this server."""
    font_rule = "font-src 'self'; " if fonts else ""  # apart, because Python 3.11 allows no quotes inside an f-string's own
    file_rule = "img-src blob:; media-src blob:; " if files else ""  # what the page fetched itself with the person's key
    frame_rule = "frame-src 'self'; " if frames else ""  # a design to look at (designs.py)
    return {
        "Content-Type": "text/html; charset=utf-8",
        "Content-Security-Policy": f"default-src 'none'; style-src {_sha(style)}; script-src {_sha(script)}; connect-src 'self'; "
                                   f"{font_rule}{file_rule}{frame_rule}"
                                   "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
    }


HEADERS = page_headers(STYLE, SCRIPT)


def send(handler, body: bytes, headers: dict) -> None:
    handler.send_response(200)
    for k, v in {**headers, "Content-Length": str(len(body))}.items():
        handler.send_header(k, v)
    handler.end_headers()
    if handler.command != "HEAD":
        handler.wfile.write(body)


def send_page(handler) -> None:
    send(handler, PAGE.encode(), HEADERS)
