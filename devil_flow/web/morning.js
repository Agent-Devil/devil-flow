// One line a day that says how much waits (morning.py). Everyone switches it on for themselves, and it has numbers only.

const WORDS_OF_IT = 'Waiting for you: 3. Late: 1. New answers: 2. Open the app.';
function morningPart(o) {
  const m = o.morning;
  if (!m) return null;
  const off = button('btn', () => act(() => call('POST', '/morning', {on: false}), 'It is off.'), 'Switch it off');
  return el('section', '', el('h2', '', 'A line in the morning'), el('p', 'mute', 'One message a day that says how much waits for you. It has numbers and no names, and it doesn\'t come when nothing waits or while you are away.'),
    m.on && el('p', 'it-is', 'It is on: ' + oftenText({week: m.week}) + ' at ' + minuteText(m.minute) + '.'),
    !m.reach && el('p', 'it-is', m.on ? 'Messages can\'t reach you outside the app now, so none comes.' : 'It can\'t be switched on yet, because messages can\'t reach you outside the app.'),
    m.reach && button('btn', () => morningSheet(m), m.on ? 'Change the time' : 'Switch it on'), m.on && off);
}
function morningSheet(m) {
  const asked = key, week = new Set(m.week), time = el('input'), wrong = el('div'), go = el('button', 'btn main', m.on ? 'Save' : 'Switch it on');
  const form = el('form', '', el('blockquote', 'said-so', WORDS_OF_IT), el('div', 'choice', el('h3', '', 'On which days'), weekDays(week, () => wrong.replaceChildren()), el('label', '', 'At what time', time)), wrong, el('div', 'row', button('btn', closeSheet, 'Go back'), go));
  time.type = 'time'; time.value = onClock(m.minute); time.oninput = () => wrong.replaceChildren(); wrong.setAttribute('role', 'alert'); form.noValidate = true;
  form.onsubmit = async e => {
    e.preventDefault();
    if (!week.size) return wrong.replaceChildren(warning('Choose at least one day of the week.'));
    if (!time.value) { wrong.replaceChildren(warning('Choose a time.')); return time.focus(); }
    go.disabled = true;
    try {
      const now_ = await call('POST', '/morning', {on: true, minute: Number(time.value.slice(0, 2)) * 60 + Number(time.value.slice(3, 5)), week: [...week].sort()});
      if (asked !== key) return;
      closeSheet(); await load(); say('It comes ' + oftenText({week: now_.week}) + ' at ' + minuteText(now_.minute) + '.');
    } catch (err) { go.disabled = false; wrong.replaceChildren(warning(trouble(err))); }
  };
  sheet('A line in the morning', el('p', 'mute', 'It looks like this:'), form);
}
