// The News page: headlines from named public sources, chosen by topic. The server fetches them, never the phone.

let topic = 0; // 0 is "For you", then one for each topic
function newsView(d) {
  if (!d) return [el('section', 'first', el('h2', 'large', 'No news yet'), el('p', 'mute', 'News for your kind of work comes here, from sources that are named.'))];
  const chosen = d.topics.filter(t => t.chosen).map(t => t.name), names = ['For you', ...d.topics.map(t => t.name)], at = topic < names.length ? topic : 0;
  const list = d.stories.filter(s => at ? s.topic === names[at] : !chosen.length || chosen.includes(s.topic));
  const out = [names.length > 1 && tabs(names, at, i => { topic = i; draw(); })];
  if (!list.length) out.push(el('section', 'first', el('h2', 'large', 'Nothing new here'), el('p', 'mute', at ? 'Nothing about ' + names[at] + ' lately.' : 'When a source has something for you, it shows here.')));
  list.forEach((s, i) => {
    const a = el('a', '', s.title), day = whenSaid(s.at);
    a.href = s.link; a.target = '_blank'; a.rel = 'noopener noreferrer';
    out.push(el('article', 'story', !i && spiceHeaps(s.id), el('h2', '', s.link ? a : s.title), s.why && el('p', '', s.why), el('p', 'mute', s.source + ', ' + day)));
  });
  if (d.topics.length) out.push(button('btn', () => chooseTopics(d), 'Choose your topics'));
  return out.filter(Boolean);
}
function chooseTopics(d) {
  const boxes = d.topics.map(t => { const b = el('input'); b.type = 'checkbox'; b.checked = t.chosen; return [t.name, b]; });
  sheet('What do you want to read about?', ...boxes.map(([name, b]) => el('label', 'check', b, name)),
    button('btn main', () => { closeSheet(); act(() => call('POST', '/stories/topics', {topics: boxes.filter(x => x[1].checked).map(x => x[0])}), 'Saved.'); }, 'Save'), button('btn', closeSheet, 'Go back'));
}
// Heaps of spice, as at a market stall, over the first story.
function spiceHeaps(seed) {
  const w = Math.min(innerWidth - 40, 472), h = 130, c = el('canvas'), d = Math.min(2, devicePixelRatio), g = c.getContext('2d'), r = Muggu.rng(seed);
  c.setAttribute('aria-hidden', 'true'); c.width = w * d; c.height = h * d; c.style.width = w + 'px'; g.scale(d, d);
  [...floor.spices, floor.spices[r() * 4 | 0]].forEach((col, i) => {
    const x = w * (.1 + i * .2), H = 48 + r() * 60, cols = Muggu.shades(col);
    g.fillStyle = Muggu.mix(col, -.12); g.beginPath(); g.moveTo(x - H * .82, h); g.quadraticCurveTo(x - H * .2, h - H * .92, x, h - H); g.quadraticCurveTo(x + H * .2, h - H * .92, x + H * .82, h); g.fill(); g.globalAlpha = .8;
    for (let k = 0; k < H * 90; k++) { const u = r() + r() - 1, y = H * (1 - Math.abs(u)) ** 1.15 * r(); g.fillStyle = cols[(u < .05 ? 3 + r() * 3 : r() * 3) | 0]; g.fillRect(x + u * H * .86, h - y, 1.2, 1.2); }
    g.globalAlpha = 1;
  });
  return c;
}
