// The look: deep blue (violet on the Personal side), cards like glass, and light that runs along the lines of a network.
// Everything works and can be read without the moving pictures, and they stand still for someone who asked for less motion.
//
// The five colours of a side: where light starts, where it ends, words, ground, and the fill under white words.
const LOOKS = {
  work: {dark: [[62, 140, 255], [86, 240, 205], [236, 244, 255], [8, 16, 34], [31, 102, 224]], light: [[24, 100, 235], [0, 135, 112], [10, 25, 52], [232, 240, 252], [24, 92, 220]]},
  personal: {dark: [[150, 120, 255], [255, 170, 205], [246, 240, 255], [20, 13, 38], [112, 72, 220]], light: [[105, 70, 220], [160, 50, 180], [33, 18, 66], [243, 236, 252], [105, 66, 214]]},
};
const darkPhone = matchMedia('(prefers-color-scheme:dark)'), calmPhone = matchMedia('(prefers-reduced-motion:reduce)');
let side = 'work', hue = null, drawnDay = -1;
const hueFor = which => { const [a, b, ink, page, fill] = LOOKS[which][darkPhone.matches ? 'dark' : 'light']; return {a, b, ink, page, fill}; };
function layLook() { drawnDay = new Date().getDay(); hue = hueFor(side); paint(document.documentElement, hue); }
function paint(on, colours) { for (const k in colours) on.style.setProperty('--' + k, colours[k].join(' ')); }
const rgb = (c, a = 1) => 'rgb(' + c.join(' ') + '/' + a + ')', between = (a, b, k) => a + (b - a) * k, blend = (a, b, k) => a.map((v, i) => Math.round(between(v, b[i], k)));

Object.assign(ICONS, { // drawn for this page
  chats: '<path d="M4 5.5h16v11H11l-4.5 4v-4H4z"/>', analytics: '<path d="M4 20V10M10 20V4M16 20v-7M21 20H3"/>', work: '<path d="M4 8h16v11H4zM9 8V5h6v3M4 13h16"/>', news: '<path d="M4 5h12v14H6a2 2 0 0 1-2-2zM16 9h4v8a2 2 0 0 1-4 0M7 9h6M7 13h6"/>',
  organisation: '<path d="M9 4h6v5H9zM3 15h6v5H3zM15 15h6v5h-6zM12 9v3M6 15v-3h12v3"/>', check: '<path d="M5 12.5l4.500 4.500L19 7.500"/>', send: '<path d="M4 12h15M13 6l6 6-6 6"/>',
  status: '<path d="M12 4a8 8 0 1 0 8 8M12 8v4l3 2M16 4.600l1.500.9M19.200 8l.5 1.600"/>', mine: '<path d="M12 4a4 4 0 1 1 0 8 4 4 0 0 1 0-8M4.500 20c1-4 4-5.500 7.500-5.500s6.500 1.500 7.500 5.500"/>', share: '<path d="M12 15V4M8 8l4-4 4 4M5 13v6h14v-6"/>', friends: '<path d="M9 5a3.500 3.500 0 1 1 0 7 3.500 3.500 0 0 1 0-7M3 19c.7-3 3-4.500 6-4.500s5.300 1.500 6 4.500M16 5.500a3 3 0 0 1 0 6M17.500 14.800c1.800.6 3 2 3.500 4.200"/>',
});
ICONS.talk = ICONS.chats;

// ---------------------------------------------------------------- small pictures

const TINTS = [205, 165, 255, 38, 285, 190];
const tile = (cls, letters, tint, size) => { const t = el('i', cls, letters), s = t.style; t.setAttribute('aria-hidden', 'true'); s.setProperty('--tint', tint); s.width = s.height = size / 16 + 'rem'; s.fontSize = size * .36 / 16 + 'rem'; return t; };
const letters = name => { const w = String(name).trim().split(/\s+/); return (w.length > 1 ? [...w[0]][0] + [...w.at(-1)][0] : [...w[0]].slice(0, 2).join('')).toUpperCase(); };
// A person has the same colour everywhere, from their id.
const face = (p, size) => tile('face', letters(who(p) || '?'), TINTS[seedOf((p && p.id) || p) % TINTS.length], size);
const serverPicture = (s, i, size) => tile('server', letters(s.name), [212, 262, 165, 38][i % 4], size);
const doneMark = done => { const t = el('i', 'box' + (done ? ' on' : ''), icon('check')); t.setAttribute('aria-hidden', 'true'); return t; };
const lightMark = on => { const t = el('i', 'light' + (on ? ' on' : '')); t.setAttribute('aria-hidden', 'true'); return t; };

// ---------------------------------------------------------------- moving pictures

