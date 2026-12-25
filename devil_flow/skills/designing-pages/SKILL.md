---
description: Web pages people visit to be convinced: a shop, a launch, a company, an event, a portfolio. Animated ones too.
for: designer
---
## The page
- The first screen shows the thing itself, working or moving, and says what it is, for whom, and what to do. Not a slogan.
- Let the visitor do something real within ten seconds: pick, turn, compare, try.
- Each section answers the question the last one raised: what is it, does it fit me, can I trust it, what does it cost, what now?
  Change the layout when the content changes, not for variety.
- One main action, the same words each time it comes back. Everything else is quieter.
- Prices, sizes, delivery and how to reach a person are part of the design. Give them good places.
- Show the edge of the next part, so that nobody takes the first screen for the whole page.
- On a computer the menu is in plain sight. Hidden behind three lines it is used about half as often, and tasks take longer. On a
  phone show up to four links; hide only what is left.
- Three or four offers at most, side by side, with the same rows in the same order.
- On a phone, redraw it: one column, thumb-sized buttons (44 px), the main moment still there. Most visitors in India come
  on a phone, often a cheap one on a slow line, so show words before any heavy file has loaded.
- Never copy a page that belongs to someone else, even as a starting point.

## An animated page
Choose it when movement shows what a picture cannot: how it works, how it is made, how it feels in the hand. People who came to
get something done want it still.
- One big moment, below the first screen. The rest of the page scrolls in the normal way.
- Scrolling may drive the moment. Never take the scroll over, turn it sideways or slow it down: people get lost, think it is broken
  and leave, on phones most of all.
- Tie it to the scroll with CSS (`animation-timeline: view()` or `scroll()`), which stays smooth because it needs no script. Put it
  after the `animation` line. Every new browser has it since late 2026; older ones get the finished picture through `@supports`.
- Words people must read stand still while they read them. Move the picture or the words, not both.
- Something that comes in does so once, within 400 ms, and stays. If the script never runs, everything is still there to see.
- What moves by itself for more than five seconds has a pause button.
- It must also read well when flicked through, and as a still page for people who ask for less movement.
- 3D and canvas: draw only while visible and changing, keep the pixel ratio at 2 or below, and show a still picture if it
  cannot start.
