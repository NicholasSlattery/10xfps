# A benchmark of your own

For a game that has no benchmark, or one that does not draw what the user plays.

**Why:** Alien: Isolation's benchmark runs effects that its own menu does not offer. A patch gave +44% there, 3 runs a side. In real play it was +10 to +29%, depending on the view, and +14% on a walk. The frame rate of the
benchmark looked plausible all the time. Tuned for it, you optimize a film nobody plays.

## 1. Let the user play first

```
fps session ready "<game>"      # game closed. The recorder goes in: it counts frames and reads the graphics card's clock, it changes no picture. Undo: fps lab off, or fps door out for a Direct3D 12 game
fps session record "<game>"     # game starts, the user plays as always, 10 minutes and some places that feel slow. Ends when the game closes
fps session show "<game>"       # the slowest places with pictures, what was dear there, and which moments a benchmark should contain
fps price "<game>" --session    # the price list of real play alone, menus and loading left out
```

The recording holds frame times, the card's steps, load, heat and one small picture every 20 seconds. No keys. It stays on the PC.
A finished patch is in the game already? Then the graphics timer stays out, and the recording has frame times and pictures only.

For an already running game, `fps session record "<game>" --presentmon --minutes 10` uses the external frame counter.
Bring the game to the front first. This needs the Windows permission described by `fps bench setup`. It can check
frame rate while the player keeps playing. Graphics step overlap stays unknown. Record with the graphics timer on
both sides before using a built-in benchmark to prove anything.

## 2. Is the built-in benchmark good enough?

Run it with the lab in the game and the settings the user plays with, then `fps session against "<game>" <label>`. It compares **what the card draws**, step by step, not only the frame rate.

Check the pictures for movies with a hidden pointer. They can look like play to the recorder. When this happens,
use `--play-seconds 0 60 --play-seconds 210 360` with the intervals you verified in that recording. This estimates
the average from complete five-second pieces and compares graphics work from just those pieces. Keep a note of which
intervals you used and why. Include slow gameplay.

- 60% or more of the work is the same, and the frame rate is within 10%: use it, and check the final result once in real play.
- `ANOTHER PICTURE`: it names the steps that only one side has. Do not price, hunt or prove in this benchmark. Make a scene.

## 3. Make a scene

Three parts: **the way** from the main menu to the start, **the run** that is measured, **the way back** to the start. With a way back it repeats as often as you like in one start of the game. The way back is usually "load the last save".

**The user plays it once** (best: they know the game). Save in front of the place. F8 at the start, play 20 to 60 seconds, F8 at the end, load the save, F8 when standing at the start again:

    fps scene record "<game>" --name dark-corridor --text "mission 5, save 3: the corridor with steam, to the lift and back"

**Or you write it down**, when nobody is there to play:

    fps scene write "<game>" --name lake --text "chapter Volga, first save: look over the lake, walk to the boat" --way key:enter wait:2 key:enter --run look:1800:0:4 hold:w:12 --back key:esc wait:1 key:down key:enter

Not sure of the way through a menu? `fps scene do "<game>" key:down key:enter` sends a few steps once and takes a picture.

Then `fps scene check "<game>" <name>`: it plays it four times. It says if every run went the same way, and **the smallest gain this scene can prove**. More than 5%? Make it calmer or longer.

What makes a good scene:

- **It contains what is dear.** `session show` lists the moments: the slowest one, an ordinary one, and whatever shows a dear step that the others do not. One scene cannot show all of it? Two scenes.
- **It can run all evening.** `fps scene play` repeats it round after round: for heat, for crashes, for a leak.
- **Nothing in it decides for itself.** No enemies, no fights, no physics toys, no random weather. Time of day fixed, if the game lets you. It is a stress test of the renderer, not of the player.
- **Turn slowly.** Mouse movement is replayed count by count, and some games smooth it. A slow turn ends where it ended before; a flick does not.
- Heavy on purpose is fine (every lamp on, the thickest smoke). Say so in `--text`. But everything in it must be something the user can meet in play.
- Mouse and keyboard only. Controllers are not recorded.

## 4. Measure with it

`--play <name>` goes wherever a benchmark goes, and the game plays itself:

```
fps bench run "<game>" --label before --play dark-corridor
fps lab ride "<game>" --play dark-corridor --idea "early out: shader:<hash>" --idea "no copy: copy=0"
fps lab prove "<game>" --name turns --flip turns --play dark-corridor --same-picture
```

It looks before it acts: a key that belongs to a menu waits until that menu is there, the run starts only where it started the first time, and a run that went elsewhere is thrown away and done again. We learned that the hard way: two of our own
runs pressed Enter by the clock and measured the options menu, at 480 fps.
It says `LOST`? The picture of where it is stands beside the message. Look at it, bring the game back, or fix the step. A changed scene gets a new version, and its numbers do not mix with the old ones.

**Tell the user: hands off while it plays.** The first touch of the mouse or the keyboard stops it, and every key is let go. So does another window in front.

## 5. Then ask real play again

A scene is still not the game. With the finished patch and the recorder in the game, `fps session turns "<game>"` switches the patch on and off while the user simply plays, and says what it gives there. It is one session, so "seen", not
proven. But if it says 10% where your scene says 40%, your scene is the thing that is wrong. Report both, real play first.

## Rules

- **Not with anti-cheat, and not online.** Keys pressed by a program look like a bot.
- **Saves are sacred.** `scene check` copies them before the first key; the copy from before any program played is never thrown away. `fps scene saves "<game>" --put-back` puts them back. It found the wrong folder? `--saves "<folder>"`.
- No scene near a "delete save", "new game" or shop button. Read the menu once with `fps shots` before you write steps for it.
