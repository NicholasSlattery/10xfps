---
id: dxvk
kind: fix
title: DXVK: run Direct3D 8-11 games on Vulkan
match: [api:d3d9, api:d3d8, api:d3d10, api:d3d11+gpu:arc]
repo: doitsujin/dxvk
seen_version: v3.2.1
bottleneck: [cpu, stutter]
win: varies
risk: medium
evidence: contested
loads_code: yes
visuals: same
checked: 2026-12-27
source: https://github.com/doitsujin/dxvk/wiki/Windows
---

Replaces the graphics driver's old Direct3D path. It pays when the *driver* is the CPU bottleneck: old games with
many draw calls, and Intel Arc in Direct3D 9. It can also cost frames, so it is a measurement, not a default.

Known results point both ways: one creator's GTA IV test on an Arc A750 went from 57 to 123 fps, while The Witcher 3
(Direct3D 11) lost about 4 fps on Arc. No good NVIDIA or AMD numbers on Windows were found for this note.

## Install
1. `fps get doitsujin/dxvk "dxvk-*.tar.gz"`
2. Match the **game's** bits (`fps scan` shows them): `x32` for 32-bit, `x64` for 64-bit.
3. Copy only what the API needs, next to the exe, for example
   `fps apply "<game>" --name dxvk --put "<extracted>/dxvk-<version>/x32/d3d9.dll" --leaves "*_d3d9.log"`
   (it writes a log per DLL; `--leaves` lets undo remove them: `*_d3d11.log`, `*_dxgi.log`, and `*.dxvk-cache` for old versions)
   - d3d8: `d3d8.dll` + `d3d9.dll`
   - d3d9: `d3d9.dll`
   - d3d10: `d3d10core.dll` + `d3d11.dll` + `dxgi.dll`
   - d3d11: `d3d11.dll` + `dxgi.dll`
4. Start with the environment variable `DXVK_HUD=fps,compiler` once to prove it loaded.
5. Play the scene once to build its cache, then measure.

## Traps
- Windows is not officially supported by the project, though it generally works.
- **Never** put these files in System32 or SysWOW64: that breaks Windows.
- Variable refresh rate or latency got worse: `dxvk.allowFse = True` in `dxvk.conf`.
- Crash at start: overlays (Steam, RTSS, NVIDIA, OBS) are a common cause. Turn them off first.
- Online games may treat it as cheating.
