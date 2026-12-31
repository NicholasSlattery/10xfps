---
id: far-cry-6
kind: game
title: Far Cry 6
match: [exe:farcry6.exe]
evidence: measured
checked: 2026-12-31
source: own measurements on one PC, game version 1.8.0 from Ubisoft Connect; 4 runs a side unless a line says otherwise, the engine patch 3 to 6
---

**Limit:** one processor thread, the one that prepares every step of the picture (thread name 0xdd100001, 97 to 100% busy). On Ultra the graphics card is close behind, and with the engine patch below the card is the limit (16 to 18 ms a frame). Direct3D 12, Dunia engine in `bin/FC_m64d3d12.dll`, copy protection.
All numbers, unless a section says otherwise: RTX 4060 laptop, i9-13900H held at about 22.5 W by Windows' power saving mode, 2560x1600 native, no upscaling, no generated frames. With full power the card is the limit on every preset, see "All four presets".

## What to do to get more fps
0. **`fps install "Far Cry 6"`**: the engine patch below, +9 to +11% at the same settings and the same picture. Two rounds: the first start hands over the game's shaders. The build is the measured code cleaned up; its self test passes, nobody has played with it yet.
1. **Graphics Quality on Low, ray tracing off** (menu; Low leaves ray tracing and anti-aliasing on, switch them off yourself). +51% over Ultra with ray tracing.
2. **Go below Low.** Close the game, `fps below-low "Far Cry 6" --user-asked "<their words>"`. +11 to +18% on top. It adds `data_final/pc/patch.fat` and `patch.dat`, made from your own copy; no file of the game is changed and no code is loaded. `fps undo` takes it out.
   **It is a lower setting, not a faster engine:** roofs and nets lose parts from a few metres on, small things and grass go, palms look rough, shadows and water get coarse. A net that is not drawn still stops you.
3. **Upscaling does not help here.** FSR and half resolution gave the same frame rate as native (3 runs each), because the processor is the limit.

## Before and after
Armonía in daylight, original save, both sides in turns inside one start:

| Turning the camera, 19 s | Average | 1% low | Processor + card |
|---|---|---|---|
| Ultra with ray tracing | 49.6 fps | 30.8 | 22.6 + 71.5 W |
| Low, from the menu | 75.0 (+51%) | 42.9 | 21.6 + 69.4 W |
| Ultra, with the object and tree cuts only | 58.6 (+18%) | 36.6 | 21.9 + 72.2 W |
| Low and all cuts | **83.5 (+68%)** | 45.7 | 21.4 + 66.5 W |

| Sprinting through the village, 19 s | Average | 1% low | |
|---|---|---|---|
| Low, from the menu | 76.0 | 41.9 | 22.5 + 68.3 W |
| Low and all cuts | **89.7 (+18%)** | 47.5 | 22.6 + 68.2 W |

The installed build in a start of its own: 81.4 turning, 94.3 sprinting. The four Low runs and the four with the cuts never overlap in average. The gain in 1% low while turning (+6%) is inside the noise. Not tried: combat, driving, the city, rain, an evening of play.

**The built-in benchmark is about 6% too friendly:** 47 fps on Ultra against 44.3 in 9 minutes of play, and 25% above the rainy escape at the start (37.7). One benchmark run.

## The engine patch: same Ultra picture, less waste
An own `d3d12.dll` and `dxgi.dll` beside the game (in `bin`), which pass everything on to Windows. The game's files, its image in memory and Microsoft's shared tables stay untouched; only the objects the game gets back are ours. Ultra with ray tracing, both sides in turns inside one start, Armonía:

| | Stock | Patch | 1% low | Processor + card |
|---|---|---|---|---|
| Standing (6 runs a side) | 54.2 fps | **59.8 (+10%)** | 36.0 to 44.7 (+24%) | 93.7 to 93.4 W |
| Turning (3) | 49.3 | **54.4 (+10%)** | 30.0 to 36.3 (+21%) | 94.8 to 94.5 W |
| Sprinting (3) | 51.0 | **56.6 (+11%)** | 30.5 to 36.7 (+21%) | 93.3 to 92.9 W |

