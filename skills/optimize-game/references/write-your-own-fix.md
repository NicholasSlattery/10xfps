# Write your own engine fix

For single-player games without anti-cheat, on a copy the user owns. Whatever the limit is: hitches are nearly always code, a slow processor side is
code, and what the graphics card does each frame was decided by code too.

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
- Is the hitch gone with one feature off? Then you know whose code it is. Use settings as a **detective**, not as the cure
  (`fps lab try --mem` flips them without a restart).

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

**Two lessons from Metro Exodus.** The grass sort took 4.0 of 25 ms. The new one was 10 times faster in the test program with the same result, and gave the game nothing: the graphics card was the limit. A cheaper function only helps when
that thread is what the frame waits for. And a 96 ms hitch showed the main thread waiting in the allocator; at that moment the *render* thread was building an asset. The thread that waits is not the guilty one: look at what the others did.

**Before replacing a function or shader**, follow [Exact rewrites](exact-rewrites.md). Replay the original and competing implementations offline, then use the lab to measure the effect on the player. Identifying the right code location only verifies where to apply the change.

**Replacing a whole function safely:** find it by a byte pattern that occurs once, check that its caller points to it, write a jump to yours.
Test yours against the original method on thousands of random inputs *before* it goes near the game: same result, and how much faster.

