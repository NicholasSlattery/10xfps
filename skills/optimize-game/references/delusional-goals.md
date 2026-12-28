# Delusional goals

"Optimize this" gets you a list of settings. "Make this 10x faster, and do not come back with 8%" gets you a profiler.
`fps goal` writes the second kind. The method comes from Theo's *Your prompts should feel delusional* and
*/swarm is amazing (kinda)* (links in the README). These are one developer's experiences, not a controlled study. This
is what carries over to games.

## Six moves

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
6. **Shrink the proof.** The version that reached the number is often a mess: 36,000 lines in one case, cut to about 300
   that held most of the win. Showing it is possible is the hard part. Then rebuild it small.

## Who says it is over

Not you. In a real session with this skill, the agent settled for "the graphics card is the limit" after its first round, with
no list of what the graphics card was doing. The user pushed. The list, once made, showed one step at 3 of 11 ms, and the first idea on it looked
like 11%. (One comparison inside one run, not a 3-run result.) The number was there the whole time; the question had not been asked.

So the question is asked by a command. `fps quit-check` reads the books, not your opinion:

- Is there a price list for both sides, newer than the last win?
- Was each of the five most expensive steps cured, shown to be worth nothing even for free, or did two *different kinds* of cure fail on it?
- Was every lab win proven, or dropped?
- Are the same-spot hitches gone? Was the built-in benchmark checked against the real game?

Until then, lower settings and generated frames stay locked, and there is no report. The user can end it at any time; their words go in the report.

Do not fill the books to get past it. A lazy "tried it, nothing" costs the user the win you were hired to find.

## Fast is part of ambitious

Delusion needs attempts. At three minutes per idea you get twenty an hour at best, and you start to defend the first one.
At fifteen seconds you can afford the stupid ones, and one of those is usually it. So before the third idea, make the loop fast
(`fps lab new`): the game stays open, the code changes under it.

The same session, in numbers: about 2.7 minutes per start of the game; 42 of 97 minutes in one stretch and 44 of 81 in another spent waiting; 25
minutes lost to a "start in safe mode?" question nobody saw; 67 throwaway scripts. While five variants flipped inside one run gave the right order
in all 18 windows of 5 seconds. That is why the lab, the watchdog and the commands exist.

## The other half: do not fool yourself

A delusional goal with a soft scoreboard gives you delusional results. So:

- The target is allowed to be made up. **The result never is.**
- Missing the target is fine and gets reported: "asked for 10x, got 1.9x; these five steps are what is left, and this is what was tried on each".
- A win needs runs that do not overlap. A win in a different scene is no win.
- Ask of each win: would a sceptic with the same PC see it?

## If the user wants several attempts at once

Only one agent can drive the game: two running benchmarks on one PC ruin each other's numbers. Parallel work suits the
parts away from the game: reading separate sources, looking at disassembly, reviewing a patch. For a risky patch, a
second model as **reviewer** is worth it. Ask it: is the win real, what breaks, is it worth its complexity?
