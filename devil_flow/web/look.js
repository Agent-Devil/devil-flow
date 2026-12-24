// The look: a floor whose colours belong to the day of the week, and powder on it. The buttons that say yes, the
// pictures in the bottom bar and the day's line are drawn here. Everything works and can be read without it.
//
// d and l are the dark and the light floor: near the light, away from it, the powder of the line, and four spices.
const FLOORS = [
  {d: ['#4a1c4e', '#1b0a22', '#fbeede', ['#f6b73c', '#7fd0a0', '#f59ac0', '#8cc4f2']], l: ['#f7e6f3', '#e3c6de', '#5a1660', ['#b86e00', '#1f7a50', '#b0306f', '#2463a8']]},
  {d: ['#5c3410', '#241204', '#fff0d6', ['#ffc24a', '#9ad67c', '#f7a7b8', '#8fd0ea']], l: ['#fdeccd', '#f0cf98', '#6a3a05', ['#a35c00', '#3d7419', '#a83160', '#1f6a94']]},
  {d: ['#1e2a78', '#0a0f35', '#eef0ff', ['#ffd057', '#7fe0c0', '#ff9fc8', '#9bb8ff']], l: ['#e4e8ff', '#c2caf4', '#1c2a86', ['#a06400', '#12745a', '#b02a72', '#3350c4']]},
  {d: ['#2f4a16', '#101c06', '#f8f6dc', ['#ffd23f', '#a8e06a', '#ffa3b5', '#86d3e8']], l: ['#eaf4d4', '#c9dfa2', '#33560c', ['#966400', '#3a7a10', '#ab2f63', '#1c6d86']]},
  {d: ['#0b5560', '#04202b', '#f5efdf', ['#ffc53d', '#6fd6a4', '#ff9cb8', '#7cc9f5']], l: ['#d8f1ef', '#a3d6d6', '#07505c', ['#955a00', '#0e7350', '#ad2b63', '#17629c']]},
  {d: ['#6a2348', '#2a0819', '#fff0ee', ['#ffc657', '#8fdcae', '#ffb0d0', '#9ccbff']], l: ['#fde4ee', '#f2bcd2', '#771b4b', ['#9c5a00', '#1d7549', '#ad2470', '#285fa8']]},
  {d: ['#36393f', '#101216', '#f6f1e4', ['#ffcb45', '#8ad99c', '#f9a3c4', '#8fc6f0']], l: ['#eceae4', '#cfccc2', '#2d2f36', ['#935c00', '#22724a', '#a72e67', '#22629a']]},
];
const darkPhone = matchMedia('(prefers-color-scheme:dark)'), calmPhone = matchMedia('(prefers-reduced-motion:reduce)');
let floor = null, floorDay = -1;
// The Personal side lies three days further on, so the two sides never have the same colours.
function floorFor(day, which) {
  const dark = darkPhone.matches, [hi, lo, line, spices] = FLOORS[which === 'personal' ? (day + 3) % 7 : day][dark ? 'd' : 'l'];
  return {hi, page: lo, line, spices, gold: dark ? spices[0] : '#f4b52a'};
}
function layFloor() { floorDay = new Date().getDay(); floor = floorFor(floorDay, side); paint(document.documentElement, floor); }
function paint(on, {hi, page: lo, line, spices, gold}) {
  const dark = darkPhone.matches, rgb = [1, 3, 5].map(i => parseInt(line.slice(i, i + 2), 16)).join(' '), set = (k, v) => on.style.setProperty('--' + k, v);
  set('hi', hi); set('page', lo); set('ink', dark ? line : Muggu.mix(line, -.35)); set('gold', gold); set('on-gold', dark ? lo : Muggu.mix(line, -.45)); set('link', spices[0]);
  set('mute', 'color-mix(in srgb,' + line + (dark ? ' 80%,' + hi : ' 88%,' + lo) + ')'); set('rule', 'rgb(' + rgb + '/.24)'); set('wash', 'rgb(' + rgb + '/.09)');
}
// Specks of stone, drawn once. The policy of this page allows blob pictures only.
function layStone() {
  const c = el('canvas'), g = c.getContext('2d'), r = Muggu.rng('stone');
  c.width = c.height = 220;
  for (let i = 0; i < 5200; i++) { g.fillStyle = r() < .5 ? 'rgb(255 255 255/' + r() * .075 + ')' : 'rgb(0 0 0/' + r() * .13 + ')'; const s = r() < .985 ? 1 : 2; g.fillRect(r() * 220, r() * 220, s, s); }
  c.toBlob(b => b && document.documentElement.style.setProperty('--stone', 'url(' + URL.createObjectURL(b) + ')'));
}
function drawn(size, options, upto = 1) {
  const c = el('canvas'); c.setAttribute('aria-hidden', 'true');
  c.floor = new Muggu.Floor(c, {line: floor.line, dot: floor.spices[0], ...options, size});
  c.floor.pour(0, upto);
  return c;
}
// Where each button of the bottom bar gets its picture: the same one line, round fewer dots.
const NAV_LINE = {chats: 'two', analytics: 'pair', work: 'plus', news: 'tall', organisation: 'four', talk: 'two', status: 'oblong', mine: 'plus', share: 'hut', friends: 'nine'};
const navPicture = (id, on) => { const mid = id === 'work' || id === 'mine'; return drawn(mid ? 60 : 32, {shape: NAV_LINE[id], seed: id, line: on ? floor.spices[0] : floor.line, dot: on ? floor.line : floor.spices[0], width: mid ? 2.2 : 1.6, pad: mid ? 4 : 3, fills: id === 'mine' ? [0, 1, 2, 3, 0].map(i => floor.spices[i]) : null}); };

