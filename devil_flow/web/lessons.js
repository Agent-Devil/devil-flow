// Learning (lessons.py), the second half of the Work page: things to watch, read or try.

const KINDS = {video: 'Video', pdf: 'PDF', practice: 'Practice'};
function learningView(d) {
  if (!d) return [el('p', 'mute', 'Learning can\'t be shown right now.')];
  const given = d.items.filter(x => x.given_to_me), open = given.filter(x => !x.done_at), done = given.filter(x => x.done_at), others = d.items.filter(x => !x.given_to_me);
  const list = items => el('ul', 'lines', ...items.map(x => line(x.title, KINDS[x.kind] + (x.by ? ', from ' + who(x.by) : ''), () => lessonSheet(x), drawn(56, {shape: 'star', seed: x.id, line: x.done_at ? floor.spices[0] : floor.line, dot: floor.spices[1], width: 1.6}, x.done_at ? 1 : 0))));
  return [el('section', 'first', el('h2', 'large', open.length ? open.length + (open.length === 1 ? ' lesson to finish' : ' lessons to finish') : given.length ? 'All lessons finished' : 'No lessons yet'),
    !given.length && el('p', 'mute', 'When someone gives you something to learn, it shows here.'), list([...open, ...done])),
  others.length > 0 && el('section', '', el('h2', '', 'Given to others'), list(others)), d.may_add && button('btn', addLesson, 'Add something to learn')].filter(Boolean);
}
function lessonSheet(x) {
  const boss = org && org.me.role === 'owner', c = drawn(Math.min(260, innerWidth - 90), {shape: 'star', seed: x.id, line: floor.spices[0], dot: floor.line}, x.done_at ? 1 : 0), out = [];
  c.floor.trace(); c.classList.add('middle');
  if (x.link) { const a = el('a', 'btn main', x.kind === 'pdf' ? 'Open the PDF' : 'Watch it'); a.href = x.link; a.target = '_blank'; a.rel = 'noopener noreferrer'; out.push(a); }
  if (x.file) out.push(button('btn main', async e => { const b = e.currentTarget; b.disabled = true; try { const a = el('a'); a.href = await lessonFile(x); a.download = x.file.name; a.click(); } catch (err) { say(err.message); } finally { b.disabled = false; } }, 'Get the PDF'));
  if (x.words) out.push(el('p', 'practice', x.words));
  sheet(x.title, el('p', 'mute', KINDS[x.kind] + (x.by ? ', from ' + who(x.by) : '')), c, ...out,
    x.given_to_me && !x.done_at && button(out.some(o => o.classList.contains('main')) ? 'btn' : 'btn main', async e => {
      const b = e.currentTarget; b.disabled = true;
      try { await call('POST', '/learning/' + x.id + '/done', {done: true}); await c.floor.run(1, 1100, (px, py) => { const r = c.getBoundingClientRect(); puff(r.left + px, r.top + py, Muggu.shades(floor.spices[0]), 4, 1.2); }); closeSheet(); await load(); say('Finished.'); } catch (err) { b.disabled = false; say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
    }, 'I finished it'),
    x.done_at && button('btn', () => { closeSheet(); act(() => call('POST', '/learning/' + x.id + '/done', {done: false}), 'It is open again.'); }, 'Not finished after all'),
    (x.mine || boss) && button('btn', () => giveLesson(x), 'Give it to someone'), (x.mine || boss) && button('btn', () => lessonPeople(x), 'Who has finished it?'),
    (x.mine || boss) && button('btn', () => askFor({title: 'Remove this lesson?', about: el('p', '', x.title), fields: [], action: 'Remove it', send: () => call('POST', '/learning/' + x.id + '/remove'), done: 'Removed.'}), 'Remove it'), button('btn', closeSheet, 'Close'));
}
async function lessonFile(x) {
  const asked = key, r = await fetch('/learning/' + x.id + '/file', {headers: {Authorization: 'Bearer ' + key}});
  if (!r.ok) throw new Error('This file can\'t be opened.');
  const file = await r.blob();
  if (asked !== key) throw new Error('Someone else is signed in now.');
  if (!files.has(x.id)) files.set(x.id, URL.createObjectURL(file));
  return files.get(x.id);
}
async function lessonPeople(x) {
  try {
    const got = await call('GET', '/learning/' + x.id + '/people');
    sheet('Who has finished it?', el('p', 'mute', x.title), got.people.length ? el('ul', 'lines', ...got.people.map(p => { const li = el('li'); li.append(el('div', '', face(p.person, 44), el('span', '', el('b', '', who(p.person)), el('small', '', p.done_at ? 'Finished ' + since(p.done_at).replace('since ', '') : 'Not yet')))); return li; })) : el('p', '', 'It hasn\'t been given to anyone yet.'), button('btn main', closeSheet, 'Close'));
  } catch (err) { say(err.status ? sentence(err.message) : 'No connection. Try again.'); }
}
async function giveLesson(x) {
  const servers = org.me.role === 'owner' ? (await call('GET', '/servers').catch(() => ({servers: []}))).servers : [];
  const to = [...servers.flatMap(s => s.roles.map(r => ({label: r.name + ' in ' + s.name, body: {role: r.id}}))), ...org.colleagues.map(p => ({label: who(p), body: {user_id: p.id}}))];
  if (!to.length) return say('There is nobody else here yet.');
  askFor({title: 'Who should learn this?', about: el('p', '', x.title), fields: [{name: 'to', label: 'Person or role', kind: 'choice', options: to.map(t => t.label), required: true}], action: 'Give it',
    send: v => call('POST', '/learning/' + x.id + '/give', {...to.find(t => t.label === v.to).body, given: true}), done: 'Given. It shows on their Learning page.'});
}
function addLesson() {
  const title = {name: 'title', label: 'What is it called?', required: true, max: 120}, then = made => { giveLesson({id: made.id, title: made.title}); load(); };
  const ask = (heading, fields, body) => { let made; askFor({title: heading, about: null, fields: [title, ...fields], action: 'Add it', send: async v => { made = {...await call('POST', '/learning', {title: v.title, ...await body(v)}), title: v.title}; }, after: () => then(made)}); };
  sheet('What do you want to add?', button('btn main', () => ask('Add a video', [{name: 'link', label: 'Address of the video', kind: 'url', required: true, max: 1000}], v => ({kind: 'video', link: v.link})), 'A video'),
    button('btn', () => ask('Add a PDF', [{name: 'file', label: 'PDF, up to 3 MB', kind: 'file', required: true}], async v => ({kind: 'pdf', file: {name: v.file.name, content: await base64(v.file)}})), 'A PDF'),
    button('btn', () => ask('Add something to practise', [{name: 'words', label: 'What should they do?', kind: 'long', required: true, max: 4000}], v => ({kind: 'practice', words: v.words})), 'Something to practise'), button('btn', closeSheet, 'Go back'));
}
const base64 = file => new Promise((ok, no) => {
  if (file.size > 3e6) return no(Object.assign(new Error(), {told: 'This PDF is bigger than 3 MB. Make it smaller, or add a link.'}));
  const r = new FileReader(); r.onload = () => ok(r.result.split(',')[1]); r.onerror = () => no(Object.assign(new Error(), {told: 'This file could not be read.'})); r.readAsDataURL(file);
});
