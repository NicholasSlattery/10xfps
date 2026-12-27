---
id: alice-madness-returns
kind: game
title: Alice: Madness Returns
match: [appid:19680]
evidence: reported
checked: 2026-12-27
source: https://github.com/villevu/UnhobbleX
---

**Limit:** one CPU core, whenever PhysX effects fill the screen.

## What works: UnhobbleX
The developer lists it as supported, without numbers.
Install steps and traps are in the fix note `unhobblex`.

Also install MadnessPatch (`Wemino/MadnessPatch`): it keeps movement and physics right above 30 fps, and turns off
the background streaming that causes stutter. Its `MaxFPS` then applies (120 or less recommended).
