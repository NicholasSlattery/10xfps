---
id: frame-cap
kind: fix
title: Cap the frame rate just below what the PC can hold
match: [any:game]
bottleneck: [stutter]
win: varies
risk: low
evidence: untested
loads_code: no
visuals: same
checked: 2026-12-27
source: own reasoning, not measured yet: send numbers
---

Not more frames, but steadier ones. When a game swings between 70 and 110 fps, a cap it can always reach gives even
frame times, lower temperatures (on laptops: less throttling later) and shorter input queues when GPU-bound.

- Set it from the measured **1% low**, not the average.
- With G-Sync/FreeSync: a few fps below the display's maximum. Without: a clean divisor of the refresh rate.
- Use the game's own limiter if it has one, otherwise the driver's. Both are fine with anti-cheat.
- The opposite problem, a cap that is in the way: `beat-the-cap`.
- Remove every cap before running `fps bench`. It reports `cap-or-wait` when one is in the way.
