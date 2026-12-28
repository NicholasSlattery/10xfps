---
id: metro-exodus-enhanced-edition
kind: game
title: Metro Exodus Enhanced Edition
match: [exe:metroexodus.exe, appid:1449560]
evidence: untested
checked: 2026-12-27
source: own measurements, fewer than 3 runs a side
---

**Limit:** the graphics card. On an RTX 4060 laptop it runs at its power limit (70 W) and at 85 to 88 C, at two thirds of its top clock.
**Scene:** built-in benchmark, track valley_prolet, 2560x1440, DLSS Balanced (really drawn at 1485x835), ray tracing High. Outdoor parts are the slow
ones: 45 to 50 fps where the average is 61.

**The built-in benchmark is not the real game.** Its map sets the detail distance `r_lod` to 50; the game itself uses 1. Same PC, same settings: 61 fps in the
benchmark, about 82 in the real level `m3\12_valley`. Do not tune for the benchmark. The real level as a repeatable run: `MetroExodus.exe -benchmark m3\12_valley
-bench_runs 1` (it cannot save the game in that mode). Setting `r_lod` through `-bench_options` crashed the game at the end of loading.

## What a frame costs on the graphics card (about 11 ms, RTX 4060 laptop, one recording each)
Sun shadows 3.1 to 3.4 ms (the biggest), G-buffer 2.6 to 3.5, DLSS 1.5, denoiser 0.7 to 0.84, building the ray tracing structures 0.6.
The names of the passes are in the tool: `fps lab new`, then `fps price --gpu`.

## Best lead, not proven
**Sun shadows in turns.** All four levels are drawn again every frame. Drawing the far ones in turns: 76.5 -> 85.3 fps (+11%) in the real level, flipped
on and off inside one run. Five orders were compared; 5-second windows named the same winner 18 of 18 times. **No 3-run check yet, and shadows of moving
things far away can lag.** It is a finished patch: `fps lab new "<game>" --ready metro-sun-shadow`, key `sun_shadow`. As a DLL of its own it has never finished a run:
the only try crashed together with the `-bench_options` above, and which of the two did it is not known. The version in the tool now was changed since and
has not been run in the game.

## What helps, but changes the picture (single passes before, so not proven either)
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
- Force-closing makes the next start wait at "start in safe mode?". One such question cost 25 minutes, because nobody looked.
- The first pass after a start has hitches the later ones do not. Compare first passes with first passes.
- `r_dlss_rx`: 0 off, 1 Ultra Performance, 2 Performance, 3 Balanced, 4 Quality. `r_quality_level`: 0 Low to 4 Extreme.
- The default can be 16:9 on a 16:10 screen. 2560x1600 with DLSS Quality: 51 fps in one pass, against 61 at 2560x1440 Balanced.

## Mods
- `GreatDanish1026/MetroExodusRR` (open source, new, not tested): DLSS Ray Reconstruction, better ray tracing. Its `docs/FINDINGS.md` maps the frame's
  ray tracing passes, the best starting point for cheaper ones.
- OptiScaler works; its frame generation smears the HUD here, says its wiki.
