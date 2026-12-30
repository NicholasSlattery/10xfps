---
id: far-cry-6
kind: game
title: Far Cry 6
match: [exe:farcry6.exe]
evidence: measured
checked: 2026-12-30
source: own measurements on one PC, game version 1.8.0 from Ubisoft Connect; 4 runs a side unless a line says otherwise
---

**Limit:** one processor thread, the one that prepares every step of the picture (thread name 0xdd100001, 97 to 100% busy). On Ultra the graphics card is close behind. Direct3D 12, Dunia engine in `bin/FC_m64d3d12.dll`, copy protection.
All numbers: RTX 4060 laptop, i9-13900H held at about 22.5 W by Windows' power saving mode, 2560x1600 native, no upscaling, no generated frames.

## What to do to get more fps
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

## What failed
- **Changing the engine's code.** With the lab's DLL and its timer the game closes itself without a word; with an empty `version.dll` it runs. That fits the copy protection. Not worked around, and it should not be: no function or shader inside the running game was changed, and no list of what each graphics step costs exists.
- **The switches called `Disable...`** in `defaultrenderconfig.xml` (post, sky, clouds and so on) do nothing in the released game.
- **Two values crash it:** `DisableShadow` with `DisableShadowGen` and a tiny shadow atlas, and `EnvironmentMapLOD=4`.
- Alone, each within the noise: shadow map size and range, water, ambient light off, post effects off, fog, sky, terrain. All of them together: +5% (3 rounds).
- `LodScale` 8 with `KillLodScale` 10 and minimum sizes of 0.12: +19%, but whole houses vanish and stay solid. Not used.
- Shorter `LoadRings` and fewer physics objects in `DefaultEngineConfig.xml`: nothing, standing still.
- Pinning threads (own cores, workers on small cores, 6 variants, 3 rounds): nothing or worse, down to -21%.
- Launch option `-threadcount 6`: in the engine's list, but the worker count stays the same. Started with fewer processors allowed, the game does not open.

## For whoever goes on
- An archive (`2TAF`, version 11) and how a name becomes its hash: `scripts/tenx/dunia.py`. The engine looks into `patch.fat` first. `patchshadersobj.fat` is looked for as well, so shaders might be replaced as files. Nobody tried; with the processor as the limit it gives little.
- Most of the drawing thread's time goes into setting up about 40 steps of 1 to 8% each, and 7% into waking worker threads. No single step to throw out.
- Fps swings from 77 to 117 in one spot (clock and weather in the game move). Compare in turns, not before and after.
- The first process ends while Ubisoft Connect syncs; a second one is the game. Space twice skips the intro. The profile is `Documents/My Games/Far Cry 6/gamerprofile.xml`. Saves are under Ubisoft Connect, `savegames/<user>/5266`.
