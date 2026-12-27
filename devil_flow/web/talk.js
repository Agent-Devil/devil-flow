// What belongs to a request besides the request: questions between two people (questions.py), what it came from
// (originals.py), and the phone's lock for a yes to money (lock.py).

// Only the slip on top shows these, so they are fetched for that one request.
async function besides(d) {
  const top = queue(d)[0], id = top && top.x.case_id;
  if (!id) return;
  const [q, o] = await Promise.all([call('GET', '/cases/' + id + '/questions').catch(() => null), top.kind === 'answer' ? call('GET', '/cases/' + id + '/originals').catch(() => null) : null]);
  top.x.talk = q ? q.questions.filter(x => x.state !== 'withdrawn' && x.words && x.id !== top.x.id) : [];
  top.x.originals = o && o.originals; // null: they could not be read, so nobody can say yes for them
}

// ---------------------------------------------------------------- questions

const isMe = p => Boolean(org && p && p.id === org.me.user_id);
function talkPart(x) {
  if (!x.talk || !x.talk.length) return null;
  const said = {open: 'No answer yet.', closed: 'It was not answered.', elsewhere: 'Answered face to face.', not_me: 'Someone else has to answer this.'};
  return el('div', 'talk', ...x.talk.slice(-3).flatMap(q => [el('p', '', el('b', '', (isMe(q.asker) ? 'You' : who(q.asker)) + ' asked ' + (isMe(q.to) ? 'you' : who(q.to)) + ': '), q.words),
    el('p', '', q.state === 'answered' ? el('b', '', (isMe(q.to) ? 'You' : who(q.to)) + ': ') : null, q.state === 'answered' ? q.answer || 'The answer was taken back.' : said[q.state])]));
}
async function askAbout(x) {
  const asked = key;
  try {
    const {people: list} = await call('GET', '/cases/' + x.case_id + '/people'), pick = choices({colleagues: list});
    if (asked !== key) return;
    if (!list.length) return say('Nobody else can see this one.');
    askFor({title: 'Ask a question', about: el('p', '', titleOf(x)), fields: [{name: 'to', label: 'Ask', kind: 'choice', options: pick.labels, value: pick.labels.length === 1 ? pick.labels[0] : null, required: true}, {name: 'words', label: 'Your question', kind: 'long', max: 1000, required: true}],
      action: 'Ask', send: v => call('POST', '/cases/' + x.case_id + '/questions', {to: pick.id(v.to), words: v.words}), done: 'Asked. The answer comes back here.'});
  } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
}
const askLink = x => org && org.staff && button('link', () => askAbout(x), 'Ask a question about this');
function questionSlip(q) {
  const to = '/questions/' + q.id, about = () => el('p', '', el('b', '', who(q.asker) + ': '), q.words);
  return {body: [el('h2', '', q.words), q.title && el('p', '', 'About: ' + titleOf(q)), talkPart(q), q.later && el('p', '', 'You said you would answer ' + byWhen(q.later) + '.'),
    button('link', () => askFor({title: 'Already told them?', about: about(), fields: [], action: 'Yes', stamp: 'Told', send: () => call('POST', to + '/answer', {elsewhere: true}), done: 'Good. ' + who(q.asker) + ' sees that you told them.'}), 'I told them already')],
  stub: [button('yes', () => askFor({title: 'Your answer', about: about(), fields: [{name: 'words', label: 'Answer', kind: 'long', max: 1000, required: true}], action: 'Send', stamp: 'Told',
    send: v => call('POST', to + '/answer', v), done: 'Sent to ' + who(q.asker) + '.'}), 'Answer'),
  button('', () => askFor({title: 'When will you answer?', about: about(), fields: [{name: 'day', label: 'Day, at most a week from now', kind: 'date', required: true, from_today: true}], action: 'Send',
    send: v => call('POST', to + '/later', v), done: who(q.asker) + ' sees which day.'}), 'Later'),
  button('', () => askFor({title: 'Not yours to answer?', about: about(), fields: [], action: 'Not me', stamp: 'Not me', send: () => call('POST', to + '/not-me'), done: who(q.asker) + ' can ask someone else now.'}), 'Not me')]};
}
function answeredLine(q) {
  const by = who(q.to);
  return {answered: () => stub('Answer', ' yes', q.words, by + ': ' + q.answer), elsewhere: () => stub('Told', ' yes', q.words, by + ' says they told you already.'),
    not_me: () => stub('Not me', '', q.words, by + ' can\'t answer this. Ask someone else.')}[q.state]();
}
function waitingFor(list) {
  return el('section', 'today', el('h2', '', 'Your questions'), el('ul', 'stubs', ...list.map(q => {
    const li = el('li'), text = q.old ? 'With ' + who(q.to) + '. Do you still need this?' : q.later ? who(q.to) + ' will answer ' + byWhen(q.later) : 'With ' + who(q.to) + ' ' + since(q.asked_at);
    li.append(button('', () => sheet(q.words, el('p', 'mute', text),
      (q.late || q.old) && button('btn', () => { closeSheet(); act(() => call('POST', '/questions/' + q.id + '/again'), 'Asked again.'); }, 'Ask again'),
      button('btn', () => { closeSheet(); act(() => call('POST', '/questions/' + q.id + '/withdraw'), 'Taken back.'); }, 'Take it back'), button('btn main', closeSheet, 'Close')),
    el('div', 'mark' + (q.late ? '' : ' wait'), q.late ? 'Late' : 'Asked'), el('div', '', el('b', '', q.words), el('span', '', text))));
    return li;
  })));
}