No run of one side reaches the other side. The processor does about 20% less work per frame. What it does, by worth:
1. **The main thread no longer talks to Direct3D itself.** It spent 7.8 of 18.6 ms a frame in there. It writes the calls down, with everything they point at, and a helper thread makes them in the same order, `Present` included (one outstanding at most). Nearly the whole gain.
2. **73 small uploads (16 MB a frame)** left the card idle for 1.7 to 2.3 ms at the start of a frame. They now cross the bus while the frame before is drawn; 0.2 ms is left. Alone it gave nothing (4 rounds), because the main thread was the limit.
3. **The cloud march** (compute shader 73f55d979e33995a) reads five textures per step before it multiplies by the cloud cover. Leaving early where the result can only be 0 gives the same bits (49 million values, clear to overcast, 0 different) and is up to 9 times faster in a test with thin cloud. In the game it saved 0.2 of 1.3 ms by the card's own clock, two captures a side, in a half cloudy sky; in fps that is inside the noise.

**On Low it gives more, because there the processor is the brake.** Low, ray tracing, anti-aliasing and blur off, same place, both sides in turns inside one start, "stock" with the patch's parts switched off:

| | Low, stock | Low, patch | 1% low | Card busy | Processor + card |
|---|---|---|---|---|---|
| Turning (6 runs a side) | 74.2 fps | **85.7 (+15%)** | 43.4 to 51.2 (+18%) | 81 to 92% | 89.7 to 90.7 W |
| Sprinting (3) | 77.5 | **86.3 (+11%)** | 43.6 to 53.2 (+22%) | 86 to 93% | 92.8 to 93.6 W |
| Standing (3) | 92.1 | **97.7 (+6%)** | 55.2 to 65.0 (+18%) | 95 to 97% | 92.9 to 91.9 W |

No overlap in average. Processor work per frame 18 to 19% down. Turning, that is as fast as "Low and all cuts" above without cutting anything. A check on Low with no file of ours in the folder did not come about: that start hung on the game's own loading screen (once, cause unknown). The older stock runs without them say 75.0 and 76.0, which fits.

Picture: averages of stock and patch differ beyond their own noise in 0.001% of the points, stock and stock in 0.016%. Played about 25 minutes with map, menu, Alt+Tab, back to the main menu and loading again. Not tried: the city, driving, a long fight, rain, an evening of play, another card.

**What bit on the way, for the next Direct3D 12 game:**
- Windows swaps the function table of a command list at every `Reset`: hand the game an object of your own instead of changing the table.
- A list may only be created or reset on an allocator once the list before it is really closed. If that is still only written down, the driver crashes. This also counts when another thread takes the allocator over and when the helper is switched off.
- `Present` must report at once that the window is covered (`087a0001`). One picture later is a crash at the first Alt+Tab.
- Ubisoft's overlay is the one that calls `Present` and makes the swap chain. It asks the queue and takes and releases the swap chain every frame: waiting there cost 1.8 ms.

**Looked at and not worth it** (still Ultra): leaving out all rebuilds of the ray tracing geometry +0.1% (3 rounds, it runs beside the rest); no reflection probes at all 0.07 ms; 94,000 single descriptor copies a frame, 4 of 5 of them the same empty placeholder, under 1%; water, anti-aliasing and lighting shaders already skip what they can. Open: 498 calls a frame in which the card waits for itself. Leaving most out gave +9% standing with a wrong order (3 rounds, a ceiling, not a fix); about 155 could go safely, worth perhaps 2 to 3%, but one mistake is a broken picture.

**What stands between this and 200 fps:** 5 ms a frame, and the card needs about 16 for this picture. So the card's own steps are the wall here, and only a few of them were rewritten so far. Nobody has yet left out every step in turns in this game (`fps door walls`), and nobody has replaced one of the big ones
(shadows, G-buffer, ray tracing) whole. That is where to go on.

## All four presets with full power, and eight faster shaders
The same laptop in Windows' performance mode (card 65 to 87 W, processor 23 to 38 W), native 2560x1600, Armonía in daylight, original save. Three versions in turns inside one start per preset: stock (the patch's parts switched off), the patch above, the patch with eight rewritten compute shaders. Turning 5 runs a side, sprinting and standing 4.

