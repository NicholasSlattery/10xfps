<p align="center"><img src="docs/media/banner.svg" alt="claude give me 10 times the fps, make no mistakes" width="100%"></p>

**You will probably not get 10 times the fps.** You will get an agent that tries anyway, measures every attempt, and tells you the real number.
Lower settings do not count as a win. One command undoes what it changed.

10xfps is a skill for Claude Code, Codex and other coding agents, for the PC games you own. It was mostly built with AI, which is why it has to prove
every win.

**You choose how close the picture must stay:** byte for byte the same, off by at most the smallest step a pixel can store, the same to the eye, or small losses too. The first two are checked by [replaying recorded frames](skills/optimize-game/references/direct3d12-door.md) and [recorded calls](skills/optimize-game/references/exact-rewrites.md), not by looking. A benchmark in the game decides whether a faster function helps you.

<p>
<a href="../../actions/workflows/test.yml"><img alt="tests" src="../../actions/workflows/test.yml/badge.svg"></a>
<img alt="license MIT" src="https://img.shields.io/badge/license-MIT-ff7a2e">
<img alt="Python 3.10+, no dependencies" src="https://img.shields.io/badge/python-3.10%2B%20%C2%B7%20no%20dependencies-ff7a2e">
</p>

<!-- DEMO VIDEO goes here, once there is real footage and a proven number. Replace this whole comment with:

https://github.com/user-attachments/assets/[____]

**[____game]: [____] to [____] fps.** [____scene], [____PC], [____settings], 3 runs a side, same picture. [How it was measured]([____link to the note]).

Never fill a blank with a guess, a target or someone else's result. -->

## It has happened before

