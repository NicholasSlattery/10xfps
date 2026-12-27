---
id: unhobblex
kind: fix
title: UnhobbleX: multithreaded CPU PhysX for classic PhysX games
match: [dll:physxloader.dll, appid:49520, appid:43110, appid:43160, appid:35140, appid:200260, appid:50130, appid:17410, appid:19680]
repo: villevu/UnhobbleX
seen_version: v0.0.2
bottleneck: [cpu]
win: high
risk: low
evidence: reported
loads_code: yes
visuals: same
proof: Metro: Last Light went from 16 to 245 fps in a PhysX-heavy scene (developer's test).
checked: 2026-12-27
source: https://github.com/villevu/UnhobbleX
---

Old PhysX runs debris, fluids and cloth on one core, so heavy scenes collapse. UnhobbleX replaces the game's
`PhysXLoader.dll` and spreads that work over many cores.

Developer's numbers, same moment in the same scene, original CPU PhysX -> UnhobbleX (UnhobbleX+ in brackets):

| Game | Before | After |
|---|---|---|
| Metro: Last Light | 16 | 245 (NVIDIA GPU PhysX: 228) |
| Metro 2033 | 15 | 133 |
| Cryostasis | 11 | 125 (145) |
| Mafia II Classic | 16 | 60 (90) |
| Borderlands 2 | 37 | 73 (111) |

These are PhysX-heavy moments. Ordinary scenes gain less, and nothing changes with PhysX effects off.

## Install
1. `fps snapshot "<game>" --name unhobblex`, because it has its own installer.
2. `fps get villevu/UnhobbleX "*windows.zip" --keep`, then the user runs `UnhobbleX.exe`. Keep `UnhobbleX-files` next to it.
   The build is unsigned, so Windows warns.
3. NVIDIA cards: NVIDIA Control Panel > Configure PhysX > processor: **CPU**. It cannot speed up GPU PhysX.
4. Games / install > pick the game > set up, then `fps snapshot --done <id>`. PhysX effects must be on in the game's own settings.
5. The live monitor says **Working** when parallel physics is detected.

Mode 2 (UnhobbleX) aims to match the original effects. Mode 3 (UnhobbleX+) is faster and can look different.
Mode 4 (Max) adds cheats: single-player only.

## Traps
- Only recognized PhysX builds are patched. The Redux versions of Metro are not supported.
- Steam's "Verify" puts the old loader back. Run setup again.
- Do not copy PhysX files between games.
- Mirror's Edge can freeze on Alt+Tab in full screen (it does that without the tool too).
