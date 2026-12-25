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
    out.push(el('article', 'story', !i && wave(s.id), el('h2', '', s.link ? a : s.title), s.why && el('p', '', s.why), el('p', 'mute', s.source + ', ' + day)));
  });
  if (d.topics.length) out.push(button('btn', () => chooseTopics(d), 'Choose your topics'));
  return out.filter(Boolean);
}
function chooseTopics(d) {
  const boxes = d.topics.map(t => { const b = el('input'); b.type = 'checkbox'; b.checked = t.chosen; return [t.name, b]; });
  sheet('What do you want to read about?', ...boxes.map(([name, b]) => el('label', 'check', b, name)),
    button('btn main', () => { closeSheet(); act(() => call('POST', '/stories/topics', {topics: boxes.filter(x => x[1].checked).map(x => x[0])}), 'Saved.'); }, 'Save'), button('btn', closeSheet, 'Go back'));
}
