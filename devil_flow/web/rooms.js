// The Chats page: servers, their rooms and what is said in them (rooms.py), and how the owner sets them up.

let inServer = '', room = null; // room: the open one, with its messages
const FAR = 60; // pages of older messages that a jump may fetch
const CATCH = 4; // from so many unread messages on, the room offers to catch up
const drafts = new Map(); // what this person is writing, by room, until it is sent

const unreadIn = r => r.unread > 0 ? r.unread : 0;
const unread = d => d ? d.servers.reduce((n, s) => n + s.rooms.reduce((m, r) => m + unreadIn(r), 0), 0) : 0;
const clock = at => new Date(at * 1000).toLocaleTimeString('en-IN', {hour: 'numeric', minute: '2-digit'}).replace(/\s/g, '\u00a0');
const dayName = at => { const s = since(at).replace(/^since /, ''); return /\d:\d/.test(s) ? 'Today' : s[0].toUpperCase() + s.slice(1); };
const whenSaid = at => dayName(at) === 'Today' ? clock(at) : dayName(at);

function chatsView(d) {
  const boss = org && org.me.role === 'owner';
  if (!d) return [el('p', 'mute', 'Chats can\'t be shown right now.')];
  const setUp = boss && button('btn', serversSheet, d.servers.length ? 'Set up servers, rooms and roles' : 'Make the first server');
  if (!d.servers.length) return [el('section', '', el('h2', '', 'No rooms yet'), el('p', 'mute', boss ? 'A server is a place for a team, with rooms inside it. Make one, and choose who sees what.' : 'Your company\'s owner makes the rooms. Yours show here.'), setUp)];
  const s = d.servers.find(x => x.id === inServer) || d.servers[0];
  const rail = el('div', 'rail', ...d.servers.map((x, i) => { const b = button('', () => { inServer = x.id; draw(); }, serverPicture(x, i, 58), el('span', '', x.name), unread({servers: [x]}) > 0 && x !== s && el('span', 'mute', unread({servers: [x]}) + ' new')); b.setAttribute('aria-pressed', x === s); return b; }));
  return [button('seek', findSheet, icon('search'), 'Search'), d.servers.length > 1 && rail, el('section', 'first', el('h2', 'large', s.name), !s.rooms.length && el('p', 'mute', 'No room here is open to you.'), el('ul', 'lines', ...s.rooms.map(r => {
    const li = el('li'), last = r.last, n = unreadIn(r), said = !last ? 'Nothing said yet' : who(last.by) + ': ' + (last.words || 'sent a request');
    li.append(button('', () => openRoom(r, s), lightMark(n > 0),
      el('span', '', el('b', '', r.name), el('small', '', said)), el('span', 'side', n > 0 && el('b', '', n + ' new'), last && el('small', '', whenSaid(last.at)))));
    return li;
  }))), setUp].filter(Boolean);
}

// ---------------------------------------------------------------- one room

