---
id: metro-exodus-enhanced-edition
kind: game
title: Metro Exodus Enhanced Edition
match: [exe:metroexodus.exe, appid:1449560]
evidence: measured
checked: 2026-12-28
source: own measurements, 3 or more runs a side for the tables under Before and after; everything else says so
---

**Limit:** the graphics card. On an RTX 4060 laptop it runs at its power limit (70 W) and at 85 to 88 C, at two thirds of its top clock.

## What to do to get more fps
1. **In the menu** (or `user.cfg`): quality Ultra instead of Extreme (`r_quality_level 3`), tessellation off (`r_dx11_tess 0`), HairWorks off (`r_fur 0`), DLSS on Balanced. This changes the picture a little and gives the most.
   HairWorks off also removes a hitch of about 100 ms when the first furry animal appears.
2. **The patch** (visually checked, excludes exact mode). Close the game, `fps install "Metro Exodus Enhanced Edition"`, start the game, load a level, quit, and run the same command again. The second round adds the light part: its seven
   shaders are made from your own copy of the game and never shipped. (Going from Ultra to Extreme or back later: play once, run it again.) It needs Windows and Microsoft's free C++ Build Tools (several GB). It puts one DLL and one ini next to the exe, and `fps undo` takes them out.
3. **Still not enough?** Two trades wait in `metro-exodus.ini`, both off. `engine_tsr=1` swaps DLSS for the engine's own upscaler: thin reeds vanish and their heads float in the air. `fog_half=1` lets the fog rest while you stand still.

**Which version of the game?** The addresses are looked up in your own exe when you install, by the shape of the functions around them. Is one of them not the same any more, the patch refuses and changes nothing. All
numbers here come from the Epic version (exe stamp `6a9047de`). Nobody has run it on another version yet, so read `metro-exodus.log` after the first start there.
**Blocked?** Windows Defender took some freshly built copies in tests of the installer (`Wacatac.H!ml`, a guess by its learning part). The installer says so and leaves the game alone. Do not add an exception.

## Before and after
The game's own benchmark, so that everybody can repeat it. RTX 4060 laptop, window of 2560x1440, DLSS Balanced (the file that comes with the game), ray tracing High, no frame cap, two or three starts of the game a side, taken in turns, four to six runs a side counted. The first run after each start is left out, and every start during which a screen recorder came on or the display went to sleep.

| Settings | Without the patch | With it | With both trades |
|---|---|---|---|
| Ultra, tessellation and HairWorks off | 73.9 fps | **91.6 fps (+24%)** | 102.1 fps (+38%) |
| Extreme, tessellation and HairWorks on | 48.0 fps | **61.4 fps (+28%)** | not measured |

**All of it together**, from Extreme with everything on to Ultra with the patch: 48.0 to 91.6 fps, +91%. With the trades as well: 102.1 fps, +113%. The patch changes when shadows and light update. See the visual checks below. The step from Extreme to Ultra and the trades also change the picture.
Slowest moments, average of the lowest 1%: Ultra 50.7 to 60.6 fps (+20%), with the trades 65.4. Extreme 33.6 to 37.8 (+12%).

**The benchmark was made like the real game first.** Its map sets the detail distance `r_lod` to 50, the game itself uses 1. Of the engine's settings compared in both, it was the only one that differs. `real_detail=1` sets it to 1, on both sides
of every number here. Without that the benchmark is slower than the game and measures grass you never get to see. The key does nothing outside the benchmark. (Setting `r_lod` through `-bench_options` crashed the game while loading.)

**Repeat it**, in the game's folder, once with every key in `metro-exodus.ini` at 0 except `real_detail=1`, once with the values `fps install` wrote:
```
MetroExodus.exe -benchmark m3\12_valley_benchmark -bench_output 1 -bench_runs 4 -bench_track valley_prolet -bench_preset_name test -bench_ui -bench_options r_res_hor 2560 0,r_res_vert 1440 0,r_quality_level 3 0,r_dx11_tess 0 0,ph_advanced_physx 1 0,r_dlss_rx 3 0,r_fur 0 0,raytrace_undersample 1 0,r_vrs 1 0,r_rt_reflections 1 0,r_vsync 0 0
fps bench import "Metro Exodus" "%USERPROFILE%\Documents\4A Games\METRO EXODUS ENHANCED\Benchmark\b_res.tmp" --label before --scene "benchmark"
```
Leave the first pass out: it has hitches the later ones do not. Set your own screen size. The game closes by itself and leaves your settings alone.

**In the real level** `m3\12_valley`, flipped on and off inside one start, 3 runs a side, DLSS file 310.1 with model E on both sides, Ultra, tessellation and HairWorks off:

