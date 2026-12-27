---
id: gamecache
kind: fix
title: gamecache: let Windows cache a game's data files in memory
match: [exe:controlresonant.exe]
repo: kaveyro/gamecache
seen_version: v0.1.0
bottleneck: [stutter, loading]
win: varies
risk: low
evidence: reported
loads_code: yes
visuals: same
checked: 2026-12-27
source: https://github.com/kaveyro/gamecache
---

Some games open their data with `FILE_FLAG_NO_BUFFERING`, so Windows never caches it and every repeated read goes to
the drive. On hard disks, SATA and cheap NVMe drives that is a hitch on entering areas and fast travel. gamecache is
a small DLL that removes that one flag, for read-only files.

- Ready-made for **Control Resonant** only. Its README explains adding a game: file patterns in an ini and a proxy DLL.
- Helps with 16 GB of memory or more and a slow drive. A fast NVMe drive with its own cache gains little.
- The first visit still reads the drive. Compare the **second** visit, before and after.

Is this the cause? In Process Monitor, filter on the game and look for `ReadFile` with "Non-cached" on the same file
again and again during a hitch.

New and small project (10 stars when checked), about 400 lines of C. Never use it with anti-cheat.
