---
id: optiscaler
kind: fix
title: OptiScaler: use any upscaler in games that only offer one
match: [dll:nvngx_dlss.dll+!gpu:rtx, dll:libxess.dll, dll:amd_fidelityfx_dx12.dll]
repo: optiscaler/OptiScaler
seen_version: v0.9.5
bottleneck: [gpu]
win: varies
risk: medium
evidence: reported
loads_code: yes
visuals: changes
checked: 2026-12-27
source: https://github.com/optiscaler/OptiScaler
---

A game with only DLSS on an AMD or Intel card, or only FSR 2 on an NVIDIA card: OptiScaler takes the game's upscaler
calls and sends them to FSR, XeSS or DLSS. Needs a game that already has DLSS 2+, FSR 2+ or XeSS.

Only helps when **GPU-bound**. In a CPU-bound scene upscaling changes nothing.

## Install
1. Read the game's page in the project wiki first: many games need a specific file name or setting.
2. `fps snapshot "<game>" --name optiscaler`, then `fps get optiscaler/OptiScaler "*.7z"` (needs 7-Zip).
3. Extract next to the real exe (for Unreal: `<Project>/Binaries/Win64`) and follow its install instructions. Then `fps snapshot --done <id>`.
4. `Insert` opens the overlay in game, `Page Up` shows frame statistics.

Direct3D 11 games using Direct3D 12 upscalers pay up to about 10% for the detour.

Its README says it plainly: do not use it in online games, it can cause bans. There is no official website or
manager app; anything claiming to be one is fake.
