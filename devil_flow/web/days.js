// The Analytics page (days.py): five weeks of days, as a line of light and as a calendar whose tiles fill up.

let daysOf = 0; // 0 is this person, then one for each team
const dayShare = (due, done) => due > 0 ? Math.min(1, done / due) : done > 0 ? 1 : 0;
const dayTile = share => { const t = el('i', 'fill' + (share < 0 ? ' none' : share === 1 ? ' full' : '')); t.style.setProperty('--part', Math.max(0, share) * 100 + '%'); return t; };
const hidden = what => lookFor('work').hide.includes(what);
function analyticsView(d) {
  if (!d) return [el('p', 'mute', 'These numbers can\'t be shown right now.')];
  const places = (now.lessons && now.lessons.teams) || [], sides = [{name: 'Me', ...d.me}, ...d.teams.map(t => ({...t, server: (places.find(p => p.id === t.id) || {}).server}))], x = sides[daysOf] || sides[0];
  const top = sides.length > 1 && tabs(sides.map(s => s.name + (s.server && sides.some(o => o !== s && o.name === s.name) ? ', ' + s.server : '')), sides.indexOf(x), i => { daysOf = i; draw(); });
  if (!x.due || !x.done) return [top, el('section', 'first', el('h2', 'large', 'Too few people to show'), el('p', 'mute', 'A team\'s numbers show only when nobody\'s own work can be read from them.'))].filter(Boolean);
  const total = x.done.reduce((a, b) => a + b, 0), had = x.due.map((n, i) => n > 0 || x.done[i] > 0), full = x.due.filter((n, i) => had[i] && dayShare(n, x.done[i]) === 1).length, days = had.filter(Boolean).length;
  const at = d.days.map(t => new Date(t + 'T12:00:00')), blank = (at[0].getDay() + 6) % 7, tell = el('p', 'tell'); tell.setAttribute('role', 'status');
  const grid = el('div', 'month', ...['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(t => el('span', '', t)), ...Array.from({length: blank}, () => el('i')), ...at.map((t, i) => {
    const share = dayShare(x.due[i], x.done[i]), name = t.toLocaleDateString('en-IN', {weekday: 'long', day: 'numeric', month: 'long'}), text = !had[i] ? 'nothing was due' : things(x.done[i]) + ' finished, ' + x.due[i] + ' had to be ready';
    const b = button(had[i] ? '' : 'off', () => { tell.textContent = name + ': ' + text + '.'; }, dayTile(had[i] ? share : -1), String(t.getDate()));
    b.setAttribute('aria-label', name + ': ' + text); return b;
  }));
  return [top, el('section', 'first', el('h2', 'large', total ? things(total) + ' finished in five weeks' : 'Nothing finished yet'),
    el('p', 'mute', days ? 'On ' + full + ' of ' + days + (days === 1 ? ' day' : ' days') + ' with work, at least as much was finished as had to be ready. Those days shine.' + (hidden('calendar') ? '' : ' Tap a day.') : 'Each day with work shows here.'), days > 1 && !hidden('chart') && daysChart(...[d.days, x.due, x.done].map(list => list.filter((v, i) => had[i])), 'Finished each day beside what had to be ready.' + (hidden('calendar') ? '' : ' The same numbers are in the calendar below.')), days > 1 && !hidden('chart') && el('p', 'key', el('i', 'one'), 'Finished', el('i', 'two'), 'Had to be ready'), !hidden('calendar') && grid, !hidden('calendar') && tell)].filter(Boolean);
}
// Two or more choices at the top of a page, with a line of light under the chosen one.
function tabs(names, chosen, pick) {
  const box = el('div', 'tabs', ...names.map((n, i) => { const b = button('', () => pick(i), n); b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', i === chosen); return b; }));
  box.setAttribute('role', 'tablist');
  return box;
}
