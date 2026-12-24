// The Day Sheet for the owner and the leads (day_sheet.py), being away, and handing a task to a colleague.

const things = n => n + (n === 1 ? ' thing' : ' things');
const flowName = f => words(f || 'work').toLowerCase();
// What a line says, and what a tap on it opens. A line about several requests names their kind of work.
function sheetLine(x) {
  const name = who(x.who), about = x.title ? words(niceDates(x.title)) : null, long = since(x.since);
  return {
    stuck: () => ['Held up', '', about || things(x.count) + ' in ' + flowName(x.flow), 'Stopped at “' + words(x.step).toLowerCase() + '” ' + long, fullList],
    left: () => [x.count, '', things(x.count) + ' still with ' + name + ', who has left', about || 'The oldest ' + long, fullList],
    late: () => ['Late', '', (about || things(x.count)) + (name ? ', with ' + name : ''), 'Waiting ' + long, fullList],
    no_cover: () => ['Away', '', name + (!begun(x.since) ? ' will be away and nobody stands in' : ' is away and nobody stands in'),
      'Until ' + dayOf(x.until) + (x.count ? '. ' + things(x.count) + ' waiting.' : ''), () => awaySheet(x.who)],
    rules: () => ['Rule', ' wait', 'The rule for ' + flowName(x.flow) + (x.new ? ' is new' : x.opened_up ? ' is no longer private' : ' was changed'),
      [name && 'By ' + name, x.decides && 'who decides, or up to how much'].filter(Boolean).join(': '), fullList],
    joined: () => ['New', ' yes', name + ' joined', 'Let in by ' + who(x.by) + '. Do you know them?', () => go('organisation')],
  }[x.kind];
}
function daySheet(d) {
  // What waits for the reader is the slip above this, so it isn't said twice.
  const lines = d.lines.filter(x => x.kind !== 'yours').map(x => sheetLine(x)).filter(Boolean).map(f => f()), k = d.keeps_happening;
  const more = d.more > 0 && el('p', 'after', d.more + ' more in the full list');
  return el('section', 'today', el('h2', '', 'Your company today'), !lines.length && el('p', 'mute', 'Nothing else needs you today.'),
    lines.length > 0 && el('ul', 'stubs', ...lines.map(([mark, look, title, text, open]) => {
      const li = el('li'), b = button('', open, el('div', 'mark' + look, mark), el('div', '', el('b', '', title), text && el('span', '', text))); li.append(b); return li;
    })), more, k && el('p', 'notice', el('b', '', 'This keeps happening'), el('span', '', 'In ' + flowName(k.flow) + ', “' + words(k.step).toLowerCase() + '” got stuck in ' + k.times + ' requests in ' + k.days + ' days.')));
}
// The server keeps the day it was read, so that tomorrow's sheet starts from there. Once a day is enough.
let readOn = '';
function sheetRead() {
  const mine = today() + key;
  if (readOn === mine || document.hidden) return;
  readOn = mine;
  call('POST', '/day-sheet/opened').catch(() => { readOn = ''; });
}
// The full list is another page, which knows only a sign-in that ends with the tab.
function fullList() { sessionStorage.setItem('key', key); location.href = '/app'; }

// ---------------------------------------------------------------- being away