// A heap: powder pressed into the shape of the button it lies under, loose at the edge.
function heap(b) {
  const W = b.offsetWidth, H = b.offsetHeight, look = [W, H, floor.gold].join();
  if (!W || b.dataset.heap === look) return;
  b.dataset.heap = look;
  const old = b.querySelector(':scope>canvas.heap'), c = el('canvas', 'heap'), g = c.getContext('2d'), d = Math.min(2, devicePixelRatio), r = Muggu.rng(look), cols = Muggu.shades(floor.gold), R = Math.min(24, H / 2);
  c.setAttribute('aria-hidden', 'true');
  c.width = (W + 14) * d; c.height = (H + 14) * d; c.style.width = W + 14 + 'px'; c.style.height = H + 14 + 'px'; g.scale(d, d); g.translate(7, 7);
  const light = g.createLinearGradient(0, 0, W * .3, H);
  light.addColorStop(0, Muggu.mix(floor.gold, .14)); light.addColorStop(1, Muggu.mix(floor.gold, -.1));
  g.fillStyle = light; g.beginPath(); g.roundRect(0, 0, W, H, R); g.fill();
  const around = 2 * (W + H);
  for (let i = 0; i < around * 5; i++) {
    let t = r() * around, x = 0, y = 0;
    if (t < W) x = t; else if ((t -= W) < H) { x = W; y = t; } else if ((t -= H) < W) { x = t; y = H; } else y = t - W;
    const cx = Math.max(R, Math.min(W - R, x)), cy = Math.max(R, Math.min(H - R, y)), far = Math.hypot(x - cx, y - cy);
    if (far > R) { x = cx + (x - cx) * R / far; y = cy + (y - cy) * R / far; }
    const s = .5 + r() * 1.1; g.fillStyle = cols[r() * 6 | 0]; g.fillRect(x + (r() + r() - 1) * 4.6, y + (r() + r() - 1) * 4.6, s, s);
  }
  const soft = [Muggu.mix(floor.gold, .12), Muggu.mix(floor.gold, -.06)];
  for (let i = 0; i < W * H / 14; i++) { const s = .5 + r() * .8; g.fillStyle = soft[r() * 2 | 0]; g.fillRect(2 + r() * (W - 4), 2 + r() * (H - 4), s, s); }
  if (old) old.replaceWith(c); else b.prepend(c);
}
const HEAPS = '.main,.yes,nav i';
const sizes = new ResizeObserver(list => { for (const x of list) heap(x.target); });
let sweeping = 0;
function sweep() { sweeping = 0; sizes.disconnect(); for (const b of document.querySelectorAll(HEAPS)) sizes.observe(b); }
new MutationObserver(list => { if (!sweeping && list.some(m => [...m.addedNodes].some(n => n.nodeType === 1 && !n.classList.contains('heap')))) sweeping = requestAnimationFrame(sweep); }).observe(document.body, {childList: true, subtree: true});

