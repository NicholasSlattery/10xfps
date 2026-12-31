# Delusional goals

"Optimize this" gets you a list of settings. "Make this 10x faster, and do not come back with 8%" gets you a profiler.
`fps goal` writes the second kind. The method comes from Theo's *Your prompts should feel delusional* and
*/swarm is amazing (kinda)* (links in the README). These are one developer's experiences, not a controlled study. This
is what carries over to games.

## Seven moves

1. **Name an absurd number.** An agent stops when the result looks reasonable, so move "reasonable". His examples:
   80% less data on load (got 85%), half the tests deleted, 50% faster resume (two models gave up at 8% and 30%, a third
   reached over 80%).
2. **Give permission in words.** "Be bold", "boil the ocean is fine", "throw it away and start over if you do not like
   it". Without that, an agent assumes small and safe is wanted.
3. **Give it something to beat.** Agents work for hours against a benchmark and minutes against a feeling. The benchmark
   comes first, always.
4. **Measure the complaint, not its neighbour.** The model that gave up had measured cold launch. The user had complained
   about reopening the app. In games: the user says "it stutters in the city" and you benchmark average fps in a field.
5. **Assume the win is there.** "A friend found a 10x in here and I cannot find it" is a silly prompt that turned up real
   wins. You do not need the invented friend: work *as if* the win exists, and after each one, as if the big one is still
   missing. What was impossible for you may be done already, so check the notes and `radar`.
   **A limit is never the answer.** "GPU-bound" says which half of the machine to open, not that the work is over.
6. **Look for what is broken, not for what is expensive.** The next chapter.
7. **Shrink the proof.** The version that reached the number is often a mess: 36,000 lines in one case, cut to about 300
   that held most of the win. Showing it is possible is the hard part. Then rebuild it small.

## One broken thing beats twenty trimmed ones

