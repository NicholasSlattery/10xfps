---
id: legacy-wrappers
kind: fix
title: dgVoodoo2, DDrawCompat, dxwrapper: old graphics APIs on modern Windows
match: [api:ddraw, api:d3d8]
repo: dege-diosg/dgVoodoo2
seen_version: v2.87.8
bottleneck: [cpu, stutter]
win: varies
risk: low
evidence: untested
loads_code: yes
visuals: optional
checked: 2026-12-27
source: https://github.com/dege-diosg/dgVoodoo2
---

For games on DirectDraw, Direct3D 1-8 or Glide that crawl, stutter or run at odd speeds because modern Windows and
drivers no longer handle those APIs well.

Try in this order, one at a time, measuring each:
1. **dgVoodoo2** (`dege-diosg/dgVoodoo2`): Glide, DirectDraw and Direct3D 3-9 on Direct3D 11/12. Copy the DLLs for
   the game's API and bits, plus `dgVoodooCpl.exe` and `dgVoodoo.conf`, next to the exe. Can force resolution and MSAA.
2. **DDrawCompat** (`narzoul/DDrawCompat`): one `ddraw.dll`, for DirectDraw and Direct3D 1-7.
3. **dxwrapper** (`elishacloud/dxwrapper`): Direct3D 8 to 9, 9 to 9Ex or 12, and fixes for games that break after a
   long uptime.

Download only from those repos.

Traps: some antivirus tools flag wrappers by behaviour. Game speed tied to frame rate is common at this age, so set
a cap (often 60) before judging.