// Powder in the air, when some of it is poured.
let motes = [];
function puff(x, y, cols, n, power) {
  if (calmPhone.matches) return;
  const still = !motes.length;
  for (let i = 0; i < n && motes.length < 1500; i++) { const a = Math.random() * 6.283, v = Math.random() * power; motes.push([x, y, Math.cos(a) * v, Math.sin(a) * v - .5 * power, 1, cols[Math.random() * cols.length | 0], .6 + Math.random() * 1.5]); }
  if (still) requestAnimationFrame(fly);
}
function fly() {
  const c = $('air'), g = c.getContext('2d'), d = Math.min(2, devicePixelRatio);
  if (c.width !== Math.round(innerWidth * d) || c.height !== Math.round(innerHeight * d)) { c.width = Math.round(innerWidth * d); c.height = Math.round(innerHeight * d); }
  g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, innerWidth, innerHeight);
  motes = motes.filter(m => { m[0] += m[2]; m[1] += m[3]; m[3] += .14; m[2] *= .985; m[4] -= .02; if (m[4] <= 0) return false; g.globalAlpha = m[4]; g.fillStyle = m[5]; g.fillRect(m[0], m[1], m[6], m[6]); return true; });
  g.globalAlpha = 1;
  if (motes.length) requestAnimationFrame(fly);
}

// ---------------------------------------------------------------- the day's line

// What this person finished today is powder on the floor; what still waits for them is the rest of the line. When nothing
// waits, the line meets itself.
let lineAt = null; // what the line showed last, so that only the new part is poured
function dayLine(day) {
  if (!day || !(day.done + day.left > 0)) return null;
  const {done, left} = day, share = done / (done + left), size = Math.min(360, Math.max(230, innerHeight * .4));
  const from = calmPhone.matches ? share : lineAt && lineAt.day === floorDay && lineAt.share <= share ? lineAt.share : 0;
  const c = drawn(size, {shape: 'lamp', seed: 'day' + floorDay + ((org && org.me.id) || '')}, from);
  c.floor.trace(); lineAt = {day: floorDay, share};
  const box = el('section', 'day' + (left ? '' : ' closed'), c, left ? el('p', '', el('b', '', String(done)), el('span', '', 'done today'), el('span', 'mute', left + ' waiting for you'))
    : el('p', '', el('strong', '', 'The line is closed'), el('span', 'mute', done === 1 ? 'You finished the one thing for today.' : 'You finished all ' + done + ' things for today.')));
  if (left) box.style.minHeight = size * .96 + 'px';
  if (from < share) requestAnimationFrame(() => {
    const cols = Muggu.shades(floor.line), at = () => c.getBoundingClientRect();
    c.floor.run(share, 500 + 1300 * (share - from), (x, y) => { const r = at(); if (r.bottom > 0) puff(r.left + x, r.top + y, cols, 4, 1.1); })
      .then(() => { const r = at(); if (!left && from > 0) puff(r.left + r.width / 2, r.top + r.height / 2, floor.spices.concat(floor.line), 600, 7); });
  });
  return box;
}