function openRoom(r, s) {
  const list = el('div', 'said'), words = el('textarea'), send = el('button', 'btn main', icon('send')), form = el('form', 'write'), older = button('link', () => earlier(), 'Show what was said before'), note = el('p', 'mute');
  const draft = drafts.get(r.id) || {words: '', sendId: '', about: null}; drafts.set(r.id, draft);
  room = {id: r.id, name: r.name, server: s.name, may: r.may_write, all: new Map(), last: 0, list, words, draft, older, note, mine: key, held: unreadIn(r) >= CATCH ? unreadIn(r) : 0};
  words.rows = 1; words.maxLength = 2000; words.value = draft.words; words.placeholder = 'Message'; words.setAttribute('aria-label', 'Your message');
  const grow = () => { words.style.height = 'auto'; words.style.height = Math.min(160, words.scrollHeight) + 'px'; };
  words.oninput = () => { draft.words = words.value; draft.sendId = ''; grow(); };
  words.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && matchMedia('(hover:hover)').matches) { e.preventDefault(); form.requestSubmit(); } };
  const chosen = el('p', 'chosen'); chosen.hidden = true; room.chosen = chosen;
  const link = button('plus', pickRequest, '+'); link.setAttribute('aria-label', 'Add one of your requests');
  send.setAttribute('aria-label', 'Send'); form.append(chosen, el('div', 'row', link, words, send)); older.hidden = true;
  form.onsubmit = async e => {
    e.preventDefault();
    const here = room, text = words.value.trim();
    if (!text && !draft.about) return words.focus();
    const sent = draft.sendId = draft.sendId || (crypto.randomUUID ? crypto.randomUUID() : Date.now() + '-' + Math.random().toString(36).slice(2));
    send.disabled = true;
    try {
      await call('POST', '/rooms/' + here.id + '/messages', {words: text || 'Please look at this.', send_id: sent, ...(draft.about ? {case_id: draft.about.case_id} : {})});
      if (draft.sendId === sent) { Object.assign(draft, {words: '', sendId: '', about: null}); if (room && room.draft === draft) { room.words.value = ''; room.words.style.height = 'auto'; showChosen(); } }
      if (room !== here) return;
      sparkFrom(send, 12, 70); letGo(here);
      await listen(true);
    } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Press Send again, it will not arrive twice.'); } finally { send.disabled = false; }
  };
  const bar = room.bar = room.held > 0 && el('div', 'catch', el('span', '', room.held + ' new messages'), button('btn', () => catchUp(), 'Catch me up'));
  room.view = [button('link', async () => { const read = leaveRoom(); shown = ''; draw(); scrollTo(0, 0); await read; load(); }, 'All rooms'), el('section', 'first', el('h2', 'large', r.name), button('link quiet', () => peopleOf(room), 'Who can read this?')), older, list, note, bar, r.may_write ? form : el('p', 'mute', 'You can read here. Writing is for others.')].filter(Boolean);
  shown = ''; draw(); showChosen(); if (draft.words) grow(); return listen(true);
}
function choose(x) { room.draft.about = x; room.draft.sendId = ''; showChosen(); }
function showChosen() { const x = room.draft.about; room.chosen.hidden = !x; room.chosen.replaceChildren(...(x ? [el('span', '', 'With: ' + titleOf(x)), button('link', () => choose(null), 'Take it off')] : [])); }
function pickRequest() {
  const seen = new Set(), all = [...now.mine, ...now.stuck, ...(now.asked || [])].filter(x => x.case_id && !seen.has(x.case_id) && seen.add(x.case_id)).slice(0, 30);
  sheet('Which request?', el('p', 'mute', 'Everyone in the room sees that you talk about one. Only those who may see it can read what it is.'), all.length ? el('ul', 'lines', ...all.map(x => { const li = el('li'); li.append(button('', () => { choose(x); closeSheet(); }, lightMark(false), el('span', '', el('b', '', titleOf(x))))); return li; })) : el('p', '', 'You have no requests now.'), button('btn', closeSheet, 'Close'));
}

