# Write your own engine fix

For single-player games without anti-cheat, on a copy the user owns. When the limit is `cpu`, and for hitches always.

Agents have done this and shipped it:

| Fix | What was wrong | Result (developer's numbers) |
|---|---|---|
| UnhobbleX | PhysX effects ran on one core | 16 to 245 fps, Metro: Last Light |
| OblivionPerfFix | many engine-level costs in towns and travel | 1% low 18 to 46 fps |
| Attila Engine Performance Fix | one lock in the memory allocator stalled every thread | up to 6x campaign fps |

## 1. Find where the time goes
Record the bad scene only, 20 to 30 seconds. Start with the built-in one; it needs nothing:

`fps profile "<game>" --seconds 30 --label city`, then `--label city --code "Game.exe+0x1234"` for the hot instructions.

- *runs itself*: the function's own instructions are slow. *including what it calls*: look one level down.
- *waits*: that thread sleeps until another one is done. Find the other one.
- *STUCK*: normally done within a frame, this time not. The chain behind it (`< caller < caller`) shows what it was doing.
- `fps scan` says **symbols**? The developers left their `.pdb` in the folder, and the profile shows real function names. Rare and
  worth a lot: read the names of the callers before anything else.
- Names like `Game.exe+0x1234` are addresses, because most games ship without symbols. Middleware DLLs (PhysX, HairWorks, FMOD) do
  export names, and that is often where the answer is. Look for text near the function: file names, error messages.
- Compare a profile of the hitch with one of a quiet stretch. What appears only in the first is the suspect.
- Is the hitch gone with one feature off? Then you know whose code it is. Use settings as a **detective**, not as the cure.

Need more:
- **Windows Performance Recorder/Analyzer** (free, no injection): CPU Usage (Sampled) for hot code, CPU Usage (Precise)
  for waiting. Needs an administrator terminal: `wpr -start CPU -filemode`, play, `wpr -stop trace.etl`.
- **Superluminal, Intel VTune, AMD uProf**: the same with better views.
- **Unity Mono**: decompile `Assembly-CSharp.dll` with ILSpy. **Unreal**: Unreal Insights if the build allows it.

Sort what you see into one of these, because each has its own cure:

| Pattern | Typical cure |
|---|---|
| One thread at 100%, others idle | split its loop over threads, or cache its result |
| Threads waiting on one lock | replace the allocator (mimalloc, dlmalloc), shard or shorten the lock |
| Same expensive call repeated each frame | cache it, with a correct reason to refresh |
| Thousands of tiny draw calls | batch, instance, or cull earlier; or DXVK |
| Missing-file lookups, `stat` storms | remember the misses |
| `Sleep(1)`, coarse timers, busy waiting | proper waits, `timeBeginPeriod` |
| Hitches at area borders | spread creation over frames, load ahead |
| A pipeline or shader built when first seen (`CreateGraphicsPipelineState`, `CreateComputePipelineState`, `CreateStateObject` on the stack) | build it during loading; keep an `ID3D12PipelineLibrary` on disk |
| File read on the render thread (`NtReadFile` under it) | read ahead into the file cache |
| Memory freed and allocated again in bulk | keep and reuse it |

### Worked example: Metro Exodus Enhanced Edition
Four things this method found in one evening, in a game people call "just heavy". 25 ms per frame at the time:

| Found | How it showed | Cure |
|---|---|---|
| Grass is sorted by size / distance², worked out again for every comparison: 4.0 ms | `_Sort` high in *costs*, one caller | work it out once per blade, radix sort: same order |
| No controller plugged in, so all four slots are asked every frame: 1.3 ms | `XInputGetState` under the input manager, device functions below it | remember empty slots, look for new pads on another thread |
| 96 ms hitch when the first furry animal appears | main thread waits in `backend_alloc`; at that moment the *render* thread builds a HairWorks asset | build it while loading |
| Smaller hitch in the driver | `setup_gfx_state` stuck once | a draw state seen for the first time |

Fixes for the first two were built. The new sort was 10 times faster in the test program, with identical results. **In the game: no
measurable gain**, neither at the user's settings (graphics card at its power and heat limit) nor at 720p (76 against 72 to 75 fps, inside the
spread). They were taken out again. A cheaper function only helps when that thread is what the frame waits for.

The lesson of row three: the thread that waits is not the guilty one. Look at what the *others* did in the same milliseconds.

**Replacing a whole function safely:** find it by a byte pattern that occurs once, check that its caller points to it, write a jump to yours.
Test yours against the original method on thousands of random inputs *before* it goes near the game: same result, and how much faster.

## 2. Prove the idea cheaply
Before building anything, make the suspected cost disappear in the crudest way (skip the call, return early, one NPC
instead of forty). If fps does not move, the profile was misread. Go back to 1.

## 3. Patch in memory, never on disk
`fps patch new "<game>" --name <fix>` writes the skeleton: a proxy DLL with everything below already in it.
- **Native:** a proxy DLL the game already loads (`version.dll`, `dinput8.dll`, `winmm.dll`, `d3d9.dll`; the scan shows
  its imports) or an `.asi` with Ultimate ASI Loader. Hook with MinHook or safetyhook. Match the game's bits.
- **Unity Mono:** BepInEx + Harmony. **Unity IL2CPP:** BepInEx 6. **.NET/XNA:** Harmony or MonoMod.

Every patch must:
1. find its spot by byte pattern and **check the bytes are the expected ones**. If not, skip that patch and log it;
2. have its own on/off key in an `.ini`, on by default only if measured;
3. write one log line saying whether it is active;
4. leave the game's files untouched, so deleting the DLL removes it.

## When the graphics card is the limit
Average fps then needs cheaper GPU work. Harder without source code, and honest results are often "nothing found". In order:
1. **Find the expensive pass.** NVIDIA Nsight Graphics or Microsoft PIX show the milliseconds of each. RenderDoc cannot show ray
   tracing. These are big installs: ask first.
2. **Switch passes off one by one.** ReShade's add-on interface (BSD, `crosire/reshade`, the build with full add-on support) lets a
   small DLL see every pipeline as it is created, skip single draws and dispatches, and hand in changed shader code
   (`create_pipeline`, `draw`, `dispatch`, `dispatch_rays`). Skip a pass: how many ms come back, and is anything missing?
3. **Look for waste**: a pass that draws what another covers, full resolution where half looks the same (check with `fps look`),
   tessellation far past the pixel size, work for things off screen, one done twice.
4. Heat counts: a laptop card at its power or temperature limit gets faster when it wastes less anywhere.

## 4. Prove it is right, not just fast
- Run the original and your version side by side on the same input and compare the results. Then break your version on
  purpose and make sure the comparison notices.
- Play 20 minutes, save, load, change area, Alt+Tab, quit. Watch memory. Thread fixes fail rarely and late.
- Physics and scripts often depend on the frame rate. Check jumps, doors, timers and cutscenes at the new speed.

## 5. Measure and ship
`fps bench compare` with each patch on and off. Drop those that do not reach **better**. Then a repo with source, build
steps, SHA-256 of the release, supported game versions, the ini keys, how to remove it. And a note in the knowledge base.

Do not publish game code, decompiled sources or game files. Do not remove copy protection. If it works, tell the game's
developers what you found.
