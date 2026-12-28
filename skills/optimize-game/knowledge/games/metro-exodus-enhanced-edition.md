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

## Install it
`fps install "Metro Exodus Enhanced Edition"`, with the game closed. It builds the patch on your PC, puts one DLL and one ini next to the exe, and `fps undo` takes them out. Needs Microsoft's free C++
Build Tools (several GB). Only for the version of the game whose exe carries the stamp `6a9047de` (Epic, December 2026); any other is refused, nothing is changed.

Twice: seven shaders of the bounced light are made from your own copy of the game, never shipped. After the first `fps install`, start the game, load a level, quit, and run the same command again. Until
then you have everything but that part. `metro-exodus.ini` switches each part. The two trades are in there too, off: `engine_tsr=1`, `fog_half=1`.

Windows Defender blocked some freshly built copies in tests of the installer (`Wacatac.H!ml`, a guess by its learning part). The installer says so and leaves the game alone. Do not add an exception.

What was checked in this very form: one start up to the menu, all hooks active, all seven shaders in place. Its fps were measured in the lab, with the same code and settings, not again after that.

## Proven: the best set (+23% with the same picture, +35% with a worse one)
Everything on against everything off, inside one start, 3 runs a side of 30 s. RTX 4060 laptop, window of 2560x1440, no cap, DLSS file 310.1 with model E on both
sides at Balanced, quality Ultra, tessellation and HairWorks off on both sides, `m3\12_valley`, standing still at the lake where the opening ride ends (eye 471 / 2 / -693):

| Set | off | on | gain | 1% low |
|---|---|---|---|---|
| the four fixes below + light and ray structures every second frame | 82.8 | 101.7 fps | +23% | 60.3 to 70.8, +17% |
| the same + the engine's own upscaler + fog every second frame (**a trade**) | 82.6 | 111.4 fps | +35% | 61.7 to 76.0, +23% |
| only what is new in the second row, on top of the four fixes | 97.1 | 110.5 fps | +14% | no change |

- **Bounced light every second frame** (+5% alone, single run; +4% with 3 runs together with two processor cures that give nothing at this limit). Seven compute shaders (`8429dc58dd4daae3 abbb9b1d0760ea1b fe425a89b11d9179 f5ceae1a32ab0641
  c43a53d7d8f501ce 379237355f5df7f0 3ad3680b482dc91a`: pretrace, trace, light, gapfix, tacbm3, blur, visfield) ask the frame number (`b0[4].y`) first. In a resting frame
  tacbm3 carries the finished light over with the motion vectors, blur copies, the others leave at once. Always all seven. Full frames must use frame/2 for the
  checkerboard, or half the pixels never get a ray. The recipe `scripts/tenx/recipes/metro_light.py` makes them from the user's own game; the changed copies are never shipped.
- `tlas_rest=1`: the ray tracing structures are built every second frame, through the engine's own way out (`raytrace_anim`). +1 to +2%, single runs.
- `engine_tsr=1`: the engine's own upscaler, one byte at 0xdce53c. +10% alone, single run. **It loses thin things**: reed stems vanish and the heads float in the air.
- `fog_half=1`: the fog volume rests every second frame while the camera stands still. About +1.5%, single runs. Nothing while you move.

Same picture: standing still, averaged pictures differ less than two of the same setting do. During the opening ride (about 40 alternating pictures) no trails were seen.
Not looked at: a moving torch, muzzle flashes, opened doors. There the light may trail, it needs twice as long to settle. The original DLSS file was not measured with it.

To go on from here: `fps lab new "<game>" --ready metro-exodus` puts the code into the lab, without the seven shaders.

## Proven before: draw less for the same picture (+15 to +17%)
Four fixes together, switched on and off inside one start, 3 runs a side, RTX 4060 laptop, window of 2560x1440, no cap, DLSS file 310.1 with model E on both sides:

| Place in `m3\12_valley` | off | on | gain | 1% low |
|---|---|---|---|---|
| river bend, world frozen | 73.3 | 85.5 fps | +17% | +21% |
| second spot, world frozen (also with `pad_poll`, see below) | 87.7 | 101.2 fps | +15% | +13% |
| lake shore, normal speed (also with `pad_poll`) | 89.7 | 104.3 fps | +16% | +14% |

What each one gave alone, seen inside single runs only:
- `sun_shadow=2`: the far zones of the sun shadow take turns. +10 to +12%, the bulk of it. `=1` is the careful order: +7%.
- `grass_zones=1`: each shadow zone gets only the grass that can touch it. +3%.
- `grass_hidden=1`: grass behind hills and rocks is left out, asked of the engine's own depth copy. About +1%.
- `rt_half=1`: the probes of the bounced light every second frame. +1%.

## What a frame costs on the graphics card (lake shore, fixes on, 103 fps, one recording)
Main picture 2.4 ms (about 1,140 draws, 5 million triangles, no single big one), upscaler 1.2, ray tracing structures 1.15, sun shadows 1.0, denoiser blur 0.55,
light 0.47. If a step were free, seen in single runs: upscaler +15%, sun shadows +21% (before the fixes), all ray tracing on the compute queue +15%, screen
reflections +6%, denoiser +5%, light shafts +2 to +4%, terrain +3%. A 4 by 4 coarser shading of the materials: only +2.5%, so triangles cost, not pixels.
**The card's power is the limit, and the processor's clock hangs on it**: with the card fully loaded the fast cores ran at 2.6 to 2.9 GHz, with the card relieved at 4.0 GHz.
So less work for the card pays twice. The cause was not found.
**Heat**: 86 C and 1,830 to 1,950 of 3,105 MHz all the time. Filling gaps on the graphics queue only lowers the clock. Only less work helps.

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

**Big replacements that failed** (single runs in the lab):
- Culling on the graphics card in two phases: grass -11%, trees -25%, land nothing.
- Simpler meshes made while the game runs, half a pixel of error: +1.5% alone, nothing on top of the set above. Even the coarsest always: +4%.
- Culling moved from the thread that feeds Direct3D to a worker, and the first commands handed over at once: +5 to +6% only with the card made idle, nothing in the real game.
- Not waiting for the depth of the frame before (`visibility_fetch_sw`, 2.5 ms of waiting): nothing, the wait only moves elsewhere.
- Fewer workers woken per batch, threads kept awake or pinned to cores, descriptor copies in one call: nothing.
- An upscaler of our own in one pass: +5 to +7%, but the engine's own is 4% faster than that.
- Rewritten screen reflections, weak rays left out: nothing. Water rays without a list: -2%.
- Sun: things that touch no texel, or lie wholly in the smaller zone, left out: nothing.

## Where to go next
Ceilings, single runs: the whole bounced light free +12%, all reflections free +8%, far sun zones never redrawn +5%, fog free +4%. Nearly everything on the card free
gave only +21% more, so 10x is not in this engine on this laptop. An upscaler as cheap as the engine's that keeps thin stems would be worth about 10%.

## Traps
- The game fills its import table a second time while it starts, and Epic's overlay takes over `GetProcAddress`. A hook put there once is wiped without a word: set it again
  each time a DLL is loaded, as `gpu-timer.c` does, and look for your line in the log.
- `raytrace_undersample` runs backwards: 0 is slower than 1, 2 is faster.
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
