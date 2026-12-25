// Changing how the app looks: for oneself, or for the whole company (its owner). Everything shows at once while choosing,
// and nothing is kept until "Save". It is only looks: no right, no number and no notice depends on it.

let looks = null, ownLook = {}, trying = null; // looks: what the server keeps (GET /look). trying: chosen in the open sheet, not saved
const lookFor = which => trying && trying.which === which ? {...worn(which, {}, {}), ...trying.look} : worn(which, (looks && looks.company) || {}, which === 'personal' ? ownLook : (looks && looks.mine) || {});
function relook() { layLook(); shown = tabsAt = ''; if ($('nav').hidden) return; draw(); if (room) showSaid(false); }
const tidy = l => l && {...l, company: Object.fromEntries(Object.entries(l.company).filter(([, v]) => v !== null))};
function tookLooks(l) { l = tidy(l); if (!l || trying || JSON.stringify(l) === JSON.stringify(looks)) return; const first = !looks; looks = l; relook(); if (first && side === 'work' && view === 'work' && !room) view = lookFor('work').first; }

// ---------------------------------------------------------------- the company's name and picture above the page

let logoUrl = '', logoOf = '';
function drawBrand() {
  const c = side === 'work' && key && now && !atDoor ? {...((looks && looks.company) || {}), ...(trying && trying.company ? trying.brand : {})} : {};
  $('company').textContent = c.name || ''; $('company').hidden = !c.name;
  if ((c.logo || '') !== logoOf) {
    logoOf = c.logo || ''; showLogo(null);
    if (logoOf.startsWith('logo_')) savedLogo(logoOf); else if (logoOf) showLogo(new Blob([Uint8Array.from(atob(logoOf), x => x.charCodeAt(0))], {type: 'image/png'}));
  }
}
function showLogo(blob) { if (logoUrl) URL.revokeObjectURL(logoUrl); logoUrl = blob ? URL.createObjectURL(blob) : ''; if (logoUrl) $('logo').src = logoUrl; else $('logo').removeAttribute('src'); $('logo').hidden = !logoUrl; }
// GET /look says only which picture it is (logo_...), so the picture itself comes once.
async function savedLogo(id) {
  const r = await fetch('/look/logo', {headers: {Authorization: 'Bearer ' + key}}).catch(() => null), blob = r && r.ok ? await r.blob() : null;
  if (logoOf !== id) return;
  if (blob) showLogo(blob); else logoOf = ''; // tried again when the page is drawn next
}
// Any picture becomes a small PNG on the phone, so the server never gets the original.
async function smallPicture(file) {
  const picture = await createImageBitmap(file);
  for (const most of [256, 128, 64]) {
    const k = Math.min(1, most / Math.max(picture.width, picture.height)), c = el('canvas'); c.width = Math.max(1, Math.round(picture.width * k)); c.height = Math.max(1, Math.round(picture.height * k));
    c.getContext('2d').drawImage(picture, 0, 0, c.width, c.height);
    const text = c.toDataURL('image/png').split(',')[1]; if (text.length < 130000) return text;
  }
  throw new Error('too big');
}

// ---------------------------------------------------------------- the sheet