const dayOf = seconds => new Date(seconds * 1000).toLocaleDateString('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'long', day: 'numeric', month: 'long'});
const isoOf = seconds => new Date(seconds * 1000).toLocaleDateString('en-CA', {timeZone: 'Asia/Kolkata'});
const begun = seconds => isoOf(seconds) <= isoOf(Date.now() / 1000);
// People to choose from. Two with the same name are told apart by their job, or by their id.
function choices(o, not) {
  const all = o.colleagues.filter(p => p.id !== not), twice = p => all.filter(q => who(q) === who(p)).length > 1;
  const label = p => who(p) + (twice(p) ? ' (' + (p.title && all.filter(q => who(q) === who(p) && q.title === p.title).length === 1 ? p.title : p.id) + ')' : '') + (p.away_until ? ', away' : '');
  return {labels: all.map(label), id: text => (all.find(p => label(p) === text) || {}).id};
}
function awaySheet(p) {
  const own = !p, id = own ? org.me.user_id : p.id, name = own ? '' : who(p), pick = choices(org, id), body = own ? {} : {user_id: id};
  const told = r => r.passed_on || r.waiting ? [r.passed_on && things(r.passed_on) + (r.passed_on === 1 ? ' goes' : ' go') + ' to them now', r.waiting && things(r.waiting) + (r.waiting === 1 ? ' waits' : ' wait') + ' for ' + (own ? 'you' : name)].filter(Boolean).join('. ') + '.' : '';
  askFor({title: own ? 'When are you away?' : 'Who stands in for ' + name + '?',
    about: el('p', 'mute', 'Your stand-in answers under their own name. Private requests, and amounts above their limit, wait for ' + (own ? 'you' : name) + '.'),
    fields: [...(own ? [{name: 'from', label: 'First day', kind: 'date', value: today(), required: true, from_today: true}] : []),
      {name: 'until', label: 'Last day', kind: 'date', required: true, from_today: true, not_before: own ? 'from' : null, value: own ? null : isoDay(awayNow(id))},
      {name: 'stand_in', label: 'Who stands in', kind: 'choice', options: pick.labels, required: !own}],
    action: 'Save', send: v => call('POST', '/away', {...body, until: v.until, ...(v.from && v.from !== today() ? {from: v.from} : {}), ...(v.stand_in ? {stand_in: pick.id(v.stand_in)} : {})}),
    done: r => 'Saved. ' + told(r)});
  const choose = $('field-' + (own ? 2 : 1)), hint = el('p', 'hint');
  hint.setAttribute('aria-live', 'polite');
  choose.closest('label').after(hint);
  choose.addEventListener('change', async () => {
    const stand_in = pick.id(choose.value);
    hint.textContent = '';
    if (!stand_in) { hint.textContent = choose.value ? '' : 'Without one, everything waits for you.'; return; }
    try { const r = await call('POST', '/away/preview', {...body, stand_in}); if (pick.id(choose.value) === stand_in) hint.textContent = told(r) || 'Nothing is waiting now. New requests go to them.'; }
    catch (err) { hint.textContent = sentence(err.message); }
  });
}
const idOf = p => p && typeof p === 'object' ? p.id : p;
const awayNow = id => org.away.find(a => idOf(a.user_id) === id);
const isoDay = a => a ? isoOf(a.ends_at) : null;
function awayPart(o) {
  const me = o.me.user_id, mine = o.away.find(a => idOf(a.user_id) === me), name = x => who(typeof x === 'object' ? x : o.colleagues.find(p => p.id === x) || x);
  const others = o.away.filter(a => idOf(a.user_id) !== me);
  const line = a => (begun(a.starts_at) ? 'Until ' : 'From ' + dayOf(a.starts_at) + ' until ') + dayOf(a.ends_at) + (a.stand_in ? '. ' + name(a.stand_in) + ' stands in.' : '. Nobody stands in.');
  return el('section', '', el('h2', '', 'Away'), others.length > 0 && el('ul', 'rows', ...others.map(a => row(name(a.user_id), line(a)))),
    mine ? el('div', 'notice', el('p', '', el('b', '', begun(mine.starts_at) ? 'You are away' : 'You will be away')), el('p', '', line(mine)),
      button('btn', () => act(() => call('POST', '/away/end', {}), begun(mine.starts_at) ? 'Welcome back. New requests come to you again.' : 'Taken back.'), begun(mine.starts_at) ? 'I\'m back' : 'I\'m not going'))
      : button('btn', () => awaySheet(null), 'I\'ll be away'));
}

// ---------------------------------------------------------------- handing a task to a colleague

function handOn(s, step) {
  const pick = choices(org, org.me.user_id);
  askFor({title: 'Who takes this?', about: el('p', '', titleOf(s)), fields: [{name: 'to', label: 'Give it to', kind: 'choice', options: pick.labels, required: true}, {name: 'note', label: 'What should they know', kind: 'long', max: 500}],
    action: 'Hand it on', stamp: 'Given', send: v => call('POST', step + '/hand-on', {to: pick.id(v.to), note: v.note || null}), done: 'It is with them now, and they hear about it.'});
}
