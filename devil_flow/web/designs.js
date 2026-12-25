// The designs the owner and managers ask for (designs.py): a part of the Work page, and a sheet for each one.

const MADE = {page: 'A web page', screen: 'An app screen'};
const HOW_FAR = {wanted: 'Not started', waiting: 'Being made', making: 'Being made', questions: 'Has a question for you', ready: 'Ready to look at', approved: 'Approved', failed: 'Could not be made'};
const NEEDS_YOU = ['questions', 'ready', 'failed']; // someone has to look before it goes on
function designsPart(d) {
  if (!d || !(d.on || d.items.length)) return null;
  const list = [...d.items].sort((a, b) => NEEDS_YOU.includes(b.status) - NEEDS_YOU.includes(a.status));
  return el('section', '', el('h2', '', 'Web pages and screens'), !list.length && el('p', 'mute', 'Say what you need, and the Designer makes it. You look at it and ask for changes until it is right.'),
    list.length > 0 && el('ul', 'lines', ...list.map(x => line(x.title, HOW_FAR[x.status] + (x.for ? ', for ' + x.for : ''), () => designSheet(x.id), NEEDS_YOU.includes(x.status) && el('i', 'light on')))),
    !d.on && el('p', 'mute', 'The Designer is not switched on yet.'),
    d.on && (d.left > 0 ? button('btn', askDesign, 'Ask for a design') : el('p', 'mute', 'This month\'s designs are used up. A place comes free as they get older than 30 days.')));
}
function askDesign() {
  askFor({title: 'What should be designed?', about: el('p', 'mute', 'The owner and managers can see this. Nothing is published.'), action: 'Make it',
    fields: [{name: 'kind', label: 'What kind?', kind: 'choice', options: Object.values(MADE), value: MADE.page, required: true}, {name: 'brief', label: 'Who opens it, and what should they do there?', kind: 'long', required: true, max: 4000},
      {name: 'facts', label: 'Texts, prices or names it must use', kind: 'long', max: 8000}],
    send: (v, once) => call('POST', '/designs', {kind: Object.keys(MADE).find(k => MADE[k] === v.kind), brief: v.brief, facts: v.facts, send_id: once}), done: 'It is being made. It shows here when there is something to look at.'});
}
const bulleted = (title, items) => items.length > 0 && el('div', '', el('b', '', title), el('ul', '', ...items.map(t => el('li', '', t))));
async function designSheet(id) {
  const asked = key;
  let x;
  try { x = await call('GET', '/designs/' + id); } catch (err) { return say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
  if (asked !== key) return;
  const at = '/designs/' + id, on = now.designs.on && now.designs.left > 0, made = x.versions[0], tell = (what, done) => async e => {
    const b = e.currentTarget; b.disabled = true;
    try { await call('POST', at + '/' + what, what === 'approve' ? {version: x.version} : {}); closeSheet(); await load(); say(done); } catch (err) { b.disabled = false; say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
  };
  if (x.status === 'questions') return askFor({title: x.questions.length > 1 ? 'A few questions first' : 'One question first', about: el('p', 'mute', 'About: ' + x.title + '. Leave one empty if the Designer may decide.'), action: 'Send',
    fields: x.questions.map((q, i) => ({name: 'q' + i, label: q, kind: 'long', max: 2000, aside: ' '})), send: v => call('POST', at + '/answer', {answers: x.questions.map((q, i) => v['q' + i] || '')}), done: 'Thank you. It is being made now.'});
  const change = () => askFor({title: 'What should change?', about: null, fields: [{name: 'words', label: 'Say it in your own words', kind: 'long', required: true, max: 2000, value: x.change}], action: 'Send',
    send: v => call('POST', at + '/change', v), done: 'It is being changed. The version you saw stays until then.'});
  const off = button('btn', () => askFor({title: 'Take it off the list?', about: el('p', '', x.title), fields: [], action: 'Take it off', send: () => call('POST', at + '/remove'), done: 'Taken off.'}), 'Not needed');
  const busy = x.status === 'waiting' || x.status === 'making', seen = [];
  if (made) {
    const frame = el('iframe', 'design'), full = el('a', 'btn', 'Open it full size');
    frame.src = made.see; frame.title = x.title; frame.setAttribute('sandbox', 'allow-scripts'); full.href = made.see; full.target = '_blank'; full.rel = 'noopener noreferrer';
    seen.push(frame, full, bulleted('Made up, so please check', x.about.invented), bulleted('Not checked', x.about.not_checked), bulleted('Could be better', x.about.could_be_better));
    if (x.versions.length > 1) seen.push(el('p', '', 'Earlier: ', ...x.versions.slice(1).flatMap(v => { const a = el('a', '', 'version ' + v.n); a.href = v.see; a.target = '_blank'; a.rel = 'noopener noreferrer'; return [a, ' ']; })));
  }
  const trouble = x.trouble && el('p', 'warn', icon('triangle-alert'), el('span', '', x.trouble + (made ? ' This is still the version from before.' : '')));
  sheet(x.title, el('p', 'mute', MADE[x.kind] + (x.for ? ', for ' + x.for : x.by ? ', asked for by ' + who(x.by) : '') + (x.version ? '. Version ' + x.version : '')), trouble,
    busy && el('p', '', 'It is being made. This takes some minutes, and you can close this.'), !made && x.brief !== x.title && el('p', 'practice', x.brief), ...seen,
    x.status === 'wanted' && on && button('btn main', tell('start', 'It is being made.'), 'Start making it'),
    x.status === 'failed' && on && button('btn main', tell('start', 'It is being made again.'), 'Try again'),
    x.status === 'ready' && button('btn main', tell('approve', 'Approved. You can get the files now. Nothing was published.'), 'This is right'),
    x.status === 'approved' && button('btn main', async e => {
      const b = e.currentTarget; b.disabled = true;
      try {
        const r = await fetch(at + '/file', {headers: {Authorization: 'Bearer ' + key}});
        if (!r.ok) throw new Error();
        const a = el('a'); a.href = URL.createObjectURL(await r.blob()); a.download = 'design.zip'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      } catch (err) { say('The files can\'t be fetched right now. Try again.'); } finally { b.disabled = false; }
    }, 'Get the files'),
    ['ready', 'approved'].includes(x.status) && on && button('btn', change, 'Ask for a change'), x.status !== 'making' && off, button('btn', closeSheet, 'Close'));
}
