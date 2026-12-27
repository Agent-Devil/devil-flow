// The Personal side (held open with the middle button). It has a key of its own, so nothing here goes with the
// company's key, except asking whether the side is open and starting an account.

const OWN_VIEWS = [['talk', 'Chats'], ['status', 'Status'], ['mine', 'Personal'], ['share', 'Share'], ['friends', 'People']];
let own = null, ownKey = '';
const ownPhone = () => !key || localStorage.getItem('key') === key; // not a shared phone, and not a typed access key
const mayCross = () => !placeKey && Boolean(ownKey || (now && now.personal && now.personal.open && (ownPhone() || now.personal.made_up)));
const OUT = 'This phone is signed out of your Personal side.';
async function me(method, path, body) {
  const asked = ownKey;
  try { return await call(method, '/personal' + path, body, asked); } catch (err) {
    if (err.status !== 401) throw err;
    // signed out from another phone, or erased: only this key goes, the company's stays
    if (asked === ownKey) { dropOwn(); closeSheet(); if (side === 'personal') { shown = ''; draw(); say(OUT); } }
    throw Object.assign(new Error(OUT), {status: 401});
  }
}
// The side that belongs to the phone's owner stays in localStorage. Whoever comes in for one shift never sees it, and theirs goes when they sign out.
const freshShare = () => ({words: '', to: 'close', forDay: false, id: ''}), sharing = freshShare();
function findOwn() { ownKey = (ownPhone() && localStorage.getItem('personal')) || sessionStorage.getItem('personal') || ''; }
function keepOwn(token) { dropOwn(); ownKey = token; (ownPhone() ? localStorage : sessionStorage).setItem('personal', token); }
function dropOwn() { for (const store of [localStorage, sessionStorage]) if (store.getItem('personal') === ownKey) store.removeItem('personal'); ownKey = ''; own = null; ownLook = {}; Object.assign(sharing, freshShare()); }
findOwn();

// Crossing over: the other side opens from under the finger.
function cross(x, y) {
  if (side === 'work' && !mayCross()) return say(now && now.personal && now.personal.open ? 'The Personal side is only for a phone that is yours alone.' : 'The Personal side isn\'t open yet.');
  const to = side === 'work' ? 'personal' : 'work', next = $('next'), target = hueFor(to);
  const turn = () => { scenes.clear(); side = to; view = to === 'work' ? 'work' : 'mine'; room = null; shown = ''; if (to === 'work') own = null; layLook(); draw(); scrollTo(0, 0); if (to === 'personal') loadOwn(); };
  say(''); // what was said on one side isn't shown on the other
  if (navigator.vibrate) navigator.vibrate(18);
  if (calm() || !next.animate) return turn();
  paint(next, target); next.style.colorScheme = isDark(to) ? 'dark' : 'light'; next.hidden = false; spark(x, y, 40, 260, target);
  const far = Math.hypot(innerWidth, innerHeight), spread = next.animate([{clipPath: `circle(20px at ${x}px ${y}px)`}, {clipPath: `circle(${far}px at ${x}px ${y}px)`}], {duration: 560, easing: 'cubic-bezier(.3,.1,.2,1)'});
  spread.onfinish = () => { turn(); next.animate([{opacity: 1}, {opacity: 0}], {duration: 240}).onfinish = () => { next.hidden = true; }; };
}
// Hold for half a second. Someone who can't hold presses the arrow up, or uses the button at the top.
function holdToCross(b) {
  let timer = 0, n = 0, held = false;
  const stop = () => { clearInterval(timer); timer = 0; b.classList.remove('hold'); }, tap = b.onclick;
  b.onpointerdown = e => {
    if (e.button || timer) return;
    const r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + 24, target = mayCross() || side !== 'work' ? hueFor(side === 'work' ? 'personal' : 'work') : hue;
    n = 0; held = false; b.classList.add('hold');
    timer = setInterval(() => { if (!b.isConnected) return stop(); if (n % 3 === 0) spark(x, y, 8, 55, target); if (++n >= 9) { stop(); held = true; cross(x, y); } }, 50);
  };
  b.onpointerup = b.onpointerleave = b.onpointercancel = stop;
  b.oncontextmenu = e => e.preventDefault();
  b.onclick = e => { if (held) { held = false; return; } tap(e); };
  b.onkeydown = e => { if (e.key === 'ArrowUp') { e.preventDefault(); cross(innerWidth / 2, innerHeight - 60); } };
}