| Place | Off | On | Gain | 1% low |
|---|---|---|---|---|
| lake shore, standing still (eye 471 / 2 / -693), all six parts | 82.8 | 101.7 fps | +23% | 60.3 to 70.8 |
| the same with both trades | 82.6 | 111.4 fps | +35% | 61.7 to 76.0 |
| river bend, world frozen, only the first four parts | 73.3 | 85.5 fps | +17% | +21% |
| second spot, world frozen, first four and `pad_poll` | 87.7 | 101.2 fps | +15% | +13% |
| lake shore, normal speed, first four and `pad_poll` | 89.7 | 104.3 fps | +16% | +14% |

The level as a repeatable run: `MetroExodus.exe -benchmark m3\12_valley -bench_runs 1` (it cannot save the game in that mode).

## What each part does
Alone, seen inside single runs. Every part is a key in `metro-exodus.ini`.
- `sun_shadow=2`: the far zones of the sun shadow take turns. +10 to +12%, the bulk of it. `=1` is the careful order: +7%.
- `light_half=1`: the bounced light is traced every second frame. +5%. Seven compute shaders (`8429dc58dd4daae3 abbb9b1d0760ea1b fe425a89b11d9179 f5ceae1a32ab0641
  c43a53d7d8f501ce 379237355f5df7f0 3ad3680b482dc91a`: pretrace, trace, light, gapfix, tacbm3, blur, visfield) ask the frame number (`b0[4].y`) first. In a resting frame tacbm3 carries the finished light over
  with the motion vectors, blur copies, the others leave at once. Always all seven. Full frames must use frame/2 for the checkerboard, or half the pixels never get a ray. Recipe: `scripts/tenx/recipes/metro_light.py`.
  At Extreme quality `light` is another shader (`2fc56a6c550198af`), known as well. With another ray tracing setting than High five of them are others, which nobody has looked at. The patch only uses the set while
  the game uses all seven steps; else it leaves the light alone and the log says NOT in use. (Up to 0.9.0 it used the six or two it knew, which is wrong: install it again.)
- `grass_zones=1`: each shadow zone gets only the grass that can touch it. +3%.
- `tlas_rest=1`: the ray tracing structures are built every second frame, through the engine's own way out (`raytrace_anim`). +1 to +2%.
- `grass_hidden=1`: grass behind hills and rocks is left out, asked of the engine's own depth copy. About +1%.
- `rt_half=1`: the probes of the bounced light every second frame. +1%.
- `even_frames=1` and `pace=97` (**both off, not proven**): a more even beat, no more fps. `light_half` makes every second frame heavy: with the parts above, the frames left the graphics card about 8% early and 8% late in turns.
  `even_frames` puts the far shadow zones and the probes into the frames in which the light rests, each as often as before. `pace` lets a frame that comes too early wait before the engine reads its clock. Seen in one start of the game,
  in the lab, changed every 64 frames over one or two rides: jitter of the finished frames 9.3 to 4.4% (standard deviation against the running average), of the engine's clock 11.9 to about 5% at 98; frame rate the same within 1%. Pictures standing still
  and flicker in slow motion were no different from two shots of the same side. **No full benchmark was run with them**, no 1% lows are known, and the finished build with these keys on has never been in the game.
- `engine_tsr=1` (trade): +10%. `fog_half=1` (trade): about +1.5%, nothing while you move.

**Is the picture the same?** Standing still, averaged pictures differ less than two of the same setting do. During the opening ride (about 40 alternating pictures) no trails were seen. In the benchmark:
at Extreme, 20 s in the dark rooms compared by eye at the same moments, and nothing was found. At Ultra the brightness over the run differs a little more (4.0 to 4.6 of 255) than between two runs without the patch (3.4). Not looked at: a moving torch,
muzzle flashes, opened doors. There the light may trail, it needs twice as long to settle. Nobody has played a whole evening with it yet.

To go on from here: `fps lab new "<game>" --ready metro-exodus` puts the code into the lab, without the seven shaders.

