// The Organisation page: who is at the door, who is here, and where this person is signed in.

const ROLE_WORDS = {owner: 'Owner', manager: 'Can approve', member: 'Staff', viewer: 'Can only look', engineer: 'Devil.ai'};
const GIVEN = {'Staff': 'member', 'Can approve': 'manager', 'Can only look': 'viewer'};
const leads = me => ['owner', 'manager'].includes(me.role);

async function organisation() {
  const me = await call('GET', '/me'), boss = me.role === 'owner';
  const staff = me.role !== 'viewer' && me.role !== 'engineer';
  if (me.place) return {me, joining: [], people: [], devices: [], colleagues: staff ? (await call('GET', '/colleagues')).colleagues : [], away: [], locks: {locks: [], from_amount: null}, staff, places: null};
  const [door, list, mine, with_, gone, locks, shared, morning, keys] = await Promise.all([leads(me) ? call('GET', '/joining') : {joining: []}, boss ? call('GET', '/people') : {people: []}, call('GET', '/devices'),
    staff ? call('GET', '/colleagues') : {colleagues: []}, staff ? call('GET', '/away') : {away: []}, leads(me) ? call('GET', '/locks') : {locks: [], from_amount: null}, leads(me) ? call('GET', '/places').catch(() => null) : null, staff ? call('GET', '/morning').catch(() => null) : null, boss ? call('GET', '/key-places') : {places: []}]);
  return {me, joining: door.joining, people: list.people, devices: mine.devices, colleagues: with_.colleagues, away: gone.away, locks, staff, places: shared && shared.places, morning, keys: keys.places};
}
// How many things wait on the Organisation page, for the number on its button.
const keysAsked = o => (o.keys || []).filter(k => k.state === 'asked');
const orgCount = o => !o ? 0 : keysAsked(o).length + o.joining.length + o.people.filter(p => p.let_in_by).length + o.me.new_devices.length + unheard(o).length;

async function act(send, done) {
  try { const out = await send(); await load(); if (done) say(done); return out; } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
}
function qrCode(rows) {
  const n = rows.length + 8; let d = '';
  rows.forEach((row, y) => [...row].forEach((c, x) => { if (Number(c)) d += 'M' + (x + 4) + ' ' + (y + 4) + 'h1v1h-1z'; }));
  const make = (tag, set) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in set) e.setAttribute(k, set[k]); return e; };
  const svg = make('svg', {viewBox: '0 0 ' + n + ' ' + n, class: 'qr', role: 'img', 'aria-label': 'Code to scan', 'shape-rendering': 'crispEdges'});
  svg.append(make('rect', {width: n, height: n, fill: '#fff'}), make('path', {d, fill: '#000'}));
  return svg;
}
async function showCode(title, text, path, body) {
  const asked = key;
  try {
    const c = await call('POST', path, {...body, page: location.origin + location.pathname});
    if (asked !== key) return;
    sheet(title, qrCode(c.qr), el('p', '', 'Or type this at ' + location.host + location.pathname), el('p', 'code', c.code), el('p', 'mute', text), button('btn main', () => { closeSheet(); load(); }, 'Close'));
  } catch (err) { say(sentence(err.message)); }
}
function letIn(j, boss) {
  askFor({title: 'Let ' + j.name + ' in?', about: el('div', '', el('p', '', 'Ask to see the number on their phone and type it here.'),
    j.same_name && el('p', 'warn', icon('triangle-alert'), el('span', '', 'There is already someone called ' + j.name + ' here.'))),
    fields: [{name: 'number', label: 'Number on their phone', kind: 'digits', required: true, max: 2}, {name: 'title', label: 'Their job', value: j.job, max: 80},
      ...(boss ? [{name: 'role', label: 'What may they do?', kind: 'choice', options: Object.keys(GIVEN), value: 'Staff', required: true}] : [])],
    action: 'Let in', send: v => call('POST', '/joining/' + j.id + '/let-in', {...v, role: GIVEN[v.role] || 'member'}), done: j.name + ' is in.'});
}
function doorSlip(o) {
  const j = o.joining[0], more = o.joining.length - 1;
  const slip = slipOf([el('p', 'top', 'Someone is at the door'), el('h2', '', j.name + ' wants to join'), j.job && el('p', '', j.job),
    j.same_name && el('p', 'warn', icon('triangle-alert'), el('span', '', 'There is already someone called ' + j.name + ' here.'))],
    [button('', () => askFor({title: 'Turn ' + j.name + ' away?', about: el('p', '', 'They can ask again with the code.'), fields: [], action: 'Turn away', send: () => call('POST', '/joining/' + j.id + '/refuse'), done: j.name + ' was turned away.'}), 'No'),
      button('yes', () => letIn(j, o.me.role === 'owner'), 'Let in')]);
  return el('section', '', el('div', 'pile' + (more > 1 ? ' many' : more ? ' two' : ''), slip), more > 0 && el('p', 'after', more + ' more after this'));
}
const row = (title, text, ...buttons) => el('li', '', el('div', '', el('b', '', title), text && el('span', '', text)), ...buttons);