const scenes = new Set();
let lastFrame = 0, ticking = 0;
function tick(at) {
  ticking = 0;
  for (const s of scenes) if (!s.c.isConnected) scenes.delete(s);
  if (!scenes.size || document.hidden) return;
  if (at - lastFrame > 30) { lastFrame = at; for (const s of scenes) show(s, at / 1000); }
  if (!calmPhone.matches || [...scenes].some(s => !s.c.width || !s.drawn)) ticking = requestAnimationFrame(tick);
}
const wake = () => { if (!ticking) ticking = requestAnimationFrame(tick); };
document.addEventListener('visibilitychange', wake); calmPhone.addEventListener('change', wake);
addEventListener('resize', () => { for (const s of scenes) s.drawn = false; wake(); });
function show(s, t) {
  const {c} = s, w = c.clientWidth, h = c.clientHeight, box = c.getBoundingClientRect(), d = Math.min(2, devicePixelRatio);
  if (!w || !h || (s.drawn && (box.bottom < 0 || box.top > innerHeight))) return;
  if (c.width !== Math.round(w * d) || c.height !== Math.round(h * d)) { c.width = Math.round(w * d); c.height = Math.round(h * d); }
  const g = c.getContext('2d'); g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, w, h);
  s.drawn = true; s.draw(g, w, h, calmPhone.matches ? 3 : t);
}
function scene(cls, label, draw) {
  const c = el('canvas', cls), s = {c, draw, drawn: false};
  if (label) { c.setAttribute('role', 'img'); c.setAttribute('aria-label', label); } else c.setAttribute('aria-hidden', 'true');
  scenes.add(s); c.again = () => { s.drawn = false; wake(); }; requestAnimationFrame(wake);
  return c;
}
function glow(g, x, y, r, c, a) { const l = g.createRadialGradient(x, y, 0, x, y, r); l.addColorStop(0, rgb(c, a)); l.addColorStop(1, rgb(c, 0)); g.fillStyle = l; g.fillRect(x - r, y - r, r * 2, r * 2); }
function dot(g, x, y, r, c) { g.fillStyle = c; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); }

// The network. It turns slowly, a finger turns it too, and light runs in to the middle from wherever something waits.
let turned = 0, answeredAt = -9; // answeredAt: a wave goes out through the net when this person has answered
function network({nodes, links}, label, middle = .6) {
  const up = new Map(links.map(([a, b]) => [b, a]).reverse());
  const c = scene('web', label, (g, w, h, t) => {
    const {a, b, ink, page} = hue, turn = t * .1 + turned, cx = w * middle, cy = h * .47, size = Math.min(w * .22, h * .4), cos = Math.cos(turn), sin = Math.sin(turn), inside = d => cy + (cy - 12) * Math.tanh(d / (cy - 12)); // no point leaves the picture
    glow(g, cx, cy, Math.max(w, h) * .55, a, .2);
    const at = nodes.map(({p: [x, y, z]}) => { const X = x * cos - z * sin, Z = x * sin + z * cos, k = 3.6 / (3.6 + Z); return [cx + X * size * k, inside((y * .94 + Z * .2) * size * k * 1.05), Math.max(.1, Math.min(1, (1.7 - Z) / 3.4)), k]; });
    g.lineCap = 'round';
    for (const [i, j] of links) { const p = at[i], q = at[j], near = (p[2] + q[2]) / 2; g.strokeStyle = rgb(blend(a, ink, .25), .12 + .42 * near); g.lineWidth = .6 + near; g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke(); }
    const run = (p, q, k, col, r) => { for (let j = 0; j < 7; j++) { const u = k - j * .03; if (u > 0) dot(g, between(p[0], q[0], u), between(p[1], q[1], u), r * (1 - j / 9), rgb(col, (1 - j / 7) * .9)); } };
    links.forEach(([i, j], n) => {
      const lit = nodes[j].lit; if (!lit && n % 3) return;
      const k = (t * (lit ? .42 : .2) + n * .37) % 1; run(at[j], at[i], k, lit ? b : a, lit ? 2.6 : 1.5);
      if (lit && i && up.has(i)) run(at[i], at[up.get(i)], (k + .5) % 1, b, 2.6);
    });
    const ring = (performance.now() / 1000 - answeredAt) / 1.2;
    if (ring < 1 && !calmPhone.matches) { const e = 1 - (1 - ring) ** 3; g.strokeStyle = rgb(b, 1 - ring); g.lineWidth = 2; g.beginPath(); g.arc(cx, cy, 12 + e * size * 1.9, 0, 7); g.stroke(); }
    nodes.map((n, i) => [n, at[i]]).sort((p, q) => p[1][2] - q[1][2]).forEach(([n, [x, y, near, k]]) => {
      const r = n.r * k; if (n.me || n.lit) glow(g, x, y, r * (3.4 + Math.sin(t * 3) * .4), n.lit ? b : a, .5);
      dot(g, x, y, r, n.me ? rgb(ink) : rgb(n.lit ? b : n.hub ? a : blend(a, ink, .4), Math.min(1, near + .2)));
      if (n.me || n.hub) { g.strokeStyle = rgb(n.me ? a : ink, .7 * near); g.lineWidth = 1.5; g.beginPath(); g.arc(x, y, r + 4, 0, 7); g.stroke(); }
      if (!n.name || !(n.hub || n.lit) || near < .36 || x < w * .26 || x > w - 34) return;
      const text = n.name.length > 14 ? n.name.slice(0, 13) + '\u2026' : n.name, below = n.hub ? y + r + 18 : y - r - 9;
      g.font = (n.lit ? 650 : 550) + ' 13px Instrument,Anek,sans-serif'; g.textAlign = 'center'; g.lineWidth = 4; g.lineJoin = 'round'; g.strokeStyle = rgb(page, .85); g.strokeText(text, x, below); g.fillStyle = rgb(ink, .6 + .4 * near); g.fillText(text, x, below);
    });
  });
  let from = null;
  c.onpointerdown = e => { from = e.clientX; c.setPointerCapture(e.pointerId); };
  c.onpointermove = e => { if (from !== null) { turned -= (e.clientX - from) * .008; from = e.clientX; c.again(); } };
  c.onpointerup = c.onpointercancel = () => { from = null; };
  return c;
}

