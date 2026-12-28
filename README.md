<p align="center"><img src="docs/media/banner.svg" alt="10xfps: delusional goals, honest numbers. Say optimize any game you own; get proof, and an undo." width="100%"></p>

<p align="center"><b>A skill for Claude Code, Codex, ChatGPT and any other agent that makes the PC games you own run faster.</b><br>
It works out why your game is slow, applies the fixes people already found, measures if they helped, and remembers the answer.</p>

<p align="center">
<a href="../../actions/workflows/test.yml"><img alt="tests" src="../../actions/workflows/test.yml/badge.svg"></a>
<img alt="license MIT" src="https://img.shields.io/badge/license-MIT-ff7a2e">
<img alt="Python 3.10+, no dependencies" src="https://img.shields.io/badge/python-3.10%2B%20%C2%B7%20no%20dependencies-ff7a2e">
</p>

```
> optimize Metro: Last Light
```

## Some games are 10x too slow, and somebody already fixed them

| Game | Before | After | What did it |
|---|---|---|---|
| Metro: Last Light, heavy PhysX | 16 fps | **245 fps** | [UnhobbleX](https://github.com/villevu/UnhobbleX): PhysX on all cores, not one |
| Metro 2033, heavy PhysX | 15 fps | **133 fps** | UnhobbleX |
| Borderlands 2, heavy PhysX | 37 fps | **111 fps** | UnhobbleX+ |
| Oblivion Remastered, 1% low | 18 fps | **46 fps** | [OblivionPerfFix](https://github.com/LTSharpe/OblivionRemasteredPerformanceFix): one DLL |
| GTA IV on an Arc A750 | 57 fps | **123 fps** | [DXVK](https://github.com/doitsujin/dxvk): Direct3D 9 on Vulkan |

<sub>Measured by those projects' developers, and for GTA IV by one YouTube creator, in demanding scenes on their own PCs. They are not
results of this skill, and yours will differ. That is why it measures.</sub>

These fixes sit in forum threads, release pages and videos. You have to know they exist, know they fit your version, and
avoid the fake ones. **10xfps is the memory for all of that**, plus an agent that installs them, checks them, and goes looking when
there is nothing yet.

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

1. **Scan.** Engine, graphics API, 32 or 64 bit, upscaler and PhysX versions, anti-cheat, leftover mods. Without starting the game.
2. **Recall.** Everything known about this game, this engine and these DLLs, best first.
3. **Aim absurdly high.** "Optimize my game" becomes a brief like this one:
   > *Make it 10x faster. The target is deliberately absurd. Do not negotiate it down. Work as if a 10x win is hidden in
   > this game and nobody has told you where.*
4. **Measure.** With the game's own benchmark if it has one (Tomb Raider, Metro, Borderlands and many more), and in the scene you
   complained about. Is it the CPU, the GPU, or a cap?
   Stuck at 60? It tells you how much room is above it and what is known to break, and asks if you want it lifted.
5. **Go into the code.** Known fixes first. Then it prices every step of a frame, on the processor and on the graphics card, names the
   function behind each stutter that comes back at the same moment, and writes patches for them. **The game stays open while it does that**:
   it changes the code inside the running game, flips it on and off, and knows in 5 to 20 seconds if an idea is worth anything.
   Lower settings are offered last, and never counted as the win.
6. **Not stop at "good enough".** The agent does not decide when it is done. `fps quit-check` does: it stays closed until the target is reached, or
   the five most expensive steps were each cured or measurably cannot be, or you say stop.
7. **Shrink.** Keep the smallest set of changes that holds the win.
8. **Shrink the game too.** If its files compress well, it saves disk space with [the method CompactGUI uses](https://github.com/IridiumIO/CompactGUI),
   and checks that nothing got slower.
9. **Remember.** It writes down what worked and what did nothing. The next scan finds it.

### Why the delusional part
Ask an agent to "improve performance" and it stops at the first plausible improvement. Give it a ridiculous number and a
benchmark, and it keeps going. (And a command that says "not yet" when it wants to stop.) The method comes from Theo's videos
[Your prompts should feel delusional](https://youtu.be/DkNUoPbqdQ4) and [/swarm is amazing (kinda)](https://youtu.be/XR8DKGE-fMM):
two models gave up at 8% and 30% faster, and a third, told to start over if it wanted, got past 80%.

### Why the honest part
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
- **No security for frames.** It never turns off antivirus, memory integrity or driver signing. No registry "debloat".

What it cannot take back: files over 64 MB, or data files, that another tool's installer overwrites (it names them, and your game launcher's
"verify files" restores them), and anything such an installer does outside the game's folder.

It is still software that changes games. Anti-cheat detection reads files and can miss one: tell your agent if you play online.

## The knowledge base

[`skills/optimize-game/knowledge`](skills/optimize-game/knowledge) has three kinds of notes. Each says how good its evidence is:
`measured`, `reported`, `contested` or `untested`.

- **[fixes](skills/optimize-game/knowledge/fixes)**: tools that help many games, with the rule for *when* they apply
- **[games](skills/optimize-game/knowledge/games)**: what is known about one game
- **[myths](skills/optimize-game/knowledge/myths)**: what everyone recommends and does not work

**Every game you optimize can be the last time anyone has to.** Your agent drafts the note and gives you a link. You read it, click, and
GitHub opens the pull request. `fps kb sync` brings everyone's notes to your PC.

A weekly job (`fps radar`) checks for new releases of known fixes and looks for new ones, and posts what it finds as an issue, so the next UnhobbleX gets noticed within days.

### Most wanted
- `measured` notes for any game. There are **none** yet; yours can be the first.
- UnhobbleX against [Shatter](https://github.com/Arecsu/shatter) in Mirror's Edge
- DXVK against native Direct3D 9 on NVIDIA and AMD under Windows
- Myths, with numbers

## The command line

Your agent runs these. You can too: `python skills/optimize-game/scripts/fps.py <command>`

| | |
|---|---|
| `games` `scan` `hw` | what is installed, what it is made of, what your PC is doing wrong |
| `wiki` | from [PCGamingWiki](https://www.pcgamingwiki.com): is there a built-in benchmark, is there a frame cap, how to lift it, what breaks |
| `goal` `status` `quit-check` `report` | turns "optimize it" into the brief; one line for you every few minutes; may it stop?; the final report from the books |
| `lab new / try / look / prove / keep / off` | ideas inside the running game: flip a patch, a value, a shader or a whole graphics step on and off, and see what it gives |
| `price` `tried` | what every step of a frame costs in milliseconds, and what was tried on it |
| `bench setup / run / import / compare` | [PresentMon](https://github.com/GameTechDev/PresentMon) capture, or CSVs from CapFrameX and MangoHud; the verdict |
| `launch` `stop` | start the game through its own store, so that it is signed in; ask it to close politely |
| `live` `code` `shader` `gpu` | find a setting in memory, read a function or a shader, build your own version of it |
| `crash` `shots` | what crashed, where, and was it our patch; pictures of the running game |
| `profile` | which functions in the running game eat the time, which one is stuck during a hitch, and its hot instructions |
| `watch` | load, clocks, watts and heat of CPU and graphics card while you play, what holds them back and what sits unused |
| `mods` | bug fixes and mods others already made for this game, judged; cheats and cracks left out |
| `patch new / build` | the skeleton of an engine patch: a DLL the game loads by itself, with byte checks, an ini and a log |
| `look` | does it still look the same? Butteraugli on screenshots, with a heatmap |
| `apply` `snapshot` `manual` `changes` `undo` | change things and take them back |
| `compact` | how much smaller the game could be on disk; `--apply` does it, `undo` reverts it |
| `storage` `clean` `uninstall` | how much disk it uses; free it now; remove everything |
| `vet` `get` | check a repo; download one release file with its checksum verified |
| `radar` | newer versions, and fixes nobody has written up |
| `kb search / show / new / check / share / sync` | the memory |

With the lab in the game, nothing needs special rights. Without it, live capture needs a one-time Windows permission; `bench setup` explains it. Building patches
needs Microsoft's free C compiler; your agent asks before it installs that.

## FAQ

**Will I really get 10x?** Usually not. The big numbers come from games with one broken bottleneck. In a modern game limited by the
graphics card, expect smaller wins and fewer hitches. You get the real number either way.

**What does it send anywhere?** It talks to GitHub to vet, download and sync, and asks PCGamingWiki about the game by name or Steam number. Notes leave your PC only when you click the share link, and
`kb check` stops user names, folders, emails and Steam IDs first.

**Is it related to the tools it installs?** No. All credit goes to their authors. Star them too.

## Contributing

Notes beat code: see [CONTRIBUTING.md](CONTRIBUTING.md). The shape of this project was inspired by
[universal-modder](https://github.com/rehan-remade/universal-modder), which does for modding what this does for speed.

MIT license.
