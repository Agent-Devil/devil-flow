'use strict';
const ICONS = { // Lucide, ISC licence
  'volume-2': '<path d="M11 4.702a.705.705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997.413l3.383 3.384A.705.705 0 0 0 11 19.298z" /> <path d="M16 9a5 5 0 0 1 0 6" /> <path d="M19.364 18.364a9 9 0 0 0 0-12.728" />',
  'calendar': '<path d="M8 2v4" /> <path d="M16 2v4" /> <rect width="18" height="18" x="3" y="4" rx="2" /> <path d="M3 10h18" />',
  'wallet': '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1" /> <path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4" />',
  'hand-helping': '<path d="M11 12h2a2 2 0 1 0 0-4h-3c-.6 0-1.1.2-1.4.6L3 14" /> <path d="m7 18 1.6-1.4c.3-.4.8-.6 1.4-.6h4c1.1 0 2.1-.4 2.8-1.2l4.6-4.4a2 2 0 0 0-2.75-2.91l-4.2 3.9" /> <path d="m2 13 6 6" />',
  'minus': '<path d="M5 12h14" />',
  'camera': '<path d="M13.997 4a2 2 0 0 1 1.76 1.05l.486.9A2 2 0 0 0 18.003 7H20a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2h1.997a2 2 0 0 0 1.759-1.048l.489-.904A2 2 0 0 1 10.004 4z" /> <circle cx="12" cy="13" r="3" />',
  'triangle-alert': '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3" /> <path d="M12 9v4" /> <path d="M12 17h.01" />',
};
const $ = id => document.getElementById(id);
const VIEWS = [['chats', 'Chats'], ['analytics', 'Analytics'], ['work', 'Work'], ['news', 'News'], ['organisation', 'Organisation']];
let key = sessionStorage.getItem('key') || localStorage.getItem('key') || '', view = 'work', now = null, org = null, shown = '', sayTimer = 0;

// ---------------------------------------------------------------- small helpers