const personalHubs = () => own ? friendHubs(own) : [];
const STYLES = [['network', 'Network'], ['signal', 'Signal'], ['core', 'Core']];
function customise(forCompany) {
  const which = side, company = (looks && looks.company) || {}, fixed = which === 'work' && !forCompany && company.own_colours === false;
  const base = forCompany || which === 'personal' ? worn(which, {}, {}) : worn('work', company, {}), saved = forCompany ? company : which === 'personal' ? ownLook : looks.mine;
  trying = {which, company: forCompany, look: forCompany ? worn('work', {}, company) : lookFor(which), brand: {name: company.name || '', logo: company.logo || ''}};
  let free = company.own_colours !== false;
  const at = trying, syncs = [], stage = el('div', 'stage'), wrong = el('div'); wrong.setAttribute('role', 'alert');
  const show_ = () => { relook(); stage.replaceChildren(...(at.look.hide.includes('picture') ? [el('p', 'mute', 'No picture at the top.')] : [picture(which === 'work' ? workWeb((now.rooms && now.rooms.servers) || [], queue(now).map(() => ({name: ''}))) : webOf(personalHubs(), []), '', .5)])); for (const s of syncs) s(); };
  const set = (k, v) => { at.look[k] = v; show_(); };
  const choose = (k, list, cls = 'seg', inside = (v, name) => [name]) => { const box = el('div', cls, ...list.map(([v, name]) => { const b = button('', () => set(k, v), ...inside(v, name)); syncs.push(() => b.setAttribute('aria-pressed', at.look[k] === v)); return b; })); box.setAttribute('role', 'group'); return box; };
  const part = (title, ...inside) => { const s = el('section', 'choice', el('h3', '', title), ...inside), box = inside.find(x => x && x.getAttribute && x.getAttribute('role') === 'group'); if (box) box.setAttribute('aria-label', title); return s; };
  const check = (text, is, turn) => { const i = el('input'); i.type = 'checkbox'; i.checked = is(); i.onchange = () => turn(i.checked); syncs.push(() => { i.checked = is(); }); return el('label', 'check', i, el('span', '', text)); };
  const swatch = v => { const s = el('i', 'swatch'); syncs.push(() => { const [a, b, , page] = coloursOf(v, isDark()); s.style.background = 'linear-gradient(135deg,' + rgb(a) + ' 45%,' + rgb(b) + ')'; s.style.borderColor = rgb(page); }); return s; };

  const colours = choose('colour', Object.keys(COLOURS).map(c => [c, COLOURS[c].name]), 'swatches', (v, name) => [swatch(v), name]), pick = el('input'), mine = el('label', '', el('i', 'swatch any'), 'My own', pick);
  pick.type = 'color'; pick.oninput = () => set('colour', pick.value); colours.append(mine);
  syncs.push(() => { const c = OWN_COLOUR.test(at.look.colour); mine.classList.toggle('on', c); if (c) pick.value = at.look.colour; else pick.value = toHex(coloursOf(at.look.colour, true)[4]); mine.firstChild.style.background = c ? at.look.colour : ''; });

  const names = Object.fromEntries((which === 'work' ? VIEWS : OWN_VIEWS)), order = el('div', 'order'); order.setAttribute('role', 'group');
  const move = (i, by) => { const t = [...at.look.tabs]; [t[i], t[i + by]] = [t[i + by], t[i]]; set('tabs', t); const b = order.children[i + by].querySelectorAll('button')[by < 0 ? 0 : 1]; (b.disabled ? order.children[i + by].querySelector('button:not(:disabled)') : b).focus(); };
  syncs.push(() => { if (order.dataset.is === String(at.look.tabs)) return; order.dataset.is = String(at.look.tabs); order.replaceChildren(...at.look.tabs.map((id, i) => {
    const left = button('', () => move(i, -1), '\u2039'), right = button('', () => move(i, 1), '\u203a'); left.disabled = !i; right.disabled = i === 3; left.setAttribute('aria-label', names[id] + ' further left'); right.setAttribute('aria-label', names[id] + ' further right');
    return el('div', '', icon(id), el('span', '', names[id]), el('div', '', left, right));
  })); });
  const hides = (k, text) => check(text, () => !at.look.hide.includes(k), on => set('hide', on ? at.look.hide.filter(x => x !== k) : [...at.look.hide, k]));

  const parts = [];
  if (forCompany) {
    const name = el('input'), file = el('input'); name.maxLength = 40; name.value = at.brand.name; name.autocomplete = 'off'; name.oninput = () => { at.brand.name = name.value.trim(); drawBrand(); };
    file.type = 'file'; file.accept = 'image/png,image/jpeg,image/webp'; file.onchange = async () => { if (!file.files[0]) return; try { const small = await smallPicture(file.files[0]); if (trying !== at) return; at.brand.logo = small; wrong.replaceChildren(); drawBrand(); gone.hidden = false; } catch { wrong.replaceChildren(el('p', 'warn', icon('triangle-alert'), el('span', '', 'This picture can\'t be read. Try a PNG or a JPG.'))); wrong.scrollIntoView({block: 'nearest'}); } };
    const gone = button('link', () => { at.brand.logo = ''; file.value = ''; drawBrand(); gone.hidden = true; }, 'Take the logo off'); gone.hidden = !at.brand.logo;
    parts.push(part('Your company', el('label', '', 'Name above the page', name), el('label', '', 'Logo', file), gone));
  }
  if (fixed) parts.push(el('p', 'mute', 'Your company chose the style and the colours. The rest is yours.'));
  else parts.push(part('Style', choose('style', STYLES)), part('Colour', colours));
  parts.push(part('Light or dark', choose('light', [['auto', 'Like my phone'], ['light', 'Light'], ['dark', 'Dark']])), part('Corners', choose('corners', [['round', 'Round'], ['sharp', 'Sharp']])), part('Movement', choose('motion', [['full', 'Moving'], ['off', 'Still']])),
    part('Order of the buttons', el('p', 'mute', names[which === 'work' ? 'work' : 'mine'] + ' stays in the middle.'), order));
  if (which === 'work') parts.push(part('Opens first', choose('first', VIEWS)));
  parts.push(part('What shows', hides('picture', 'Picture at the top'), which === 'work' && hides('chart', 'Line of days in Analytics'), which === 'work' && hides('calendar', 'Calendar in Analytics')));
  if (forCompany) parts.push(part('Your people', check('People may choose their own style and colour', () => free, on => { free = on; })));

  const send = async (look, back) => {
    const asked = [key, ownKey];
    save.disabled = plain.disabled = true;
    try {
      const fresh = await (which === 'personal' ? me('POST', '/look', {look}) : call('POST', forCompany ? '/look/company' : '/look', {look}));
      if (asked[0] !== key || asked[1] !== ownKey || trying !== at) return;
      if (which === 'work') looks = tidy(fresh); else ownLook = look;
      trying = null; closeSheet(); relook(); say(!back ? 'Saved.' + (now && now.personal && now.personal.made_up ? ' This is the made-up company, so it is forgotten when the server restarts.' : '') : 'Back to the ' + (which === 'work' && !forCompany && Object.keys(company).length ? 'company\'s look.' : 'template.'));
    } catch (err) { save.disabled = plain.disabled = false; wrong.replaceChildren(el('p', 'warn', icon('triangle-alert'), el('span', '', err.status ? sentence(err.message) : 'No connection. Try again.'))); }
  };
  const save = button('btn main', () => {
    const look = differs(at.look, base);
    if (fixed) for (const k of ['style', 'colour']) { delete look[k]; if (saved[k] !== undefined) look[k] = saved[k]; }
    if (forCompany) { for (const k of ['name', 'logo']) if (at.brand[k]) look[k] = at.brand[k]; if (!free) look.own_colours = false; }
    send(look);
  }, 'Save'), kept = forCompany ? Object.fromEntries(Object.entries(company).filter(([k]) => k === 'name' || k === 'logo')) : {}, plain = button('btn', () => send(kept, true), which === 'work' && !forCompany && Object.keys(company).length ? 'Back to the company\'s look' : 'Back to the template');
  sheet(forCompany ? 'The company\'s look' : 'Make it yours', stage, ...parts, wrong, el('div', 'row', button('btn', closeSheet, 'Go back'), save), Object.keys(saved).length > Object.keys(kept).length && plain);
  show_(); $('sheet').scrollTop = 0;
}
// Closed, by any way out: nothing of a sheet stays in the page (it may have shown a code), and a look that wasn't saved goes back.
$('sheet').addEventListener('close', () => { if ($('sheet').open) return; if ($('sheet').dataset.hold) return $('sheet').showModal(); $('sheet').replaceChildren(); if (trying) { trying = null; relook(); } });
const lookPart = o => looks && el('section', '', el('h2', '', 'How the app looks'), button('btn', () => customise(false), 'Make it yours'), o.me.role === 'owner' && looks.may_set && button('btn', () => customise(true), 'Set it for the company'));