| Average fps (1% low) | Stock | Patch | Patch + 8 shaders | Against stock | Shaders alone |
|---|---|---|---|---|---|
| Ultra + ray tracing, turning | 53.4 (43.3) | 58.1 (46.8) | **58.4 (48.0)** | +9.3% | +0.6% |
| Ultra + ray tracing, sprinting | 53.2 (42.4) | 57.3 (45.3) | **57.9 (47.2)** | +8.8% | +1.0% |
| Ultra + ray tracing, standing | 51.1 (43.0) | 54.5 (47.4) | **54.4 (47.1)** | +6.5% | -0.2% |
| High, turning | 75.4 (57.1) | 81.9 (65.4) | **82.5 (64.4)** | +9.4% | +0.7% |
| High, sprinting | 73.0 (55.7) | 79.0 (63.3) | **80.1 (65.0)** | +9.7% | +1.4% |
| High, standing | 78.8 (62.2) | 85.4 (71.9) | **86.3 (73.1)** | +9.6% | +1.1% |
| Medium, turning | 88.4 (68.8) | 97.1 (71.2) | **98.2 (71.0)** | +11.1% | +1.2% |
| Medium, sprinting | 89.4 (66.6) | 98.1 (71.1) | **99.4 (72.3)** | +11.1% | +1.3% |
| Medium, standing | 88.2 (70.0) | 96.1 (73.8) | **97.2 (77.5)** | +10.3% | +1.2% |
| Low, turning | 97.1 (72.9) | 106.8 (74.6) | **107.9 (76.4)** | +11.2% | +1.1% |
| Low, sprinting | 97.7 (72.1) | 107.0 (77.4) | **108.1 (77.6)** | +10.6% | +1.0% |
| Low, standing | 94.6 (76.3) | 103.8 (82.0) | **104.6 (82.3)** | +10.7% | +0.8% |

The patch against stock never overlaps inside a preset. The eight shaders alone are worth about 0.1 ms a frame on High, Medium and Low; on Ultra that is inside the noise. With full power **the card is the limit on every preset** (busy 100% in stock too), and it runs into its heat limit at 86 °C: on Ultra the clock fell from 2,240 to 1,900 MHz within ten minutes. Watts on Medium and Low: processor 11 to 17% less, card 3 to 6% more, together the same within 1%. No frame cap is involved: no V-Sync, no limit, no pile-up at 60.

**How the shaders were found.** About 150 shaders cost more than 0.02 ms in some preset, 51 of them in all four. For about 60 steps, everything one step reads and writes was saved from a real frame and replayed outside the game; the untouched shader gives the game's own bits there for most of them. A search then put work whose result is multiplied by 0 or not picked behind a branch, one place at a time, and kept what was faster with the same picture.

| Shader | Presets | Card time in the replay | Other than the game's result |
|---|---|---|---|
| Sky and fog (fcd36fa59d0a2219; Medium has its own, b9706f17768dc7b3) | all | 0.51 to 0.41 ms, 0.53 to 0.42 | 0.03% of the values, one storage step |
| Clouds (73f55d979e33995a) | all | -7% Ultra, -25% High, -31% Medium, -38% Low | none |
| Motion at half size (cce4b33aa8860e41) | all | 0.09 to 0.14 down to 0.05 to 0.06 ms | none |
| Main lighting (d4b5f61d68e2e6b6) | High, Medium, Low | 0.66 to 0.62 ms | none |
| Fog lighting (01a276d3055c26dc) | Ultra, High | -7 to -8% | 1 or 2 values, one step |
| Fog lighting, small (550ecbd830f5b65e) | Medium, Low | -3 to -4% | none |
| Adding up the fog (bd935853f832d8f7) | all | -4 to -13% | none |

**What `fps install` ships:** seven of the eight, as lists of edits that make each shader again from the user's own copy. Adding up the fog is left out, it gave nothing in the game. In the replay the rebuilt ones are as good or better: sky and fog -21 and -20%, clouds -22%, motion -50%, main lighting -6%, fog lighting -7%, small -5% (one saved
frame or more each; at most one storage step off, clouds, motion, main lighting and the small fog lighting not at all). In the game they were not measured again.

- **Sky and fog:** it works out sunlight and moonlight for every point, all day, although one is 100,000 times weaker. The weaker one is skipped then, sun or moon. Seen by day only; at dusk both are worked out as before.
- **Motion:** it read the motion texture for every point and threw the value away for everything that does not move by itself.
- **What gave nothing:** flattening loops, fixed powers as products, fewer barriers in the classifying steps. The driver does the first two itself, and most full screen steps wait for the card's memory, not for arithmetic. A read that is not needed is worth more than a hundred sums.
- **Clouds on the second queue** (beside the shadows): Ultra +0.16 ms a frame won, High -0.61, Medium -0.57, Low -0.35. Left out.
- **Held-back waits:** 0.02 ms. **Ubisoft's overlay** draws one full screen layer a frame, about 0.14 ms (1 to 1.5% on High to Low), also when nothing of it is on screen. Switching it off in Ubisoft Connect was not measured.

Picture on Low, 13 pictures of stock and 11 of the new version (one with the hero inspecting the rifle left out): 0.031% of the points differ beyond their own noise, stock and stock 0.038%. That build ran about 4 minutes on Ultra with map and menu. Not tried with the new shaders: night, rain, the city, an evening of play.

