// A phone that several people use (counter.py). It belongs to a place and shows first names. Someone taps theirs, types a
// PIN, and does their own work until they sign out or three quiet minutes. That key is only ever held in this page's memory.

let placeKey = localStorage.getItem('place') || '', place = null, touched = 0, told = 0, warned = false, lookedAt = 0;
if (placeKey) key = '';
const inTurn = () => Boolean(placeKey && key);
const turnName = () => org && org.me ? who({id: org.me.user_id, name: org.me.name}) : ''; // at the top of the page, so that nobody works in someone else's turn

function openPlace(code) {
  const yes = button('yes', async () => {
    yes.disabled = true;
    try {
      const {token} = await knock('/place/open', {code, device: device()});
      if (key) await call('POST', '/sign-out', {}).catch(() => {});
      forget(key); forget(localStorage.getItem('key')); notAsking(); key = ''; atDoor = null; clearOut();
      placeKey = token; localStorage.setItem('place', token); lookPlace();
    } catch (err) { doorTrouble(err); }
  }, 'Yes'), no = button('', () => backOut('Nothing was changed.'), 'No');
  if (ownKey) return door(slipOf([el('p', 'top', 'A phone for several people'), el('h2', '', 'Your Personal side is open here'), el('p', '', 'Close it first: go to Personal, then Settings. After that, scan the code again.')], [button('yes', () => backOut(''), 'Go back')]));
  door(slipOf([el('p', 'top', 'A phone for several people'), el('h2', '', 'Make this a shared phone?'), el('p', '', 'It shows first names. Each person opens their own work with a PIN. Chats, approvals and the Personal side stay closed here.'),
    key && el('p', '', 'You are signed in on this phone. That ends here.')], [no, yes]));
}
async function lookPlace() {
  const mine = placeKey;
  lookedAt = Date.now();
  try { const got = await knock('/place/look', {token: mine}); if (mine === placeKey) { place = got; if (!key) draw(); } } catch (err) {
    if (mine !== placeKey) return;
    if (err.status === 403) { placeKey = ''; place = null; localStorage.removeItem('place'); key = ''; clearOut(); draw(); say('This is not a shared phone any more. Ask for a new code.'); } else { draw(); if (!key) say('No connection. The names may be out of date.'); }
  }
}
function drawPlace() {
  for (const id of ['login', 'door', 'nav', 'cross', 'leave']) $(id).hidden = true;
  $('view').hidden = false; $('tabs').replaceChildren(); drawBrand(); $('title').textContent = place ? place.place : 'Shared phone';
  const state = 'place' + JSON.stringify([place, drawnDay]);
  if (state === shown) return;
  shown = state;
  $('view').replaceChildren(el('section', 'first', el('h2', 'large', place ? 'Who are you?' : 'One moment'), place && !place.people.length && el('p', 'mute', 'Nobody is on this phone yet. The owner or a manager adds people.'),
    place && el('div', 'faces who', ...place.people.map(p => button('', () => p.pin === 'missing' ? choosePin(p) : pinSheet(p), face(p, 72), el('b', '', p.name), p.pin === 'missing' && el('small', '', 'No PIN yet'), p.pin === 'resting' && el('small', '', 'Rests until ' + clock(p.rests_until)))))));
}
function pinSheet(p) {
  let pin = '', busy = false;
  const dots = el('p', 'pin'), wrong = el('div'), show = () => { dots.replaceChildren(...Array.from({length: 6}, (x, i) => el('i', i < pin.length ? 'on' : ''))); dots.setAttribute('aria-label', pin.length + ' of 6'); };
  dots.setAttribute('role', 'status'); wrong.setAttribute('role', 'alert');
  const press = async n => {
    if (busy) return;
    if (n === '' ) { pin = pin.slice(0, -1); return show(); }
    if (!pin) wrong.replaceChildren();
    pin += n; show();
    if (pin.length < 6) return;
    busy = true;
    try { const {token} = await knock('/place/enter', {token: placeKey, user_id: p.id, pin}); if (!pad.isConnected) return handBack(token); closeSheet(); await begin(token); } catch (err) { wrong.replaceChildren(warning(trouble(err))); lookPlace(); }
    pin = ''; busy = false; show();
  };
  const pad = el('div', 'pad', ...['1', '2', '3', '4', '5', '6', '7', '8', '9', null, '0', ''].map(n => n === null ? el('i') : button('', () => press(n), n || 'Delete')));
  show();
  const body = sheet('Hello ' + p.name, el('p', 'mute', 'Type your PIN.'), dots, wrong, pad, button('link', () => choosePin(p), 'I have a code for a new PIN'), button('btn', closeSheet, 'That\'s not me'));
  body.onkeydown = e => { if (/^\d$/.test(e.key)) { e.preventDefault(); press(e.key); } else if (e.key === 'Backspace') press(''); };
}
function choosePin(p) {
  let token = '';
  askFor({title: 'A new PIN for ' + p.name, about: el('p', 'mute', 'Ask the owner for a code. Or set your PIN on your own phone: Organisation, then “My PIN for shared phones”.'),
    fields: [{name: 'code', label: 'Code from the owner', required: true, max: 20}, {name: 'pin', label: 'New PIN, six digits', kind: 'digits', required: true, max: 6}], action: 'Save and open',
    send: async v => { token = (await knock('/place/pin', {token: placeKey, user_id: p.id, code: v.code, pin: v.pin})).token; }, after: () => begin(token)});
}
async function begin(token) {
  key = token; touched = told = Date.now(); view = 'work'; half = 0; room = null; shown = '';
  await load();
  scrollTo(0, 0);
}
const handBack = token => fetch('/sign-out', {method: 'POST', keepalive: true, headers: {Authorization: 'Bearer ' + token, 'Content-Type': 'application/json'}, body: '{}'}).catch(() => {});
function endTurn(text) {
  if (!inTurn()) return;
  const company = looks && looks.company;
  handBack(key); key = ''; clearOut();
  if (company) { looks = tidy({company: {...company, logo: null}, mine: {}, may_set: false}); relook(); }
  draw(); scrollTo(0, 0); say(text); lookPlace();
}
// A touch keeps the turn, on the server too. Without one, nothing is asked for, so the server's three minutes run out as well.
function touch() {
  if (!inTurn()) return;
  touched = Date.now(); warned = false;
  if (touched - told > 30000) { told = touched; call('GET', '/me').catch(() => {}); }
}
for (const what of ['pointerdown', 'keydown', 'input']) document.addEventListener(what, touch, true);
function turnClock() {
  if (!placeKey || document.hidden) return;
  if (!key) { if (Date.now() - lookedAt > 60000 && !$('sheet').open) lookPlace(); return; }
  const left = (place ? place.quiet_seconds : 180) - (Date.now() - touched) / 1000;
  if (left <= 0) endTurn('Closed, because nobody touched the phone.');
  else if (left <= 20 && !warned) { warned = true; say('Still there? Touch the screen, or this closes in 20 seconds.'); }
}
setInterval(turnClock, 1000); document.addEventListener('visibilitychange', turnClock);