// Where a stored key may be sent. Only the owner answers; they can change their mind.
function keyPart(o) {
  const say = (k, allow) => askFor({title: (allow ? 'Send' : 'Never send') + ' this key there?', about: el('div', '', el('p', '', 'Key: ' + k.name), el('p', '', 'To: ' + k.place),
    allow && el('p', 'warn', icon('triangle-alert'), el('span', '', 'Whoever runs that address can use the key. Say yes only if you know it.'))), fields: [], action: allow ? 'Yes, send it' : 'No',
    send: () => call('POST', '/key-places', {name: k.name, place: k.place, allow}), done: allow ? 'Allowed. Try the stopped work again.' : 'It won\'t be sent there.'});
  return el('section', '', el('h2', '', 'Where may your keys go?'), el('p', 'mute', 'A flow can send a stored key only where you said yes.'),
    el('ul', 'rows', ...o.keys.map(k => row(k.place, k.name + (k.state === 'yes' ? ', allowed' : k.state === 'no' ? ', refused' : ', waits for you'),
      k.state !== 'yes' && button('btn', () => say(k, true), 'Allow'), k.state !== 'no' && button('btn', () => say(k, false), k.state === 'yes' ? 'Stop it' : 'No')))));
}
function personSheet(p, o) {
  const name = who(p.person), id = '/people/' + p.user_id;
  sheet(name, el('p', 'mute', [p.person.title, ROLE_WORDS[p.role] || words(p.role)].filter(Boolean).join(', ')),
    button('btn', () => showCode('Sign in ' + name, 'It works once, for ten minutes. Only ' + name + ' should scan it.', '/sign-in/codes', {user_id: p.user_id}), 'Sign in a phone for ' + name),
    p.role !== 'owner' && button('btn', () => askFor({title: 'What may ' + name + ' do?', about: null, fields: [{name: 'role', label: 'Choose one', kind: 'choice', options: Object.keys(GIVEN), value: ROLE_WORDS[p.role], required: true}],
      action: 'Save', send: v => call('POST', id + '/role', {role: GIVEN[v.role]}), done: 'Saved.'}), 'Change what they may do'),
    button('btn', () => askFor({title: 'Sign ' + name + ' out everywhere?', about: el('p', '', 'For a lost phone. They need a new code to come back.'), fields: [], action: 'Sign out', send: () => call('POST', id + '/sign-out'), done: name + ' is signed out everywhere.'}), 'Lost phone'),
    button('btn', () => pinCode(p), 'A new PIN for shared phones'),
    p.role !== 'owner' && button('btn', () => removeSheet(p, name, o), 'They have left'), button('btn main', closeSheet, 'Close'));
}
function removeSheet(p, name, o) {
  const others = o.people.filter(x => x.user_id !== p.user_id && x.role !== 'viewer' && x.role !== 'engineer');
  const label = x => who(x.person) + (others.filter(y => who(y.person) === who(x.person)).length > 1 ? ' (' + x.user_id + ')' : '');
  askFor({title: name + ' has left?', about: el('p', '', 'They are signed out at once. What waits for them goes to the person you choose. Without one, it waits for you to hand it on.'),
    fields: [{name: 'to', label: 'Who takes over', kind: 'choice', options: others.map(label)}], action: 'Yes, they left',
    send: v => call('POST', '/people/' + p.user_id + '/remove', v.to ? {to: others.find(x => label(x) === v.to).user_id} : {}), done: name + ' is out.'});
}

