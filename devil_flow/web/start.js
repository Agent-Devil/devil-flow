// Everything is defined: listen, and open the page.

$('login').onsubmit = e => { e.preventDefault(); const text = $('key').value.trim(); $('key').value = ''; if (text) typed(text); };
$('leave').onclick = () => askFor({title: 'Sign out here?', about: el('p', '', 'You need a new code to come back.'), fields: [], action: 'Sign out',
  send: () => call('POST', '/sign-out', {}).catch(err => { if (!err.status) throw err; }), after: () => leave('You are signed out.')});
addEventListener('hashchange', atStart);
$('sheet').onclick = e => { if (e.target === $('sheet') && !$('sheet').querySelector('input,textarea,select')) closeSheet(); };
setInterval(() => { if (!document.hidden && key && !$('sheet').open) load(); }, 15000);
document.addEventListener('visibilitychange', () => { if (!document.hidden && key && !$('sheet').open) load(); });
if (!atStart()) load();
