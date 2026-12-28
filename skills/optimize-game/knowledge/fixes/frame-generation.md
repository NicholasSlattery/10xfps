---
id: frame-generation
kind: fix
title: Frame generation for games without it: smoother on fast screens, not faster
match: [api:d3d11+gpu:rtx, api:d3d12+gpu:rtx, dll:nvngx_dlss.dll]
bottleneck: [gpu, cpu]
win: varies
risk: medium
evidence: reported
loads_code: yes
visuals: changes
checked: 2026-12-27
source: https://www.pcgamer.com/hardware/graphics-cards/nvidia-announces-the-official-release-of-smooth-motion-for-rtx-40-series-gpus-enabling-frame-generation-in-unsupported-games
---

**Last resort, after the real work.** The screen can do 120 Hz and the game makes a steady 60 to 70 real frames? Then generated ones
in between look smoother. They add delay and need graphics card time and memory, so the real fps drops somewhat. Never report
them as performance (myth note `generated-frames-are-performance`).

Below about 50 real fps, or with hitches: do not. It makes both worse to look at. Fix those first.

## Ways, simplest first
1. **NVIDIA Smooth Motion** (RTX 40 and newer, DirectX 11 and 12, Vulkan): NVIDIA app > Graphics > the game > Driver settings > Smooth
   Motion. No game file changes. It is a driver setting, so the user switches it; write it down with `fps manual`.
2. **AMD Fluid Motion Frames**: the same idea in AMD's driver.
3. **OptiScaler** (note `optiscaler`) puts FSR or XeSS frame generation into games that have an upscaler. Better motion data, but the
   game's text and markers can smear: its wiki keeps a list of games where that cannot be cured. Read the game's page first.

## Measure
Count real frames (`fps bench` ignores generated ones where it can see them). Compare real fps with it on and off, and ask the user
how the mouse feels. V-Sync and caps limit real plus generated frames together: at 120 Hz with V-Sync the game itself
is held to 60.
