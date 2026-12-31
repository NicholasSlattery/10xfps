"""Turn "optimize my game" into a goal worth working on: an absurd target, an honest scoreboard."""
from __future__ import annotations

import re

from . import display

BRIEF = """\
# Goal: make {name} {times} faster

The target is deliberately absurd. Do not negotiate it down, and do not report that it is unrealistic before
`fps quit-check {arg}` passes. Work as if a {times} win is hidden in this game and nobody has told you where.
Say {times} in every status. The screen's refresh rate is a milestone on the way there, not a smaller goal to settle for.
"GPU-bound", "CPU-bound", "out of reach" and "already well optimized" are not answers: name the step, its milliseconds, and what you tried on it. A wall is a place to work at.
**The one next step, always: `fps next {arg}`.**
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
- Picture quality: {quality}
- Limit: {limit}
- Benchmark: {benchmark}
- Frame cap: {cap}
- Target: {target}

{limited}{start}## Scoreboard
1. `fps bench run {arg} --label baseline --scene "<the exact spot>"` after one throwaway warm-up lap. 3 runs.
2. **Big first.** The first three attempts each aim at 15% of the frame or more. It fails? Then half of it. Nothing under 3% gets a start of the game for itself.
   All winners go in together, then `{prove}`. Only a bundle that loses is taken apart.
3. It only counts when that says **better**. "Feels smoother" does not count, and neither do generated frames
   or a lower resolution the user did not agree to.
4. The first idea is tested inside the running game within 15 minutes. Reading more is not a reason to wait.
5. `fps status {arg}` to the user at least every 10 minutes. Their messages are answered before the next start of the game.

## The ladder. Climb when a rung stops paying.
1. **Machine.** {machine_rung}
2. **Known fixes and mods.** {fix_rung}
   Then `fps mods {arg}`: what others built for this very game. Read what each one changes, check version and store, measure it.
{upper_rungs}
**Trades, last and apart.** Settings that lower the picture are not a win, they are an offer, and `fps apply` keeps them locked until
quit-check passes or the user asks for exactly that. Confirm the best; ask before applying. Report free wins and trades in two tables.
**Generated frames, a third table.** Real fps too far below the target after all this, but steady at 50 or more? Offer frame generation
(note `frame-generation`). It smooths motion, adds delay, and never counts as the game running faster.

Tapped out? You are not the judge of that: `fps quit-check {arg}` is. It lists what is still open. After every win make the price list again,
because the order changes. Then look at the problem from another side (hitches instead of average, the picture instead of the profile), and
try the kind of cure you believe in least.

## Then shrink it
The pile of changes that reached the best number is a proof, not a result. Remove them one at a time, measuring,
and keep the smallest set that holds almost all of the win.

## Done means
- `fps quit-check {arg}` passes, and `fps report {arg}` writes the report from the books.
- The compare table: baseline against final, three runs or more each, same scene.
- The short list of what is installed, and `fps undo <id>` for each.
- What was tried and did nothing.
- A note written with `fps kb new {arg}`, so nobody has to find this again.
- If {times} was not reached, say so plainly, with the real number and what the limit is now.
"""

BOLD = """\
You have permission to be bold: wrap or replace the graphics API, swap libraries, profile the engine, write a
native patch, throw out a whole pass or system and write your own, or move the game to a rebuilt engine. Boiling the ocean is fine. A big change that is
measured is better than a small one that is safe.
**Look for the one broken thing before you trim twenty healthy ones.** UnhobbleX took Metro: Last Light from 16 to 245 fps in a PhysX scene (its developer's
test). Nobody got there by making effects 5% cheaper: somebody asked why a physics library runs on ONE core, and replaced it. No price list shows that, and no
"what if it were free" does. Ask it of every library, thread, lock and wait in this game."""
UPPER = """\
3. **Fix the code.** This is the job. All hooks go in at once (`fps session ready {arg}`), the user plays ten minutes, and the recording says where the time goes. Then the walls, then the search with the game closed
   (64-bit Direct3D 12: references/direct3d12-door.md), or `fps lab new {arg}` and `fps lab try` from the top of the price list: first "what if it were free?", then a cure, 5 to 20 seconds each
   (references/write-your-own-fix.md). After every win: `fps hunt {arg}`, for the one thing that is broken rather than expensive.
   Each of the three dearest steps gets a replacement, parallel implementation or replay-verified rewrite. For recurring hitches profile the producer of the wait. Try preloading identical assets and cached pipelines.
   Start with `fps rewrite new {arg}` and references/exact-rewrites.md. Capture real calls and effects, try competing implementations, reject mismatches, then prove the winner in the game. Reprice after each win.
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


FINISHED = """\
# {name}: take over what is there

The user chose this: "{chose}". So no hunt and no lab. Minutes, not hours.

1. Picture quality: {quality}
2. Offer to measure what it gives on this machine. Yes? Then 3 runs now, before anything goes in: `fps bench run {arg} --label before --scene "<the spot>"`, and 3 after step 4 with `--label after`.
   No? Then the number from the other machine is told as what it is: from another machine.
3. {what}
4. Start the game once, load a level, read the log. Two rounds needed? `fps install {arg}` says so.
5. `fps quit-check {arg}`, `fps report {arg}`. Measured? `fps kb result {arg} --compare before after --what <patch> --settings "<quality, upscaler>"`, and offer to share it: the next one with such a machine
   sees it.
