// Everything is defined: listen, and open the page.

$('login').onsubmit = e => { e.preventDefault(); const text = $('key').value.trim(); $('key').value = ''; if (text) typed(text); };
layFloor(); layStone();
darkPhone.addEventListener('change', () => { layFloor(); shown = tabsAt = ''; draw(); if (room) showSaid(false); });
$('cross').onclick = e => { const r = e.currentTarget.getBoundingClientRect(); cross(r.left + r.width / 2, r.top + r.height / 2); };
$('leave').onclick = () => side === 'personal' ? ownSheet() : askFor({title: 'Sign out here?', about: el('p', '', 'You need a new code to come back.'), fields: [], action: 'Sign out',
  // 400 is an access key, which has no device to sign out, and 401 is signed out already. Anything else means it didn't work.
  send: () => call('POST', '/sign-out', {}).catch(err => { if (![400, 401].includes(err.status)) throw err; }), after: () => leave('You are signed out.')});
addEventListener('hashchange', atStart);
$('sheet').onclick = e => { if (e.target === $('sheet') && !$('sheet').querySelector('input,textarea,select')) closeSheet(); };
const refresh = () => { if (document.hidden || $('sheet').open) return; if (side === 'personal') loadOwn(); else if (key) load(false); };
setInterval(refresh, 15000);
setInterval(() => { if (!document.hidden && key && room && !$('sheet').open) listen(false); }, 4000);
document.addEventListener('visibilitychange', refresh);
if (!atStart()) load();