// ---------------------------------------------------------------- what a request came from

const files = new Map(), onScreen = new Set(); // id -> address of the file in this browser; the ids that were really shown
async function fileOf(o) {
  if (!files.has(o.id)) {
    const asked = key, r = await fetch('/originals/' + o.id, {headers: {Authorization: 'Bearer ' + key}});
    if (!r.ok) throw new Error('This can\'t be shown.');
    const file = await r.blob();
    if (asked !== key) throw new Error('Someone else is signed in now.');
    files.set(o.id, URL.createObjectURL(file));
  }
  return files.get(o.id);
}
function dropFiles() { for (const url of files.values()) URL.revokeObjectURL(url); files.clear(); onScreen.clear(); }
function originalsPart(list) {
  if (list === null) return el('p', 'warn', icon('triangle-alert'), el('span', '', 'What this came from could not be loaded.'));
  if (!list || !list.length) return null;
  return el('div', 'came', el('b', '', 'What it came from'), ...list.map(o => {
    const from = who(o.by) + ', ' + since(o.at).replace('since ', '');
    if (o.erased_at) return el('p', '', 'Something from ' + who(o.by) + ' was erased' + (o.erased_by ? ' by ' + who(o.erased_by) : '') + '.');
    const box = el('figure', '', o.words && el('blockquote', '', o.words), el('figcaption', '', from)), fail = () => box.prepend(el('p', '', 'This could not be shown. Look again before you answer.'));
    if (o.kind === 'picture') { const img = el('img'); img.alt = 'Photo from ' + who(o.by); img.onload = () => onScreen.add(o.id); img.onerror = () => { img.remove(); fail(); }; fileOf(o).then(u => { img.src = u; box.prepend(img); }, fail); }
    if (o.kind === 'sound') { const a = el('audio'); a.controls = true; fileOf(o).then(u => { a.src = u; box.prepend(a); onScreen.add(o.id); }, fail); }
    if (o.kind === 'pdf') { const a = el('a', '', 'Open the PDF'); a.download = 'from-' + who(o.by) + '.pdf'; fileOf(o).then(u => { a.href = u; box.prepend(a); onScreen.add(o.id); }, fail); }
    return box;
  }));
}
// The yes is for what was on the slip. The server refuses it when something was added or taken away since.
// So the yes waits until everything is really there.
function notShown(a) {
  const missing = a.originals === null || (a.originals || []).some(o => !o.erased_at && ['picture', 'sound', 'pdf'].includes(o.kind) && !onScreen.has(o.id));
  if (missing) { shown = ''; load(); }
  return missing ? 'Not everything it came from is shown yet. Wait a moment, then press Yes again.' : '';
}
const shownOriginals = a => (a.originals || []).filter(o => !o.erased_at).map(o => o.id);

// ---------------------------------------------------------------- the phone's lock

