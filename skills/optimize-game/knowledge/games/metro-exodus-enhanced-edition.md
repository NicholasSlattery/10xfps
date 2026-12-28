---
id: metro-exodus-enhanced-edition
kind: game
title: Metro Exodus Enhanced Edition
match: [exe:metroexodus.exe, appid:1449560]
evidence: measured
checked: 2026-12-27
source: own measurements
---

**Limit:** the graphics card. On an RTX 4060 laptop it runs at its power limit (70 W) and at 85 to 88 C, at two thirds of its top clock.
**Scene:** built-in benchmark, track valley_prolet, 2560x1440, DLSS Balanced, ray tracing High. Outdoor parts are the slow ones: 45 to 50 fps
where the average is 61.

## What helps, but changes the picture
Extreme to Ultra quality, tessellation off, HairWorks off (`user.cfg`: `r_quality_level 3`, `r_dx11_tess 0`, `r_fur 0`): 40 to 61 fps
average, 1% low 21 to 37. Ultra alone gives most of it. The "before" runs were single passes, the "after" runs back to back.

## Found in the code (the game ships `MetroExodus.pdb`, so profiles show real names)
- **Hitch of about 100 ms when the first furry animal appears**: the render thread builds a HairWorks asset (`r_fur_server::_create_apx`) and the
  main thread waits for it. Once per start. Gone with HairWorks off. Not fixed in code yet.
- `r_detail_server::_render_groups` sorts grass and works out size / distance² again for each comparison: 4 ms per frame at Extreme.
- `cinput_manager_xbox::update_xbox360ctrl` asks for four controllers every frame when none is plugged in: 1.3 ms.
- Both were cured with a proxy `winmm.dll`. **No measurable gain**: the graphics card stayed the limit, and at 720p the results overlapped.
  They may matter on a fast graphics card with a slower CPU. Not tested there.

## Did nothing
Advanced PhysX off, `r_vrs 0`.

## Traps
- Benchmark: `Benchmark.exe` is in the game's folder; Epic's launcher does not show it. Results: `Documents/4A Games/METRO EXODUS ENHANCED/Benchmark/b_res.tmp`,
  which `fps bench import` reads.
- Epic, started from the exe without being signed in: opens a sign-in page in the browser each time. Signing in there once stopped that.
- Force-closing makes the next start wait at "start in safe mode?".
- The first pass after a start has hitches the later ones do not. Compare first passes with first passes.
- `r_dlss_rx`: 0 off, 1 Ultra Performance, 2 Performance, 3 Balanced, 4 Quality. `r_quality_level`: 0 Low to 4 Extreme.
- The default can be 16:9 on a 16:10 screen. 2560x1600 with DLSS Quality: 51 fps in one pass, against 61 at 2560x1440 Balanced.

## Mods
- `GreatDanish1026/MetroExodusRR` (open source, new, not tested): DLSS Ray Reconstruction, better ray tracing. Its `docs/FINDINGS.md` maps the frame's
  ray tracing passes, the best starting point for cheaper ones.
- OptiScaler works; its frame generation smears the HUD here, says its wiki.
