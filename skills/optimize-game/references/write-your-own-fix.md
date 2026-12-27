# Write your own engine fix

For single-player games without anti-cheat, on a copy the user owns, when the limit is `cpu` or hitches and no fix exists.

Agents have done this and shipped it:

| Fix | What was wrong | Result (developer's numbers) |
|---|---|---|
| UnhobbleX | PhysX effects ran on one core | 16 to 245 fps, Metro: Last Light |
| OblivionPerfFix | many engine-level costs in towns and travel | 1% low 18 to 46 fps |
| Attila Engine Performance Fix | one lock in the memory allocator stalled every thread | up to 6x campaign fps |

## 1. Find where the time goes
Record the bad scene only, 20 to 30 seconds.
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
| Memory freed and allocated again in bulk | keep and reuse it |

## 2. Prove the idea cheaply
Before building anything, make the suspected cost disappear in the crudest way (skip the call, return early, one NPC
instead of forty). If fps does not move, the profile was misread. Go back to 1.

## 3. Patch in memory, never on disk
- **Native:** a proxy DLL the game already loads (`version.dll`, `dinput8.dll`, `winmm.dll`, `d3d9.dll`; the scan shows
  its imports) or an `.asi` with Ultimate ASI Loader. Hook with MinHook or safetyhook. Match the game's bits.
- **Unity Mono:** BepInEx + Harmony. **Unity IL2CPP:** BepInEx 6. **.NET/XNA:** Harmony or MonoMod.

Every patch must:
1. find its spot by byte pattern and **check the bytes are the expected ones**. If not, skip that patch and log it;
2. have its own on/off key in an `.ini`, on by default only if measured;
3. write one log line saying whether it is active;
4. leave the game's files untouched, so deleting the DLL removes it.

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