const STATES = {waiting: 'Waiting for an answer', approved: 'Approved', refused: 'Refused', finished: 'Done', working: 'On its way', stuck: 'Held up', cancelled: 'Stopped'};
function aboutPart(a) {
  const mine = now.mine.find(x => x.case_id === a.case_id) || now.stuck.find(x => x.mine && x.case_id === a.case_id), state = STATES[a.state] || words(a.state || 'not known');
  return el('div', 'about', doneMark(['approved', 'finished'].includes(a.state)), el('div', '', el('b', '', a.title ? niceDates(a.title) : 'A request'), el('span', '', a.title ? state : 'You can\'t see what it is.'), mine && button('link', () => go('work'), 'It waits for you')));
}
function messageLine(m, before) {
  const box = [], next = !before || dayName(before.at) !== dayName(m.at);
  if (next) box.push(el('p', 'then', dayName(m.at)));
  if (m.deleted) { box.push(el('p', 'gone-words', (m.mine ? 'You' : who(m.by)) + ' deleted a message')); return box; }
  const about = m.about && aboutPart(m.about), at = el('small', '', clock(m.at) + (m.edited ? ', changed' : ''));
  const may = m.mine || jobsOn() || (org && org.me.role === 'owner');
  const change = may && button('dots', () => messageSheet(m), '\u2026'); if (change) change.setAttribute('aria-label', 'More about this message');
  if (m.mine) { const text = el('div', 'mine main', el('p', '', m.words)); box.push(el('div', 'from-me', text, about, el('div', 'under', at, change))); return box; }
  const same = !next && before && !before.mine && !before.deleted && before.by.id === m.by.id && m.at - before.at < 300;
  box.push(el('div', 'message' + (same ? ' same' : ''), same ? el('i') : face(m.by, 40), el('div', '', !same && el('b', '', who(m.by)), el('p', '', m.words), about, el('div', 'under', at, change))));
  return box;
}
function showSaid(toEnd) {
  const all = [...room.all.values()].sort((a, b) => a.n - b.n);
  room.list.replaceChildren(...all.flatMap((m, i) => { const box = messageLine(m, all[i - 1]); box.at(-1).dataset.n = m.n; return box; }));
  if (!all.length) room.list.replaceChildren(el('p', 'mute', room.may ? 'Nothing said yet. You can start.' : 'Nothing said yet.'));
  if (toEnd) scrollTo(0, document.documentElement.scrollHeight);
}
async function listen(toEnd) {
  const here = room;
  if (!here) return;
  if (here.busy) { here.again = here.again || toEnd; return; } // after sending: look once more when this look is over
  here.busy = true;
  try {
    const low = innerHeight + scrollY > document.documentElement.scrollHeight - 120, first = !here.last;
    let got, change = false;
    do {
      got = await call('GET', '/rooms/' + here.id + '/messages' + (here.last ? '?after=' + here.last : ''));
      if (room !== here || here.mine !== key) return;
      for (const m of got.messages) { here.all.set(m.id, m); change = true; }
      here.last = Math.max(here.last, got.last || 0);
      if (first) { here.older.hidden = !got.more; got.more = false; }
    } while (got.more);
    if (change || first) showSaid(toEnd || low);
    here.note.textContent = '';
    if (!here.held && !document.hidden && here.last > (here.read || got.read || 0)) { here.read = here.last; await call('POST', '/rooms/' + here.id + '/read', {n: here.last}); }
  } catch (err) {
    if (room === here && key) {
      if (err.status === 401) load();
      else if ([400, 403, 404].includes(err.status)) { drafts.delete(here.id); room = null; shown = ''; say('This room is not open to you any more.'); load(); } else here.note.textContent = (err.status ? 'Something went wrong.' : 'No connection.') + ' This may be out of date.';
    }
  } finally { here.busy = false; if (here.again) { here.again = false; if (room === here) listen(true); } }
}
async function earlier(quietly = false) { // quietly: more of it follows, so the page isn't drawn yet
  const here = room, first = Math.min(...[...here.all.values()].map(m => m.n)), tall = document.documentElement.scrollHeight;
  here.older.disabled = true;
  try {
    const got = await call('GET', '/rooms/' + here.id + '/messages?before=' + first);
    if (room !== here) return;
    for (const m of got.messages) here.all.set(m.id, m);
    here.older.hidden = !got.more;
    if (!quietly) { showSaid(false); scrollBy(0, document.documentElement.scrollHeight - tall); }
    return true;
  } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); } finally { here.older.disabled = false; }
}
// Catching up (catch_up.py). Many unread messages stay unread until someone has caught up, has written or leaves the
// room, because the server starts from there.
function letGo(here) {
  if (!here.held) return null;
  here.held = 0; here.bar.remove(); here.read = here.last;
  return here.last ? call('POST', '/rooms/' + here.id + '/read', {n: here.last}).catch(() => { here.read = 0; }) : null;
}
function leaveRoom() { const here = room; room = null; return here && here.mine === key ? letGo(here) : null; }
const POINTS = {you: 'To you', request: 'Waits for you', decided: 'Decided', point: 'Good to know', question: 'Still open', day: 'A day is named'};
async function catchUp() {
  const here = room, press = here.bar.querySelector('button');
  press.disabled = true;
  try {
    const got = await call('POST', '/rooms/' + here.id + '/catch-up');
    if (room !== here || here.mine !== key) return;
    letGo(here);
    sheet(here.name, el('p', 'mute', got.new + (got.new === 1 ? ' new message' : ' new messages') + (got.more ? '. Only the newest were looked at' : '') + (got.read_by === 'ai' ? '. Summed up by AI, so tap a line to see the message' : '') + '.'),
      got.points.length ? el('ul', 'lines points', ...got.points.map(p => { const li = el('li'); li.append(button('', () => jumpTo(p.n), lightMark(p.kind === 'you' || p.kind === 'request'), el('span', '', el('small', '', POINTS[p.kind] || 'Good to know'), el('b', '', p.words || p.quote), el('small', '', (p.words ? '“' + p.quote + '” ' : '') + who(p.by) + ', ' + (dayName(p.at) === 'Today' ? '' : dayName(p.at) + ' ') + clock(p.at))))); return li; }))
        : el('p', '', 'I found nothing in them that asks for you, was decided or names a day.'), button('btn main', closeSheet, got.points.length ? 'Close' : 'Read them'));
  } catch (err) { press.disabled = false; say(trouble(err)); }
}
async function jumpTo(n) {
  const here = room, find = () => here.list.querySelector('[data-n="' + n + '"]');
  closeSheet();
  if (!here) return;
  const first = () => Math.min(...[...here.all.values()].map(m => m.n));
  if (!here.all.size) return; // it couldn't be loaded, and the room says so
  for (let i = 0; i < FAR && !here.older.hidden && first() > n; i++) { const got = await earlier(true); if (room !== here) return; if (!got) { showSaid(false); return; } }
  if (!find()) showSaid(false);
  const said = find();
  if (!said) return say(first() > n && !here.older.hidden ? 'That is very far back. Go on with "Show what was said before".' : 'That message is not here any more.');
  said.scrollIntoView({block: 'center'}); said.classList.add('found'); setTimeout(() => said.classList.remove('found'), 2500);
}
function messageSheet(m) {
  const may = m.mine || (org && org.me.role === 'owner'), again = async () => { const here = room; closeSheet(); if (here) { await listen(false); } };
  sheet(m.mine ? 'Your message' : 'Message from ' + who(m.by), el('p', '', m.words),
    m.mine && button('btn main', () => askFor({title: 'Change your message', about: null, fields: [{name: 'words', label: 'Message', kind: 'long', max: 2000, required: true, value: m.words}], action: 'Save', send: v => call('POST', '/messages/' + m.id + '/edit', {words: v.words}), after: again}), 'Change it'),
    jobsOn() && button('btn' + (m.mine ? '' : ' main'), () => jobFrom(m), 'Make it a job'),
    may && button('btn', async () => { try { await call('POST', '/messages/' + m.id + '/delete'); await again(); } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); } }, 'Delete it for everyone'), button('btn', closeSheet, 'Go back'));
}
async function peopleOf(r) {
  const asked = key;
  try {
    const got = await call('GET', '/rooms/' + r.id + '/people');
    if (asked !== key) return;
    sheet('Who can read ' + r.name + '?', el('ul', 'lines', ...got.people.map(p => { const li = el('li'); li.append(el('div', '', face(p.person, 44), el('span', '', el('b', '', who(p.person)), el('small', '', p.may_write ? 'Reads and writes' : 'Reads')))); return li; })),
      el('p', 'mute', 'The owner is only in rooms where they are listed here.'), button('btn main', closeSheet, 'Close'));
  } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
}