function organisationView(o) {
  if (!o) return [el('p', 'mute', 'One moment.')];
  const out = [], boss = o.me.role === 'owner', name = p => who(p.person), unknown = o.people.filter(p => p.let_in_by);
  if (o.joining.length) out.push(doorSlip(o));
  if (o.keys && o.keys.length) out.push(keyPart(o));
  for (const d of o.me.new_devices) out.push(el('div', 'notice', el('p', '', el('b', '', 'A new phone was signed in as you.')), el('p', '', d.name + ', let in by ' + who(d.let_in_by) + ', ' + since(d.created_at).replace('since ', '') + '.'),
    button('btn', () => act(() => call('POST', '/sign-out', {device: d.id}), 'That phone is signed out.'), 'That wasn\'t me, sign it out')));
  out.push(...unheard(o).map(k => lockNotice(k, o)));
  if (unknown.length) out.push(el('section', '', el('h2', '', 'Do you know them?'), el('p', 'mute', 'Whoever let them in can\'t answer their requests until you say so.'),
    el('ul', 'rows', ...unknown.map(p => row(name(p), 'Let in by ' + who(p.let_in_by), button('btn', () => act(() => call('POST', '/people/' + p.user_id + '/known'), 'Good. ' + name(p) + ' is known here.'), 'I know them'))))));
  if (boss) out.push(el('section', '', el('h2', '', 'People'), el('ul', 'rows', ...o.people.map(p => {
    const li = el('li'); li.append(button('person', () => personSheet(p, o), face(p.person, 44), el('b', '', name(p)), el('span', '', [p.person.title, ROLE_WORDS[p.role] || words(p.role)].filter(Boolean).join(', ')))); return li;
  })), button('btn', () => askFor({title: 'Make a join code?', about: el('p', '', 'For the wall or a new colleague. It replaces the code you made before, and only opens "ask to join". You still let each person in.'),
    fields: [], action: 'Make it', send: async () => null, after: () => showCode('Scan to join', 'Whoever scans it asks to join, and shows you a number.', '/join-code', {})}), 'Bring someone in')));
  if (o.staff) out.push(awayPart(o));
  if (leads(o.me)) out.push(lockPart(o));
  out.push(morningPart(o), placesPart(o), listenerPart(o), lookPart(o));
  out.push(el('section', '', el('h2', '', 'Where you are signed in'), el('ul', 'rows', ...o.devices.map(d => row(d.name, d.this ? 'This one' : since(d.seen_at).replace('since', 'Last used'),
    !d.this && button('btn', () => act(() => call('POST', '/sign-out', {device: d.id}), 'Signed out there.'), 'Sign out')))),
    !o.devices.length && el('p', 'mute', 'You came in with an access key.'),
    button('btn', () => showCode('Sign in on another phone', 'It works once, for ten minutes. Anyone who scans it is signed in as you, so show it to nobody.', '/sign-in/codes', {}), 'Add my other phone or computer'), o.me.role !== 'engineer' && button('btn', myPin, 'My PIN for shared phones')));
  return out.filter(Boolean);
}