// A field of points with a wave running through it, over the first story. Each story has its own.
function wave(seed) {
  const n = seedOf(seed), f = [1 + n % 5 * .22, 1.4 + n % 7 * .2, n % 11];
  return scene('field', '', (g, w, h, t) => {
    const {a, b} = hue, step = 13; glow(g, w * (.25 + n % 6 * .1), h * .4, w * .5, a, .5); glow(g, w * (.9 - n % 5 * .1), h * .8, w * .35, b, .3);
    for (let x = step / 2; x < w; x += step) for (let y = step / 2; y < h; y += step) { const v = Math.sin(x / w * 6 * f[0] + t * .7 + f[2]) + Math.sin(y / h * 3 * f[1] - t * .5 + x / w * 4), k = (v + 2) / 4; dot(g, x, y + v * 3, .7 + k * k * 3.4, rgb(blend(a, b, k), .25 + k * .75)); }
  });
}

// Finished work over the days as a line of light, and what had to be ready as a line of dots.
function daysChart(days, due, done, label) {
  const top = Math.max(2, ...due, ...done), born = performance.now() / 1000, since = days.map(d => Date.parse(d) - Date.parse(days[0])), whole = since.at(-1) || 1;
  return scene('chart', label, (g, w, h, t) => {
    const {a, b, ink} = hue, X = i => 7 + since[i] / whole * (w - 14), Y = v => h - 26 - v / top * (h - 46), grown = calmPhone.matches ? 1 : Math.min(1, Math.max(0, 1 - (1 - (performance.now() / 1000 - born) / 1.1) ** 3)), last = grown * (days.length - 1);
    const path = list => { g.beginPath(); g.moveTo(X(0), Y(list[0])); for (let i = 1; i <= last; i++) { const m = (X(i - 1) + X(i)) / 2; g.bezierCurveTo(m, Y(list[i - 1]), m, Y(list[i]), X(i), Y(list[i])); } };
    g.font = '550 13px Instrument,Anek,sans-serif'; g.lineCap = 'round';
    for (const v of [0, Math.round(top / 2), top]) { g.fillStyle = rgb(ink, .13); g.fillRect(0, Y(v), w, 1); if (v) { g.fillStyle = rgb(ink, .7); g.textAlign = 'left'; g.fillText(v, 0, Y(v) - 4); } }
    path(done); g.lineTo(X(Math.floor(last)), Y(0)); g.lineTo(X(0), Y(0)); const f = g.createLinearGradient(0, 0, 0, h); f.addColorStop(0, rgb(a, .5)); f.addColorStop(1, rgb(a, 0)); g.fillStyle = f; g.fill();
    path(due); g.setLineDash([1, 6]); g.strokeStyle = rgb(ink, .75); g.lineWidth = 2; g.stroke(); g.setLineDash([]);
    path(done); const l = g.createLinearGradient(0, 0, w, 0); l.addColorStop(0, rgb(a)); l.addColorStop(1, rgb(b)); g.strokeStyle = l; g.lineWidth = 3; g.stroke();
    const u = t * .14 % 1 * (days.length - 1), i = Math.floor(u), k = u - i, y = between(Y(done[i]), Y(done[Math.min(i + 1, days.length - 1)]), k * k * (3 - 2 * k)), x = between(X(i), X(Math.min(i + 1, days.length - 1)), k);
    if (u < last && !calmPhone.matches) { glow(g, x, y, 18, b, .8); dot(g, x, y, 3.5, rgb(ink)); }
    const name = d => new Date(d + 'T12:00:00').toLocaleDateString('en-IN', {day: 'numeric', month: 'long'}); g.fillStyle = rgb(ink, .75); g.textAlign = 'left'; g.fillText(name(days[0]), 0, h - 5); g.textAlign = 'right'; g.fillText(name(days.at(-1)), w, h - 5);
  });
}

