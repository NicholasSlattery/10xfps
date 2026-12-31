# The command line

[Back to the README](../README.md)

Your agent runs these. You can too: `python skills/optimize-game/scripts/fps.py <command>`

| | |
|---|---|
| `games` `scan` `hw` | what is installed, what it is made of, what your PC is doing wrong |
| `install` | puts a finished, measured patch into a game: one command, with undo. So far for Metro Exodus Enhanced Edition, Alien: Isolation and Far Cry 6 |
| `next` | the one next step for this game, from the files |
| `preflight` | what to ask you once before the first start: charger, recording, overlays, free memory |
| `wiki` | from [PCGamingWiki](https://www.pcgamingwiki.com): is there a built-in benchmark, is there a frame cap, how to lift it, what breaks |
| `options` | what is there for this game already, how your PC differs from the one it was measured on, and what your agent should ask you; `--for steam-deck` for another machine |
| `pack` | a finished patch as a zip for another machine, with the steps in it |
| `goal` `status` `quit-check` `report` | turns "optimize it" into the brief; one line for you every few minutes; may it stop?; the final report from the books. `goal --limited-to "30 W"`: the same frame rate on a machine you hold back |
| `rewrite new / run / show` | [Capture and replay](../skills/optimize-game/references/exact-rewrites.md) real calls, compare implementations byte for byte and time the survivors. Set allowed differences with `goal --fidelity exact\|near\|visual\|trade`. |
| `hunt` | where could the one broken thing sit? One thread that does everything, an old library, a lock, a wait |
| `door in / walls / steps / grab / bundle / set / prove / keep / out` | [between a 64-bit Direct3D 12 game and Windows](../skills/optimize-game/references/direct3d12-door.md): what every step costs and is worth, whole steps saved for the search, all faster shaders at once, a helper thread for the game's Direct3D calls |
| `search` | with the game closed: hundreds of versions of each saved shader, on real frames; only what draws the same stays |
| `act teach / do / preset / recover` | the game's menus by themselves: load the save, set a graphics preset, come back after a freeze |
| `lab new / try / look / prove / keep / off` | ideas inside the running game: flip a patch, a value, a shader or a whole graphics step on and off, and see what it gives |
| `lab ride` | up to five ideas in turns while a benchmark or a ride goes on, judged for the whole way and for each part of it |
| `lab same` | does a rewritten shader draw the same as the game's, byte for byte? Direct3D 11, on real draws, with controls |
| `lab watts` | what a change does to the power draw, off and on in turns |
| `lab add / queue / run / drop` | a list of ideas, the most promising tested first, risky ones last; goes on where it stopped after a crash |
| `lab tour` | writes along while you ride or walk through a level: where is it slowest, and what costs the most there |
| `lab spot` `lab set` `lab ceiling` | save the place where everything is measured; hold a value, such as the game's clock; leave out the dearest graphics steps all at once |
| `price` `tried` | what every step of a frame costs in milliseconds (graphics card: Direct3D 11 and 12), and what was tried on it |
| `bench setup / run / import / compare` | [PresentMon](https://github.com/GameTechDev/PresentMon) capture, or CSVs from CapFrameX and MangoHud; the verdict |
| `session ready / record / show / against / turns` | records real play, everything at once: where it is slow, what is dear there, and whether a benchmark draws the same thing. `turns` switches a finished patch on and off while you play and says what it gives |
| `scene record / write / check / play / saves` | [a benchmark of your own](../skills/optimize-game/references/own-benchmark.md): you play a short way once, and it plays itself again, the same way, as often as needed. Copies your saves first |
| `keys` | the switches of an installed patch, and what each does; `<key>=0` turns one off, also while the game runs |
| `launch` `stop` | start the game through its own store, so that it is signed in; ask it to close politely |
| `live` `code` `shader` `gpu` | list a game's hidden settings and names, find a value in memory, read a function or a shader, build your own version of it, show one frame in order |
| `crash` `shots` | what crashed, where, and was it our patch; pictures of the running game |
| `profile` | which functions in the running game eat the time, which one is stuck during a hitch, and its hot instructions |
| `watch` | load, clocks, watts and heat of CPU and graphics card while you play, what holds them back and what sits unused; `--stops` finds the program that makes the whole computer hitch |
| `mods` | bug fixes and mods others already made for this game, judged; cheats and cracks left out |
| `patch new / build` | the skeleton of an engine patch: a DLL the game loads by itself, with byte checks, an ini and a log |
| `look` | does it still look the same? Butteraugli on screenshots, with a heatmap |
| `apply` `snapshot` `manual` `changes` `undo` | change things and take them back |
| `compact` | how much smaller the game could be on disk; `--apply` does it, `undo` reverts it |
| `storage` `clean` `uninstall` | how much disk it uses; free it now; remove everything |
| `vet` `get` | check a repo; download one release file with its checksum verified |
| `radar` | newer versions, and fixes nobody has written up |
| `kb search / show / new / result / check / share / sync` | the memory; `result` writes down what one machine gained, for the next one like it |

With the lab in the game, nothing needs special rights. Without it, live capture needs a one-time Windows permission; `bench setup` explains it. Building patches
needs Microsoft's free C compiler; your agent asks before it installs that.
