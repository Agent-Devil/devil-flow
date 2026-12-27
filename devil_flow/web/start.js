// Everything is defined: listen, and open the page.

$('login').onsubmit = e => { e.preventDefault(); const text = $('key').value.trim(); $('key').value = ''; if (text) typed(text); };
layLook();
darkPhone.addEventListener('change', () => { layLook(); shown = tabsAt = ''; draw(); if (room) showSaid(false); });
$('cross').onclick = e => { const r = e.currentTarget.getBoundingClientRect(); cross(r.left + r.width / 2, r.top + r.height / 2); };
const stays = () => ownPhone() && ownKey && ownKey === localStorage.getItem('personal');
$('leave').onclick = () => inTurn() ? endTurn('Signed out. The next person can start.') : side === 'personal' ? ownSheet() : askFor({title: 'Sign out here?', about: el('div', '', el('p', '', 'You need a new code to come back.'), stays() && el('p', '', 'Your Personal side is open on this phone too. If someone else will use the phone, close it. You need a code from another phone, or the one you wrote down, to open it again.')),
  fields: stays() ? [{name: 'close', label: 'Close your Personal side here too?', kind: 'yesno', required: true}] : [], action: 'Sign out',
  // 400 is an access key, which has no device to sign out, and 401 is signed out already. Anything else means it didn't work.
  send: async v => {
    if (v.close && ownKey) { await me('POST', '/sign-out').catch(err => { if (err.status !== 401) throw err; }); dropOwn(); }
    await call('POST', '/sign-out', {}).catch(err => { if (![400, 401].includes(err.status)) throw err; });
  }, after: () => leave('You are signed out.')});
addEventListener('hashchange', atStart);
$('sheet').onclick = e => { if (e.target === $('sheet') && !$('sheet').dataset.hold && !$('sheet').querySelector('input,textarea,select')) closeSheet(); };
const refresh = () => { if (placeKey || document.hidden || $('sheet').open) return; if (side === 'personal') loadOwn(); else if (key) load(false); };
setInterval(refresh, 15000);
setInterval(() => { if (!document.hidden && key && room && !$('sheet').open) listen(false); }, 4000);
document.addEventListener('visibilitychange', refresh);
if (!atStart()) load();
