// Points to tick and a photo on a job (points.py). Each tick is kept by the server as it is made, and the photo goes on
// its own, so a phone that is closed in between loses nothing. "Done" counts only when nothing is missing.

const stepOf = s => '/cases/' + s.case_id + '/steps/' + s.step;
const pointsLeft = p => p.points.filter(x => !x.done && !x.not_needed);
const photoLeft = p => p.photo && !p.photos.length && !p.without;
const count = (n, one, many) => n + ' ' + (n === 1 ? one : many);
const asksFor = r => [(r.points || []).length && count(r.points.length, 'point to tick', 'points to tick'), r.photo && 'a photo'].filter(Boolean).join(' and ');
function missing(p, onItsWay = false) {
  const left = p ? pointsLeft(p).length : 0;
  return !p ? '' : left ? 'First tick what is done, or say why it doesn\'t apply. ' + count(left, 'point is', 'points are') + ' left.' : photoLeft(p) ? onItsWay ? 'The photo is still on its way.' : 'Add a photo first.' : '';
}
// The page is fetched again all the time, also while a tick or a photo is on its way. An answer that was asked for before
// the server had it doesn't know it yet, so what this phone did since is laid over it.
const ticks = new Map(), sending = new Set(), sent = new Map(); // point -> {at, now}, at is Infinity until the server has it; steps with a photo on its way; photo -> {step, at}
let choosing = null; // the open camera: the page behind it may be drawn anew, and the picture must still find its way
function keepTicks(d, began) {
  for (const s of d.stuck) if (s.proof) {
    for (const x of s.proof.points) { const t = ticks.get(stepOf(s) + '/' + x.n); if (t && t.at > began) Object.assign(x, t.now); }
    for (const [id, p] of sent) if (p.step === stepOf(s) && p.at > began && !s.proof.photos.includes(id)) s.proof.photos.push(id);
  }
}
// The same task on the page as it is now: it may have been drawn anew since the tap.
const proofNow = s => { const t = now && now.stuck.find(x => stepOf(x) === stepOf(s)); return (t && t.proof) || s.proof; };

// ---------------------------------------------------------------- for whoever does it