**Now and then a start hangs** in the game's own loading screen, once also without any file of ours. Cause unknown.

## The slow frames: looked for a stall, there is none
With the patch, one frame in 100 still takes about 1.4 times as long as the usual one. From a recorder inside the patch's DLL (Low, patch on, standing still, four pieces of about 14 s): slow and normal frames hold **the same work** (about 4,650 calls written down in both), and the main thread is off the processor for only 1.0 to 1.4 ms. Its clock is lower (1.3 to 1.4 instead of 1.7 GHz) and the same work takes 16 to 29% more clocks. Processor and card share a tight power budget here; that this is the whole reason is likely, not proven. A PC with more power for the processor should show fewer of them.

**A real waste in the engine, and why its fix is not in the patch.** Ten worker threads all listen to the same 13 "there is work" events. Every single job wakes all ten, one gets it, the others search and go back to sleep: about 48,000 thread switches a second. Letting only some of them listen (the rest stay on their own event, a watcher calls them back when a job waits too long), patch against patch with this fix, in turns inside one start:

| | Patch | With the worker fix | 1% low |
|---|---|---|---|
| Ultra, turning (5 runs a side) | 53.6 fps | 53.3 (-0.6%) | 36.4 to 35.4 |
| Ultra, sprinting (5) | 54.6 | 55.2 (+1.2%) | 36.9 to 37.1 |
| Low, turning, first series (5) | 83.5 | 79.3 (-5.1%) | 48.9 to 46.8 |
| Low, turning, long series (12) | 84.8 | 88.4 (+4.2%, standard error 1.1) | 52.7 to 53.1 |
| Low, sprinting (5) | 83.5 | 84.9 (+1.6%) | 49.4 to 51.5 |

On Low the game keeps 5.3 instead of 6.3 cores busy and switches threads 59% less often (3 runs a side). That does not reach the slow frames, and on Ultra it does not reach the fps. It has to change lists in the engine's own memory while the game runs: too much risk for nothing on Ultra. Left out.

Also without effect, Ultra, turning: asking Windows for full speed for the main and helper thread (-0.3%), the same with higher priority (+1.2%, 1% low -4.6%).

**Two traps:** taking 1,000 stack samples a second of five threads slowed the game to 13 fps, and what it showed (a thread stuck fetching mouse messages) was made by the sampling. And five runs a side were not enough on Low: two series of the same comparison said -5% and +4%.

## What failed
- **The old lab timer closes the game** without a word. The door (`references/direct3d12-door.md`) does not: it is this patch's own way in. That is not a reaction to a DLL as such: three starts with an own `d3d12.dll`, one with an exception handler, one with a watcher thread, one with a changed import entry, all ran on for over a minute. The likely cause is the timer writing into Direct3D's shared tables; not tested on its own. Changing the engine's own code bytes was never tried and is not needed.
- **The switches called `Disable...`** in `defaultrenderconfig.xml` (post, sky, clouds and so on) do nothing in the released game.
- **Two values crash it:** `DisableShadow` with `DisableShadowGen` and a tiny shadow atlas, and `EnvironmentMapLOD=4`.
- Alone, each within the noise: shadow map size and range, water, ambient light off, post effects off, fog, sky, terrain. All of them together: +5% (3 rounds).
- `LodScale` 8 with `KillLodScale` 10 and minimum sizes of 0.12: +19%, but whole houses vanish and stay solid. Not used.
- Shorter `LoadRings` and fewer physics objects in `DefaultEngineConfig.xml`: nothing, standing still.
- Pinning threads (own cores, workers on small cores, 6 variants, 3 rounds): nothing or worse, down to -21%.
- Launch option `-threadcount 6`: in the engine's list, but the worker count stays the same. Started with fewer processors allowed, the game does not open.

## For whoever goes on
- An archive (`2TAF`, version 11) and how a name becomes its hash: `scripts/tenx/dunia.py`. The engine looks into `patch.fat` first. `patchshadersobj.fat` is looked for as well, so shaders might be replaced as files. Nobody tried; the patch above swaps a shader when the pipeline is set, which needs no archive.
- Most of the drawing thread's time goes into setting up about 40 steps of 1 to 8% each, and 7% into waking worker threads. No single step to throw out.
- Fps swings from 77 to 117 in one spot (clock and weather in the game move). Compare in turns, not before and after.
- The first process ends while Ubisoft Connect syncs; a second one is the game. Space twice skips the intro. The profile is `Documents/My Games/Far Cry 6/gamerprofile.xml`. Saves are under Ubisoft Connect, `savegames/<user>/5266`.
