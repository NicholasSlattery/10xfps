---
id: metro-exodus-enhanced-edition
kind: game
title: Metro Exodus Enhanced Edition
match: [exe:metroexodus.exe, appid:1449560]
evidence: measured
checked: 2026-12-28
source: own measurements in the lab, 3 runs a side for what is under Proven; everything else says so
---

**Limit:** the graphics card. On an RTX 4060 laptop it runs at its power limit (70 W) and at 85 to 88 C, at two thirds of its top clock.
**Scene:** built-in benchmark, track valley_prolet, 2560x1440, DLSS Balanced (really drawn at 1485x835), ray tracing High. Outdoor parts are the slow
ones: 45 to 50 fps where the average is 61.

**The built-in benchmark is not the real game.** Its map sets the detail distance `r_lod` to 50; the game itself uses 1. Same PC, same settings: 61 fps in the
benchmark, about 82 in the real level `m3\12_valley`. Do not tune for the benchmark. The real level as a repeatable run: `MetroExodus.exe -benchmark m3\12_valley
-bench_runs 1` (it cannot save the game in that mode). Setting `r_lod` through `-bench_options` crashed the game at the end of loading.

## Proven: draw less for the same picture (+15 to +17%)
Four fixes together, switched on and off inside one start, 3 runs a side, RTX 4060 laptop, window of 2560x1440, no cap, DLSS file 310.1 with model E on both sides:

| Place in `m3\12_valley` | off | on | gain | 1% low |
|---|---|---|---|---|
| river bend, world frozen | 73.3 | 85.5 fps | +17% | +21% |
| second spot, world frozen (also with `pad_poll`, see below) | 87.7 | 101.2 fps | +15% | +13% |
| lake shore, normal speed (also with `pad_poll`) | 89.7 | 104.3 fps | +16% | +14% |

`fps lab new "<game>" --ready metro-sun-shadow`, then the keys. What each one gave alone, seen inside single runs only:
- `sun_shadow=2`: the far zones of the sun shadow take turns. +10 to +12%, the bulk of it. `=1` is the careful order: +7%.
- `grass_zones=1`: each shadow zone gets only the grass that can touch it. +3%.
- `grass_hidden=1`: grass behind hills and rocks is left out, asked of the engine's own depth copy. About +1%.
- `rt_half=1`: the probes of the bounced light every second frame. +1%.

**Not known yet:** the finished file was tidied after these runs and compiles, but has not run in the game in this form, neither in the lab nor as a DLL
of its own. Nobody has walked around with it looking for lagging shadows or grass that pops up; pictures of standing scenes showed no difference.

## What a frame costs on the graphics card (lake shore, fixes on, 103 fps, one recording)
Main picture 2.4 ms (about 1,140 draws, 5 million triangles, no single big one), upscaler 1.2, ray tracing structures 1.15, sun shadows 1.0, denoiser blur 0.55,
light 0.47. If a step were free, seen in single runs: upscaler +15%, sun shadows +21% (before the fixes), all ray tracing on the compute queue +15%, screen
reflections +6%, denoiser +5%, light shafts +2 to +4%, terrain +3%. A 4 by 4 coarser shading of the materials: only +2.5%, so triangles cost, not pixels.
**Heat is the limit**: 86 C and 1,830 to 1,950 of 3,105 MHz all the time. Filling gaps on the graphics queue only lowers the clock. Only less work helps.

## What helps, but changes the picture (single passes before, so not proven either)
Extreme to Ultra quality, tessellation off, HairWorks off (`user.cfg`: `r_quality_level 3`, `r_dx11_tess 0`, `r_fur 0`): 40 to 61 fps
average, 1% low 21 to 37. Ultra alone gives most of it. The "before" runs were single passes, the "after" runs back to back.

## Found in the code (the game ships `MetroExodus.pdb`, so profiles show real names)
- **Hitch of about 100 ms when the first furry animal appears**: the render thread builds a HairWorks asset (`r_fur_server::_create_apx`) and the
  main thread waits for it. Once per start. Gone with HairWorks off. Not fixed in code yet.
- `r_detail_server::_render_groups` sorts grass and works out size / distance² again for each comparison: 4 ms per frame at Extreme.
- `cinput_manager_xbox::update_xbox360ctrl` asks for four controllers every frame when none is plugged in: 1.3 ms. Asked once a second instead: nothing at the
  graphics limit, +2.9% in one run where the processor held things up.
- The job threads fight over locks. Over 90% of the time of `light_clustering::append_dxrt` (3.3 to 4 ms per frame, all threads together),
  `execute_task_context::main_task` (2.5 to 3) and `entity_processor<0,0,1>::process_chunk` (2.2 to 3) is spinning on one lock or counter. Cured in the lab, that
  saved about 6 ms of thread time per frame. **No gain here**: the graphics card is the limit. Worth a try with a fast card and a slow processor.

## Did nothing
Advanced PhysX off. `r_vrs 0` costs nothing, so it can stay off for a slightly sharper picture (one run).
Seen inside single runs: seven rewritten shaders (3 runs a side for five of them: 102.0 and 102.5 fps), four shadow zones in one pass, grass sorted from near to far,
hidden terrain left out, detail levels matched to the real pixels, fewer moving things in ray tracing, sending ray tracing work off earlier. Job threads on the
economical cores: 2 to 4% slower.

## Where to go next
Nobody tried a cure for the upscaler beyond the newer DLSS file (its effect on fps was not measured), though it is worth about 15%. Nobody replaced a whole pass (main picture, shadows, ray tracing) by another method: everything above
is a trim. With nearly all drawing and ray tracing left out by accident, one run showed 154 fps instead of 97. So cheaper drawing alone ends about there, and anything
beyond that has to come from the processor's side.

## Traps
- **Never switch off the "minimum input latency" brake** (`use_minimum_input_latency_state`): the game locked up. Never switch `r_via` in the running game: it crashed.
- The day goes on while you measure. At one spot the same settings gave 94, 104 and 118 fps, depending on the sun. Freeze the world, or flip on and off in one run.
- Hitches at a steady beat of 5.2 s were not the game's: HP's System Management window, left open, stopped the whole computer. `fps watch --stops` shows that.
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
