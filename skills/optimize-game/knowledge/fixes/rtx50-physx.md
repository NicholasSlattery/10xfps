---
id: rtx50-physx
kind: fix
title: RTX 50 cards: 32-bit PhysX came back for some games
match: [gpu:rtx50+dll:physxloader.dll]
bottleneck: [cpu]
win: high
risk: low
evidence: reported
loads_code: no
visuals: same
checked: 2026-12-27
source: https://www.tomshardware.com/pc-components/gpu-drivers/nvidia-reinstates-32-bit-physx-support-for-rtx-50-series-as-part-of-its-latest-game-ready-driver-rollout-9-titles-included-in-initial-release
---

RTX 50 cards launched without 32-bit CUDA, so old PhysX games fell back to one CPU core and crawled. In December 2025
NVIDIA's 591.44 driver brought GPU PhysX back for a list of games, nine at first.

1. Update the driver, and check its release notes for the game.
2. Listed: GPU PhysX works again. Measure it against `unhobblex`, which beat GPU PhysX in Metro: Last Light (245
   against 228 fps, developer's test).
3. Not listed: use `unhobblex` if it supports the game. Otherwise turn PhysX effects off.
