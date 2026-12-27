// What the picture on the Work page shows: this person in the middle, their servers and rooms around them, and what waits
// for them close by. It is worked out from what the page already holds, so it never shows more than the lists do.
//
// A node is {p: [x, y, z], r: size, name, hub, lit}. A link is [from, to]. Lit means that something waits there.
const MAX_HUBS = 6, MAX_LEAVES = 6, MAX_NEAR = 8;
const seedOf = text => [...String(text)].reduce((n, c) => (n * 31 + c.charCodeAt(0)) >>> 0, 7);
function webOf(hubs, near) {
  const nodes = [{p: [0, 0, 0], r: 11, me: true}], links = [], heights = [-.36, .34, -.14, .42, .1, -.42], add = (from, n) => { nodes.push(n); links.push([from, nodes.length - 1]); return nodes.length - 1; };
  const shown = hubs.slice(0, MAX_HUBS), round = Math.max(3, shown.length);
  while (shown.length < 3) shown.push({name: ''});
  shown.forEach((hub, i) => {
    const a = i / round * Math.PI * 2 + .5, y = heights[i], at = add(0, {p: [Math.cos(a) * .95, y, Math.sin(a) * .95], r: 6, name: hub.name, hub: true, lit: Boolean(hub.lit)}), leaves = (hub.leaves || []).slice(0, MAX_LEAVES);
    leaves.forEach((leaf, j) => { const b = a + (j - (leaves.length - 1) / 2) * .34; add(at, {p: [Math.cos(b) * (1.45 + j % 2 * .25), y * 1.3 + (j % 2 ? .3 : -.22), Math.sin(b) * (1.45 + j % 2 * .25)], r: 4, name: leaf.name, lit: Boolean(leaf.lit)}); });
    let before = 0; // small points without a name, so that a young company has a net too
    for (let k = 0; k < 4; k++) { const b = a + (k - 1.5) * .26, n = add(at, {p: [Math.cos(b) * (1.3 + k % 3 * .28), y + Math.sin(k * 2.4 + i) * .5, Math.sin(b) * (1.3 + k % 3 * .28)], r: 1.7}); if (before) links.push([before, n]); before = n; }
  });
  near.slice(0, MAX_NEAR).forEach((n, i, all) => { const a = (i + .5) / all.length * Math.PI * 2 + .1; add(0, {p: [Math.cos(a) * .6, (i % 2 ? .52 : -.5), Math.sin(a) * .6], r: 4.5, name: n.name || '', lit: true}); });
  return {nodes, links};
}
// The Work side: servers with their rooms (or only the rooms, when there is one server), and one lit point for each thing in the queue. Only a question says who asks.
function workWeb(servers, waiting) {
  const rooms = s => s.rooms.map(r => ({name: r.name, lit: r.unread > 0}));
  return webOf(servers.length === 1 ? rooms(servers[0]) : servers.map(s => ({name: s.name, leaves: rooms(s)})), waiting);
}
