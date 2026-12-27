---
id: scskiller
kind: fix
title: SCSKiller: compile shaders before playing instead of during
match: [api:d3d12, api:d3d11, api:vulkan, engine:unreal]
repo: BlueHeisenberg/SCSKiller
seen_version: v1.4.11
bottleneck: [stutter]
win: varies
risk: low
evidence: reported
loads_code: no
visuals: same
checked: 2026-12-27
source: https://github.com/BlueHeisenberg/SCSKiller
---

The hitch when a new effect first appears is the driver compiling a shader while the frame waits. SCSKiller
compiles a game's shaders into the driver's cache ahead of time, with the game closed.

It fixes shader-compilation stutter **only**. Tell the difference first:
- Hitch the first time an effect or area is seen, gone the second time: shader compilation. Use this.
- Hitch at the same place every time you cross it: streaming/traversal. This will not help.

## Use
1. `fps get BlueHeisenberg/SCSKiller "SCSKiller-*Portable.zip" --keep`. Unsigned, so SmartScreen warns.
2. Queue the game, press Compile, keep the game closed.
3. Some games need a recording first: Record on, play a few minutes, compile.
4. Repeat after every driver update, which clears the cache.

DirectX 11, DirectX 12 and Vulkan on NVIDIA and AMD. Intel is experimental.

## Measuring it
Clear the driver's shader cache before **both** sides, or the second run wins just for being second. It has a
built-in cold/compiled comparison. Watch hitches per minute and 0.1% low; average fps should not move.

## Anti-cheat
It only reads those games' files. Its recorder does load into the game: leave that off in anything protected.
