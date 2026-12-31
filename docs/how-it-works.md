# How it works

[Back to the README](../README.md)

## What happens when you say "optimize"

1. **Scan.** Engine, graphics API, 32 or 64 bit, upscaler and PhysX versions, anti-cheat, leftover mods. Without starting the game.
2. **Recall.** Everything known about this game, this engine and these DLLs, best first. If somebody already wrote and measured a patch, `fps install` looks up its places in your version of the game and builds it on your PC
   and puts it in, and that can be the end of it.
3. **Ask you, once.** What is there gave +23% on an RTX 4060 laptop, but you have another card and a smaller screen. Use it as it is, tune it for your PC, or look for something new? At which picture
   quality do you want to play? Is it for this PC or for a Steam Deck?
4. **Aim absurdly high.** "Optimize my game" becomes a brief like this one:
   > *Make it 10x faster. The target is deliberately absurd. Do not negotiate it down. Work as if a 10x win is hidden in
   > this game and nobody has told you where.*
5. **Measure.** With the game's own benchmark if it has one (Tomb Raider, Metro, Borderlands and many more), and in the scene you
   complained about. Is it the CPU, the GPU, or a cap?
   **A benchmark can lie:** the one in Alien: Isolation runs effects that its own menu does not offer, so a patch gave +44% there and +10 to +29% in play. So it records you playing for ten minutes, and compares what the graphics card really draws.
   If the benchmark shows something else, or there is none, it makes its own: you play a short way once, and from then on it plays itself, checks by pictures that it went the same way, and throws away every run that did not.
   Fast enough already? Then you can make it hard from the other side: the same frame rate on 30 watts.
   Stuck at 60? It tells you how much room is above it and what is known to break, and asks if you want it lifted.
6. **Record everything once.** You play for ten minutes. For a 64-bit Direct3D 12 game a door stands between the game and Windows meanwhile: it notes every frame's length and what each graphics step costs, looks at the processor now and then, and saves whole steps
   with everything they read and write. Then it leaves out every step in turns, and all of them at once, to see what really holds the game up: single steps, or the engine's own code.
7. **Go into the code, big steps first.** Known fixes first. Then it hunts for the one broken thing: UnhobbleX did not make PhysX 5% cheaper, it asked why it runs on one core.
   With the game closed, a search tries hundreds of versions of each saved shader on your real frames: work whose result is multiplied by zero goes behind a question, and only versions that draw the same are kept. All winners go in together.
   For everything else it prices every step of a frame, names the
   function behind each stutter that comes back at the same moment, and writes patches for them. **The game stays open while it does that**:
   it changes the code inside the running game, flips it on and off, and knows in 5 to 20 seconds if an idea is worth anything. If the unchanged game suddenly runs at another speed than before, it
   gives no verdict at all.
   Lower settings are offered last, and never counted as the win.
8. **Not stop at "good enough".** The agent does not decide when it is done. `fps quit-check` does: it stays closed until the goal is reached, or
   the five most expensive steps were each cured or measurably cannot be, or you say stop. A wall that nobody attacked keeps it closed as well. Trims are not enough: the three dearest steps each need an attempt to replace them
   whole. Filling your screen's refresh rate is a milestone that it tells you about, not the finish line.
9. **Shrink and install.** Keep the smallest set of changes that holds the win, put it into your game, and start it once. A patch that never ran is not a result.
10. **Shrink the game too.** If its files compress well, it saves disk space with [the method CompactGUI uses](https://github.com/IridiumIO/CompactGUI),
   and checks that nothing got slower.
11. **Remember.** It writes down what worked and what did nothing. The next scan finds it.

## Why the delusional part
Ask an agent to "improve performance" and it stops at the first plausible improvement. Give it a ridiculous number and a
benchmark, and it keeps going. (And a command that says "not yet" when it wants to stop.) The method comes from Theo's videos
[Your prompts should feel delusional](https://youtu.be/DkNUoPbqdQ4) and [/swarm is amazing (kinda)](https://youtu.be/XR8DKGE-fMM):
two models gave up at 8% and 30% faster, and a third, told to start over if it wanted, got past 80%.

## Why the honest part
Because FPS advice is full of placebo. Popular Unreal "stutter fix" files reportedly
[did nothing when Digital Foundry tested them](https://en.gamegpu.com/news/igry/mod-dlya-uskoreniya-igr-na-ue5-okazalsya-bespoleznym-digital-foundry-razoblachila-ini-nastrojki-p40l0x):
the second run was smoother because the shaders were already compiled. So here a win needs a warm-up lap, three runs on each side, and
**every** run after the change beating **every** run before it. Generated frames do not count.

"Looks the same" gets the same treatment. `fps look` compares screenshots with [Butteraugli](https://github.com/libjxl/libjxl),
which scores what a person can see. Moving the camera by one pixel scores worse than rendering at half resolution, so it first
measures how much two *unchanged* screenshots differ, and says "cannot tell" when that drowns the answer.

## A real scan

```
$ fps scan "lego batman"
LEGO® Batman™: The Videogame  (4.5 GB, steam 21000)
  engine      tt-games
  bits        32
  graphics    d3d9
  anti-cheat  none found in the files (ask if it is played online)
  ! 32-bit and not large-address-aware: limited to 2 GB of memory, a classic cause of
    stutter and crashes with mods or high-resolution textures.

Known fixes that match
  dxvk: DXVK: run Direct3D 8-11 games on Vulkan
      win varies on cpu/stutter | risk medium | contested | picture same | matched api:d3d9
  right-gpu: Make the game use the fast GPU
      win varies on gpu | risk low | untested | picture same | matched gpu:nvidia+gpu:intel
  ...
```