// ---------------------------------------------------------------- the owner sets it up

const SEES = {'Can\'t see it': null, 'Reads': false, 'Reads and writes': true};
const seesFields = (roles, have) => roles.map((r, i) => { const h = have.find(x => x.id === r.id); return {name: 'role' + i, label: r.name, kind: 'choice', options: Object.keys(SEES), required: true, value: !h ? 'Can\'t see it' : h.may_write ? 'Reads and writes' : 'Reads'}; });
const seesOf = (roles, v) => roles.map((r, i) => ({id: r.id, may_write: SEES[v['role' + i]]})).filter(r => r.may_write !== null);
const line = (title, text, onclick, picture) => { const li = el('li'); li.append(button('', onclick, picture, el('span', '', el('b', '', title), text && el('small', '', text)))); return li; };
const nameIt = (title, path, value, after) => askFor({title, about: null, fields: [{name: 'name', required: true, max: 60, value}], action: 'Save', send: v => call('POST', path, v), after});

async function serversSheet() {
  const asked = key;
  try {
    const {servers} = await call('GET', '/servers');
    if (asked !== key) return;
    sheet('Your servers', el('p', 'mute', 'A server is a place for a team. Its rooms are where people talk, and its roles say who sees which room.'),
      el('ul', 'lines', ...servers.map((s, i) => line(s.name, s.rooms.length + (s.rooms.length === 1 ? ' room, ' : ' rooms, ') + s.roles.length + (s.roles.length === 1 ? ' role' : ' roles'), () => serverSheet(s.id), serverPicture(s, i, 44)))),
      button('btn main', () => nameIt('Name the new server', '/servers', '', () => serversSheet()), 'Make a server'), button('btn', () => { closeSheet(); load(); }, 'Close'));
  } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
}
async function serverSheet(id) {
  const asked = key;
  try {
    const {servers} = await call('GET', '/servers'), s = servers.find(x => x.id === id), back = () => serverSheet(id);
    if (asked !== key) return;
    if (!s) return serversSheet();
    sheet(s.name, el('h3', '', 'Rooms'), el('ul', 'lines', ...s.rooms.map(r => line(r.name, r.roles.map(x => { const role = s.roles.find(y => y.id === x.id); return role ? role.name + (x.may_write ? '' : ' (only reads)') : ''; }).filter(Boolean).join(', ') || 'Nobody can see it yet', () => roomSheet(s, r)))),
      button('btn', () => askFor({title: 'Make a room', about: el('p', 'mute', 'Choose what each role may do in it.'), fields: [{name: 'name', required: true, max: 60}, ...seesFields(s.roles, [])], action: 'Make it',
        send: v => call('POST', '/servers/' + id + '/rooms', {name: v.name, roles: seesOf(s.roles, v)}), after: back}), 'Make a room'),
      el('h3', '', 'Roles'), el('p', 'mute', 'A role opens rooms. It never gives the right to say yes to money or posts.'),
      el('ul', 'lines', ...s.roles.map(r => line(r.name, r.everyone ? 'Everyone in the company' : r.people.map(who).join(', ') || 'Nobody yet', () => roleSheet(s, r)))),
      button('btn', () => nameIt('Name the new role', '/servers/' + id + '/roles', '', back), 'Make a role'),
      button('btn', () => nameIt('Rename the server', '/servers/' + id + '/name', s.name, back), 'Rename the server'),
      button('btn', () => askFor({title: 'Remove ' + s.name + '?', about: el('p', '', 'Its rooms and everything said in them are deleted for everyone. This can\'t be undone.'), fields: [], action: 'Remove it', send: () => call('POST', '/servers/' + id + '/remove'), after: serversSheet}), 'Remove the server'),
      button('btn main', serversSheet, 'All servers'));
  } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
}
function roomSheet(s, r) {
  const back = () => serverSheet(s.id);
  sheet(r.name, button('btn main', () => askFor({title: 'Who sees ' + r.name + '?', about: null, fields: seesFields(s.roles, r.roles), action: 'Save', send: v => call('POST', '/rooms/' + r.id + '/roles', {roles: seesOf(s.roles, v)}), after: back}), 'Who sees it'),
    button('btn', () => nameIt('Rename the room', '/rooms/' + r.id + '/name', r.name, back), 'Rename it'),
    button('btn', () => askFor({title: 'Remove ' + r.name + '?', about: el('p', '', 'Everything said in it is deleted for everyone. This can\'t be undone.'), fields: [], action: 'Remove it', send: () => call('POST', '/rooms/' + r.id + '/remove'), after: back}), 'Remove it'), button('btn', back, 'Go back'));
}
function roleSheet(s, r) {
  const back = () => serverSheet(s.id), inIt = new Set(r.people.map(p => p.id));
  const list = !r.everyone && el('div', '', ...org.people.filter(p => p.role !== 'engineer').map(p => {
    const box = el('input'); box.type = 'checkbox'; box.checked = inIt.has(p.user_id);
    box.onchange = async () => { box.disabled = true; try { await call('POST', '/chat-roles/' + r.id + '/people', {user_id: p.user_id, in: box.checked}); } catch (err) { box.checked = !box.checked; say(err.status ? sentence(err.message) : 'No connection. Try again.'); } finally { box.disabled = false; } };
    return el('label', 'check', box, face(p.person, 40), who(p.person));
  }));
  sheet(r.name, r.everyone ? el('p', '', 'Everyone in the company has this role, new people too.') : el('p', 'mute', 'Tick who has this role. Each tick is saved at once.'), list,
    !r.everyone && button('btn', () => nameIt('Rename the role', '/chat-roles/' + r.id + '/name', r.name, back), 'Rename it'),
    !r.everyone && button('btn', () => askFor({title: 'Remove ' + r.name + '?', about: el('p', '', 'Rooms that only this role could see are then open to nobody.'), fields: [], action: 'Remove it', send: () => call('POST', '/chat-roles/' + r.id + '/remove'), after: back}), 'Remove it'), button('btn main', back, 'Done'));
}
