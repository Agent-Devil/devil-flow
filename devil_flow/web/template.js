// The interface as a template: what can be changed, and readable colours made from any colour. No page needed here.
//
// Three layers, the later one wins: the template itself, what the company chose, what this person chose.
const PLAIN = {style: 'network', colour: 'ocean', light: 'auto', corners: 'round', motion: 'full', tabs: null, first: 'work', hide: []};
const OUTER = {work: ['chats', 'analytics', 'news', 'organisation'], personal: ['talk', 'status', 'share', 'friends']};

const mixed = (a, b, k) => a.map((v, i) => Math.round(v + (b[i] - v) * k));
const WHITE = [255, 255, 255], DARK_WORDS = [6, 35, 29], WASHED = .1; // DARK_WORDS stand on the second colour at night; WASHED is how much of it a full button takes in (--lit)
const luminance = c => c.map(v => v / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((n, v, i) => n + v * [.2126, .7152, .0722][i], 0);
const contrast = (c, d) => { const [x, y] = [luminance(c), luminance(d)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
// The first step on the way from one colour to another that is good enough to read.
function until(from, to, good) { for (let k = 0; k < 1; k += .02) { const c = mixed(from, to, k); if (good(c)) return c; } return to; }
const fromHex = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
const toHex = c => '#' + c.map(v => v.toString(16).padStart(2, '0')).join('');

// The five colours of a look (look.js says what each is for) from two.
function shades(main, second, dark) {
  const black = [0, 0, 0], page = dark ? mixed([6, 9, 17], main, .06) : mixed(WHITE, main, .1), ink = dark ? mixed(WHITE, main, .06) : mixed([12, 16, 28], main, .1);
  const a = until(main, dark ? WHITE : black, c => contrast(c, page) >= 4.5), b = until(second, dark ? WHITE : black, c => contrast(c, page) >= 4.5 && contrast(c, dark ? DARK_WORDS : WHITE) >= 4.5);
  const fill = until(main, black, c => contrast(c, WHITE) >= 4.6 && contrast(mixed(c, b, WASHED), WHITE) >= 4.5 && (dark || contrast(c, page) >= 4.5));
  return [a, b, ink, page, fill];
}
// A second colour that goes with someone's own: a little further round the circle, and never grey for a colourful one.
function beside([r, g, b]) {
  const top = Math.max(r, g, b), low = Math.min(r, g, b), span = top - low;
  if (span < 24) return mixed([r, g, b], WHITE, .4);
  const turn = (60 * (top === r ? (g - b) / span : top === g ? 2 + (b - r) / span : 4 + (r - g) / span) + 412) % 360, part = n => { const k = (n + turn / 60) % 6; return Math.round(235 - 150 * Math.max(0, Math.min(k, 4 - k, 1))); };
  return [part(5), part(3), part(1)];
}
const made = (main, second = beside(main)) => ({dark: shades(main, second, true), light: shades(main, second, false)});
const COLOURS = {
  ocean: {name: 'Ocean', dark: [[62, 140, 255], [86, 240, 205], [236, 244, 255], [8, 16, 34], [31, 102, 224]], light: [[24, 100, 235], [0, 130, 108], [10, 25, 52], [232, 240, 252], [24, 92, 220]]},
  violet: {name: 'Violet', dark: [[150, 120, 255], [255, 170, 205], [246, 240, 255], [20, 13, 38], [112, 72, 220]], light: [[105, 70, 220], [160, 50, 180], [33, 18, 66], [243, 236, 252], [105, 66, 214]]},
  emerald: {name: 'Emerald', ...made([20, 170, 115], [190, 235, 80])},
  amber: {name: 'Amber', ...made([235, 160, 20], [90, 205, 190])},
  orchid: {name: 'Orchid', ...made([205, 80, 185], [110, 150, 255])},
  graphite: {name: 'Graphite', ...made([120, 134, 158], [195, 212, 235])},
};
const OWN_COLOUR = /^#[0-9a-f]{6}$/;
const coloursOf = (colour, dark) => (COLOURS[colour] || (OWN_COLOUR.test(colour) ? made(fromHex(colour)) : COLOURS.ocean))[dark ? 'dark' : 'light'];

// What someone sees. A choice this page doesn't know, from an older or newer one, counts as not made.
function worn(which, company, mine) {
  const chosen = which === 'work' && company.own_colours === false ? Object.fromEntries(Object.entries(mine).filter(([k]) => k !== 'style' && k !== 'colour')) : mine;
  const all = {...PLAIN, ...(which === 'personal' ? {colour: 'violet'} : company), ...chosen}, look = Object.fromEntries(Object.keys(PLAIN).map(k => [k, all[k]])), one = (k, list) => { if (!list.includes(look[k])) look[k] = PLAIN[k]; };
  one('style', ['network', 'signal', 'core']); one('light', ['auto', 'light', 'dark']); one('corners', ['round', 'sharp']); one('motion', ['full', 'off']); one('first', ['work', ...OUTER.work]);
  if (!Array.isArray(look.tabs) || [...look.tabs].sort().join() !== [...OUTER[which]].sort().join()) look.tabs = OUTER[which];
  if (!Array.isArray(look.hide)) look.hide = [];
  return look;
}
// Only what differs is kept, so that a later change by the company still reaches whoever didn't choose for themselves.
const differs = (look, base) => Object.fromEntries(Object.entries(look).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(base[k])));