function el(tag, cls, ...children) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...children.filter(c => c !== null && c !== undefined && c !== false && c !== ''));
  return e;
}
function icon(name) {
  const doc = new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true">' + ICONS[name] + '</svg>', 'image/svg+xml');
  return document.importNode(doc.documentElement, true);
}
function button(cls, onclick, ...children) { const b = el('button', cls, ...children); b.type = 'button'; b.onclick = onclick; return b; }
const words = k => { const t = String(k).replace(/_/g, ' '); return t[0].toUpperCase() + t.slice(1); };
// A person is {id, name, title}. The name comes with sign-in; until then the id is made readable.
const who = p => p ? (typeof p === 'object' ? p.name || words(p.id) : words(p)) : '';
const people = list => list.map(who).join(' and ');
const rupees = n => '₹' + Number(n).toLocaleString('en-IN');
const today = () => { const d = new Date(); return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-'); };
const niceDates = t => String(t).replace(/\b\d{4}-\d\d-\d\d\b/g, d => {
  const x = new Date(d + 'T12:00:00');
  return isNaN(x) ? d : x.toLocaleDateString('en-IN', {weekday: 'short', day: 'numeric', month: 'short'});
});
// The server's reasons are written for the record: 'asha' becomes a name, and the reason a sentence.
function sentence(text) {
  const t = String(text).replace(/'([\w.-]+)'/g, (all, id) => { const p = org && org.colleagues.find(x => x.id === id); return p ? who(p) : all; });
  return t[0].toUpperCase() + t.slice(1) + (/[.?!]$/.test(t) ? '' : '.');
}
function since(seconds) {
  const then = new Date(seconds * 1000), day = d => new Date(d).setHours(0, 0, 0, 0), days = Math.round((day(new Date()) - day(then)) / 864e5);
  if (days <= 0) return 'since ' + then.toLocaleTimeString('en-IN', {hour: 'numeric', minute: '2-digit'}).replace(/\s/g, '\u00a0');
  if (days === 1) return 'since yesterday';
  return 'since ' + then.toLocaleDateString('en-IN', days < 7 ? {weekday: 'long'} : {day: 'numeric', month: 'long'});
}
function say(text) {
  clearTimeout(sayTimer);
  $('say').textContent = text;
  if (text) sayTimer = setTimeout(() => say(''), 5000);
}
async function call(method, path, body, token = key) {
  const r = await fetch(path, {method, headers: {Authorization: 'Bearer ' + token, 'Content-Type': 'application/json'}, body: body && JSON.stringify(body)});
  const out = await r.json().catch(() => ({}));
  if (r.status === 401 && token && token === key && inTurn()) endTurn('Your time on this phone is over. Type your PIN to go on.');
  if (!r.ok) throw Object.assign(new Error(out.error || 'Something went wrong.'), {status: r.status});
  return out;
}

// ---------------------------------------------------------------- amounts

// The server refuses an amount it cannot read. This offers what someone probably meant, and sends it only after a tap.
function meant(text) {
  const m = text.trim().toLowerCase().match(/^(?:₹|rs\.?)?\s*(\d{1,4}(?:\.\d{1,2})?)\s*(k|thousand|hazaa?r|lakhs?|lacs?|crores?|cr)$/);
  return m ? Math.round(m[1] * {k: 1e3, t: 1e3, h: 1e3, l: 1e5, c: 1e7}[m[2][0]]) : 0;
}
function amount(text) {
  const m = text.trim().match(/^(?:₹|rs\.?|inr)?\s*(\d+|\d{1,3}(?:,\d{2,3})*,\d{3})(\.\d{1,2})?(?:\s*\/-)?$/i);
  return m ? Number(m[1].replace(/,/g, '') + (m[2] || '')) : 0;
}
const SMALL = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(' ');
const TENS = '- - twenty thirty forty fifty sixty seventy eighty ninety'.split(' ');
function spell(n) {
  if (n < 20) return SMALL[n];
  if (n < 100) return TENS[Math.floor(n / 10)] + (n % 10 ? ' ' + SMALL[n % 10] : '');
  const [size, name] = [[1e7, 'crore'], [1e5, 'lakh'], [1e3, 'thousand'], [100, 'hundred']].find(x => n >= x[0]);
  return spell(Math.floor(n / size)) + ' ' + name + (n % size ? ' ' + spell(n % size) : '');
}
function inWords(n) {
  const whole = Math.floor(n), paise = Math.round((n - whole) * 100);
  return spell(whole) + ' rupees' + (paise ? ' and ' + spell(paise) + ' paise' : '');
}

// ---------------------------------------------------------------- the sheet that comes up from below

function sheet(title, ...children) {
  const box = $('sheet'), body = el('div', '', el('h2', '', title), ...children);
  box.replaceChildren(body); delete box.dataset.hold;
  if (!box.open) box.showModal();
  return body;
}
const closeSheet = () => { delete $('sheet').dataset.hold; if ($('sheet').open) $('sheet').close(); }; // hold: shown only once, so only its own button closes it

function field(f, n) {
  let input;
  if (f.kind === 'choice' || f.kind === 'yesno') {
    input = el('select');
    for (const [value, text] of [['', 'Choose'], ...(f.kind === 'yesno' ? [['yes', 'Yes'], ['no', 'No']] : f.options.map(o => [o, o]))]) {
      const o = el('option', '', text); o.value = value; input.append(o);
    }
  } else if (f.kind === 'file') { input = el('input'); input.type = 'file'; input.accept = 'application/pdf'; } else if (f.kind === 'long') { input = el('textarea'); input.rows = 3; } else {
    input = el('input');
    input.type = {email: 'email', url: 'url', phone: 'tel', date: 'date'}[f.kind] || 'text';
    if (f.kind === 'money' || f.kind === 'number') input.inputMode = 'decimal';
    if (f.kind === 'digits') input.inputMode = 'numeric';
    input.autocomplete = 'off';
  }
  input.id = 'field-' + n;
  if (f.max && f.kind !== 'date') input.maxLength = f.max;
  if (f.value !== null && f.value !== undefined) input.value = f.kind === 'yesno' ? (f.value ? 'yes' : 'no') : f.value;
  const label = el('label', '', words(f.label || f.name) + (f.required ? '' : f.aside || ', only if you want to'), input);
  const hint = el('p', 'hint');
  hint.setAttribute('aria-live', 'polite');
  if (f.kind === 'money') input.addEventListener('input', () => {
    const n = amount(input.value), guess = meant(input.value);
    hint.replaceChildren(n ? inWords(n) : guess ? button('link', () => { input.value = guess; input.dispatchEvent(new Event('input')); }, 'Did you mean ' + rupees(guess) + '?')
      : input.value.trim() ? 'Write it like 1500 or 1500.50' : '');
  });
  const read = () => {
    if (f.kind === 'file') return input.files[0];
    const v = input.value.trim();
    return v === '' ? undefined : f.kind === 'number' ? Number(v.replace(/,/g, '')) : f.kind === 'yesno' ? v === 'yes' : v;
  };
  return {f, input, read, box: el('div', '', label, f.kind === 'money' && hint)};
}

// One form for every question on this page. `send` gets the values and an id that stays the same when they press again.
function askFor({title, about, fields, action, send, done, stamp: mark, after}) {
  const asked = key, inputs = fields.map(field), wrong = el('div', '', ''), once = crypto.randomUUID ? crypto.randomUUID() : Date.now() + '-' + Math.random().toString(36).slice(2);
  const go = el('button', 'btn main', action), back = button('btn', closeSheet, 'Go back'), form = el('form', '', ...inputs.map(i => i.box), wrong, el('div', 'row', back, go));
  let sure = false;
  wrong.setAttribute('role', 'alert');
  form.noValidate = true;
  const stop = (said, input) => { const text = sentence(said); wrong.replaceChildren(el('p', 'warn', icon('triangle-alert'), el('span', '', text))); go.disabled = back.disabled = false; if (input) input.focus(); };
  form.oninput = () => { wrong.replaceChildren(); sure = false; };
  form.onsubmit = async e => {
    e.preventDefault();
    const values = {}, at = {};
    for (const i of inputs) { const v = i.read(); if (v !== undefined) values[i.f.name] = v; at[i.f.name] = i; }
    for (const i of inputs) {
      const f = i.f, v = values[f.name], name = words(f.label || f.name);
      if (v === undefined) { if (f.required) return stop(name + ' is missing.', i.input); continue; }
      if (f.kind === 'money' && !amount(v)) return stop('Write the amount like 1500 or 1500.50.', i.input);
      if (f.kind === 'number' && Number.isNaN(v)) return stop(name + ' must be a number.', i.input);
      if (f.not_before && v < values[f.not_before]) return stop(name + ' cannot be before ' + words(at[f.not_before].f.label || f.not_before).toLowerCase() + '.', i.input);
    }
    const gone = inputs.find(i => i.f.from_today && values[i.f.name] < today());
    if (gone) return stop('Choose a day from today.', gone.input);
    const past = inputs.find(i => i.f.kind === 'date' && values[i.f.name] < today());
    if (past && !sure) { stop('That day has passed. If you mean it, for example for sick leave you already took, press again.'); sure = true; return; }
    go.disabled = back.disabled = true;
    try {
      const answer = await send(values, once);
      if (asked !== key) return; // signed out while it was on its way
      closeSheet();
      if (after) return after();
      if (mark) await stamp(mark);
      await load();
      say(typeof done === 'function' ? done(answer) : done);
    } catch (err) {
      stop(err.status ? err.message : err.told || 'No connection. Press again when you are online, it will not be sent twice.');
    }
  };
  sheet(title, about, form);
  if (inputs[0] && inputs[0].f.kind !== 'date') inputs[0].input.focus();
}

// ---------------------------------------------------------------- what comes next

const titleOf = a => niceDates(a.message || a.title).replace(/(₹[\d,]+)\.00\b/g, '$1');
// A message says its amount at the end, for people who read it elsewhere. On a slip the big number already does.
const slipTitle = a => titleOf(a).replace(/: ₹([\d,.]+)\?$/, (all, n) => Number(n.replace(/,/g, '')) === Number(a.facts.amount) ? '?' : all);
function facts(f) {
  const dl = el('dl');
  for (const [k, v] of Object.entries(f || {})) {
    if (v === null || v === '' || k === 'amount') continue;
    const dd = el('dd');
    if (typeof v === 'string' && /^https:\/\/\S+$/.test(v)) {
      const a = el('a', '', v); a.href = v; a.target = '_blank'; a.rel = 'noopener noreferrer'; dd.append(a);
    } else dd.textContent = typeof v === 'number' ? v.toLocaleString('en-IN') : typeof v === 'boolean' ? (v ? 'Yes' : 'No') : typeof v === 'object' ? JSON.stringify(v) : niceDates(v);
    dl.append(el('dt', '', words(k)), dd);
  }
  return dl.childElementCount ? dl : null;
}
// A task already says what to do, so its details stay folded and the button stays in reach on a small phone.
function more(dl) {
  return dl && el('details', '', el('summary', '', 'Details'), dl);
}
// First what others wait for, the oldest first: requests, then questions. Then this person's own work, by the day it is needed. What they said they can't do comes last.
const queue = d => [...d.mine.map(x => ({kind: 'answer', x})), ...((d.questions || {}).for_me || []).filter(q => !(q.later * 1000 > Date.now())).map(x => ({kind: 'question', x})), ...d.stuck.filter(s => s.mine).sort((a, b) => Boolean(a.cannot) - Boolean(b.cannot) || (a.due || Infinity) - (b.due || Infinity) || a.since - b.since).map(x => ({kind: 'work', x})), ...((d.questions || {}).for_me || []).filter(q => q.later * 1000 > Date.now()).map(x => ({kind: 'question', x}))];

function answer(a, yes) {
  const failed = a.failed || [], reason = !yes || failed.length > 0;
  askFor({title: yes ? 'Say yes?' : 'Say no?',
    about: el('div', '', el('p', '', titleOf(a)), a.facts.amount > 0 && el('p', '', el('b', '', rupees(a.facts.amount))), ...failed.map(t => el('p', 'warn', icon('triangle-alert'), el('span', '', t)))),
    fields: reason ? [{name: 'note', label: yes ? 'Why is a yes still right?' : 'Why not?', kind: 'long', required: true, max: 500}] : [],
    action: yes ? 'Yes' : 'No', stamp: yes ? 'Yes' : 'No',
    send: async v => call('POST', '/approvals/' + a.approval_id + '/decide', {decision: yes ? 'approve' : 'reject', note: v.note || null, ...(yes ? {seen: shownOriginals(a), ...(a.lock ? {lock: await openLock({approval_id: a.approval_id})} : {})} : {})}),
    done: r => !yes ? 'You said no. They will see your reason.' : r.pending ? 'Your yes is saved. One more person has to answer.' : 'You said yes.'});
}
// A slip: what it says, and a stub to answer on. An amount is the first thing anyone looks for, so it is the biggest.
function answerSlip(a) {
  const failed = a.failed || [], sum = a.facts.amount > 0;
  return {body: [sum && el('p', 'sum', rupees(a.facts.amount)), el('h2', '', slipTitle(a)),
    ...failed.map(t => el('p', 'warn', icon('triangle-alert'), el('span', '', t))), !failed.length && a.line && el('p', '', a.line),
    facts(a.facts), originalsPart(a.originals), talkPart(a), a.approved_by.length > 0 && el('p', '', people(a.approved_by) + ' already said yes.'),
    a.waiting_for.length > 0 && el('p', '', 'Also waits for ' + people(a.waiting_for) + '.'), ...(a.lock && !hasLock() ? lockNeeded() : []), askLink(a)],
  stub: [button('', () => answer(a, false), 'No'), (!a.lock || hasLock()) && button('yes', () => { const wait = notShown(a); if (wait) say(wait); else answer(a, true); }, 'Yes')]};
}
// "by Friday, 26 December". The time only counts when it isn't the end of a day.
function byWhen(due) {
  const d = new Date(due * 1000), at = o => d.toLocaleString('en-IN', {timeZone: 'Asia/Kolkata', ...o}), left = (due - Date.now() / 1000) / 3600;
  const day = o => o.toLocaleDateString('en-CA', {timeZone: 'Asia/Kolkata'}), time = at({hour: 'numeric', minute: '2-digit', hour12: true}).replace(/\s/g, '\u00a0');
  const name = day(d) === day(new Date()) ? 'today' : day(d) === day(new Date(Date.now() + 864e5)) ? 'tomorrow' : at({weekday: 'long', day: 'numeric', month: 'long'});
  return 'by ' + (/^11:59/.test(time) && at({hour: 'numeric', hour12: false}) === '23' || left < -24 ? name : name + ', ' + time);
}
function whenLine(s) {
  if (s.cannot) return 'You said you can\'t. It stays here until someone else takes it.';
  if (!s.due) return 'With you ' + since(s.since) + '. Nobody has named a day.';
  return (s.due * 1000 < Date.now() ? 'Late. It was needed ' : 'Needed ') + byWhen(s.due) + '.';
}
function workSlip(s) {
  const step = '/cases/' + s.case_id + '/steps/' + s.step, about = () => el('p', '', titleOf(s)), simple = s.finish && s.finish.simple;
  const otherDay = button('', () => askFor({title: s.due ? 'Which day instead?' : 'Which day will it be done?', about: about(),
    fields: [{name: 'day', label: 'Day', kind: 'date', required: true, from_today: true}, {name: 'reason', label: 'Why', kind: 'long', max: 500, aside: s.due ? ', needed if it is later than before' : ''}],
    action: 'Send', send: v => call('POST', step + '/new-date', v), done: 'Your day is saved. Whoever asked for this hears it.'}), s.due ? 'Another day' : 'Name a day');
  const cannot = !s.cannot && button('', () => askFor({title: 'What is in the way?', about: about(), fields: [{name: 'reason', label: 'Say why', kind: 'long', max: 500, required: true}],
    action: 'Send', stamp: 'Can\'t', send: v => call('POST', step + '/cannot', v), done: 'Whoever asked for this hears it now.'}), 'I can\'t');
  return {body: [el('h2', '', titleOf(s)), s.why && el('p', '', niceDates(s.why)), proofPart(s), proofsPart(s), more(facts(s.facts)), el('p', '', whenLine(s)), org && org.colleagues.length > 1 && button('link', () => handOn(s, step), 'Give it to someone else'), talkPart(s), askLink(s),
    !simple && el('p', '', inTurn() ? 'This one needs a longer answer. Open it on your own phone.' : 'This one needs a longer answer. Open it in the full list below.')],
  stub: [simple && button('yes', () => missing(s.proof, sending.has(stepOf(s))) ? say(missing(s.proof, sending.has(stepOf(s)))) : askFor({title: 'Finish this?', about: el('p', '', titleOf(s)),
    fields: s.finish.fields.map(f => ({...f, label: words(f.name)})), action: 'Done', stamp: 'Done',
    send: v => call('POST', step + '/finish', {output: v}), done: 'Done. It moves on by itself.'}), 'Done'), otherDay, cannot]};
}
function readAloud(text) {
  speechSynthesis.cancel();
  speechSynthesis.speak(Object.assign(new SpeechSynthesisUtterance(text), {lang: 'en-IN'}));
}
function nextSlip(d) {
  const line = queue(d), first = line[0], more = line.length - 1;
  const label = first && first.kind === 'answer' ? 'Someone waits for your answer' : first && first.kind === 'question' ? who(first.x.asker) + ' asks you' : 'Next for you';
  const text = first ? (first.kind === 'question' ? first.x.words : (first.kind === 'answer' ? slipTitle : titleOf)(first.x)) + (first.kind === 'answer' && first.x.facts.amount > 0 ? '. ' + first.x.facts.amount + ' rupees' : '') + (first.kind === 'work' && first.x.proof ? '. ' + pointsLeft(first.x.proof).map(x => x.text).join('. ') : '') : 'Nothing needs you now';
  const read = 'speechSynthesis' in window && button('', () => readAloud(label + '. ' + text), icon('volume-2'));
  if (read) read.setAttribute('aria-label', 'Read it to me');
  const {body, stub} = first ? {answer: answerSlip, question: questionSlip, work: workSlip}[first.kind](first.x) : {body: [el('h2', '', text), el('p', '', 'When something does, it shows here.')], stub: null};
  const slip = el('article', 'slip' + (!stub ? ' bare' : stub.filter(Boolean).length > 2 ? ' three' : ''), el('div', 'body', el('div', 'top', el('p', '', label), read), ...body), stub && el('div', 'stub', ...stub));
  slip.id = 'slip';
  return el('section', '', el('div', 'pile' + (more > 1 ? ' many' : more > 0 ? ' two' : ''), slip), more > 0 && el('p', 'after', more + ' more after this'));
}
// The answer is written over the request and the request leaves, so it is clear which one was answered.
async function stamp(text) {
  const slip = $('slip');
  if (!slip) return;
  slip.append(el('div', 'stamp', el('b', '', text)));
  slip.classList.add('gone');
  const at = slip.getBoundingClientRect(); answeredAt = performance.now() / 1000; spark(at.left + at.width / 2, Math.min(innerHeight - 80, at.top + at.height / 2), 32, 170);
  await new Promise(r => setTimeout(r, 800));
}

// ---------------------------------------------------------------- asking for something

const formIcon = f => f.fields.some(x => x.kind === 'date') ? 'calendar' : f.fields.some(x => x.kind === 'money') ? 'wallet' : 'hand-helping';
function askButton(f) {
  const reader = (f.decides || []).length ? people(f.decides) + (f.private ? ' and the owner read this. Nobody else.' : ' decides this.') : 'Your company rules pick who decides.';
  return button('', () => askFor({title: f.title, fields: f.fields, action: 'Send', about: el('p', 'mute', reader),
    send: (values, once) => call('POST', '/app/submit', {door: f.door, values, submission_id: once}), done: 'Sent. You will hear back here.'}), icon(formIcon(f)), f.title);
}
// The stub of a slip this person sent: what came of it, and who has it.
function askedLine(a) {
  const answered = a.answer || null, no = a.state === 'refused' || (answered && !answered.yes), yes = !no && (a.state === 'approved' || Boolean(answered));
  const mark = no ? 'No' : yes ? 'Yes' : {working: 'On its way', waiting: 'Waiting', finished: 'Done', stuck: 'Held up', cancelled: 'Stopped'}[a.state] || words(a.state);
  const more = answered ? who(answered.by) + (answered.note ? ': ' + answered.note : '') : a.state === 'waiting' && (a.with || []).length ? 'With ' + people(a.with) + (a.since ? ' ' + since(a.since) : '')
    : a.state === 'stuck' ? 'The owner can see it.' : '';
  const line = stub(mark, yes || a.state === 'finished' && !no ? ' yes' : no ? '' : ' wait', titleOf(a), more);
  if (a.flow === 'quick_job' && a.state === 'waiting') line.lastChild.append(button('link', () => howFar(a), 'How far is it?'));
  return line;
}
function stub(mark, look, title, more) {
  return el('li', '', el('div', 'mark' + look, mark), el('div', '', el('b', '', title), more && el('span', '', more)));
}

// ---------------------------------------------------------------- what came back

const ENDINGS = {yes: ['Yes', ' yes'], no: ['No', ''], done: ['Done', ' yes'], cancelled: ['Stopped', ''], held_up: ['Held up', ' wait'],
  passed_on: ['Still waiting', ' wait'], no_answer: ['No answer', ' wait'], new_date: ['New day', ' wait'], cannot: ['Can\'t', ''], late: ['Late', '']};
function newsLine(n) {
  const [mark, look] = ENDINGS[n.what] || [words(n.what), ' wait'], by = who(n.by);
  const more = {new_date: n.day ? niceDates((by ? by + ' will do it by ' : 'It will be done by ') + n.day) + (n.note ? ': ' + n.note : '') : by, late: (by || 'Nobody') + ' has not said when it will be done.', passed_on: 'Nobody answered in time, so someone else was asked.', no_answer: 'Nobody answered in time.', held_up: 'The owner can see it.'}[n.what]
    || (by && n.note ? by + ': ' + n.note : by || n.note);
  return stub(mark, look, titleOf(n), more);
}
// Only the newest word about each request, and it stays here until the person says they have read it.
const latest = news => news.filter((n, i) => news.findIndex(x => x.case_id === n.case_id) === i);
const AT_ONCE = 5;
function cameBack(news, answered) {
  const heard = answered.slice(0, AT_ONCE), lines = latest(news), shown = lines.slice(0, AT_ONCE - heard.length), more = lines.length + answered.length - shown.length - heard.length, cases = new Set(shown.map(n => n.case_id));
  const read = button('btn', async () => {
    read.disabled = true;
    try { if (shown.length) await call('POST', '/news/seen', {ids: news.filter(n => cases.has(n.case_id)).map(n => n.id)}); if (heard.length) await call('POST', '/questions/seen', {ids: heard.map(q => q.id)}); await load(); } catch (err) { read.disabled = false; say(sentence(err.message)); }
  }, 'Got it');
  return el('section', 'back', el('h2', '', 'What came back'), el('ul', 'stubs', ...heard.map(answeredLine), ...shown.map(newsLine)), more > 0 && el('p', 'after', more + ' more after these'), read);
}

// ---------------------------------------------------------------- the page

let half = 0; // the Work page: 0 is my work, 1 is learning
function workView(d) {
  const top = !inTurn() && tabs(['My work', 'Learning'], half, i => { half = i; draw(); });
  if (half) return [top, ...learningView(d.lessons)];
  const news = d.news || [], q = d.questions || {answered: [], mine: []}, told = new Set(latest(news).slice(0, AT_ONCE - Math.min(q.answered.length, AT_ONCE)).map(n => n.case_id)), asked = (d.asked || []).filter(a => !told.has(a.case_id));
  const out = [top, workTop(d), nextSlip(d)].filter(Boolean), older = (d.more && d.more.asked) || 0, all = el('a', '', 'Open the full list');
  all.href = '/app'; all.onclick = e => { e.preventDefault(); fullList(); };
  if (news.length || q.answered.length) out.push(cameBack(news, q.answered));
  if (q.mine.length) out.push(waitingFor(q.mine));
  if (d.sheet) out.push(daySheet(d.sheet));
  out.push(designsPart(d.designs));
  out.push(handOutPart(d));
  if (d.forms.length) out.push(el('section', 'asks', el('h2', '', 'Ask for something'), ...d.forms.map(askButton)));
  if (asked.length) out.push(el('section', '', el('h2', '', 'What you asked for'), el('ul', 'stubs', ...asked.map(askedLine)), older > 0 && !inTurn() && el('p', 'after', older + ' older ones are in the full list.')));
  if (!inTurn()) out.push(el('p', 'all', all));
  return out.filter(Boolean);
}
function go(id) { leaveRoom(); view = id; draw(); scrollTo(0, 0); if (id === 'work' || id === 'analytics') newDays(); }
// The days are counted from weeks of the record, so they are asked for only when someone looks, or has done something.
async function newDays() {
  const asked = key, days = await call('GET', '/days').catch(() => null);
  if (asked === key && now && days) { now.days = days; draw(); }
}
function draw() {
  if (drawnDay !== new Date().getDay()) layLook();
  if (placeKey && !key) return drawPlace();
  if (side === 'personal' && !atDoor) return drawOwn();
  const inside = Boolean(key && now && !atDoor);
  $('cross').hidden = atDoor || !(inside ? mayCross() : ownKey); $('cross').textContent = 'Personal'; $('leave').textContent = 'Sign out';
  $('login').hidden = inside || Boolean(atDoor); $('door').hidden = !atDoor; if (atDoor && $('door').firstChild !== atDoor) $('door').replaceChildren(atDoor); $('nav').hidden = !inside || inTurn(); $('leave').hidden = !inside; $('view').hidden = !inside;
  drawBrand(); $('title').textContent = inside && inTurn() ? turnName() || 'Your work' : inside ? VIEWS.find(v => v[0] === view)[1] : 'Your work';
  if (!inside) { shown = ''; $('view').replaceChildren(); $('tabs').replaceChildren(); return; }
  const state = view === 'chats' && room ? 'room ' + room.id : view + JSON.stringify([now, org, half, inServer, daysOf, topic, drawnDay]), waits = {organisation: orgCount(org), chats: unread(now.rooms)};
  drawTabs(waits);
  if (state === shown) return;
  shown = state;
  $('view').replaceChildren(...(view === 'work' ? workView(now) : view === 'organisation' ? organisationView(org) : view === 'chats' ? (room ? room.view : chatsView(now.rooms)) : view === 'analytics' ? analyticsView(now.days) : newsView(now.stories)));
}
function drawOwn() {
  $('login').hidden = $('door').hidden = true; $('nav').hidden = $('view').hidden = $('cross').hidden = false; $('leave').hidden = !own; $('leave').textContent = 'Settings'; $('cross').textContent = 'Work';
  drawBrand(); $('title').textContent = OWN_VIEWS.find(v => v[0] === view)[1];
  drawTabs({friends: own ? own.asking.length : 0});
  if (view === 'share' && shown.startsWith('personal share') && sharing.words && document.activeElement.tagName === 'TEXTAREA') return; // someone is writing: what is new shows afterwards
  const state = 'personal ' + view + JSON.stringify([own, ownKey, drawnDay]);
  if (state === shown) return;
  shown = state; $('view').replaceChildren(...ownView());
}
// Apart from the page, so that a new message changes its number while someone is typing.
let tabsAt = '';
const barOf = which => { const all = which === 'work' ? VIEWS : OWN_VIEWS, [p, q, r, s] = lookFor(which).tabs; return [p, q, all[2][0], r, s].map(id => all.find(v => v[0] === id)); };
function drawTabs(waits) {
  const state = side + view + JSON.stringify([waits, drawnDay, hue.page]);
  if (state === tabsAt && $('tabs').firstChild) return;
  tabsAt = state;
  $('tabs').replaceChildren(...barOf(side).map(([id, name], i) => {
    const b = button(i === 2 ? 'mid' : '', () => go(id), el('span', 'pic', icon(id)), waits[id] > 0 && el('b', '', waits[id]), el('span', 'word', name));
    if (id === view) b.setAttribute('aria-current', 'page');
    b.setAttribute('aria-label', name + (waits[id] ? ', ' + waits[id] + (id === 'chats' ? ' new' : ' waiting') : '') + (i === 2 ? '. Hold for ' + (side === 'work' ? 'Personal' : 'Work') : ''));
    if (i === 2) holdToCross(b);
    return b;
  }));
  // With very large text the five words do not fit, so only the button you are on keeps its word.
  $('nav').classList.remove('tight');
  $('nav').classList.toggle('tight', [...$('tabs').querySelectorAll('.word')].some(s => s.offsetWidth > s.parentElement.clientWidth));
}
// Nothing of one person stays for the next one on the same phone, not even hidden in the page.
function clearOut() { scenes.clear(); now = org = looks = trying = null; ownLook = {}; room = null; half = daysOf = 0; lookedFor = ''; drafts.clear(); inServer = ''; own = null; ticks.clear(); sending.clear(); sent.clear(); Object.assign(sharing, freshShare()); topic = 0; side = 'work'; layLook(); view = 'work'; shown = ''; dropFiles(); closeSheet(); $('sheet').replaceChildren(); if ('speechSynthesis' in window) speechSynthesis.cancel(); }
function leave(text) { if (!ownPhone()) sessionStorage.removeItem('personal'); forget(key); key = ''; findOwn(); clearOut(); draw(); say(text); }
async function load(days = true) {
  if (!key || atDoor) return draw();
  const asked = key, began = Date.now();
  if (!now || drawnDay !== new Date().getDay()) days = true;
  try {
    const [d, back, o] = await Promise.all([call('GET', '/app/data'), call('GET', '/news?unseen=1').catch(() => ({news: []})), organisation().catch(() => null)]);
    d.news = back.news; keepTicks(d, began);
    d.questions = o && o.staff ? await call('GET', '/questions').catch(() => null) : null;
    await besides(d);
    const get = path => inTurn() ? null : call('GET', path).catch(() => null); // a shared phone opens only one's own work
    const [rooms, lessons, counted, stories, personal, listener, repeats, l] = await Promise.all([get('/rooms'), get('/learning'), days && get('/days'), get('/stories'), get('/personal'), days && get('/listener'), days && get('/repeats'), call('GET', '/look').catch(() => null)]);
    Object.assign(d, {rooms, lessons, stories, personal, listener: listener || (now && now.listener), repeats: repeats ? repeats.repeats : now && now.repeats});
    d.sheet = o && leads(o.me) ? await call('GET', '/day-sheet').catch(() => null) : null;
    d.designs = o && leads(o.me) ? await call('GET', '/designs').catch(() => null) : null;
    if (asked !== key) return;
    d.days = counted || (now && now.days); now = d; org = o || org; tookLooks(l); draw();
    if (d.sheet && view === 'work') sheetRead();
  } catch (err) {
    if (asked !== key) return;
    if (placeKey) { if (!now) endTurn('No connection. Try again.'); else say(trouble(err)); return; }
    if (err.status === 401) leave('That doesn\'t sign you in any more. Ask for a new code.');
    else say(err.status ? sentence(err.message) : 'No connection. This may be out of date.');
    if (!now) draw();
  }
}
