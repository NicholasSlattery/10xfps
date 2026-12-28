"""Turn "optimize my game" into a goal worth working on: an absurd target, an honest scoreboard."""
from __future__ import annotations

import re

from . import display

BRIEF = """\
# Goal: make {name} {times} faster

The target is deliberately absurd. Do not negotiate it down, and do not report that it is unrealistic before
the ladder below is used up. Work as if a {times} win is hidden in this game and nobody has told you where.
{proof}
{permission}
What is not fine: a number you did not measure, a change you cannot undo, or anything that touches anti-cheat.
(`fps` below is `{fps}`.)

## The complaint
{complaint}
Build the benchmark for exactly this. A great number in a different scene is a failure: the best-known version of
this mistake is an agent that optimized cold launch when the user had complained about resume.

## What is known
- {facts}
- Machine: {machine}
- Limit: {limit}
- Benchmark: {benchmark}
- Frame cap: {cap}
- Target: {target}

## Scoreboard
1. `fps bench run {arg} --label baseline --runs 3 --scene "<the exact spot>"` after one throwaway warm-up lap.
2. One change at a time, then the same command with a new label, then `fps bench compare {arg} baseline <label>`.
3. It only counts when compare says **better**. "Feels smoother" does not count, and neither do generated frames
   or a lower resolution the user did not agree to.

## The ladder. Climb when a rung stops paying.
1. **Machine.** {machine_rung}
2. **Known fixes and mods.** {fix_rung}
   Then `fps mods {arg}`: what others built for this very game. Read what each one changes, check version and store, measure it.
{upper_rungs}
**Trades, last and apart.** Settings that lower the picture are not a win, they are an offer. At most 6 launches of testing;
confirm the best; ask before applying. Report free wins and trades in two tables.
**Generated frames, a third table.** Real fps too far below the target after all this, but steady at 50 or more? Offer frame generation
(note `frame-generation`). It smooths motion, adds delay, and never counts as the game running faster.

Tapped out? Before stopping: re-read the limit (it moves after every win), record one lap with a different
view of the problem (hitches instead of average, loading instead of combat), and try the next rung twice.

## Then shrink it
The pile of changes that reached the best number is a proof, not a result. Remove them one at a time, measuring,
and keep the smallest set that holds almost all of the win.

## Done means
- The compare table: baseline against final, three runs or more each, same scene.
- The short list of what is installed, and `fps undo <id>` for each.
- What was tried and did nothing.
- A note written with `fps kb new {arg}`, so nobody has to find this again.
- If {times} was not reached, say so plainly, with the real number and what the limit is now.
"""

BOLD = """\
You have permission to be bold: wrap or replace the graphics API, swap libraries, profile the engine, write a
native patch, or move the game to a rebuilt engine. Boiling the ocean is fine."""
UPPER = """\
3. **Fix the code.** This is the job. Hitches that return at the same moment are bugs with an address. `fps profile` names the
   function, also without symbols; `fps patch new` gives the DLL to cure it in (references/write-your-own-fix.md).
   Agents have shipped this: Oblivion Remastered, Total War: ATTILA, legacy PhysX.
4. **Swap the layer.** Graphics API translation, newer upscaler libraries, a replaced physics or audio library.
5. **Leave the engine.** Source port, reimplementation, 64-bit rebuild (note `source-ports`)."""
CAREFUL = """\
This game has anti-cheat ({ac}), so be bold everywhere except inside the game: the PC, the driver, Windows,
every setting, every launch option its developer documents. No DLLs, wrappers, hooks or replaced files, ever."""
UPPER_CAREFUL = """\
3. **Around the game.** Driver version, per-game driver settings, the driver's own upscaler override, which GPU and
   which display output it uses, background load, memory speed, temperatures and power limits.
4. **There is no rung 4.** Patching this game risks the account. Report what is left to its developer instead."""


def brief(scan: dict, hw: dict, found: dict, complaint: str | None, times: str, limit: str | None, fps: str,
          wiki: dict | None = None) -> str:
    arg = '"' + (scan["path"] if scan["store"] == "folder" else re.sub("[™®©]", "", scan["name"])) + '"'
    ac = ", ".join(scan["anticheat"])
    facts = [f"{scan['name']}: {scan['engine'] or 'unknown engine'} {scan['engine_detail']}".strip(),
             f"{scan['bits']}-bit" if scan["bits"] else "", "/".join(scan["apis"] or scan["apis_possible"]),
             "anti-cheat: " + (", ".join(scan["anticheat"]) or "none found (ask whether it is played online)")]
    top = found["fixes"][:5]
    fixes = "; ".join(f"`{n['id']}` ({n['win']} win, {n['evidence']})" for n in top) or "none match yet; run radar --discover"
    if found["games"]:
        fixes = "Read the note `" + found["games"][0]["id"] + "` first. " + fixes
    if found["blocked"]:
        fixes += f". {len(found['blocked'])} more are blocked by anti-cheat; leave them alone"
    problems = [f["what"].split(":")[0].rstrip(".") for f in hw["findings"] if f["level"] == "fix"]
    proof = next((f"It has been done here before: {n['proof']}" for n in found["games"] + top if n.get("proof")), "")
    w = wiki or {}
    built_in, files = w.get("benchmark"), scan.get("benchmark_files")
    benchmark = (f"the game has one. {built_in['how'] or 'Where: look in its graphics menu.'} {built_in['notes']}".strip()
                 if built_in else f"there is one in its folder: {', '.join(files)}" if files else
                 "none known. Use a fixed save and a fixed path.")
    if built_in or files:
        benchmark += " Use it for the numbers, and check the user's own bad spot as well: benchmarks are often lighter."
    c = w.get("cap")
    found_keys = "; ".join(dict.fromkeys(f"{x['key']}={x['value']}" for x in scan.get("cap_settings", [])[:6]))
    cap = "not known. If the frame rate sits on one number, ask the user about it."
    if c and c["capped"]:
        notes = " ".join(filter(None, (c[k]["notes"] for k in ("60 fps", "120 fps"))))
        cap = f"yes, or trouble above 60. {notes[:400]} **Ask the user** whether to lift it, and tell them this (note `beat-the-cap`)."
    elif c:
        cap = "the game itself has none known. V-Sync, the driver or the monitor can still cap it."
    if found_keys:
        cap += f" In its config files: {found_keys}."
    return BRIEF.format(benchmark=benchmark, cap=cap, target=display.target(hw.get("displays") or [], scan.get("resolution") or []),
        name=scan["name"], times=times, permission=CAREFUL.format(ac=ac) if ac else BOLD,
        upper_rungs=UPPER_CAREFUL if ac else UPPER, proof=proof + "\n" if proof else "", arg=arg, fps=fps,
        complaint=complaint or "Not given. Ask one question: where does it feel worst (place, moment, or first minutes)?",
        facts=", ".join(filter(None, facts)),
        machine=f"{hw.get('cpu')}, {' + '.join(g['name'] for g in hw['gpus'])}",
        limit=limit or "not measured yet. This decides everything below, so measure first.",
        machine_rung="Fix first: " + "; ".join(problems) + "." if problems else "Nothing obviously wrong. Move on.",
        fix_rung=fixes + ".")
