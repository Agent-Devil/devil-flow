// Find where something was said (find.py). The words go only to the server, and stay on this page until the person leaves it.

ICONS.search = '<path d="m21 21-4.340-4.340"/><circle cx="11" cy="11" r="8"/>'; // Lucide, ISC licence
let lookedFor = '';

function findSheet() {
  const asked = key, box = el('input'), out = el('div'), go = el('button', 'btn main', 'Search'), form = el('form', '', el('label', '', 'What are you looking for?', box), el('div', 'row', button('btn', closeSheet, 'Close'), go));
  let turn = 0;
  box.type = 'search'; box.maxLength = 200; box.value = lookedFor; box.enterKeyHint = 'search'; box.autocomplete = 'off'; out.setAttribute('role', 'status'); form.noValidate = true;
  form.onsubmit = async e => {
    e.preventDefault();
    const text = box.value.trim(), mine = ++turn;
    if (!text) { out.replaceChildren(); return box.focus(); }
    go.disabled = true;
    try {
      const got = await call('POST', '/find', {words: text});
      if (asked !== key || mine !== turn || !out.isConnected) return;
      lookedFor = text; box.blur(); out.replaceChildren(...foundPart(got));
    } catch (err) { if (mine === turn) out.replaceChildren(warning(trouble(err))); } finally { go.disabled = false; }
  };
  sheet('Search', el('p', 'mute', 'It looks in your rooms, lessons and requests, and finds only what you may see yourself.'), form, out);
  if (lookedFor) form.requestSubmit(); else box.focus();
}
function foundPart(got) {
  if (!got.found.length) return [el('p', '', 'Nothing found. Try another word, or only a part of what was said.')];
  return [el('ul', 'lines places', ...got.found.map(foundLine)), got.cut && el('p', 'mute', 'There were very many places, so the oldest were left out.')].filter(Boolean);
}
const saidWhen = at => (dayName(at) === 'Today' ? '' : dayName(at).replace('Yesterday', 'yesterday') + ' ') + clock(at);
function foundLine(p) {
  const li = el('li'), [where, what, more, open] = placeOf(p), body = el('span', '', el('small', '', where), el('b', '', what), ...more.map(t => el('small', '', t)));
  li.append(open ? button('', open, body) : el('div', '', body));
  return li;
}
// What a place shows, and where a tap leads. A request of others that this person may only read has no page to open.
function placeOf(p) {
  if (p.kind === 'message') return [p.room.name, p.words, [who(p.by) + ', ' + saidWhen(p.at), ...(p.next || []).map(n => 'Then ' + who(n.by) + ': ' + n.words)], () => openSaid(p)];
  if (p.kind === 'lesson') { const x = ((now.lessons && now.lessons.items) || []).find(l => l.id === p.id); return ['Lesson', p.title, [], x && (() => lessonSheet(x))]; }
  const here = [...now.mine, ...now.stuck, ...(now.asked || [])].some(x => x.case_id === p.case_id);
  return ['Request', p.title ? niceDates(p.title) : 'A request', [(STATES[p.state] || words(p.state || 'not known')) + ', asked ' + saidWhen(p.at)], here && (() => { closeSheet(); half = 0; go('work'); })];
}
async function openSaid(p) {
  const s = ((now.rooms && now.rooms.servers) || []).find(x => x.rooms.some(r => r.id === p.room.id));
  closeSheet();
  if (!s) { say('This room is not open to you any more.'); return load(); }
  inServer = s.id;
  const opened = openRoom(s.rooms.find(r => r.id === p.room.id), s), here = room;
  await opened;
  if (room === here) jumpTo(p.n);
}
