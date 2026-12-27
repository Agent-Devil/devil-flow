---
description: How to look through a stopped case, and what the signs mean.
---
Work through the looks in this order, and stop as soon as the cause is shown.
1. history: what happened, event by event. Start at the last step_failed. Then look at what the steps before it gave.
2. settings of the step that stopped: what it does, what it reads, and whether those things are there. "is missing" or
   "is empty text" for something the step reads is a strong sign, and that line can be quoted.
3. systems: which outside systems the engine is waiting for because they keep failing.
4. alike: other cases of the same flow. All stopped for the same reason points at a key, a setting or an outside system. Only
   this one stopped points at what came in with this case.

What the signs mean
- kind "transient": the outside system was away or slow, and the engine gave up after several tries. The cause is there.
- kind "data": something in this case isn't right, or a person must decide.
- kind "permanent": trying again won't help until somebody changes something, such as a key or a right.
- 401 or 403: the key is wrong, has run out, or lacks a right. 404: the address or the thing is gone. 429: too many calls.
  5xx: the other side has a fault.
- "It may have been done all the same": nobody knows whether the change went through. A person checks in the other system.

Values that came in or that a step gave are described, not shown: "text, 12 letters", "list of 0". An empty list where work
was expected is worth naming.