| | |
|---|---|
| Metro: Last Light, 16 -> 245 fps (its developer's test, a PhysX-heavy scene) | one library did on one core what many could do. UnhobbleX replaced it |
| Total War: ATTILA, up to 6x (developer's number) | one lock in the memory manager, and every thread queued for it |
| A real session with this skill: +15 to 17% (3 runs a side, in the lab) | four trims: shadows in turns, less grass, light probes every second frame |

The first two were not found by making things cheaper. Somebody asked **why does it work like this at all?** and threw it out. The third session ran 94 tests in three hours, 3 of them replaced anything. It was fast, honest and timid.

So the books now ask for three things a careful mind skips:

- **`fps hunt`**: one thread at 100% while the others sleep, a library ten years older than the game, a lock everybody queues for, a device asked every frame that is not
  there. Each strong lead is tested, or dropped with a reason that goes into the report. Then bring leads of your own.
- **A replacement for each of the three dearest steps** (`--cure replace` or `parallel`). Not "fewer samples": another method, another library, all cores, your own version.
  It may fail. It must have been tried.
- **A gain is not a cure.** Taking 2% off a step that costs a quarter of the frame leaves the step open. `quit-check` compares what is left with what it cost.

**A "what if it were free" test can never end the search.** It answers one question: what is the most that doing *this part* cheaper can give? Leave out every shadow in
Metro: Last Light's PhysX scene and it would still crawl: the picture was never what held it up. A small ceiling on the graphics side means: look at the other side. `fps lab ceiling` says so itself.

When all else is quiet, ask the questions that sound stupid: Why does this run at all? Why on this thread? Who else solved it, and in what year? What if I delete
this DLL's job and do it myself in 200 lines? What would the game's own developers have thrown out with one more year?

**Sometimes the one broken thing is a habit.** In Alien: Isolation no single step gave more than about 2 ms, yet the sum took the game's own benchmark from 148.5 to 213.3 fps (3 runs a side; +10 to +29% in real play). The same careless
shadow filter sat in 80 shaders. So when one cure works, ask at once: where else does this game do that? `wasted-graphics-work.md` lists the usual habits.

## Shrink the machine

A goal that is reached before you start makes nobody inventive. Alien: Isolation ran at 148 fps at the highest settings, and the user wanted 120. So they made it hard from the other side: **120 fps, highest settings, with
the graphics card held at about 30 W.** That is as delusional as "10x", and better in one way: more hardware cannot answer it, only less work a frame can.

It went from 83 to 120 fps there (+45%; one start without the patch, two with it, so seen, not proven). The same patch at full power: +44% in that benchmark, 3 runs a side, at the same watts, and +10 to +29% in real play. What was won in the small machine counts in the big one,
as frames or as silence.

- **The user names the limit and sets it**, with the power mode of their laptop or its maker's tool: `fps goal "<game>" --fps 120 --limited-to "30 W"`. You offer it when `goal` or `quit-check` says the number was there already. You do not
  change it, and you never list it as "the problem".
- Other machines of this kind: on battery, the processor's power saver, a cap at half the refresh rate with "fewest watts" as the score, `--for steam-deck`.
- Same limit on both sides, always. At the end measure both: with it and without it.
- A cure can be worth more here than at full power, or less. Price the frame again under the limit.
- Watts need turns inside one start (`fps lab watts`). From one start to the next the same game drew 17 and 22 W.

## Who says it is over

Not you. In a real session with this skill, the agent settled for "the graphics card is the limit" after its first round, with
no list of what the graphics card was doing. The user pushed. The list, once made, showed one step at 3 of 11 ms, and the first idea on it looked
like 11%. (One comparison inside one run, not a 3-run result.) The number was there the whole time; the question had not been asked.

So the question is asked by a command. `fps quit-check` reads the books, not your opinion:

- Is there a price list for both sides, newer than the last win?
- Was each of the five most expensive steps cured (at least half of its cost gone), shown to be worth nothing even for free, or were two *different kinds* of cure measured
  on it? For the dearest three, was one of them a replacement?
- Was the one broken thing looked for, and every strong lead answered?
- Is there a wall that no graphics step gets the goal past, and did anybody attack it?
- Does an idea still wait in the queue?
- Was every lab win proven, or dropped? A proof of four changes at once belongs to the four together. Each step gets only what its own change gave alone.
- Is the winner installed, and did the game run with it once?
- Are the same-spot hitches gone? Was the built-in benchmark checked against a recording of real play (`fps session against`)?

A full screen (the refresh rate) is a milestone. Tell the user the moment you reach it, they may say that is enough. If they do not, the goal is still 10x: the worst places,
heat and noise all live from headroom. Both numbers are in every status, so that nobody quietly swaps the big one for the small one.

Until then, lower settings and generated frames stay locked, and there is no report. The user can end it at any time; their words go in the report.

Do not fill the books to get past it. A lazy "tried it, nothing" costs the user the win you were hired to find.

## Big first, and fast

- **The first three attempts each aim at 15% of the frame or more.** An attempt that fails at 15% teaches you where the time is not. Twenty that succeed at 0.5% are inside the noise.
- **Nothing under 3% gets a start of the game for itself.** It goes into the bundle, and the bundle is measured once.
- **All winners at once**, against nothing. Only a bundle that loses is split in halves.
- Delusion needs attempts. At three minutes an idea you defend the first one; at fifteen seconds you can afford the stupid ones, and one of those is usually it. So the game stays open and the code changes under it.
- **What the search can do, do not do by hand.** In Far Cry 6 a program tried hundreds of versions of each shader on saved frames, with the game closed, and found reads that nobody would have looked for.

What earlier sessions lost their hours on, and what does it now:

| Lost on | Now |
|---|---|
| 44 minutes of reading before the first idea ran | `fps next`, and a reminder when it is overdue |
| one thing recorded at a time, over dozens of starts | `fps session ready` and `record`: everything in ten minutes of play |
| single trims, each tested alone, each inside the noise | the walls first, then bundles |
| "out of reach", said before the engine's own code was opened | `quit-check` asks for an attack on the wall |
| 25 minutes behind a "safe mode?" question nobody saw | every command watches for questions |
| a crash: back to the menu, the save, the settings, the list | `fps act recover`, `fps lab run` goes on |
| the unchanged game suddenly at 38 fps instead of 101, and ideas judged on it | `NOT COMPARABLE`, before any verdict |
| "zero difference", because nothing was drawn there | controls first, and `NOTHING DRAWN` as an answer |
| "what are you waiting for?" | say it before you wait |

## The other half: do not fool yourself

A delusional goal with a soft scoreboard gives you delusional results. So:

- The target is allowed to be made up. **The result never is.**
- Missing the target is fine and gets reported: "asked for 10x, got 1.9x; these five steps are what is left, and this is what was tried on each".
- A win needs runs that do not overlap. A win in a different scene is no win.
- Ask of each win: would a sceptic with the same PC see it?

## If the user wants several attempts at once

Only one agent can drive the game: two running benchmarks on one PC ruin each other's numbers. Parallel work suits the
parts away from the game: reading separate sources, looking at disassembly, writing a replacement, reviewing a patch.

**Helpers bring ideas, the queue keeps them.** Give each one *one* question and the price list, and tell it to be bold: "replace this step altogether", "why is this on one thread",
"how do the three best engines do this". Each answer goes into the queue at once: `fps lab add "<game>" "<idea>" --step ... --cure ... --worth 12 --by "helper 2"`, with `--risky`
if it may crash. Ideas without code go in too, so that they are not forgotten. `fps lab run` tests the most promising first and the risky ones last.
**A new round after every proven win**, with the new price list.

**A helper can stop at any moment**, because its allowance is used up or it crashed. So each one gets a folder of its own and three rules: `first.md` within 10 minutes (what it looks at, what it
expects), code and findings to disk as they come, `result.md` at the end with the idea, the file and how to test it. Another helper goes on in the same folder, with the words "read what is there first".
You read `result.md`, not the whole conversation: your own memory has to last until the end. Several accounts or models? Spread the helpers over them from the start, not when the first one is empty.

For a risky patch, a
second model as **reviewer** is worth it. Ask it: is the win real, what breaks, is it worth its complexity?
