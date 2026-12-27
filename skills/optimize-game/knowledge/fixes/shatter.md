---
id: shatter
kind: fix
title: Shatter: rebuilt CPU PhysX effects for Mirror's Edge
match: [appid:17410, exe:mirrorsedge.exe]
repo: Arecsu/shatter
seen_version: v1.0.7
bottleneck: [cpu]
win: high
risk: low
evidence: reported
loads_code: yes
visuals: same
checked: 2026-12-27
source: https://github.com/Arecsu/shatter
---

A second, independent answer to the problem `unhobblex` solves, for one game: glass, debris, smoke, steam and cloth
in Mirror's Edge (2009) on many cores, with any graphics card. The original CPU path is one thread of x87 code.

No comparison between Shatter and UnhobbleX was found. **Measure both**, breaking glass in the same spot, and send
the note. They both replace `PhysXLoader.dll`, so undo one before installing the other.

## Install
1. `fps snapshot "Mirror's Edge" --name shatter`, then `fps get Arecsu/shatter "ShatterSetup-*.exe"` and the user runs it. Then `fps snapshot --done <id>`.
2. Turn PhysX on in the game's options.
3. Its **Game settings** can raise the 62 fps cap. If the rooftop slide in chapter 1 no longer steers above 62 fps,
   turn on its slide-steering fix.

Works with the Steam, GOG and EA app versions. On Linux run the installer in the game's own prefix.