## On another PC
What follows from the measurements here, for other machines. Ideas, not results: nobody measured them there.
- if vendor!=nvidia: there is no DLSS, so its 1.2 ms per frame do not exist, and `engine_tsr` may change nothing. The finished patch only touches the engine, not the driver, but it never ran on such a card. Price the frame first.
- if screen<2560x1440: the shadow sheet stays 4096x4096 at every screen size, so shadows are a larger part of the frame here. `sun_shadow` and the two grass parts come first. `light_half` works per pixel and should give less.
- if screen>2560x1440: light, denoiser and upscaler are paid per pixel. `light_half` should give more than it did, and an upscaler as cheap as the engine's own that keeps thin stems is worth more too.
- if limit=cpu: what gave nothing on a laptop held back by its graphics card comes first: the lock in `light_clustering::append_dxrt` and the counters in `execute_task_context::main_task` and `entity_processor::process_chunk` (together about 6 ms of thread time per frame), and asking for missing controllers once a second (1.3 ms). Details under "Found in the code".
- if cores<8: the job threads fight over a few locks, and with fewer cores the processor is the limit sooner. Record `fps profile` before you believe that it is the graphics card.
- if vram<8: measured with 8 GB. Watch the video memory first: textures that do not fit hitch, and no part of this patch cures that.
- if handheld=yes: Digital Foundry got about 30 fps with ray tracing at 504 lines on a Steam Deck in 2022, under Windows (https://www.techspot.com/news/94194-steam-deck-handles-ray-tracing-demanding-games-better.html). So ray tracing is heavy there even at a small size: look at what `light_half`, `tlas_rest` and `rt_half` give as well, and let the price list decide.
- if os=linux: the patch hooks Direct3D 12 and the game's exe. It never ran under Proton. First see that its log says active, then measure.

## What a frame costs on the graphics card (lake shore, fixes on, 103 fps, one recording)
Main picture 2.4 ms (about 1,140 draws, 5 million triangles, no single big one), upscaler 1.2, ray tracing structures 1.15, sun shadows 1.0, denoiser blur 0.55,
light 0.47. If a step were free, seen in single runs: upscaler +15%, sun shadows +21% (before the fixes), all ray tracing on the compute queue +15%, screen
reflections +6%, denoiser +5%, light shafts +2 to +4%, terrain +3%. A 4 by 4 coarser shading of the materials: only +2.5%, so triangles cost, not pixels.
**The card's power is the limit, and the processor's clock hangs on it**: with the card fully loaded the fast cores ran at 2.6 to 2.9 GHz, with the card relieved at 4.0 GHz.
So less work for the card pays twice. The cause was not found.
**Heat**: 86 C and 1,830 to 1,950 of 3,105 MHz all the time. Filling gaps on the graphics queue only lowers the clock. Only less work helps.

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
- `light_clustering::append_dxrt` with an AVX2 search or a tournament tree instead of walking 256 lights: byte for byte the same on 500 recorded frames, 16 edge cases and 256 random ones, and nothing in the game (two rides in the lab).
- Less processor work to leave more power to the graphics card: the two share one budget (3.6 W more on the processor took 4 W off the card's limit), but the processor drew its 24 W whatever was taken away. Job threads pinned to the economical cores: half the fps.
- Rewritten screen reflections, weak rays left out: nothing. Water rays without a list: -2%.
- Sun: things that touch no texel, or lie wholly in the smaller zone, left out: nothing.

## Where to go next
Ceilings, single runs: the whole bounced light free +12%, all reflections free +8%, far sun zones never redrawn +5%, fog free +4%. Nearly everything on the card free
gave only +21% more, so 10x is not in this engine on this laptop. An upscaler as cheap as the engine's that keeps thin stems would be worth about 10%.

## Traps
- The game fills its import table a second time while it starts, and Epic's overlay takes over `GetProcAddress`. A hook put there once is wiped without a word: set it again
  each time a DLL is loaded, as `gpu-timer.c` does, and look for your line in the log.
- NVIDIA's instant replay came on by itself in some starts and not in others, and cost 3 to 5%. `nvidia-smi --query-gpu=encoder.stats.sessionCount --format=csv` must say 0 during a run.
- After some time without mouse or keyboard the display goes to sleep. The game then draws nothing and still counts: 225 fps, or 15, with the card at 210 MHz. Throw such runs away.
- `raytrace_undersample` runs backwards: 0 is slower than 1, 2 is faster.
- **Never switch off the "minimum input latency" brake** (`use_minimum_input_latency_state`): the game locked up. Never switch `r_via` in the running game: it crashed.
- The day goes on while you measure. At one spot the same settings gave 94, 104 and 118 fps, depending on the sun. Freeze the world, or flip on and off in one run.
- Hitches at a steady beat of 5.2 s were not the game's: HP's System Management window, left open, stopped the whole computer. `fps watch --stops` shows that.
- The benchmark with a menu: `Benchmark.exe` is in the game's folder; Epic's launcher does not show it. Results: `Documents/4A Games/METRO EXODUS ENHANCED/Benchmark/b_res.tmp`,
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
