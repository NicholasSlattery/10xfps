---
id: dlss-swapper
kind: fix
title: DLSS Swapper: newer upscaler libraries in games that already have one
match: [dll:nvngx_dlss.dll, dll:libxess.dll, dll:amd_fidelityfx_dx12.dll]
repo: beeradmoore/dlss-swapper
seen_version: v1.2.8.0
bottleneck: [gpu]
win: low
risk: low
evidence: reported
loads_code: yes
visuals: changes
checked: 2026-12-27
source: https://github.com/beeradmoore/dlss-swapper
---

Games ship the upscaler version of their release day. A newer DLSS, FSR or XeSS library usually looks better, not
faster. The frames come from the next step: a better picture lets you drop one quality level (Quality to Balanced)
without seeing it. Newer models can also cost more GPU time per frame, most of all on older cards.

## Use
1. `fps scan` lists the versions a game has.
2. NVIDIA: try the per-game DLSS override in the NVIDIA app first. It changes no game files.
3. Otherwise `fps get beeradmoore/dlss-swapper "*portable.zip" --keep`. It keeps the original for restoring.
4. Compare picture and numbers at the same output resolution, then try one quality level lower.

Its authors do not promise better performance, and a swap can stop a game from starting. There are fake DLSS Swapper
sites: only the GitHub repo is real. Do not swap files in games with anti-cheat.
