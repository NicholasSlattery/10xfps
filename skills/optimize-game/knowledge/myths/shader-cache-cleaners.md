---
id: shader-cache-cleaners
kind: myth
title: 'Shader cache cleaner' tools
match: [api:d3d12, api:d3d11, engine:unreal]
evidence: reported
checked: 2026-12-27
source: https://github.com/BlueHeisenberg/SCSKiller
---

Deleting the shader cache makes the driver compile everything again, so the next session stutters **more**. It only
helps when a cache is corrupt, and then deleting it once by hand is enough.

GitHub is full of these for every popular game, posted in bulk by new accounts. Run `fps vet` on one to see why you
should not run them. To prevent shader stutter, compile ahead of time: `scskiller`.
