---
id: beat-the-cap
kind: fix
title: Lift the frame cap, if the user wants it lifted
match: [any:game]
bottleneck: [any]
win: varies
risk: medium
evidence: reported
loads_code: no
visuals: same
checked: 2026-12-27
source: https://www.pcgamingwiki.com/wiki/Glossary:Frame_rate_(FPS)
---

**Is it a cap?** `fps bench run` says so when frames keep landing on one well-known rate while the graphics card has time
left. To be sure, drop the resolution a lot or stare at a wall. If the number does not move, it is a cap.

**Ask before lifting it.** Many people set one on purpose for heat, noise or an even picture. Offer: lift it only while
measuring, lift it for good, or leave it and work on hitches. Tell them what breaks above it (`fps wiki "<game>"`).

## Whose cap is it? Cheapest first, stop when the number moves

1. **The game's menu**: V-Sync, frame limit, "half refresh rate", refresh rate in fullscreen.
2. **The PC**: on battery (laptop drivers often cap games there), the monitor running at 60 Hz (`fps hw`), a global or
   per-game limit or forced V-Sync in the graphics driver, RivaTuner/RTSS, Steam's or an overlay's limiter.
3. **A config file**: `fps scan` lists cap and V-Sync keys it found. Change with `fps apply --ini`. Unreal Engine 3:
   `bSmoothFrameRate` and `MaxSmoothedFrameRate`. Unreal 4 and 5: `t.MaxFPS`, `r.VSync`, `FrameRateLimit`.
4. **A launch option** the game documents.
5. **A tool made for exactly this game.** `fps wiki` shows what its page recommends. `fps vet` it first.
6. **Your own patch** of the timing constant: `references/write-your-own-fix.md`.

Steps 5 and 6 change the game's code: **never with anti-cheat or in online play**. Steps 1 to 4 are the end of the road there.

## What breaks

Older engines and many console ports tie the game's speed, physics or scripts to the frame rate. Known cases:

- Dark Souls Remastered: capped at 60, game speed tied to it.
- Mirror's Edge: capped at 62; above it, small gameplay changes. Physics effects have a cap of their own.
- LEGO Batman: vehicles can stop responding above 60, so some levels cannot be finished.
- Alice: Madness Returns: capped at 29; hit detection and cutscenes can fail above it.

So after lifting: time a fixed animation or a fall with a stopwatch at both rates, play one scripted scene, and load a
save. If anything is off, go back, or try a cap at 2x the old one. **Smooth at the cap may be the best answer there is.**
Then the goal is zero hitches at the cap.
