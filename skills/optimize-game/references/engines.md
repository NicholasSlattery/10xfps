# Engine by engine

Where to look first. Starting points from general engine knowledge, not measured claims: test each one. `fps scan`
names the engine.

**Unreal 4/5.** Limit is often the game or render thread. Config: `%LOCALAPPDATA%\<Project>\Saved\Config\Windows` (or
`WindowsNoEditor`), `Engine.ini` and `GameUserSettings.ini`. Settings that do something: Lumen or ray tracing off, virtual
shadow maps to a lower level, volumetric fog, view distance and foliage in `Scalability`. Two kinds of hitch: shader
compilation (`scskiller`) and traversal (loading the next area, which only an engine fix cures). "Stutter fix" ini packs
are placebo. Offline only: some games take `-dx11` or `-dx12`; compare them.

**Unreal 3.** Old, 32-bit, one or two threads. `<Game>/Config/*Engine.ini`. PhysX effects are the classic killer
(`unhobblex`). `bSmoothFrameRate` with `MaxSmoothedFrameRate` hides a cap (62 is typical). Texture `PoolSize` is set for
2010 cards.

**Unity.** `<Game>_Data/boot.config`: `gfx-enable-gfx-jobs=1` and `gfx-enable-native-gfx-jobs=1` can move work off the main
thread; it is also a known cause of crashes, so test well. Launch options `-force-d3d11`, `-force-vulkan` or `-force-d3d12`
switch the API if the build includes it. Regular hitches every few seconds are usually garbage collection. Mono games can
be profiled and patched with BepInEx/Harmony; IL2CPP is harder.

**Source / Source 2.** CPU-bound at low resolutions. `mat_queue_mode 2` turns on multicore rendering in Source. Valve's
online games: launch options and settings only.

**Creation Engine (Skyrim, Fallout).** Game speed is tied to frame rate: above 60 fps you need a physics fix (Skyrim SE:
SSE Display Tweaks and SSE Engine Fixes). Shadow distance and object fade are draw calls. In modded setups find the mod
that costs most before tweaking.

**REDengine, RE Engine, FromSoft, RAGE, Frostbite, id Tech, Decima.** Good schedulers, few hidden switches. The menu
settings, an upscaler and shader precompilation are most of what there is. FromSoft caps at 60 with logic tied to it.
Rockstar and FromSoft games have online modes: patched files offline only.

**CATHODE (Alien: Isolation).** Direct3D 11, 32-bit, the graphics card is the limit at high resolutions. Settings in `DATA/ENGINE_SETTINGS.XML`. Its shadow filters read the same samples twice in 80 shaders, and few
effects leave early: `wasted-graphics-work.md` is made from it.

**TT Games (LEGO).** Direct3D 9, 32-bit, driver-heavy: candidates for DXVK and the 4 GB flag.

**GameMaker, RPG Maker, Ren'Py, LÖVE, FNA/XNA, Godot.** Rarely limited by hardware. If one is slow, look for one bad
script, a frame-locked loop, the wrong GPU, or software rendering (Electron and Flash/AIR: hardware acceleration off).

**Java (Minecraft, Project Zomboid).** Heap too small gives constant cleanup, too large gives long pauses. See
`minecraft-java`.

**Emulated and translated games (Proton, CrossOver, RPCS3).** First compare the translation layer's versions. Proton GE,
DXVK and VKD3D-Proton updates often beat any tweak.

**Before 2005 (DirectDraw, Direct3D 1-8, Glide, OpenGL 1).** `legacy-wrappers`, then `source-ports`. Cap at 60 first:
running too fast is as common as too slow.
