---
id: source-ports
kind: fix
title: Leave the old engine: source ports and rebuilt engines
match: [appid:22320, appid:285330, appid:2310, appid:9050, appid:108800]
bottleneck: [any]
win: varies
risk: medium
evidence: untested
loads_code: no
visuals: optional
checked: 2026-12-27
source: https://github.com/OpenMW/openmw
---

For some classics the biggest win is not running the original program at all. The community rebuilt the engine; you
bring the game files you own.

| Game | Project |
|---|---|
| Morrowind | `OpenMW/openmw` |
| Diablo | `diasurgical/DevilutionX` |
| RollerCoaster Tycoon 2 | `OpenRCT2/OpenRCT2` |
| Quake | `Novum/vkQuake` |
| Doom 3 | `dhewm/dhewm3`, and `RobertBeckebans/RBDOOM-3-BFG` for the BFG Edition |
| Daggerfall | `Interkarma/daggerfall-unity` |
| Command & Conquer, Red Alert | `OpenRA/OpenRA` |
| Crysis 2 | `Rowelka/crysis2-64bit`, a 64-bit launcher around the official Mod SDK's engine |

Before installing: `fps vet <repo>`, and check three things with the user. Do their saves carry over? Do their mods
work? Should it feel the same, or is it a remake (OpenRA is)?

Not listed? Search "<game> source port", "<game> reimplementation" and "<game> decompilation". If you find one that
works, add it here.