async function loadOwn() {
  if (!ownKey) return draw();
  const asked = ownKey;
  try {
    const [look_, who_, list, posts, friends] = await Promise.all([me('GET', '/look').catch(err => { if (err.status === 401) throw err; return null; }), me('GET', '/me'), me('GET', '/list'), me('GET', '/posts'), me('GET', '/friends')]);
    if (asked !== ownKey || side !== 'personal') return;
    own = {me: who_, items: list.items, posts: posts.posts, friends: friends.friends, asking: friends.asking, look: Boolean(look_)}; if (look_ && !trying && JSON.stringify(look_.look) !== JSON.stringify(ownLook)) { ownLook = look_.look; relook(); } draw();
  } catch (err) {
    if (side === 'personal' && (asked === ownKey || err.status === 401)) say(err.status ? sentence(err.message) : 'No connection. This may be out of date.');
  }
}
async function actOwn(send, done) { try { await send(); await loadOwn(); if (done) say(done); } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); } }
function ownView() {
  if (!ownKey) return startOwn();
  if (!own) return [el('p', 'mute', 'One moment.')];
  return {mine: mineView, status: statusView, share: shareView, friends: friendsView, talk: friendTalkView}[view](own);
}

// ---------------------------------------------------------------- starting, and coming back

function startOwn() {
  const start = () => { let made; askFor({title: 'Start your Personal side', about: el('p', 'mute', 'Your company can\'t see this side, and it stays yours if you change jobs.'),
    fields: [{name: 'name', label: 'What do your friends call you?', required: true, max: 60}, {name: 'adult', label: 'Are you 18 or older?', kind: 'yesno', required: true}], action: 'Start',
    send: async v => { if (!v.adult) throw Object.assign(new Error('The Personal side is only for people of 18 and older.'), {status: 400}); made = await call('POST', '/personal/start', {name: v.name, adult: true}); },
    after: () => { keepOwn(made.key); shown = ''; draw(); loadOwn(); recovery(made.recovery); }}); };
  return [el('section', 'first', el('h2', 'large', 'This side is yours'), el('p', '', 'Your own list, and your friends. Your company can\'t see this side.')), friendWeb([], 'A network with you in the middle'),
    now && button('btn main', start, 'Start'), button('btn', () => openOwn(), 'I have one already')].filter(Boolean);
}
// With a code from another phone or the one written down, or with a link from another phone.
function openOwn(link) {
  let got;
  askFor({title: link ? 'Open your Personal side here?' : 'I have one already', about: el('p', 'mute', link ? 'Say yes only if you made this code just now, on your own other phone.' : 'Type the code from your other phone, or the code you wrote down.'),
    fields: link ? [] : [{name: 'code', required: true, max: 80}], action: 'Open', send: async v => { got = await knock('/personal/enter', {code: link || v.code}); },
    after: () => { keepOwn(got.key); shown = ''; draw(); loadOwn(); if (got.recovery) recovery(got.recovery, 'The old code doesn\'t work any more, and your other phones are signed out. '); }});
}
function askFriend(link) {
  let got;
  askFor({title: link ? 'Ask to be friends?' : 'Type your friend\'s code', about: link ? el('p', '', 'The person who showed you this code sees your name and can say yes.') : null, fields: link ? [] : [{name: 'code', required: true, max: 80}], action: 'Ask',
    send: async v => { got = await me('POST', '/friends/add', {code: link || v.code}); }, after: () => { loadOwn(); say(got.name + ' can say yes now.'); }});
}
// A scanned link: #personal-CODE from one's own other phone, #friend-CODE from a friend.
function ownLink(what, code) {
  if (what === 'personal' && ownKey) { draw(); return say('This phone has a Personal side open already. Sign out of that one first.'); }
  if (what === 'friend' && !ownKey) { draw(); return say('Open your Personal side first, then scan the code again.'); }
  if (side === 'work') { side = 'personal'; layLook(); }
  view = what === 'friend' ? 'friends' : 'mine'; room = null; shown = ''; draw(); if (ownKey) loadOwn();
  if (what === 'friend') askFriend(code); else openOwn(code);
}
function recovery(code, before = '') {
  sheet('Write this down', el('p', 'code', code), el('p', '', before + 'If you lose this phone, this code brings your Personal side back. It is shown only now. Without it or a second phone, nobody can bring it back, not even us.'), button('btn main', closeSheet, 'I wrote it down')); $('sheet').dataset.hold = 'yes';
}
function ownSheet() {
  sheet(own ? own.me.name : 'Personal', own && own.look && button('btn', () => customise(false), 'Make it yours'), button('btn', () => ownCode('/devices/code', 'On your other phone', 'Scan this with it, or hold the middle button there, choose "I have one already" and type the code. It works for ten minutes. Whoever has it can open your Personal side.'), 'Add my other phone'),
    button('btn', () => askFor({title: 'Close it on this phone?', about: el('p', '', 'You need a code from another phone, or the one you wrote down, to open it here again.'), fields: [], action: 'Close it', send: () => me('POST', '/sign-out').catch(err => { if (err.status !== 401) throw err; }), after: () => { dropOwn(); shown = ''; draw(); }}), 'Sign out of Personal here'),
    button('btn', () => askFor({title: 'Delete everything?', about: el('p', '', 'Your list, your posts and your friends here are deleted for good. This can\'t be undone.'), fields: [], action: 'Delete it all', send: () => me('POST', '/leave'), after: () => { dropOwn(); shown = ''; draw(); say('Your Personal side is deleted.'); }}), 'Delete my Personal side'), button('btn main', closeSheet, 'Close'));
}
async function ownCode(path, title, text) {
  const asked = ownKey;
  try {
    const c = await me('POST', path, {page: location.origin + location.pathname});
    if (asked === ownKey && side === 'personal') sheet(title, c.qr && qrCode(c.qr), el('p', 'code', c.code), el('p', 'mute', text), button('btn main', () => { closeSheet(); loadOwn(); }, 'Close'));
  } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
}

