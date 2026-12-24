// A job for a colleague from one sentence (jobs.py), and jobs that come back (repeats.py). The server reads the sentence
// and starts nothing. What it read is shown as a form, next to the sentence, and only the button at its end hands it out.

const jobsOn = () => Boolean(now && now.listener && now.listener.jobs);
const usable = x => Boolean(x && x.available && x.on && x.left > 0);
const newId = () => crypto.randomUUID ? crypto.randomUUID() : Date.now() + '-' + Math.random().toString(36).slice(2);
const trouble = err => err.status ? sentence(err.message) : err.told || 'No connection. Try again when you are online.';
const warning = text => el('p', 'warn', icon('triangle-alert'), el('span', '', text));
const WEEK = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const listed = names => names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names.at(-1);
const nth = n => n + (n % 100 > 10 && n % 100 < 14 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th');
const oftenText = o => o.month ? o.month === 31 ? 'on the last day of every month' : 'on the ' + nth(o.month) + ' of every month' : o.week.length === 7 ? 'every day' : 'every ' + listed(o.week.map(i => WEEK[i]));
const minuteText = m => (Math.floor(m / 60) % 12 || 12) + (m % 60 ? ':' + String(m % 60).padStart(2, '0') : '') + (m < 720 ? '\u00a0am' : '\u00a0pm');
const onClock = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');

function handOutPart(d) {
  if (!jobsOn()) return null;
  const list = (d.repeats || []).filter(r => r.stopped !== 'stopped');
  const text = r => (r.stopped ? 'Stopped, because one of you can\'t do it any more. It was with ' + who(r.who) : who(r.who) + ', ' + oftenText(r.often) + (r.minute === null ? '' : ' by ' + minuteText(r.minute)) + (asksFor(r) ? ', with ' + asksFor(r) : '')) + '.' + (r.next ? ' Next on ' + niceDates(r.next) + '.' : '');
  return el('section', '', el('h2', '', 'Hand out work'), el('div', 'asks', button('', () => jobSheet(), icon('send'), 'Give someone a job')),
    list.length > 0 && el('h3', 'again', 'Jobs that come back'), list.length > 0 && el('ul', 'rows', ...list.map(r => row(r.what, text(r), r.may_stop && button('btn', () => askFor({title: 'Stop this job?', about: el('p', '', r.what), fields: [], action: 'Stop it',
      send: () => call('POST', '/repeats/' + r.id + '/stop'), done: 'It won\'t come back. One that is already with them stays.'}), 'Stop')))));
}

// ---------------------------------------------------------------- saying it

function jobSheet(words_ = '') {
  const asked = key, box = el('textarea'), wrong = el('div'), go = el('button', 'btn main', 'Next'), voice = now.listener.voice, talk = usable(voice) && canRecord() && button('btn', () => record(), 'Say it instead');
  let tape = null;
  box.rows = 3; box.maxLength = 2000; box.value = words_; box.placeholder = 'Ravi, send the new photos to the shop by Friday';
  wrong.setAttribute('role', 'alert');
  const stop = err => { wrong.replaceChildren(warning(trouble(err))); go.disabled = false; if (talk) { talk.disabled = false; talk.textContent = 'Say it instead'; } };
  const read = async (body, said) => {
    go.disabled = true; if (talk) talk.disabled = true; wrong.replaceChildren();
    try { const got = await call('POST', '/jobs/read', {...body, points: true}); if (asked === key && form.isConnected) draftSheet(got, {words: got.heard || said}); } catch (err) { stop(err); }
  };
  const record = async () => {
    if (tape) { talk.disabled = true; talk.textContent = 'One moment'; return tape.stop(); }
    wrong.replaceChildren(); talk.disabled = go.disabled = true;
    try {
      tape = await recorder();
      if (!form.isConnected) return tape.drop(); // closed while the phone was still asking for the microphone
      talk.textContent = 'Stop, I\'m done'; talk.disabled = false;
      const sound = await tape.sound; tape = null;
      if (asked === key && form.isConnected) await read({sound}, '');
    } catch (err) { tape = null; stop(err); }
  };
  const form = el('form', '', el('label', '', 'Who should do what, and until when?', box), wrong, el('div', 'row', button('btn', closeSheet, 'Go back'), go), talk, talk && el('p', 'mute', 'Up to 28 seconds. The recording goes to a speech service to be written down. We don\'t keep it.'));
  form.onsubmit = e => { e.preventDefault(); const text = box.value.trim(); if (!text) return box.focus(); read({words: text}, text); };
  sheet('Give someone a job', el('p', 'mute', 'You check it on the next page before it goes out. A list below the sentence, one line each, becomes points to tick.'), form);
  $('sheet').addEventListener('close', () => { if (tape) tape.drop(); }, {once: true});
  box.focus();
}
// From a message in a room. Whoever isn't in the room would read words from it, so the page says so.
async function jobFrom(m) {
  const here = room, asked = key;
  try {
    const [got, inside] = await Promise.all([call('POST', '/jobs/read', {room_id: here.id, n: m.n, points: true}), call('GET', '/rooms/' + here.id + '/people').catch(() => null)]);
    if (asked === key) draftSheet(got, {words: m.words, room: here.name, inside: inside && new Set(inside.people.map(p => p.person.id))});
  } catch (err) { closeSheet(); say(trouble(err)); }
}

// ---------------------------------------------------------------- checking it

function draftSheet(got, from, at = 0) {
  const d = got.drafts[at] || {who: null, maybe: [], what: from.words.slice(0, 500), due_at: null, often: null, minute: null, said: from.words, money: false, outside: false, unsure: ['who']}, many = got.drafts.length;
  const next = () => { if (at + 1 < many) draftSheet(got, from, at + 1); else { closeSheet(); load(); } }, title = many > 1 ? 'Job ' + (at + 1) + ' of ' + many : 'Is this right?';
  const quote = el('blockquote', 'said-so', d.said), again = !at && button('btn', () => from.room ? closeSheet() : jobSheet(from.words), 'Go back'), skip = many > 1 && button('btn', next, at + 1 < many ? 'Leave this one out' : 'Leave it out');
  if (d.money) {
    const ask = now.forms.find(f => f.fields.some(x => x.kind === 'money'));
    return sheet(title, quote, warning('This is about paying, and that needs a yes first. So it can\'t be handed out as a job.'), ask && el('div', 'asks', askButton(ask)), el('div', 'row', again, skip));
  }
  const unsure = what => d.unsure.includes(what), pick = choices({colleagues: got.people}), who_ = el('select'), what = el('textarea'), wrong = el('div'), outside = el('div');
  who_.append(...['Choose', ...pick.labels].map((text, i) => { const o = el('option', '', i && got.people[i - 1].id === org.me.user_id ? 'Myself' : text); o.value = i ? got.people[i - 1].id : ''; return o; }));
  who_.value = d.who ? d.who.id : ''; what.rows = 2; what.maxLength = 500; what.value = d.what; wrong.setAttribute('role', 'alert'); outside.setAttribute('aria-live', 'polite');
  const when = whenPart(d), proof = proofForm(d), named = d.maybe.filter(p => got.people.some(x => x.id === p.id));
  const go = el('button', 'btn main'), nameOf = () => { const p = got.people.find(x => x.id === who_.value); return p && (p.id === org.me.user_id ? 'myself' : who(p)); };
  let id = newId(), sure = false;
  const fresh = () => {
    id = newId(); sure = false; wrong.replaceChildren();
    const p = who_.value, out = p && from.room && (from.inside ? !from.inside.has(p) : d.outside && d.who && d.who.id === p);
    outside.replaceChildren(...(out ? [warning(nameOf() + ' can\'t read ' + from.room + '. They will see what you write here.')] : []));
    go.textContent = p ? nameOf() === 'myself' ? 'Put it on my list' : 'Give it to ' + nameOf() : 'Give it';
  };
  const form = el('form', '', el('div', 'choice', el('label', '', 'Who does it', who_), unsure('who') && el('p', 'hint', named.length ? 'Who is meant?' : 'It isn\'t clear who should do this.'),
    named.length > 0 && el('div', 'seg', ...named.map(p => button('', () => { who_.value = p.id; fresh(); }, pick.labels[got.people.findIndex(x => x.id === p.id)]))), outside), el('label', '', 'What', what), when.box, proof.box, wrong, el('div', 'row', again, go), skip);
  const stop = text => { wrong.replaceChildren(warning(text)); go.disabled = false; };
  form.addEventListener('input', fresh); form.addEventListener('changed', fresh); form.noValidate = true;
  form.onsubmit = async e => {
    e.preventDefault();
    const asked = key, t = when.read(), text = what.value.trim(), p = who_.value;
    if (!p) { stop('Choose who should do this.'); return who_.focus(); }
    if (!text) { stop('Write what there is to do.'); return what.focus(); }
    if (t.wrong) return stop(t.wrong);
    if (unsure('when') && !t.often && !t.due_at && !sure) { stop('The sentence says something about time that I can\'t read. Choose a day, or press again to give it without one.'); sure = true; return; }
    go.disabled = true;
    const name = nameOf();
    try {
      const made = await (t.often ? call('POST', '/repeats', {who: p, what: text, often: t.often, minute: t.minute, ...proof.read(), send_id: id}) : call('POST', '/jobs', {who: p, what: text, due_at: t.due_at, ...proof.read(), send_id: id}));
      if (asked !== key) return;
      next(); say(name === 'myself' ? 'It is on your list.' : t.often ? name + ' gets it ' + oftenText(t.often) + '.' : name + ' has it now. You hear when it is done.');
      return made;
    } catch (err) { stop(err.status ? trouble(err) : 'No connection. Press again when you are online, it will not be sent twice.'); }
  };
  sheet(title, el('div', 'about-it', from.room && el('p', 'mute', 'From ' + from.room), quote, got.read_by === 'ai' && el('p', 'mute', 'Read by AI. Please check it.')), form);
  $('sheet').scrollTop = 0;
  fresh();
}
const weekDays = (week, changed) => el('div', 'seg week', ...WEEK.map((name, i) => {
  const b = button('', () => { if (!week.delete(i)) week.add(i); b.setAttribute('aria-pressed', week.has(i)); changed(); }, name.slice(0, 3));
  b.setAttribute('aria-pressed', week.has(i)); b.setAttribute('aria-label', name);
  return b;
}));
// Once, on days of the week, or on a day of the month. Days and times are India's, like everywhere on the server.
function whenPart(d) {
  let mode = !d.often ? 'once' : d.often.month ? 'month' : 'week';
  const week = new Set(d.often && d.often.week), make = (type, value) => { const i = el('input'); i.type = type; i.value = value; return i; };
  const due = d.due_at && new Date(d.due_at * 1000).toLocaleTimeString('en-GB', {timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit'});
  const day = make('date', d.due_at ? isoOf(d.due_at) : ''), time = make('time', d.often ? d.minute === null ? '' : onClock(d.minute) : due && due !== '23:59' ? due : ''), date = make('text', d.often && d.often.month || '');
  day.min = isoOf(Date.now() / 1000); date.inputMode = 'numeric'; date.maxLength = 2;
  const box = el('div', 'choice'), changed = () => box.dispatchEvent(new Event('changed', {bubbles: true})), pressed = (b, is) => { b.setAttribute('aria-pressed', is); return b; };
  const show = () => box.replaceChildren(el('h3', '', 'Until when'), d.unsure.includes('when') && el('p', 'hint', 'The sentence isn\'t clear about this.') || '',
    el('div', 'seg', ...[['once', 'Once'], ['week', 'Weekly'], ['month', 'Monthly']].map(([m, text]) => pressed(button('', () => { mode = m; show(); changed(); }, text), m === mode))),
    mode === 'month' ? el('label', '', 'Which day of the month, 1 to 31', date) : mode === 'week' && weekDays(week, changed) || '',
    el('div', 'pair', mode === 'once' && el('label', '', 'Day', day), el('label', '', mode === 'once' ? 'Time' : 'By what time', time)), el('p', 'hint', mode === 'once' ? 'Leave them empty if there is no hurry.' : 'Leave it empty for the end of the day.'));
  show();
  const read = () => {
    const minute = time.value ? Number(time.value.slice(0, 2)) * 60 + Number(time.value.slice(3, 5)) : null;
    if (mode === 'week') return week.size ? {often: {week: [...week].sort()}, minute} : {wrong: 'Choose at least one day of the week.'};
    if (mode === 'month') return /^\d{1,2}$/.test(date.value.trim()) && date.value >= 1 && date.value <= 31 ? {often: {month: Number(date.value)}, minute} : {wrong: 'Write a day of the month, from 1 to 31.'};
    if (!day.value) return time.value ? {wrong: 'Choose the day too.'} : {due_at: null};
    const due_at = new Date(day.value + 'T' + (time.value || '23:59:59') + '+05:30').getTime() / 1000;
    return due_at > Date.now() / 1000 ? {due_at} : {wrong: 'That time has passed. Choose a later one.'};
  };
  return {box, read};
}

// ---------------------------------------------------------------- the voice note: half a minute at most, as the speech service wants it

const RATE = 16000;
const canRecord = () => Boolean(window.MediaRecorder && window.OfflineAudioContext && navigator.mediaDevices);
async function recorder() {
  let mic;
  try { mic = await navigator.mediaDevices.getUserMedia({audio: true}); } catch (err) { throw stopped('The microphone is off, so please type.'); }
  const tape = new MediaRecorder(mic), parts = [], off = () => { clearTimeout(end); mic.getTracks().forEach(t => t.stop()); };
  let dropped = false;
  const sound = new Promise((yes, no) => {
    tape.ondataavailable = e => parts.push(e.data);
    tape.onstop = async () => {
      off();
      if (dropped) return no(stopped('Nothing was sent.'));
      try { yes(await asWave(new Blob(parts, {type: tape.mimeType}))); } catch (err) { no(stopped('I could not hear that. Please say it again or type.')); }
    };
  });
  const stop = () => { if (tape.state !== 'inactive') tape.stop(); }, end = setTimeout(stop, 28000);
  sound.catch(() => {});
  tape.start();
  return {sound, stop, drop: () => { dropped = true; stop(); }};
}
async function asWave(blob) {
  const ctx = new OfflineAudioContext(1, 1, RATE), heard_ = await ctx.decodeAudioData(await blob.arrayBuffer()), n = Math.min(29 * RATE, Math.ceil(heard_.duration * RATE));
  const one = new OfflineAudioContext(1, n, RATE), from = one.createBufferSource(); from.buffer = heard_; from.connect(one.destination); from.start();
  const wave_ = (await one.startRendering()).getChannelData(0), v = new DataView(new ArrayBuffer(44 + n * 2)), put = (at, s) => [...s].forEach((c, i) => v.setUint8(at + i, c.charCodeAt(0)));
  put(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); put(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, RATE, true); v.setUint32(28, RATE * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); put(36, 'data'); v.setUint32(40, n * 2, true);
  wave_.forEach((x, i) => v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, x)) * 32767, true));
  const bytes = new Uint8Array(v.buffer); let text = '';
  for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(text);
}

// ---------------------------------------------------------------- the owner's switch

function listenerPart(o) {
  const l = now && now.listener, parts = l ? [l.ai, l.voice] : [];
  if (o.me.role !== 'owner' || !parts.some(x => x.available)) return null;
  const on = parts[0].on;
  return el('section', '', el('h2', '', 'AI that reads along'), el('p', 'mute', 'When it is on, a sentence for a job, and a room\'s new messages when someone taps “Catch me up”, are sent to Claude, an AI by Anthropic. Voice notes go to a speech service. Nothing is sent by itself. When it is off, simple rules do it here.'),
    button('btn', () => askFor({title: on ? 'Switch it off?' : 'Switch it on?', about: on ? null : el('p', '', 'Tell your people first that an AI may read what they write in rooms.'), fields: [], action: on ? 'Switch it off' : 'Switch it on',
      send: () => call('POST', '/listener', {on: !on}), done: 'Saved.'}), on ? 'It is on. Switch it off' : 'It is off. Switch it on'));
}
