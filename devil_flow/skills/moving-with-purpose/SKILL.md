---
description: How to use movement, timing and sound in pages, screens and films.
for: designer
---
Movement must tell something: where a thing came from, what changed, what to look at, or what the subject is like. If it
tells nothing, leave it still.

## Timing
- A press, a hover, a switch: 100 to 160 ms. A menu or a small panel: 150 to 250 ms. A dialog or a drawer: 200 to 350 ms.
  The one memorable moment: 600 ms or longer, as it needs.
- Things come in fast and settle: ease-out, such as cubic-bezier(0.23, 1, 0.32, 1). Leaving is quicker than arriving.
- Something used a hundred times a day hardly moves. Nothing opened from the keyboard is animated.
- Grow from where it was touched, starting at about 95% of its size, never from nothing.
- Move and fade only (transform, opacity). Changing width, height or position stutters on cheap phones.
- A person can interrupt it at any point. Drags follow the finger and keep its speed when let go.
- One thing leads. If everything moves, nobody knows where to look.
- When the device asks for less movement, show the finished state, not an empty one.

## Weight
Heavy things start slowly and stop late. Paper flutters, metal does not. Give each object one way of moving and keep it.

## Sound
- Put the quiet before the loudest moment, not after it. Half a second of silence makes a small sound land.
- Movement and sound hit on the same frame. Work out both from the same list of times.
- Nothing plays by itself in a page.
