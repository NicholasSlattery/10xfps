---
id: right-gpu
kind: fix
title: Make the game use the fast GPU
match: [gpu:nvidia+gpu:intel, gpu:amd+gpu:intel, laptop:yes]
bottleneck: [gpu]
win: varies
risk: low
evidence: untested
loads_code: no
visuals: same
checked: 2026-12-27
source: own reasoning, not measured yet: send numbers
---

Laptops and some desktops have two graphics chips, and old games often start on the weak one. Free, and easy to miss.

## Check
Task Manager > Performance while the game runs: which GPU is busy? On NVIDIA, `nvidia-smi` should list the game.

## Fix
Settings > System > Display > Graphics > add the game's **real** exe (`fps scan` prints it; for Unreal it is the
`-Shipping.exe`, not the small launcher) > Options > High performance.

## Then
- Frames may still be copied through the integrated GPU to reach the laptop's own screen. A MUX switch ("dGPU
  only" in the maker's app or BIOS) or an external monitor on a port wired to the GPU removes that.
- On battery both chips are power-limited. Test on the charger, in the maker's performance mode.