6. Say in one sentence that it can be tuned for this very machine, if they ever want more.
{target}"""
TUNED = """\
## The start: what others made
The user wants the known result tuned for this machine. First put in what is there (`fps install {arg}`, or `fps lab new {arg} --ready <patch>` to go on working on it) and measure it here: that is
the first win, and the new baseline. Then price the frame ON THIS MACHINE, because the order is another one:
{different}
"""
OWN = """\
## The start: something new
The user wants a new result, not the known one. Read the note all the same: what failed there needs a new reason before it is tried again.

"""
LIMITED = """\
## The machine is held at {limited}, on purpose
The user wants it that way: it makes the target hard, and what is won there is won as quiet, cool and long on battery everywhere else. So:
- Never ask to lift it, and never report it as the problem. Work saved per frame is the only way through.
- The same limit on both sides of every comparison. `fps bench compare` says so when the card was allowed other watts.
- The limit is the user's to set and to take away. You change no power plan, no fan mode and no driver setting.
- Watts vary from one start of a game to the next: compare them in turns, `fps lab watts`. Tell what a frame costs in millijoules.
- At the end, 3 runs a side with the limit and 3 without: at full power the same patch gives another number, and the user wants to know both.

"""
TARGET = """\
## It is for another machine: {name}
{what}
- What you measure on this PC is a guide, never the result. Say so with every number. The result comes from there: `fps pack {arg}`, the user copies it over, then `fps bench import {arg} ... --on {id}`.
- Set the game here to what will be played there: {screen}, the same quality. Look at both sides, processor and graphics: the balance there is not the balance here.
- Prefer cures that save work on both sides, or that do not depend on the maker of the graphics card. Nothing that needs hardware the other machine lacks.

"""


def for_machine(m: dict | None, arg: str) -> str:
    from . import choose
    return TARGET.format(name=m["name"], what=choose.describe(m), id=m["id"], screen=m.get("screen", "its resolution (ask)"), arg=arg) if m else ""


def _quality(q: str | None) -> str:
    if not q:
        return "NOT ASKED YET. Ask: low, medium, high, ultra, or as it is now? Then run this command again with --quality."
    if q == "as it is":
        return "as the user has it now. Write the settings down before the first run."
    return f"**{q}**, the user's choice. Set the game to it before the baseline (`fps apply --ini ... --as-chosen`, or in its menu and then `fps manual ... --as-chosen`), and keep it there on both sides. What this step alone gives is never a win of yours."


def argument(scan: dict) -> str:
    return '"' + (scan["path"] if scan["store"] == "folder" else re.sub("[™®©]", "", scan["name"])) + '"'


def finished(scan: dict, chose: str, quality: str | None, patches: list[dict], fixes: list[str], target: dict | None) -> str:
    arg = argument(scan)
    what = (f"`fps pack {arg}`: the finished patch as a zip for that machine, with the steps in it." if target else f"`fps install {arg}`: the finished patch.") if patches else (
        f"The known fixes, one at a time, each with `fps apply`: {', '.join(fixes) or 'see `fps scan`'}. Read each note first (`fps kb show <id>`).")
    return FINISHED.format(name=scan["name"], chose=chose, quality=_quality(quality), what=what, arg=arg, target=for_machine(target, arg))


def brief(scan: dict, hw: dict, found: dict, complaint: str | None, times: str, limit: str | None, fps: str,
          wiki: dict | None = None, wanted: float | None = None, quality: str | None = None, start: str = "", different: list[str] | None = None, target: dict | None = None, limited: str = "") -> str:
    """`hw`: the machine it is for. `different`: how that one differs from the machine the known result comes from, and the ideas for it."""
    arg = argument(scan)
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
        benchmark += " Before tuning for it: record it (`--benchmark`) and the user's own bad spot, then `fps bench same`. Some draw far more or less than the real game."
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
    begin = {"tuned": TUNED.format(arg=arg, different="\n".join(f"- {x}" for x in different or ["nothing special is known about it"])), "own": OWN}.get(start, "") + for_machine(target, arg)
    return BRIEF.format(limited=LIMITED.format(limited=limited) if limited else "", quality=_quality(quality), start=begin, benchmark=benchmark, cap=cap, target=(f"**{wanted:g} real fps**, the user's own number. " if wanted else "") + display.target(hw.get("displays") or [], scan.get("resolution") or []),
        name=scan["name"], times=times, permission=CAREFUL.format(ac=ac) if ac else BOLD,
        upper_rungs=UPPER_CAREFUL if ac else UPPER.format(arg=arg),
        prove=f"fps bench run {arg} --label <new>` and `fps bench compare {arg} baseline <new>" if ac else f"fps lab prove {arg} --name <idea> --flip <key> --scene \"<the spot>\" --same-picture", proof=proof + "\n" if proof else "", arg=arg, fps=fps,
        complaint=complaint or "Not given. Ask one question: where does it feel worst (place, moment, or first minutes)?",
        facts=", ".join(filter(None, facts)),
        machine=f"{hw.get('cpu')}, {' + '.join(g['name'] for g in hw['gpus'])}",
        limit=limit or "not measured yet. This decides everything below, so measure first.",
        machine_rung="Fix first: " + "; ".join(problems) + "." if problems else "Nothing obviously wrong. Move on.",
        fix_rung=fixes + ".")
