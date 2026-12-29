---
id: alien-isolation
kind: game
title: Alien: Isolation
match: [exe:ai.exe+engine:cathode, appid:214490]
evidence: measured
checked: 2026-12-29
source: own measurements on one PC; each table says how many runs and which build
---

**Limit:** the graphics card, in the benchmark and in play. Direct3D 11, 32-bit, engine CATHODE, no anti-cheat. All numbers: RTX 4060 laptop, i9-13900H, Epic version, performance mode, plugged in.

## What to do to get more fps
1. **The patch.** Close the game, `fps install "Alien: Isolation"`. One round is enough: it makes about 105 shaders for all levels from your own copy of the game (none are shipped). It needs Windows and Microsoft's free C++ Build Tools.
   `fps undo` takes it out.
2. **Cap the frame rate**, `pace=` in `alien-isolation.ini`: 120 plugged in, 60 on battery. PCGamingWiki reports missing sounds above about 105 fps and odd physics above 60. Neither was tested here. `pace=0`, no cap, is the default.
3. **In the menu**, if that is not enough: shadow map size and SSAO first, they feed the dearest steps. Not measured.

The patch has no fixed addresses except for `wake`, which looks at the bytes first and stays off if they differ. Shaders are known by their hash. So Steam or GOG should work, but nobody has tried: read `alien-isolation.log` after the first start.

## Before and after
**In real play**, 2560x1440 fullscreen, Ultra, SMAA T1x, SSAO Standard, no V-sync. The finished build, its keys turned on and off in turns inside one start (Survivor Mode, Basement):

| Place | Off | On | Gain | 1% low |
|---|---|---|---|---|
| start of the map, 3 times 11 pairs | 268 to 271 fps | 296 to 298 fps | **+10%** | 204-209 to 225-229 |
| second view (3 s ahead, turned right), 3 times 11 pairs | 246 to 247 | 312 to 313 | **+27%** | 188-192 to 237-240 |
| five more views, once each | 211 to 334 | 272 to 387 | +12, +16, +16, +24, +29% | |
| the same short walk, 14 walks in turns | 314.5 | 359.4 | **+14%** | 212 to 247 |

"Off" there still has the DLL in the game. **Against the game without the DLL**, separate starts, only two a side: start of the map 275 and 275 fps without, 293 and 301 with it (+6 to +9%); second view 250 and 249 without, 267 and 319 with it
(+7 and +27%). So the hooks themselves cost about 2%. Why one start gained so little at the second view is not known: no picture of it was kept, it may have stood elsewhere.

**The game's own benchmark**, 2560x1600, everything at the highest (HDAO, SMAA T2x, motion blur), 3 runs a side in turns, with the **lab version** of the same parts. The finished build has not run it:

| | Without | With |
|---|---|---|
| average | 148.5 fps | **213.3 fps (+44%)** |
| 1% low | 109 | 153 (+40%) |
| card and processor | 106.5 W, 642 mJ a frame | 107.1 W, 464 mJ a frame |

By scene: large_shadowcaster +67%, tessellation +46%, lab_room_flyby +39%, lab_room +37%, volumetric +33%.

**The benchmark promises more than the game gives.** Its settings were forced to effects the menu does not offer in that way, and its scenes are full of shadowed lights. Tell people the real play numbers first.

**On a small power budget** (laptop's 30 W mode, the same benchmark): 83 to 120 fps, one run without and two with it, so seen, not proven. Capped, card and processor together, single runs: 120 fps about 43 W, 105 fps 41.5 W, 90 fps 38 W, 60 fps 32 W.

## What each part does
Alone, at the second view, 11 pairs each. Every part is a key in `alien-isolation.ini`; a changed key counts within a second.
- `lights`: **+14%** (0.51 ms). The shadow filter reads the same points twice, once to look for blockers and once to blur, and keeps 112 values in hand. The rewritten one reads once, in a loop, and leaves early where no light falls. The habit sits in 80 shaders.
- `glass`: +3% (0.12 ms). The effect behind marked glass and its two whole-picture copies ran when no such glass was in view. Now the card is asked first.
- `copies`: +2% (0.09 ms). Whole-picture copies wait until somebody reads them.
- `corners`: +1.5% (0.06 ms). SSAO Standard reads a depth picture of half the size. Not exact, it looks the same.
- `marks`: +1% (0.04 ms). Lights are marked in the stencil without a pixel shader.
- `wake`: nothing there; 0.1 ms at the start of the map in one lab session. A new job wakes one worker, not all.
- `final` (SMAA T2x and the last pass in one step) and `flip` (window or borderless): nothing with the menu settings above, by design.

**Is the picture the same?** On against off in play: 36 to 45 dB. The game against itself 3 seconds later: 35 to 45 dB, because the camera sways. With time frozen in the lab: 50 to 53 dB. Side by side nothing was seen. Not looked at: the motion
tracker up close, fire, smoke, cutscenes. 128,000 frames without a crash; nobody has played a whole evening with it.

## Did nothing
Single runs in the lab: Direct3D without its thread lock, workers on the economical cores, softer frame pacing, more helper threads, starting threads without waiting, rewritten velocity and tone mapping passes, SSAO with 12 samples, the game's own
half-size depth (it keeps the farthest point, edges change). The Windows power slider changed nothing either.

## On another PC
What follows from the measurements, not results: nobody measured them there.
- if vendor!=nvidia: nothing in it but `pace` talks to the driver, and that falls back to a timer. The shaders are plain Direct3D 11. Whether they gain as much there is open.
- if screen<2560x1440: lights are paid per pixel, so the gain shrinks and the processor may become the limit.
- if screen>2560x1440: `lights`, `copies` and `glass` should give more.
- if limit=cpu: only `wake` helps the processor, and little.
- if handheld=yes: the watts are the prize. Cap at 40 or 60 with `pace`.
- if os=linux: never run under Proton. DXVK replaces Direct3D 11 there, so read the log first and compare the picture.

## Repeat it in real play
- The start options `-benchmark -engine_settings=<file>` run the benchmark with settings from a file, so your own stay alone.
- Survivor Mode, Basement, starts at the same spot each time. **Never finish the challenge while testing: it has an online ranking.** Walk near the start and quit.
- Work on a copy of the save folder, and compare the hashes of the real one afterwards.
- Turn the keys on and off inside one start, every two seconds. Separate starts differ more than the small parts give.
- Take a picture in every run and look at it. Five of nine starts here had landed in the options menu, because keys sent on a timer came too early. They showed 420 and 480 fps, a fine gain of nothing.

## Traps
- The shaders lie uncompressed (`DXBC`) in the `*SHADERS_DX11_BIN.PAK` files under `DATA/ENV/PRODUCTION`: 26 files, 2,244 different pixel and compute shaders. That is why one round is enough.
- The game asks for `xinput1_3.dll` by number, not by name. A stand-in for it must forward the numbers too.
- Watching every draw costs the processor: the first version took 0.7 ms for 3,000 draws, the finished one 0.15.
- Never freeze the game's time for long: it ran out of memory for particles and crashed after some minutes.
- Epic's start options and crash dumps hold a sign-in code. Do not print or share them.
