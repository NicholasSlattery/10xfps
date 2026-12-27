---
id: total-war-attila
kind: game
title: Total War: ATTILA
match: [appid:325610]
evidence: reported
proof: Total War: ATTILA's campaign map runs up to 6x faster with an engine patch (developer's claim).
checked: 2026-12-27
source: https://github.com/JSa25/AttilaCPUPerfFix
---

**Limit:** CPU. The memory allocator has a single lock that stalls the game's threads.

## What works: Attila Engine Performance Fix
`JSa25/AttilaCPUPerfFix`: a `dinput8.dll` that replaces the allocator and batches or caches battle and campaign hot
spots, in memory. The developer claims up to 6x campaign fps. No independent test was found.

- Get it from the Steam Workshop (id 3824249154: subscribe, then run `install.bat` in the mod's folder) or Nexus
  (totalwarattila/mods/168). The repo holds the source and the DLL's SHA-256.
- It switches off any part whose target bytes do not match your version, and says so in its log.

A good model for writing your own fix: each part is tested against the game's own function, and each test is run on
deliberately broken copies too.