function proofPart(s) {
  const p = s.proof, box = el('div', 'proof'), room_ = el('div', 'proof'), wrong = el('div');
  if (!p) return null;
  wrong.setAttribute('role', 'alert');
  const failed = err => { if (box.isConnected) return wrong.replaceChildren(warning(trouble(err))); shown = ''; draw(); say(trouble(err)); };
  const head = el('p', 'how-far'), far = () => { const n = pointsLeft(p).length; head.textContent = n ? count(n, 'point', 'points') + ' left to tick' : 'Every point is settled'; };
  const line = x => {
    const id = stepOf(s) + '/' + x.n, other = button('dots', () => pointSheet(s, x), '\u2026'), b = button('', async () => {
      const last = ticks.get(id), asked = key;
      if (last && last.at === Infinity) return;
      const before = {done: x.done, not_needed: x.not_needed, by: x.by, at: x.at}, after = {done: !x.done, not_needed: null, by: x.done ? null : {id: org && org.me.user_id, name: org && org.me.name}, at: x.done ? null : Date.now() / 1000};
      ticks.set(id, {at: Infinity, now: after}); Object.assign(x, after); show(); wrong.replaceChildren();
      try { await call('POST', stepOf(s) + '/tick', {n: x.n, done: after.done}); if (asked === key) ticks.set(id, {at: Date.now(), now: after}); } catch (err) {
        if (asked !== key) return;
        ticks.delete(id);
        for (const p_ of [p, proofNow(s)]) Object.assign(p_.points[x.n - 1], before);
        show(); failed(err);
      }
    }), show = () => { b.replaceChildren(pointMark(x), el('span', '', el('b', '', x.text), x.not_needed ? el('small', '', 'Doesn\'t apply: ' + x.not_needed) : x.done && x.by && !isMe(x.by) && el('small', '', who(x.by)))); b.setAttribute('aria-pressed', x.done); other.hidden = x.done; far(); };
    other.setAttribute('aria-label', 'If it doesn\'t apply: ' + x.text); show();
    return el('li', '', b, other);
  };
  const photos = () => room_.replaceChildren(...[p.photos.length && shots(p.photos, inTurn() ? null : id => takeAway(s, id)), p.without && !p.photos.length && el('p', '', who(p.without) + ' said that it goes without a photo.'), addPhoto()].filter(Boolean));
  const addPhoto = () => {
    const file = el('input'); file.type = 'file'; file.accept = 'image/*'; file.hidden = true;
    const b = button('btn', () => { choosing = file; file.click(); }, icon('camera'), sending.has(stepOf(s)) ? 'Sending the photo' : p.photos.length ? 'Another photo' : 'Add a photo');
    b.disabled = sending.has(stepOf(s));
    file.onchange = async () => {
      const asked = key; wrong.replaceChildren();
      if (!file.files[0]) return;
      sending.add(stepOf(s)); b.disabled = true; b.lastChild.textContent = 'Sending the photo';
      if (!box.isConnected) { shown = ''; draw(); }
      let wentWrong = null;
      try {
        const content = await forSending(file.files[0]), {id} = await call('POST', '/cases/' + s.case_id + '/originals', {content});
        if (asked !== key) return;
        sent.set(id, {step: stepOf(s), at: Date.now()});
        for (const p_ of new Set([p, proofNow(s)])) if (!p_.photos.includes(id)) p_.photos.push(id);
        say('The photo is added.');
      } catch (err) { wentWrong = err; }
      if (asked !== key) return;
      sending.delete(stepOf(s));
      if (box.isConnected) photos(); else { shown = ''; draw(); }
      if (wentWrong) failed(wentWrong);
    };
    return el('div', '', b, file);
  };
  if (p.points.length) box.append(head, el('ul', 'lines ticks', ...p.points.map(line)));
  if (p.photo) { photos(); box.append(room_); }
  box.append(wrong);
  return box;
}
const pointMark = x => { if (!x.not_needed) return doneMark(x.done); const t = el('i', 'box skip', icon('minus')); t.setAttribute('aria-hidden', 'true'); return t; };
// Nobody should tick what they did not do, so a point can also be settled with a reason.
function pointSheet(s, x) {
  const id = stepOf(s) + '/' + x.n, last = ticks.get(id), asked = key, send = async reason => {
    await call('POST', stepOf(s) + '/tick', {n: x.n, done: false, ...(reason ? {reason} : {})});
    if (asked !== key) return;
    ticks.set(id, {at: Date.now(), now: {done: false, not_needed: reason || null, by: reason ? {id: org && org.me.user_id, name: org && org.me.name} : null, at: reason ? Date.now() / 1000 : null}});
  };
  if (last && last.at === Infinity) return;
  if (x.not_needed) return askFor({title: 'Does it apply after all?', about: el('p', '', x.text), fields: [], action: 'It applies', send: () => send(null), done: 'It is open again.'});
  askFor({title: 'It doesn\'t apply?', about: el('p', '', x.text), fields: [{name: 'reason', label: 'The reason', kind: 'long', max: 200, required: true}], action: 'Send', send: v => send(v.reason), done: 'Saved. Whoever asked reads your reason.'});
}
// Drawn again on the phone, at most 1600 pixels: quick to send, and without the place and the time that a camera writes into it.
async function forSending(file) {
  let picture;
  try { picture = await createImageBitmap(file); } catch (err) { throw stopped('This picture can\'t be read. Take a new one, or choose another.'); }
  const k = Math.min(1, 1600 / Math.max(picture.width, picture.height)), c = el('canvas'), pen = c.getContext('2d');
  c.width = Math.max(1, Math.round(picture.width * k)); c.height = Math.max(1, Math.round(picture.height * k));
  pen.fillStyle = '#fff'; pen.fillRect(0, 0, c.width, c.height); pen.drawImage(picture, 0, 0, c.width, c.height); picture.close();
  return c.toDataURL('image/jpeg', .82).split(',')[1];
}
const takeAway = (s, id) => askFor({title: 'Take this photo away?', about: el('p', '', 'It is erased, and nobody can see it any more.'), fields: [], action: 'Take it away', send: () => call('POST', '/originals/' + id + '/erase'), done: 'The photo is erased.'});

// ---------------------------------------------------------------- for whoever looks at it

