# Starting the game, and numbers that hold

## Starting it
- **Tell the user first, in the chat**: which start this is, how long it takes, what they will see (ugly settings? missing shadows?), at which real resolution, and what they have to do. `fps launch` refuses without `--told` and lists the facts.
- **Always through its store.** An Epic game started from its exe has no login and opens a sign-in page every time. Epic takes launch options only in its own window; the command says what to paste.
- `launch`, `bench run`, the lab and the door watch for questions, crashes, sign-in pages and a game that is not in front, once a second. They stop at once and say why. Do not wait for a timeout yourself, and do not repeat a start
  without fixing the reason.
- **Borderless window from the first start**: the user can answer you without stopping the test, and pictures work.
- New C code goes through a small test program first (`lab new` and `door in` do that by themselves). The game is not the place to find out that it does not load.
- Something they must wait for? Say it before ("the ride plays once, about 4 minutes, nothing for you to do").

## Measuring

```
fps bench run "<game>" --label baseline --scene "<exact spot, exact path>"     # 3 runs; --benchmark if it is the built-in one
fps bench run "<game>" --label baseline --play <name>                          # a scene of your own plays itself; `lab ride`, `lab prove` and `door prove` take --play too
fps bench compare "<game>" baseline dxvk
fps session turns "<game>"                                                     # what the finished patch gives in real play: on and off while they play
```

- With the lab or the door in the game, `bench run` counts the frames itself. Without them it uses PresentMon, which needs a one-time Windows permission (`fps bench setup`). Neither? The game's own benchmark with `fps bench import`, or
  CapFrameX or MangoHud. Nothing at all: **not measured**.
- **Is the built-in benchmark like the real game?** Check before you tune anything: `fps session against "<game>" <label>` with a recording of real play. It compares what the card draws, not only the frame rate. Alien: Isolation's benchmark
  runs effects its menu does not offer: +44% there was +10 to +29% in play. It differs by one setting? Find it (`fps live --settings`) and set the benchmark's to the game's, on both sides. Otherwise: `own-benchmark.md`.
- One **warm-up lap first, thrown away**, on both sides, so that shaders are compiled. This is how placebo tweaks get famous.
- A label belongs to one set of installed changes. `compare` says what differs, and `NOT THE SAME MACHINE STATE` when the card was allowed other watts on one side: record both again.
- Laptops heat up, and later runs lose. `lab prove` and `door prove` take turns for you. By hand: A B B A.
- Match the number to the complaint: stutter is 1% low and hitches a minute, not average fps. An average hides the slowest place: report that one too.
- **Open the pictures** (`fps shots`): sharp? fills the screen? right place? an overlay in the corner that costs frames?
- **A check that cannot fail proves nothing.** Before you compare two versions: does the step do anything here, and does one spoiled on purpose fail?

**Frame caps.** `cap-or-wait` or a `FRAME CAP` block means the game sits on one number. Remove V-Sync, caps and frame generation while measuring. **Ask the user**: lift it only to measure, for good, or leave it? How: `fps kb show beat-the-cap`. If they
keep it, the goal becomes zero hitches at the cap.

## Aim at the screen
120 Hz means 8.3 ms a frame, and 60 fps is halfway there. Turn the gap into milliseconds and say which steps could give how many.

- **Wrong resolution first.** Below the screen's own, or another shape (16:9 on a 16:10 laptop)? Tell the user, measure at the real one.
- **Say the hidden number too.** DLSS, FSR and XeSS draw smaller than they say: Quality 67%, Balanced 58%, Performance 50% of each side. 2560x1440 at Balanced is drawn at 1485x835. `fps price --gpu` prints the real size.

## Where to look
- **Same-spot hitches** first: hitches that return at the same moment in every run are bugs with an address. `fps profile "<game>" --seconds 30` over that moment names the function that was `STUCK`. The thread that waits is not the guilty one:
  see what the others did. At a steady beat, wherever you are? `fps watch --stops --seconds 40`: the whole computer may be stopping, and it names the program at work.
- **Ask of each line in the price list**: must this be done every frame, at this size, at this distance, on this thread, this way? Usual bugs: sorting what hardly changed, shadows of things that never move, full resolution for something
  blurred afterwards, asking Windows for a device that is not there.
- **What is not used?** `fps watch` and every `bench run` show load, clocks, watts and heat. Graphics card under 90%: the processor or a wait is in the way. One thread full and 19 idle: an opening for `move` or `parallel`. Held back by power or heat:
  every saved millisecond counts double. Video memory above 93%: textures travel, which hitches.
- Watts move from one start to the next (17 and 22 W for the same thing), so `lab watts` compares them in turns.
- Read the source of good mods for this game, also if you do not install them: they show where the engine's passes and functions are.

## Trades
Locked until `quit-check` passes, or the user asks for exactly that. Then: single passes of the likely three or four, the best confirmed with 3 runs a side, ask before applying. Real fps too far off but steady at 50 or more? Offer frame generation
(note `frame-generation`). `fps apply --ini`, `fps manual`, `fps act preset` and `fps lab prove` want to know: `--same-picture`, or `--trade "<what gets worse>"`.

`fps look --before a1.png a2.png --after b1.png` is Butteraugli, a measure of what people can see. It needs two shots of the unchanged game to learn how much shots differ anyway, all from one spot with the camera still, as PNG, without HDR. `CANNOT TELL` means
just that. It judges stills: look for shimmer and ghosting yourself.

## Another machine
`--for steam-deck`, or `--for "gpu=Radeon RX 6600, vram=8, screen=1920x1080, hz=144"`: find the cures here, at that machine's resolution and quality. `fps pack` makes a zip with the finished patch and the steps for the user, `fps bench import ... --on
steam-deck` reads what they recorded there. Until then every number is "on this PC", and `quit-check` stays closed.