// ---------------------------------------------------------------- the five pages

// Friends as a network, and whoever shared something today is lit.
const friendWeb = (list, label) => { const c = picture(webOf(list, []), label, .5); c.classList.add('alone'); return c; };
const friendHubs = d => { const today_ = new Set(d.posts.filter(isStatus).map(p => p.by.id)); return d.friends.map(p => ({name: who(p).split(' ')[0], lit: today_.has(p.id)})); };
function mineView(d) {
  const done = d.items.filter(x => x.done).length, left = d.items.length - done, hubs = friendHubs(d), web = webOf(hubs, []), out = [];
  out.push(el('div', 'today-web', onTop(web, 'Your friends as a network', d.items.length ? left ? String(left) : 'All done' : '', left ? 'left on your list' : '', d.items.length ? 'Only you see this' : ''), d.items.length > 0 && meter(done, d.items.length)));
  if (!d.items.length) out.push(el('section', 'first', el('h2', 'large', 'Your list is empty'), el('p', 'mute', 'Write down what you don\'t want to forget. Only you see it.')));
  out.push(el('ul', 'lines', ...d.items.map(x => {
    const li = el('li'), tick = button('tick', e => { if (!x.done) sparkFrom(e.currentTarget.firstChild, 12, 60); actOwn(() => me('POST', '/list/' + x.id + '/done', {done: !x.done})); },
      doneMark(x.done), el('span', '', el('b', '', x.words), x.day && el('small', '', niceDates(x.day))), el('span', 'side', el('small', '', x.done ? 'Done' : '')));
    tick.setAttribute('aria-pressed', x.done); li.append(tick); return li;
  })));
  out.push(button('btn main', () => askFor({title: 'What do you want to remember?', about: null, fields: [{name: 'words', label: 'Write it', required: true, max: 200}, {name: 'day', label: 'Day', kind: 'date'}], action: 'Add', send: v => me('POST', '/list', {words: v.words, day: v.day || null}), after: loadOwn}), 'Add to my list'));
  if (done) out.push(button('btn', () => actOwn(() => Promise.all(d.items.filter(x => x.done).map(x => me('POST', '/list/' + x.id + '/remove'))), 'Cleared.'), 'Clear what is done'));
  return out;
}
const isStatus = p => p.until && p.until * 1000 > Date.now();
function statusView(d) {
  const all = d.posts.filter(isStatus), people = [...new Map(all.map(p => [p.by.id, p.by])).values()], add = button('btn main', () => { sharing.forDay = true; go('share'); }, 'Add yours');
  if (!people.length) return [el('section', 'first', el('h2', 'large', 'Nothing shared today'), el('p', 'mute', 'What you or your friends share for a day shows here. After a day it is gone.')), friendWeb(d.friends.map(p => ({name: who(p).split(' ')[0]})), 'Your friends as a network'), add];
  const tiles = people.map((p, i) => {
    const theirs = all.filter(x => x.by.id === p.id), b = button('', () => statusSheet(people, i, all), face(p, 40), el('p', '', theirs[0].words), el('small', '', (p.id === d.me.id ? 'You' : who(p).split(' ')[0]) + ', ' + whenSaid(theirs[0].at) + (theirs.length > 1 ? ', ' + (theirs.length - 1) + ' more' : '')));
    b.style.setProperty('--tint', TINTS[seedOf(p.id) % TINTS.length]); return b;
  });
  return [el('section', 'first', el('h2', 'large', people.length === 1 ? 'One person shared today' : people.length + ' people shared today'), el('p', 'mute', 'Gone after a day.')), el('div', 'tiles', ...tiles), add];
}
function statusSheet(people, i, all) {
  const p = people[i], theirs = all.filter(x => x.by.id === p.id), pic = face(p, 96); pic.classList.add('middle');
  sheet(p.id === own.me.id ? 'You' : who(p), pic, ...theirs.map(x => el('div', '', el('p', 'loud', x.words), el('p', 'mute', whenSaid(x.at)), x.mine && button('link', () => { closeSheet(); actOwn(() => me('POST', '/posts/' + x.id + '/remove'), 'Taken away.'); }, 'Take it away'))),
    i < people.length - 1 && button('btn main', () => statusSheet(people, i + 1, all), 'Next'), button('btn', closeSheet, 'Close'));
}
function shareView(d) {
  const box = el('textarea'), send = el('button', 'btn main', 'Share it'), form = el('form', '', box);
  box.rows = 3; box.maxLength = 1000; box.placeholder = 'What do you want to tell them?'; box.setAttribute('aria-label', 'Your post'); box.value = sharing.words; box.oninput = () => { sharing.words = box.value; sharing.id = ''; };
  const pick = (names, chosen, set) => { const row = el('div', 'seg', ...names.map(([v, n]) => { const b = button('', () => { set(v); sharing.id = ''; for (const x of row.children) x.setAttribute('aria-pressed', x === b); }, n); b.setAttribute('aria-pressed', v === chosen); return b; })); return row; };
  form.append(pick([['close', 'Close friends'], ['all', 'All friends']], sharing.to, v => { sharing.to = v; }), pick([[false, 'It stays'], [true, 'Only for a day']], sharing.forDay, v => { sharing.forDay = v; }), send);
  form.onsubmit = async e => {
    e.preventDefault(); const text = box.value.trim(); if (!text) return box.focus();
    sharing.id = sharing.id || (crypto.randomUUID ? crypto.randomUUID() : Date.now() + '-' + Math.random().toString(36).slice(2)); send.disabled = true;
    try { await me('POST', '/posts', {words: text, to: sharing.to, for_a_day: sharing.forDay, send_id: sharing.id}); const day = sharing.forDay; sparkFrom(send, 24, 130); Object.assign(sharing, {words: '', id: '', forDay: false}); await loadOwn(); if (day) go('status'); say('Shared.'); } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Press again, it will not be shared twice.'); } finally { send.disabled = false; }
  };
  const posts = d.posts.filter(p => !p.until);
  return [form, el('section', '', el('h2', '', 'From you and your friends'), posts.length ? el('ul', 'lines posts', ...posts.map(p => { const li = el('li'); li.append(el('div', '', face(p.by, 46), el('span', '', el('b', '', p.mine ? 'You' : who(p.by)), el('p', '', p.words), el('small', '', whenSaid(p.at) + (p.mine ? p.to === 'close' ? ', to close friends' : ', to all friends' : ''))),
    p.mine && button('link', () => askFor({title: 'Take this away?', about: el('p', '', p.words), fields: [], action: 'Take it away', send: () => me('POST', '/posts/' + p.id + '/remove'), after: loadOwn}), 'Remove'))); return li; })) : el('p', 'mute', d.friends.length ? 'Nothing yet. You see what your friends share from the day you became friends.' : 'Nothing yet.'))];
}
function friendsView(d) {
  const out = d.asking.map(p => el('div', 'notice', el('p', '', el('b', '', who(p) + ' wants to be your friend here.')), el('p', '', 'Say yes only if you know them.'), el('div', 'row', button('btn', () => actOwn(() => me('POST', '/friends/' + p.id + '/no')), 'No'), button('btn main', () => actOwn(() => me('POST', '/friends/' + p.id + '/yes'), 'You are friends now. You see what they share from now on.'), 'Yes'))));
  out.push(el('section', 'first', el('h2', 'large', d.friends.length ? 'Your people' : 'Nobody here yet'), !d.friends.length && el('p', 'mute', 'Sit next to a friend, show them your code, and say yes when they ask.')));
  if (d.friends.length) out.push(el('div', 'faces', ...d.friends.map(p => button('', () => friendSheet(p), face(p, 68), el('b', '', who(p)), p.close && el('small', '', 'Close friend')))));
  out.push(button('btn main', () => ownCode('/friends/code', 'Show this to your friend', 'They scan it, or type it under People on their Personal side. Then you see their name and say yes.'), 'Show my code'),
    button('btn', () => askFriend(), 'I have a friend\'s code'));
  return out;
}
function friendSheet(p) {
  const pic = face(p, 96); pic.classList.add('middle');
  sheet(who(p), pic, el('p', 'mute', 'Nobody is told who your close friends are.'), button('btn main', () => { closeSheet(); actOwn(() => me('POST', '/friends/' + p.id + (p.close ? '/not-close' : '/close')), 'Saved.'); }, p.close ? 'Not a close friend any more' : 'Make a close friend'),
    button('btn', () => askFor({title: 'Remove ' + who(p) + '?', about: el('p', '', 'You stop seeing each other\'s posts at once.'), fields: [], action: 'Remove', send: () => me('POST', '/friends/' + p.id + '/remove'), after: loadOwn}), 'Remove'), button('btn', closeSheet, 'Close'));
}
const friendTalkView = () => [el('section', 'first', el('h2', 'large', 'Chats with friends come later'), el('p', '', 'India has rules for messaging between friends, and we do those checks first. Until then you can share with your friends under Share and Status.')), button('btn main', () => go('share'), 'Share something')];