const stopped = text => Object.assign(new Error(text), {status: 0, told: text});
async function openLock(body) {
  const question = await call('POST', '/locks/question', body);
  try { return await phoneLock.answer(question); } catch (err) { throw stopped('Nothing was sent, because your phone\'s lock did not open.'); }
}
const hasLock = () => Boolean(org && org.locks.locks.some(k => k.counts));
// Only the made-up company waits less than a day (demo_login.py).
const lockWait = usual => org && org.locks.waits < 3600 ? 'after a minute, because this company is made up' : usual;
async function makeLock() {
  if (!phoneLock.can()) return say('This browser can\'t use the lock. Try the browser of your phone.');
  try {
    const made = await phoneLock.make(await call('POST', '/locks/new', {})), proof = hasLock() ? await openLock({for: 'older'}) : undefined;
    await call('POST', '/locks', {...made, proof});
    await load();
    hush(false);
    say(proof ? 'This phone\'s lock is set up.' : 'Set up. It counts ' + lockWait('from tomorrow') + '.');
  } catch (err) { say(err.status ? sentence(err.message) : err.told || 'The lock was not set up. Please try again.'); }
}
// A lock made or removed in this person's name. Each device keeps for itself what was tapped away on it: whoever is
// signed in as them somewhere else can't make this disappear here.
function heard() { try { return JSON.parse(localStorage.getItem('locks')) || []; } catch (err) { return []; } }
const unheard = o => (o.me.new_locks || []).filter(k => !heard().includes(k.id));
function hear(k) { if (k) localStorage.setItem('locks', JSON.stringify([...heard(), k.id].slice(-50))); shown = ''; draw(); }
// What was just done on this device itself is no news here.
const hush = removed => hear(unheard(org).find(k => k.removed === removed));
function lockNotice(k, o) {
  // The notice comes from the log, which doesn't say which lock it was. The name and the moment do.
  const lock = k.removed ? null : o.locks.locks.filter(x => x.name === k.name && Math.abs(x.created_at - k.at) < 5)[0];
  const next = o.devices.some(d => !d.this) ? 'Sign out the phones below that aren\'t yours.' : 'Tell the owner that somebody else can sign in as you.';
  return el('div', 'notice', el('p', '', el('b', '', k.removed ? 'A phone\'s lock was removed.' : 'A phone\'s lock was set up in your name.')),
    el('p', '', words(k.name || 'a phone') + ', ' + since(k.at).replace('since ', '') + '.' + (lock ? ' It can say yes to money for you.' : '')),
    el('div', 'row', button('btn', async () => {
      if (lock) {
        try { await call('POST', '/locks/' + lock.id + '/remove'); await load(); } catch (err) { return say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
        hush(true);
      }
      hear(k);
      say((lock ? 'That lock is gone. ' : '') + next);
    }, 'That wasn\'t me'), button('btn', () => hear(k), 'That was me')));
}
function lockNeeded() {
  const soon = org && org.locks.locks[0];
  return [el('p', '', soon ? 'A yes to this needs your phone\'s lock, and yours counts ' + lockWait('from ' + dayOf(soon.counts_from)) + '. Until then somebody else has to say yes.'
    : 'A yes to this needs your phone\'s lock: your fingerprint, face or PIN. A new lock counts ' + lockWait('after a day') + (org && org.locks.waits < 3600 ? '.' : ', so that nobody can make one in your name unseen.')),
  !soon && button('link', makeLock, 'Set up this phone\'s lock')];
}
function lockPart(o) {
  const {locks, from_amount: from} = o.locks, boss = o.me.role === 'owner';
  return el('section', '', el('h2', '', 'Your phone\'s lock'), el('p', 'mute', from === 0 ? 'Every yes to money asks for your fingerprint, face or PIN.' : from ? 'A yes to ' + rupees(from) + ' or more asks for your fingerprint, face or PIN.' : 'Asks for your fingerprint, face or PIN when a yes needs it.'),
    el('ul', 'rows', ...locks.map(k => row(words(k.name || 'a phone'), k.counts ? 'Set up' : 'Counts ' + lockWait('from ' + dayOf(k.counts_from)),
      button('btn', () => askFor({title: 'Remove this lock?', about: el('p', '', 'You need another one before you can say yes to money again.'), fields: [], action: 'Remove', send: () => call('POST', '/locks/' + k.id + '/remove'), after: async () => { await load(); hush(true); say('Removed.'); }}), 'Remove')))),
    button('btn', makeLock, locks.length ? 'Set up another lock' : 'Set up this phone\'s lock'),
    boss && button('btn', hasLock() ? () => askFor({title: 'From which amount?', about: el('p', '', 'From here on every yes in your company asks for the phone\'s lock. Leave it empty to switch this off.'),
      fields: [{name: 'amount', label: 'Amount in rupees', kind: 'money', value: from}], action: 'Save',
      send: async v => call('POST', '/locks/money', {from_amount: v.amount ? amount(v.amount) : null, lock: await openLock({for: 'money'})}), done: 'Saved.'})
      : () => say('Set up your own lock first. It counts ' + lockWait('after a day') + '.'), 'When the company asks for it'));
}
