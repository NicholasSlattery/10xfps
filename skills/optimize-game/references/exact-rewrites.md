# Capture a function, compare replacements and measure the game

A compute shader of a 64-bit Direct3D 12 game needs none of this: `fps search` captures, replays and compares by itself ([the door](direct3d12-door.md)). This page is for the engine's own functions, and for shaders elsewhere.

Use this for eligible offline Windows games without anti-cheat. Follow the skill's vetting, backup, lab self-test and undo rules. The CLI never discovers a function signature or serializes arbitrary process memory for you. Write a small, reviewed adapter for the specific call. If you cannot bound its inputs and effects, leave it unverified. Never install a visual approximation for an exact-only user.

## Pick the problem

Start with `fps profile`, `fps hunt` and `fps price`. Rank by milliseconds actually delaying a frame. CPU time summed across workers can exceed wall time. On a GPU bottleneck, reducing work in an overlapping CPU task can give zero FPS. Use a temporary free test where safe. Recheck the critical path after every win.

| What delays a frame | First two candidates |
|---|---|
| Repeated sorting or geometry work | Precompute keys once preserving ties, then batch contiguous records and try SIMD |
| Serial physics or animation | Split independent chunks, then merge in a fixed order preserving the original floating-point reductions |
| Shared counters or locks | Accumulate privately and merge in order, or move preparation outside the lock |
| Scripting or decompression | Batch across the language boundary, then compare a native kernel in C, C++ or Rust |
| GPU pass | Reduce dependent reads or barriers in HLSL, then try an equivalent pass fusion. Capture textures, constants, history and all written resources. Synchronize readback before comparing |
| First encounter hitch | Prebuild the same asset or pipeline during loading, or cache it by all inputs and invalidate on changes |

For stutter, find the producer behind a wait. Reproduce a first encounter after equivalent fresh starts on each side. Keep cold results separate from warmed runs. Measure the spike at the trigger, hitches/min, 1% lows, loading time and peak memory. If the trigger happens once per launch, use separate launches for proof. Never credit an already warmed cache. For recurring spikes outside the game, check `fps watch --stops` first.

## Build a private project

```
fps rewrite new "Game" sort --step "grass sort" --target sort=1 --contract "N and records with initial order, return count, sorted records, ordered notifications"
```

Use a unique price-list substring, `hunt: ...` or `hitch at 12 s`. The target must be the exact enabled lab key and value, or `shader:0123456789abcdef`. Use one project per target. The command fingerprints the executable and creates a directory under `~/.10xfps/lab/<game>/rewrites/`. Keep all local adapters, libraries, included code and build settings there. Treat captures as private game data. Never upload them or put them in a note. Normal cleanup retains this work with the lab. Remove the project when the user requests deletion.

1. Define a byte layout for the input plus initial state, return value, modified buffers and ordered effects. Include indirect writes, relevant flags, errors, RNG and history. Encode aliasing, use deterministic handle IDs, exclude padding and process addresses. Preserve floating-point bits, signed zero, NaNs, ordering and rounding. For a cache, test misses, hits, invalidation and eviction as a sequence inside a single case.
2. Test new C code on a small standalone program first. In a temporary lab adapter include the generated `capture.h`. Copy inputs **before** calling the original, copy results after, then drain a bounded queue from one writer. Open `_wfopen(TENX_CAPTURE, L"ab")` once. Call `tenx_capture(file, input, n, result, r, writes, w, effects, e)` with byte lengths. Check for failure, flush and close. Disable capture and remove the instrumentation before timing. Keep ordinary, busy and pathological calls, at most 10,000. Each file is limited to 64 MiB including headers. Leave room for generated cases.
3. The binary format is four little-endian uint32 lengths followed by the four byte arrays in that order. For a Python recorder use `tenx.replay.record(binary_stream, data, result, writes, effects)`. Empty fields use `b""`. At least one output byte is required. Never record unrelated memory or credentials.
4. Fill in `original.py` with an offline original or faithful reference. It must reproduce every recorded call. Write valid `edges()` and `random_case(rng)` inputs for that contract. Generated expectations come from this reference. A reconstruction has weaker evidence beyond recorded inputs. State that explicitly. Test min/max lengths, ties, overflow boundaries, empty and dense batches, unexpected alignment, visibility changes and legitimate exceptional values.
5. Write at least two competing implementations where feasible. Use the same code, compiler flags and data layout in the lab as in replay. Check the mapping yourself. Hashes detect changes to local files, but cannot establish that an adapter invokes the right function, covers every effect or uses the same external dependencies. Recreate the project when the game, driver or external dependencies change.

## Worked adapter for a toy byte sort

For this example the return is a little-endian count, the only write is the sorted bytes and there are no other effects. A toy call with input `b"cab"` records `(b"cab", b"\x03\x00\x00\x00", b"abc", b"")`. Use actual captured calls for any game claim.

```python
# original.py
def run(data):
    return len(data).to_bytes(4, "little"), bytes(sorted(data)), b""

def edges():
    return [b"", b"\0", b"\xff" * 512, bytes(range(256)), b"cabca"]

def random_case(rng):
    return rng.randbytes(rng.randrange(4097))
```