// ---------------------------------------------------------------- setting one up, and one's own PIN

const showPlaceCode = (name, made) => sheet('Sign in the phone for ' + name, qrCode(made.qr), el('p', '', 'Scan it with that phone. Or open ' + location.host + location.pathname + ' there and type:'), el('p', 'code long', 'place ' + made.code),
  el('p', 'mute', 'It works once, for ten minutes. The phone stays signed in as ' + name + ', not as a person.'), button('btn main', () => { closeSheet(); load(); }, 'Close'));
const pageHere = () => location.origin + location.pathname;
function placeForm(p) {
  const asked = key, name = el('input'), wrong = el('div'), on = new Set(p ? p.people.map(x => x.id) : []), all = [...org.colleagues, ...(p ? p.people.filter(x => !org.colleagues.some(c => c.id === x.id)) : [])];
  const go = button('btn main', async () => {
    if (!p && !name.value.trim()) { wrong.replaceChildren(warning('Give the place a name.')); return name.focus(); }
    if (!on.size) return wrong.replaceChildren(warning('Tick at least one person.'));
    go.disabled = true;
    try {
      const made = await call('POST', p ? '/places/' + p.id + '/people' : '/places', p ? {people: [...on]} : {name: name.value.trim(), people: [...on], page: pageHere()});
      if (asked !== key) return;
      if (p) { closeSheet(); await load(); say('Saved.'); } else showPlaceCode(name.value.trim(), made);
    } catch (err) { go.disabled = false; wrong.replaceChildren(warning(trouble(err))); }
  }, p ? 'Save' : 'Next');
  name.maxLength = 60; name.placeholder = 'Counter 1'; wrong.setAttribute('role', 'alert');
  sheet(p ? 'Who uses ' + p.name + '?' : 'A phone for several people', !p && el('p', 'mute', 'For a counter, a kitchen or a gate. It shows first names, and each person opens their own work with a PIN.'), !p && el('label', '', 'Name of the place', name),
    el('div', '', ...all.map(c => { const box = el('input'); box.type = 'checkbox'; box.checked = on.has(c.id); box.onchange = () => { if (box.checked) on.add(c.id); else on.delete(c.id); wrong.replaceChildren(); }; return el('label', 'check', box, face(c, 40), who(c)); })),
    wrong, el('div', 'row', button('btn', closeSheet, 'Go back'), go));
}
function placeSheet(p) {
  sheet(p.name, el('p', 'mute', p.signed_in ? words(p.device || 'a phone') + ', last used ' + since(p.seen_at).replace('since ', '') + '.' : 'No phone is signed in here.'),
    button('btn', () => placeForm(p), 'Who uses it'),
    button('btn', async () => { const asked = key; try { const made = await call('POST', '/places/' + p.id + '/code', {page: pageHere()}); if (asked === key) showPlaceCode(p.name, made); } catch (err) { say(trouble(err)); } }, p.signed_in ? 'Use another phone here' : 'Sign in a phone'),
    button('btn', () => askFor({title: 'Remove ' + p.name + '?', about: el('p', '', 'Its phone is signed out at once. Nobody\'s work or PIN is lost.'), fields: [], action: 'Remove it', send: () => call('POST', '/places/' + p.id + '/remove'), done: p.name + ' is gone, and its phone is signed out.'}), 'Remove it'),
    button('btn main', closeSheet, 'Close'));
}
function placesPart(o) {
  if (!o.places) return null;
  return el('section', '', el('h2', '', 'Shared phones'), el('p', 'mute', 'One phone at a counter that several people use, each with a PIN.'),
    o.places.length > 0 && el('ul', 'rows', ...o.places.map(p => row(p.name, (p.people.length ? listed(p.people.map(who)) : 'Nobody yet') + (p.signed_in ? '' : '. No phone signed in'), button('btn', () => placeSheet(p), 'Change')))),
    button('btn', () => placeForm(null), 'Set up a shared phone'));
}
const myPin = () => askFor({title: 'My PIN for shared phones', about: el('p', 'mute', 'You type it at a phone that several people use. Choose one that nobody guesses, and not the one of your bank card. It replaces the one you have.'),
  fields: [{name: 'pin', label: 'Six digits', kind: 'digits', required: true, max: 6}], action: 'Save', send: v => call('POST', '/pin', {pin: v.pin}), done: 'Your PIN is saved.'});
async function pinCode(p) {
  const asked = key, name = who(p.person);
  try {
    const made = await call('POST', '/people/' + p.user_id + '/pin-code', {});
    if (asked === key) sheet('A PIN for ' + name, el('p', '', name + ' taps their name on the shared phone, types this code and chooses a PIN:'), el('p', 'code', made.code), el('p', 'mute', 'It works once, for ten minutes. ' + name + ' is told that you made it.'), button('btn main', closeSheet, 'Close'));
  } catch (err) { say(trouble(err)); }
}
