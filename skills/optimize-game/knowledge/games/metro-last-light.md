---
id: metro-last-light
kind: game
title: Metro: Last Light (original)
match: [appid:43160]
evidence: reported
proof: Metro: Last Light (original): 16 to 245 fps with multithreaded PhysX (developer's test).
checked: 2026-12-27
source: https://github.com/villevu/UnhobbleX
---

**Limit:** one CPU core, whenever PhysX effects fill the screen.

## What works: UnhobbleX
Developer's test, PhysX-heavy scene: **16 to 245 fps, against 228 with NVIDIA GPU PhysX**.
Install steps and traps are in the fix note `unhobblex`.

The Venice test scene can crash while closing. Redux is not supported.