// Signals that leave a point: they run straight, turn once, as on a circuit, and go out.
let signals = [];
function spark(x, y, n = 14, far = 90, colours = hue) {
  if (calmPhone.matches) return;
  const still = !signals.length, at = performance.now();
  for (let i = 0; i < n; i++) { const way = i % 8 * Math.PI / 4, off = (Math.random() - .5) * 22; signals.push({x: x + (i % 4 ? off : 0), y: y + (i % 4 === 0 ? off : 0), way, turn: way + (Math.random() < .5 ? 1 : -1) * Math.PI / 4, far: far * (.5 + Math.random() * .6), at: at + Math.random() * 90, c: i % 2 ? colours.a : colours.b}); }
  if (still) requestAnimationFrame(fly);
}
function fly(now_) {
  const c = $('air'), g = c.getContext('2d'), d = Math.min(2, devicePixelRatio);
  if (c.width !== Math.round(innerWidth * d) || c.height !== Math.round(innerHeight * d)) { c.width = Math.round(innerWidth * d); c.height = Math.round(innerHeight * d); }
  g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, innerWidth, innerHeight); g.lineCap = g.lineJoin = 'round'; g.lineWidth = 2;
  signals = signals.filter(s => {
    const k = (now_ - s.at) / 620; if (k >= 1) return false; if (k < 0) return true;
    const e = 1 - (1 - k) ** 2, go_ = u => { const v = Math.max(0, u) * s.far, one = Math.min(v, s.far * .45), two = v - one; return [s.x + Math.cos(s.way) * one + Math.cos(s.turn) * two, s.y + Math.sin(s.way) * one + Math.sin(s.turn) * two]; };
    g.strokeStyle = rgb(s.c, 1 - k); g.beginPath(); for (let j = 0; j <= 4; j++) { const [x, y] = go_(e - .3 + j * .075); if (j) g.lineTo(x, y); else g.moveTo(x, y); } g.stroke(); const [x, y] = go_(e); dot(g, x, y, 2.6, rgb(s.c, 1 - k)); return true;
  });
  if (signals.length) requestAnimationFrame(fly);
}
const sparkFrom = (e, ...more) => { const r = e.getBoundingClientRect(); spark(r.left + r.width / 2, Math.max(0, Math.min(innerHeight, r.top + r.height / 2)), ...more); };

// ---------------------------------------------------------------- the top of the Work page

// How many small lamps show a day's work: one for each thing, or a share of forty when there are more.
function meter(done, all) {
  const n = Math.min(40, all), on = all > 40 ? Math.floor(done / all * 40) : done;
  const box = el('div', 'meter', ...Array.from({length: n}, (_, i) => { const lamp = el('i', i < on ? 'on' : ''); lamp.style.setProperty('--n', i / n); return lamp; })); box.setAttribute('aria-hidden', 'true'); return box;
}
function onTop(web, label, big, text, small) { return el('section', 'top-web', network(web, label), el('p', '', big && el('b', /^\d+$/.test(big) ? '' : 'words', big), text && el('span', '', text), small && el('span', 'mute', small))); }
function workTop(d) {
  const line = queue(d), left = line.length, done = d.days ? d.days.me.done.at(-1) : 0, web = workWeb((d.rooms && d.rooms.servers) || [], line.map(({kind, x}) => ({name: kind === 'question' ? who(x.asker) : ''})));
  return el('div', 'today-web', onTop(web, 'Your servers and rooms as a network. ' + (left ? things(left) + ' waiting for you.' : 'Nothing waits for you.'), left ? String(left) : done ? 'All done' : 'All clear', left ? left === 1 ? 'needs you' : 'need you' : '', done || (d.days && left) ? done + ' of ' + (done + left) + ' done today' : ''), done + left > 0 && d.days && meter(done, done + left));
}
