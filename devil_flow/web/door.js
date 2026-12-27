// Coming in: a code that signs this phone in as someone, or the code on the wall that asks to join (signin.py).
// A code link is <page>#<code>. The code is taken out of the address at once, so it doesn't stay in the history.

let atDoor = null, asking = 0;

async function knock(path, body) {
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(out.error || 'Something went wrong.'), {status: r.status});
  return out;
}
function device() {
  const ua = navigator.userAgent, kind = [[/iPhone/, 'iPhone'], [/iPad/, 'iPad'], [/Android/, 'Android phone'], [/Windows/, 'Windows computer'], [/Mac/, 'Mac'], [/Linux|CrOS/, 'computer']].find(k => k[0].test(ua));
  return kind ? kind[1] : 'phone';
}
// A person's own phone stays signed in. A shared one forgets when the page is closed, and so does a typed access key.
function keep(token, onlyNow) {
  forget(sessionStorage.getItem('key')); forget(localStorage.getItem('key')); notAsking();
  clearOut();
  sessionStorage.removeItem('personal'); // that one belonged to whoever tried this phone before
  key = token; atDoor = null;
  (onlyNow ? sessionStorage : localStorage).setItem('key', token);
  findOwn();
}
// Only this key: another tab may have stored a newer one since.
function forget(old) { for (const store of [sessionStorage, localStorage]) if (store.getItem('key') === old) store.removeItem('key'); }
// Whoever scans the wall code while signed in stays signed in when they aren't let in.
function notAsking() { sessionStorage.removeItem('asked'); }
function door(...children) { atDoor = el('div', '', ...children); draw(); }
function slipOf(body, stub) { return el('article', stub ? 'slip' : 'slip bare', el('div', 'body', ...body), stub && el('div', 'stub', ...stub)); }
function backOut(text) { atDoor = null; if (key) load(); else draw(); if (text) say(text); }
const doorTrouble = err => backOut(err.status ? sentence(err.message) : 'No connection. Try again when you are online.');

async function useCode(code) {
  try {
    const c = await knock('/codes/look', {code});
    if (c.for === 'join') askToJoin(code, words(c.company)); else signInAs(code, words(c.name), words(c.company));
  } catch (err) { doorTrouble(err); }
}
// The name is shown before anything happens: a link that someone else sent could belong to another person.
function signInAs(code, name, company) {
  const shared = el('input'), yes = button('yes', async () => {
    yes.disabled = true;
    try { const {token} = await knock('/sign-in', {code, device: device(), shared: shared.checked}); keep(token, shared.checked); await load(); } catch (err) { doorTrouble(err); }
  }, 'Yes');
  shared.type = 'checkbox';
  door(slipOf([el('p', 'top', 'Sign in at ' + company), el('h2', '', 'Are you ' + name + '?'), el('label', 'check', shared, 'Other people use this phone too')],
    [button('', () => backOut('Then don\'t use this code. Ask for one of your own.'), 'No'), yes]));
}
function askToJoin(code, company) {
  const inputs = [field({name: 'name', label: 'Your name', required: true, max: 60}, 'name'), field({name: 'job', label: 'Your job', max: 80}, 'job')];
  const wrong = el('p', 'hint'), go = el('button', 'btn main', 'Ask to join'), form = el('form', '', el('h2', '', 'Join ' + company), ...inputs.map(i => i.box), wrong, go);
  wrong.setAttribute('role', 'alert');
  form.noValidate = true;
  form.onsubmit = async e => {
    e.preventDefault();
    const [name, job] = inputs.map(i => i.read());
    if (!name) { wrong.textContent = 'Write your name.'; inputs[0].input.focus(); return; }
    go.disabled = true;
    try {
      const asked = {...await knock('/join', {code, name, job, device: device()}), company};
      sessionStorage.setItem('asked', JSON.stringify(asked));
      waitAtDoor(asked);
    } catch (err) { go.disabled = false; wrong.textContent = err.status ? sentence(err.message) : 'No connection. Try again when you are online.'; }
  };
  door(form);
}
function waitAtDoor(asked) {
  const mine = ++asking;
  door(slipOf([el('p', 'top', 'Joining ' + asked.company), el('p', 'sum', asked.number), el('h2', '', 'Show this number to the person who lets you in')]),
    el('p', 'after', 'Keep this page open. It moves on by itself.'));
  const look = async () => {
    if (mine !== asking || !atDoor) return;
    try {
      const {state} = await knock('/join/check', {token: asked.token});
      if (mine !== asking) return;
      if (state === 'in') { keep(asked.token); await load(); say('You are in. Welcome.'); return; }
      if (state !== 'waiting') { notAsking(); return backOut(state === 'refused' ? 'You were not let in. Ask the person who sent you the code.' : 'This took too long. Scan the code again.'); }
    } catch (err) { if (err.status >= 400 && err.status < 500) { notAsking(); return doorTrouble(err); } }
    setTimeout(look, 3000);
  };
  setTimeout(look, 1500);
}
function atStart() {
  const code = location.hash.slice(1).replace(/[^0-9a-z=-]/gi, ''), asked = sessionStorage.getItem('asked');
  if (code) history.replaceState(null, '', location.pathname);
  if (placeKey) { if (!key) lookPlace(); if (code) say('This is a shared phone. Tap your name and type your PIN.'); return true; }
  if (/^place=/.test(code)) { openPlace(code.slice(6)); return true; }
  const own_ = code.match(/^(personal|friend)-(.+)/);
  if (own_) { if (key) load(); ownLink(own_[1], own_[2]); return true; }
  if (code) { useCode(code); return true; }
  if (asked && !key) { waitAtDoor(JSON.parse(asked)); return true; }
  return false;
}
// A sign-in code has twelve letters and digits. Anything else that is typed is an access key.
function typed(text) {
  if (/^place\b/i.test(text)) return openPlace(text.replace(/^place[\s=:-]*/i, ''));
  if (text.replace(/[^0-9a-z]/gi, '').length === 12 && text.length < 20) return useCode(text);
  keep(text, true);
  return load();
}