| Game | Before | After | What did it |
|---|---|---|---|
| Metro: Last Light, heavy PhysX * | 16 fps | **245 fps** | [UnhobbleX](https://github.com/villevu/UnhobbleX): PhysX on all processor cores, not one |
| Metro 2033, heavy PhysX * | 15 fps | **133 fps** | UnhobbleX |
| Borderlands 2, heavy PhysX * | 37 fps | **73 fps** | UnhobbleX |
| Oblivion Remastered, 1% low | 18 fps | **46 fps** | [OblivionPerfFix](https://github.com/LTSharpe/OblivionRemasteredPerformanceFix): one DLL, same settings |
| GTA IV on an Arc A750 | 57 fps | **123 fps** | [DXVK](https://github.com/doitsujin/dxvk): Direct3D 9 on Vulkan |

<sub>**None of these are our results.** They were measured by those projects' developers, and for GTA IV by one YouTube creator, in demanding scenes on their own
PCs. Yours will differ. That is why this skill measures.<br>
* The "before" is PhysX running on the processor, as on AMD and Intel cards. An RTX 3090 running PhysX itself already got 228 fps in that Metro: Last Light scene.</sub>

### Our own first result, and you can have it

| Metro Exodus Enhanced Edition, its own benchmark | Before | After | |
|---|---|---|---|
| **The patch, visually checked** (Ultra) | 73.9 fps | **91.6 fps** | **+24%**, 1% low 51 to 61 |
| The patch at Extreme, tessellation and HairWorks on | 48.0 fps | 61.4 fps | +28%, 1% low 34 to 38 |
| From Extreme with everything on to Ultra **with** the patch (looks a little different) | 48.0 fps | **91.6 fps** | **+91%** |
| The same with two trades on top: thin reeds disappear | 48.0 fps | 102.1 fps | +113% |

<sub>RTX 4060 laptop, 2560x1440, DLSS Balanced, ray tracing High, four to six runs a side. Not 10x. The benchmark draws 50 times the detail distance of the real game; for these numbers it was set to that of the game, on both sides.
In the real level, standing at the lake: 82.8 to 101.7 fps. Nobody has played a whole evening with it yet: light may trail behind a moving torch or an opened door.
[How to repeat it, every part, and what failed](skills/optimize-game/knowledge/games/metro-exodus-enhanced-edition.md).</sub>

Metro reuses lighting and shadows between frames. These results cover visual checks only. Fast lighting changes can trail.

| Alien: Isolation | Before | After | |
|---|---|---|---|
| **Real play**, a short walk, Ultra, 2560x1440 | 314 fps | **359 fps** | **+14%**, 1% low 212 to 247. Standing still +10 to +29%, depending on the view |
| Its own benchmark, everything at the highest, 2560x1600 | 148.5 fps | 213.3 fps | +44%, 1% low 109 to 153, at the same watts |

<sub>RTX 4060 laptop. Real play: the finished patch turned on and off inside one start. Its hooks cost about 2%, which these numbers leave out. Against the game without the patch, only two starts a side: +6 and +9% at one spot, +7 and +27% at another.
The benchmark ran 3 times a side with the lab version of the same parts. The picture looked the same.
[Every part, and what failed](skills/optimize-game/knowledge/games/alien-isolation.md).</sub>

| Far Cry 6, native 2560x1600, turning the camera | Before | After | |
|---|---|---|---|
| Ultra with ray tracing | 53.4 fps | **58.4 fps** | **+9%**, the same picture |
| High / Medium / Low | 75.4 / 88.4 / 97.1 fps | **82.5 / 98.2 / 107.9 fps** | +9 / +11 / +11% |

<sub>RTX 4060 laptop at full power, 5 runs a side in turns inside one start, the same settings on both sides. Not 10x. A helper thread makes the game's Direct3D calls, and seven shaders skip work whose result is thrown away.
Measured with the lab version, which had an eighth shader that gave nothing. The build that `fps install` makes is the same code cleaned up. It passed its self test, and nobody has played with it yet.
[Every part, and what failed](skills/optimize-game/knowledge/games/far-cry-6.md).</sub>

You do not have to repeat the work. [Install the skill](#install), then tell your agent:

> install the finished Metro Exodus patch

Or without an agent, with the game closed:

```
git clone https://github.com/NicholasSlattery/10xfps
python 10xfps/skills/optimize-game/scripts/fps.py install "Metro Exodus Enhanced Edition"
```

- **Alien: Isolation**: the same command with its name, and one round is enough.
- **Far Cry 6**: the same, two rounds. Before the first it tests itself for a few minutes on a pretend game; it says how.
- **Metro takes two rounds.** Run it, start the game and load a level, quit, run it again (also after you change between Ultra and Extreme). The second round builds the light part from your own game's shaders, because we do not ship game code.
- **It needs** Python 3.10+, Windows, [Microsoft's free C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) (several GB), and the game. It was measured on the Epic
  version; in any other it looks for the same code, and if an update changed some of it, it refuses and changes nothing.
- **Your antivirus may block it.** The file is new and unsigned, and Windows Defender flagged some of our own test builds. Then it stops and says so. Do not switch your antivirus off for it.
- `fps undo --all` takes it out again.

### The speed was there all along

Two of the three projects in the first table were made with coding agents, and say so: UnhobbleX, and OblivionPerfFix, which Claude built while a person set the
rules and played every build.

These fixes sit in forum threads, release pages and videos. You have to know they exist, know they fit your version, and avoid the fake ones.
10xfps finds the ones that fit, installs them, checks them, and goes looking when there is nothing yet.

**Why bother?** In December 2026, new graphics cards at Newegg [cost far more than at launch](https://techfuelhq.com/data/gpu-msrp-museum/index.html). You may already
pay for Claude or ChatGPT. Let that work on the game first.

## Install

| Agent | How |
|---|---|
| **Claude Code** | `/plugin marketplace add NicholasSlattery/10xfps`<br>`/plugin install 10xfps@10xfps` |
| **Codex** | `codex plugin marketplace add NicholasSlattery/10xfps`<br>`codex plugin add 10xfps@10xfps` |
| **Gemini CLI** | `gemini extensions install https://github.com/NicholasSlattery/10xfps` |
| **Any agent with skills** | `npx skills add NicholasSlattery/10xfps` |
| **ChatGPT or Claude in the browser** | If your plan has skills: zip `skills/optimize-game` and upload it as a skill. It cannot touch your PC from there, so it guides you instead |

Needs Python 3.10+. Built for Windows 10/11; scanning, notes and undo also run on Linux.

Then just talk:

> optimize Borderlands 2

> Elden Ring stutters when I enter a new area, fix it

> is this "FPS booster" repo safe?

## What happens when you say "optimize"

1. **It looks**, without starting the game: engine, graphics API, anti-cheat, leftover mods, and every known fix that matches.
2. **It asks you, once.** Somebody already found something for this game? Your agent says what it gave, on which PC, and what is different about yours. Then you choose: use it, tune it for your machine, or
   look for something new. And at which picture quality you want to play, and whether it is for this PC or another one, such as a Steam Deck.
3. **It sets a target nobody sane would set.** Ask an agent to "improve performance" and it stops at the first plausible improvement. Give it a
   ridiculous number and a benchmark, and it keeps going.
4. **You play for ten minutes.** It records everything at once: frame times, what every step of a frame costs, what the processor does, and whole steps to work on later. Then it leaves out each step in turns and finds what really holds the game up.
5. **It goes into the code, big steps first.** It looks for the one thing that is broken, like a physics library that uses a single core. For Direct3D 12 games it tries hundreds of versions of the game's own shaders on your recorded frames while the game is
   closed. Other ideas are flipped on and off inside the running game, and 5 to 20 seconds later it knows if they are worth anything. Everything that won goes in together.
6. **It is not allowed to stop early, or to play it safe.** A command decides when it is done, not the agent. It wants every wall attacked, and it asks for real replacements of the most expensive
   steps, not only trims. Or you say stop.
7. **It keeps the smallest set of changes that holds the win**, and writes down what worked and what did nothing.

**What counts as a win:** a warm-up lap, three runs on each side, and **every** run after the change beating **every** run before it. Generated frames
never count. Lower settings are offered last, and listed separately. "Looks the same" is checked by comparing screenshots, and when it cannot
tell, it says so.

More: [how it works, step by step](docs/how-it-works.md) · [all commands](docs/commands.md)

## It will not wreck your PC or your account

- **One-command undo.** Every file it changes is backed up first. `fps undo` checks the backup and restores it byte for byte, removes what was
  added, and refuses if the game was updated since. `fps undo --all` takes everything off. Settings you changed by hand in a menu
  are written down, so it can tell you what to set back.
- **It cleans up after itself.** Recordings are deleted once the numbers are saved, backups once an undo has succeeded, and downloads
  after a week, or sooner above 500 MB. It never fills the last 2 GB of a drive. `fps storage` shows every megabyte.
- **It leaves completely.** `fps undo --all`, then `fps uninstall`.
- **Anti-cheat is a wall.** If one is found, everything that loads code into the game or reads its memory is blocked, the lab included, even a renamed DLL. Settings and driver options only.
- **Downloads are vetted.** Searching for FPS fixes is how people get malware. `fps vet` checks whether a repo's stars, watchers,
  downloads, age and source code add up. In one live search, it hid 12 of the 18 new "performance fix" repos it found.
- **No security for frames.** It never turns off antivirus, memory integrity or driver signing, and it never works around them. No registry "debloat".

What it cannot take back: files over 64 MB, or data files, that another tool's installer overwrites (it names them, and your game launcher's
"verify files" restores them), and anything such an installer does outside the game's folder.

It is still software that changes games. Anti-cheat detection reads files and can miss one: tell your agent if you play online.

## The knowledge base

[`skills/optimize-game/knowledge`](skills/optimize-game/knowledge) has five kinds of notes. Each says how good its evidence is:
`measured`, `reported`, `contested` or `untested`.

- **[fixes](skills/optimize-game/knowledge/fixes)**: tools that help many games, with the rule for *when* they apply
- **[games](skills/optimize-game/knowledge/games)**: what is known about one game
- **[results](skills/optimize-game/knowledge/results)**: what one machine gained, one file each. The scan shows you the one most like yours
- **[devices](skills/optimize-game/knowledge/devices)**: machines you can optimize for from another PC. So far the two Steam Decks; any other PC works by its parts
- **[myths](skills/optimize-game/knowledge/myths)**: what everyone recommends and does not work

**Another machine than your own?** `fps options "<game>" --for steam-deck` compares, `fps pack` makes a zip to carry over. The cures are found on a PC, the result is measured on the Deck. This is new: a patch
from here loads under Wine in a small test, but nobody has run one in a game on a Deck yet.

**Every game you optimize can be the last time anyone has to.** Your agent drafts the note and gives you a link. You read it, click, and
GitHub opens the pull request. `fps kb sync` brings everyone's notes to your PC.

A weekly job (`fps radar`) checks for new releases of known fixes and looks for new ones, and posts what it finds as an issue, so the next UnhobbleX gets noticed within days.

### Most wanted
- `measured` notes for any game. There are **three** so far.
- An evening with the Far Cry 6 build, and its numbers on any other PC
- The Metro and Alien: Isolation patches on other graphics cards, on the Steam versions, on a Steam Deck, and after an evening of real play
- UnhobbleX against [Shatter](https://github.com/Arecsu/shatter) in Mirror's Edge
- DXVK against native Direct3D 9 on NVIDIA and AMD under Windows
- Myths, with numbers

## FAQ

**Will I really get 10x?** Usually not. The big numbers come from games with one broken bottleneck. In a modern game limited by the
graphics card, expect smaller wins and fewer hitches. You get the real number either way, also when it is zero.

**Isn't it just lowering settings?** No. Those stay locked until the real work is done or you ask for them, and they never count as the win.

**Will I get banned?** It is meant for single-player. If it finds anti-cheat, the tool refuses to put code into the game. It can miss one, so tell your
agent if you play online. Nobody can promise zero risk in an online game.

**Is this AI slop?** The skill was mostly built with AI, and AI writes the patches. So do not take its word for anything: judge the measurements, read the
code, undo what you do not like.

**What does it cost?** The skill is free. The agent uses your plan's normal allowance, and a long session can use up a lot of it. If your plan can
buy extra credits, check that setting first.

**Can I leave it alone?** Partly. You load the save and stand in the slow spot. After that it can test ideas without restarting the game. It stops when the
game asks something, crashes, or is no longer in front.

**What does it send anywhere?** It talks to GitHub to vet, download and sync, and asks PCGamingWiki about the game by name or Steam number. Your agent itself
sends what it reads to its own provider, as always. Notes leave your PC only when you click the share link, and
`kb check` stops user names, folders, emails and Steam IDs first.

**Is it related to the tools it installs, or to Anthropic or OpenAI?** No. All credit goes to the tools' authors. Star them too.

## Contributing

Notes beat code: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits

- [REA: Reverse Engineer Anything](https://github.com/morluto/rea) inspired this. It showed how far a coding agent can get into software without its source.
- [universal-modder](https://github.com/rehan-remade/universal-modder) gave it its shape. It does for modding what this does for speed.
- The delusional goals come from Theo's videos [Your prompts should feel delusional](https://youtu.be/DkNUoPbqdQ4) and
  [/swarm is amazing (kinda)](https://youtu.be/XR8DKGE-fMM).

MIT license.