```python
# fast.py
def run(data):
    counts = [0] * 256
    for x in data:
        counts[x] += 1
    out = b"".join(bytes([x]) * n for x, n in enumerate(counts))
    return len(data).to_bytes(4, "little"), out, b""
```

For a local native candidate, export a C ABI function `int replay(const unsigned char *input, size_t n, unsigned char *out, size_t capacity)`. Return zero on success and fill exactly the concatenated return, writes and effects. C++ uses `extern "C"`. Rust can export the same ABI from a cdylib. Use a library matching the worker Python's architecture. Build with optimizations and matching floating-point semantics. Keep the build local. The wrapper for that toy contract is:

```python
# simd.py
from replay import native
run = native("simd.dll", lambda data: (4, len(data), 0))
```

For the Windows lab, keep the hot function in a local static library with a C interface. C++ can build it with MSVC and Rust with `--crate-type staticlib` for the matching MSVC target. Use compatible architecture, runtime and compiler options. Keep exceptions, panics and allocator ownership on their original side. Put the reviewed library in the lab's `parts` directory. Reference it explicitly from the C wrapper with `#pragma comment(lib, "parts/kernel.lib")` and declare its C signature. Link the same library into the offline adapter. The lab includes these files in its build ID and copies them to the kept patch. No library is linked automatically. Never put unvetted code here.

Use an ordinary Python adapter for variable layouts or a GPU runner. Reset all state on every call. Optionally implement `traffic(data)` returning instrumented bytes read and written per call. JSON reports their means separately from timing. Leave unknown values absent. These are adapter counts, not hardware bandwidth. For scaling use separate one-, two- and four-worker adapters over the same data, then compare small and large workloads separately.

## A shader inside the running game (Direct3D 11)

`fps lab same "<game>" --shader <hash>` takes real draws of the running game, draws each one with the game's shader and with yours into copies of the same targets, and compares every byte of colour, depth and buffers. It answers in seconds and needs no adapter, so do it before `lab try`. Two controls run by themselves, and both must pass before the word IDENTICAL appears:

1. **Does the draw change anything here?** A step that is not visible lets any two shaders pass. The answer is then `NOTHING DRAWN`: go where it shows.
2. **Does the game's shader give the same output twice?** If not (`NOT REPEATABLE`), a difference means nothing. Capture the inputs and replay them instead.

The third control is yours: **spoil your version on purpose once** (add 0.01 to its result) and see it fail. A check that never failed has not been checked.

`IDENTICAL` covers the draws it saw. Repeat it with other lights, materials and settings, and each time you edit the shader. It is the evidence for choosing a candidate, not a replacement for `--exact`, which still asks for a matched rewrite project. `DIFFERENT` by at most 1/255 is rounding: visually equivalent, not exact.

## Reject mismatches before measuring the game

```
fps rewrite run "Game" sort --candidate fast --candidate simd --seed 42 --count 256 --rounds 7
fps rewrite show "Game" sort --json
```

Only name trusted code you wrote or vetted. Workers are ordinary local processes with your permissions. Process separation limits crashes and timeouts, not malicious actions. Use stderr for diagnostics. The reference first checks recorded cases and generates the remaining expectations. Candidates run in fresh workers against that same corpus in both orders, during timing and afterward. A failure gives the zero-based case, field and first differing byte where possible. Recreate it with the same seed, capture and generators. A failed reference invalidates the run. A failed candidate is excluded. The command exits nonzero if none matched.

Timing alternates order, uses the captured workload only, includes adapter costs and excludes comparisons. JSON includes all samples. A clear offline win requires every candidate round to beat every reference round by over 3%. Batch very small functions and use comparable wrappers. Never infer native speed from an interpreted reference. Measure actual memory pressure and GPU time in the lab. Select the strongest matching implementation for the player's workload. If nothing helps, record the failure and change the approach.

## Tie evidence to the installed change

After editing lab sources or shader replacements, rerun every affected project with capture off. Compare screenshots and motion as a separate integration check. With `fast` as the chosen candidate:

```
fps lab try "Game" "precomputed keys" --step "grass sort" --cure rewrite --flip sort
fps lab prove "Game" --name sort1 --flip sort --exact sort/fast
fps tried "Game" --step "grass sort" --cure rewrite --proof bench:sort1-off:sort1-on
fps lab set "Game" sort=1
fps lab prove "Game" --everything --name final1 --exact sort/fast
fps lab keep "Game" --name sort-fix --verified-by final1
fps lab off "Game"
```

Use `--shader HASH` instead of a flip for shaders, including on the whole proof and keep. Repeat `--exact` for each target. For an isolated first-use hitch also compare matching cold starts with `bench compare`. A warm win cannot prove a cold hitch fix. Check that the intended metric improves without material regressions. Never count offline timing, a different scene or a bundle as the isolated result. Exact installation requires a winning whole lab proof and the unchanged pair of files printed by `lab keep`. Follow the printed `fps apply` command, check actual usage in the log, keep undo available and reprofile.

Report the contract, number of recorded, boundary and generated cases, limitations, and measured game result separately. An exact replay covers tested outputs only. It does not prove universal equivalence, concurrency safety, absence of undefined behavior or identical whole frames.