function shots(ids, away) {
  return el('div', 'shots', ...ids.map((id, i) => {
    const name = 'Photo ' + (i + 1), img = el('img'), b = button('', () => { if (!img.src) return; const big = el('img'); big.src = img.src; big.alt = name; sheet(name, el('figure', '', big), away && button('btn', () => away(id), 'Take it away'), button('btn main', closeSheet, 'Close')); }, img);
    img.alt = name;
    fileOf({id}).then(url => { img.src = url; }, () => b.replaceChildren(el('span', '', name + ' can\'t be shown')));
    return b;
  }));
}
function shownProof(p) {
  return el('div', 'proof', p.points.length > 0 && el('ul', 'lines ticks', ...p.points.map(x => el('li', '', el('div', 'point', pointMark(x), el('span', '', el('b', '', x.text), x.not_needed && el('small', '', 'Doesn\'t apply: ' + x.not_needed), el('small', '', x.by ? who(x.by) + ', ' + since(x.at).replace('since ', '') : 'Not yet')))))),
    p.photos.length > 0 && shots(p.photos), p.photo && !p.photos.length && el('p', 'mute', p.without ? 'Without a photo. ' + who(p.without) + ' said that this is fine.' : 'No photo yet.'));
}
// At the last look: what was ticked and shown. When the job came back once, the newest round is open and the rest folded.
function proofsPart(s) {
  const all = s.proofs || [], newest = all.at(-1), older = all.slice(0, -1);
  if (!newest) return null;
  if (s.proof) return el('details', '', el('summary', '', 'What was done before'), ...all.map(shownProof));
  return el('div', 'proof', el('b', '', 'What was done'), shownProof(newest), older.length > 0 && el('details', '', el('summary', '', 'Before it came back'), ...older.map(shownProof)));
}
async function howFar(a) {
  const asked = key;
  try {
    const c = await call('GET', '/cases/' + a.case_id + '/card'), all = c.proof || [];
    if (asked !== key) return;
    const free = !inTurn() && !(c.with || []).some(isMe) && all.find(photoLeft);
    sheet(titleOf(c), (c.with || []).length > 0 && el('p', 'mute', 'With ' + people(c.with) + (c.since ? ' ' + since(c.since) : '') + '.' + (c.due ? ' Needed ' + byWhen(c.due) + '.' : '')), ...all.map(shownProof),
      free && button('btn', () => askFor({title: 'Go on without a photo?', about: el('p', '', 'For example when the camera is broken. It stays on record that you said so.'), fields: [], action: 'No photo needed', send: () => call('POST', '/cases/' + a.case_id + '/steps/' + free.step + '/no-photo'), done: 'They can finish it without a photo.'}), 'It can go without a photo'),
      button('btn main', closeSheet, 'Close'));
  } catch (err) { say(trouble(err)); }
}

// ---------------------------------------------------------------- when giving the job

function proofForm(d) {
  const box = el('div', 'choice'), list = el('div', 'to-tick'), photo = el('input'), inputs = [], changed = () => box.dispatchEvent(new Event('changed', {bubbles: true}));
  const more = button('btn', () => { add('').focus(); changed(); }), show = () => { more.textContent = inputs.length ? 'Another point' : 'Add points to tick'; more.hidden = inputs.length >= 20; };
  const add = text => {
    const i = el('input'), off = button('dots', () => { const at = inputs.indexOf(i); inputs.splice(at, 1); line.remove(); show(); changed(); (inputs[at] || more).focus(); }, '\u00d7'), line = el('div', '', i, off);
    i.maxLength = 200; i.value = text; i.autocomplete = 'off'; i.setAttribute('aria-label', 'Point to tick'); off.setAttribute('aria-label', 'Take this point off');
    i.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); if (i.value.trim() && !more.hidden) more.click(); } };
    inputs.push(i); list.append(line); show();
    return i;
  };
  photo.type = 'checkbox'; photo.checked = Boolean(d.photo);
  for (const text of d.points || []) add(text);
  show();
  box.append(el('h3', '', 'Before it counts as done'), list, more, el('label', 'check', photo, 'Ask for a photo'));
  return {box, read: () => { const points = inputs.map(i => i.value.trim()).filter(Boolean); return {...(points.length ? {points} : {}), ...(photo.checked ? {photo: true} : {})}; }};
}