## 2. Open the lab
(A 64-bit Direct3D 12 game? Start with [the door](direct3d12-door.md): it measures more in one start, and lives in games that close with the lab's timer in them. The lab without its timer, `--no-timer`, still runs your `patch.c`.)

```
fps lab new "<game>"                       # tests itself on pretend games first, then goes in; undo: fps lab off
fps lab try "<game>" "shadows for free" --free --skip 4096x4096 --step "4096x4096"       # what is it worth at most?
fps lab try "<game>" "shadows in turns" --flip turns --cure reuse --step "4096x4096"     # your code, in patch.c
fps lab prove "<game>" --name turns --flip turns --same-picture                          # 3 runs a side, same start, at the saved spot
fps tried "<game>" --step "4096x4096" --cure reuse --proof bench:turns-off:turns-on
```

`fps lab new "<game>"` puts a small loader next to the exe (a stand-in for a DLL the game loads anyway). Everything else lies in
`~/.10xfps/lab/<game>/`, outside the game. Start the game once. From now on it stays open:

| You do | The lab does | Takes |
|---|---|---|
| edit `patch.c`, `fps lab try ... --flip my_key` | builds it, loads it into the running game, turns the old one off, flips your key off-on-on-off-off-on ... | build under 1 s, verdict 5 to 20 s |
| `--mem 0x164f280:f=25,12.5` | writes a value per side, puts it back if the game overwrites it, restores it afterwards | 5 to 20 s |
| `--code 0x1234=C3` | makes a function return at once. Only for functions that give nothing back | 5 to 20 s |
| `--skip 4096x4096` / `--skip <shader hash>` / `--skip rays` | leaves those graphics steps out (Direct3D 11 and 12) | 5 to 20 s |
| `--shader <hash>` | runs your version of a shader on side B (Direct3D 11 and 12). Several with commas, or `all` | 5 to 20 s |
| `fps lab ride --idea "a: key=1" --idea "b: shader:<hash>"` | up to five ideas and the untouched game, in turns of 16 frames, while a benchmark or a ride goes on. Judges the whole way and each part of it. `--wait 120` catches a benchmark that starts by itself | one run |
| `fps lab same --shader <hash>` | your shader against the game's on real draws, byte for byte (Direct3D 11) | 5 to 30 s |
| `fps lab watts ...` | off, on, on, off: watts of card and processor, and millijoules a frame | 2 min |
| `fps lab look ...` | photographs the same spot off, on, on, off; each picture is the average of 16, so moving leaves do not count; Butteraugli compares | 10 s |
| `fps lab prove ...` | 3 runs a side, in turns, every frame recorded, at the saved spot | 6 x 30 s |
| `fps lab tour` | writes along while the user rides or walks: the slowest parts of the way, with pictures and what was dear there | 60 s |
| `fps lab prove --everything` | everything you hold, and all changed shaders, against the untouched game | 6 x 30 s |
| `fps lab set key=1` | holds it, so that somebody can play with it. `--reset` lets go | at once |
| `fps lab set 0x164cf30:f=0.001` | holds a value in memory during every test, on both sides | at once |
| `fps lab add ...`, `fps lab run` | a queue: the most promising idea first, risky ones last; a crash costs one idea, the rest goes on after the restart | about 10 s per idea |
| `fps lab spot "<save, place, view>"` | keeps the place, a picture and its fps. After a restart, `fps lab spot` compares both pictures and says if this is the place. `prove` checks it by itself | at once |
| `fps lab ceiling` | the 8 dearest graphics steps left out together. A wall for those steps only, never a reason to stop | 12 s |

Both sides see the same place at the same temperature, which two starts of a game never do. The user must stand still, or play a
part that repeats. Results carry the build's number: an old build can never pass for a new one.

**Three traps the lab watches for you**, because each once cost hours:
- *The unchanged side is suddenly slower than an hour ago.* In a real session it fell from 101 to 38 fps, and ideas were judged on that for a while. The lab remembers what "off" gave here and says
  `NOT COMPARABLE` when it is 20% away. Look at the charger, a recording, the time of day, what is still held (`fps lab status`).
- *Code that was pasted in and never called.* The build lists functions nothing leads to from `install()`, and refuses to flip a key that only they ask for.
- *Two of your own hooks on one place.* The log says "another hook of ours sits there", not "the game was updated". Join them in one function.

**The game behind other windows.** The lab's loader keeps it drawing at full speed when the user clicks away, without the mouse being caught. `fps lab new --let-it-pause` leaves that out, for a game
that does not like it. A test still needs a PC that is otherwise quiet.

**A world that stands still shows small gains.** Clouds, animals and the sun move the frame rate more than most cures do. Find the game's clock, its time scale or its pause
(`fps live --names "*time*scale*"`, `--settings`, `--find 1`), then hold it nearly still with `fps lab set 0x...:f=0.001`, or detour it in `patch.c` with a key of its own. Not 0: many
games divide by it. A fixed camera helps in the same way. Prove the winner once more at normal speed.

It counts frames in Direct3D 9, 10, 11, 12 and OpenGL. **Vulkan**: call `frame_done()` in `patch.c` from something that runs once per frame.
Something the lab cannot hot-swap (code that runs only while loading)? Then a restart is right. Write *all* such ideas first, one key each, and
let one start answer them.

### Price list
- Processor: `fps profile "<game>" --label city`, then `fps price "<game>" --profile city --fps <fps while recording>`.
- Graphics card, Direct3D 11 (32- and 64-bit) and 64-bit Direct3D 12: `fps price "<game>" --gpu`. `--detail` makes every shader a step of its own: full-screen effects all draw into pictures of one size. More: `fps gpu <lab folder's name> --detail`, `--only 4096x4096`.
  In Direct3D 11 a step after which the card waits for the processor looks dearer than it is. `lab try --free --skip` tells its worth.
- Graphics card, everything else: RenderDoc, PIX or Nsight (big installs, ask first), or leave passes out one by one in `patch.c` and read the
  difference. Then `fps price --gpu-steps "shadows=2.4" "fog=1.1" --fps 60 --source RenderDoc`.

### What is broken?
`fps hunt "<game>"` reads the newest profile and the game's folder, and lists where one broken thing could sit. The price list cannot show it: a library that uses one core of twelve
looks like any other cost. What to do with a lead:

| Lead | Bold try |
|---|---|
| one thread does it all | `parallel`: split its largest loop over all cores. Independent items first (particles, cloth, animation, visibility), results collected before the next reader |
| an old library (PhysX 2, an old upscaler, mixer, script engine) | `replace`: a DLL with the same exports and your own insides, or a newer version behind a thin translation. That is what UnhobbleX is |
| a lock or the memory manager | `replace`: mimalloc behind malloc/free, a pool per thread, a counter per thread |
| processor and graphics card take turns | `no-wait`: use last frame's answer; two or three copies of the buffer they share |
| the driver on one thread (Direct3D 8/9, OpenGL) | `replace`: DXVK |
| a whole pass that is dear by nature (shadows, reflections, light, upscaling) | `replace`: how do the newest engines do this very thing? Write that version, with the same inputs and outputs |

First search if somebody did it already: `fps mods`, `fps radar --discover`, "<library> multithreaded replacement", "<engine> <pass> rewrite". Then write it. Test a replacement in a small program
against the original, on real inputs written out from the game, before it goes near the game.

### What if it were free?
Make the suspect disappear in the crudest way before you write a cure. The picture may break, that is fine for ten seconds; tell the user.
- fps does not move: the profile was misread, or something else is waiting next to it. Next step. You just saved a day.
- It moves: now you know the most that doing this step cheaper can give. Write that number down (`--step` does).
- Your own key left out only a part of the step? Then "nothing" says nothing about the rest. `--whole` is for keys that leave out all of it.
- It never tells you that a game cannot get faster. It cannot see the lock, the lonely thread or the wrong library next door.

### Then the cure
A graphics step? Go down the list in [Wasted graphics work](wasted-graphics-work.md) first: the picture stays, and it is the quickest to write.

| Kind | |
|---|---|
| **`replace`** | throw the whole step out; another method or library does its job: your own pass, a newer upscaler, own allocator, DXVK |
| **`parallel`** | split over all cores what one thread does now: physics, animation, visibility, streaming |
| `rewrite` | a cheaper function or shader with the same result |
| `reuse` | keep last frame's result, refresh parts of it in turns (far shadows, reflections, light probes, crowds) |
| `half-rate` | every second frame, or half the resolution with a good upscale |
| `skip-hidden` | leave out what is off screen, covered, tiny or far |
| `cache` | work it out once, until its input changes |
| `move` | to another thread, to the async compute queue, or to loading time |
| `batch` | many small jobs as one |
| `no-wait` | take out the lock, the `Sleep`, the wait for the other side |

Each of the three dearest steps gets a replacement, a parallel version or a replay-verified rewrite. Take a *different kind* when one fails. What usually fits:

| Step | First idea | Second |
|---|---|---|
| shadow maps of a sun with several levels | `reuse`: draw far levels in turns, every 2nd to 8th frame | `skip-hidden`: leave out casters smaller than a pixel of the map |
| ambient occlusion, reflections, fog, light shafts | `half-rate` with an upscale that keeps edges | `rewrite`: fewer samples, better spread over frames |
| denoiser, blur, post filters | `rewrite`: split into rows and columns, half precision, fewer reads | `move` to async compute |
| ray tracing structures | `reuse`: refit instead of rebuild, distant ones in turns | `skip-hidden`: leave out what no ray can reach |
| G-buffer, vegetation, hair | `skip-hidden`: triangles smaller than a pixel, things behind walls | `batch`: one draw for many |
| crowds, AI, animation | `half-rate` with distance | `move`: spread over threads |
| sorting, culling, searching | `cache` the key, or keep last frame's order | `replace` by radix sort, a grid, a table |
| allocations, locks | `replace` the allocator | `no-wait`: a lock per thread |
| streaming, shader compilation | `move` to loading time | `cache` on disk |

### Large patches
Put each part into its own file, `parts/<name>.c` next to `patch.c`, with its own `static void install_<name>(void)`. It is built in by itself. Two helpers can then work at the same time, and a part
that does not build is taken out by moving one file.

### Tools inside patch.c (`tenx.h`)
- `on("key")`, `amount("key")`: ask them **inside** your function, every time. Then the lab can flip them. Never wrap the installation in `if (on(...))`.
- `detour("key", address, "expected bytes", n, mine, &real)`: replaces a function. `fps code "<game>" 0x1234` prints this line ready to use.
- `hook_import(module, "KERNEL32.dll", "Sleep", mine)`: returns the original. `find(module, "48 8B ?? 74")`: a place by its bytes, if there is exactly one.
- `patch("key", address, "expected", "new", n)`: other bytes, follows its key by itself. A name with `+` in front stays in place in both sides, for
  hooks that ask `on()` themselves.
- `now_ms()`, `say("...")`: time it, and write it to the log.
- Keys asked only once, when the game starts, cannot be flipped. The lab says `NEVER RUN` when nothing asked during the test.

### Find the place
- `fps live "<game>" --settings r_`: the names of hidden settings in the exe, with the table their values are in. `--names "*shadow*"`: the developers' own names of functions and
  values, if the game shipped its `.pdb` (the scan says **symbols**).
- `fps live "<game>" --text r_shadow_dist`: where a setting's name stands, which code uses it, and the values in its table. Old engines keep hundreds of
  settings that no menu shows.
- No name? `fps live --find 60`, change it in the game's menu, `fps live --find 75 --again`, until few are left. Then `lab try --mem`.
- `fps code "<game>" 0x1234 --callers`: the function, and who calls it.
- `fps shader show "<game>" <hash>`: a shader as text. (Saving them: `dump=1` in the lab folder's `loader.ini`, one start.) Write yours in HLSL with the same
  registers, `fps shader build`, `lab try --shader`.
- Packed games (Denuvo and others) show nonsense in the file. Read them while they run.

### Crashed?
`fps crash "<game>"`: what, where, who called it, and whether your patch is in the chain. `fps lab status` has the last errors too. Take the newest change
out, start once, and only then guess. Do not try a second new idea on top of a crash.

## 3. The patch that stays
`fps lab keep "<game>" --name <fix>` builds `patch.c` as a DLL of its own, with the keys you hold now and the changed shaders you name with `--shader`; `fps lab off`; `fps apply` installs it with an undo. For games where the lab cannot
go: `fps patch new` and `fps patch build` make the same thing by hand.
- **Native:** the DLL stands in for one the game already loads (`version.dll`, `dinput8.dll`, `winmm.dll`; the scan shows its imports).
- **Unity Mono:** BepInEx + Harmony. **Unity IL2CPP:** BepInEx 6. **.NET/XNA:** Harmony or MonoMod.

Every patch must:
1. find its spot by byte pattern or address and **check the bytes are the expected ones**. If not, skip that patch and log it;
2. have its own on/off key in an `.ini`, on by default only if measured;
3. write one log line saying whether it is active, and its build;
4. leave the game's files untouched, so deleting the DLL removes it.

After installing it, one look: does the log say *active*, with the right build, and is the frame rate the one `lab prove` found? After 20 seconds in a level the log also lists `used so far` and
`on but not used yet`. Active and never used is the quiet way to ship nothing.

**The antivirus takes the DLL away?** New, unsigned, named like a file of Windows: it guesses. Stop and tell the user. The maker of the antivirus takes reports of false alarms. Never ask for an
exception, never change the code to look different to it.

### For everybody with this game
A patch that was proven can be put into `templates/ready/<name>.c`, and `fps install "<game>"` then builds it on anyone's PC. Its head says which exe and version it is for, which keys were proven
(`best:`), what each part does and gave alone (`part: key | side | alone | what`, so that somebody with another machine sees what fits), what was measured where (`proof:`) and the lines of its ini. 

Addresses belong to one version, and games get updates. `python tools/make_places.py <name> <exe>` (in the repository, on your PC only) writes `<name>.places.json`: how to find every address of the patch again by the shape of the
functions around it, without a byte of the game's code. `fps install` looks them up in the user's own exe. All found: it builds the patch for that version and says that nobody ran it there yet. One function changed by an update: it refuses.
Name in a comment (`0x…`) every function whose layout your code relies on, then it is checked as well. Compare calls by where they go, not by their bytes. Changed shaders contain the game's own code, so they are never shipped: write a recipe
(`scripts/tenx/recipes/`) that makes them from the user's own copy of the game, with only your own lines in it. `metro-exodus.c` and `metro_light.py` are the example.
No fixed addresses in it (shaders known by hash, pictures by format, the few places looked at byte by byte before they are used)? Then leave `build:` out and it needs no places file. Do the game's shaders lie readable in its files
(search them for `DXBC`)? Then the recipe can make all of them at once, for levels nobody has visited as well, and one round is enough: `alien-isolation.c` and `alien_shaders.py`.

## 4. Prove it is right, not just fast
- Run the original and your version side by side on the same input and compare the results. Then break your version on
  purpose and make sure the comparison notices.
- Play 20 minutes, save, load, change area, Alt+Tab, quit. Watch memory. Thread fixes fail rarely and late.
- Physics and scripts often depend on the frame rate. Check jumps, doors, timers and cutscenes at the new speed.

## 5. Measure and ship
Only what `fps lab prove` or `fps bench compare` calls **better** stays. Then a repo with source, build
steps, SHA-256 of the release, supported game versions, the ini keys, how to remove it. And a note in the knowledge base.

Do not publish game code, decompiled sources or game files. Do not remove copy protection. If it works, tell the game's
developers what you found.
