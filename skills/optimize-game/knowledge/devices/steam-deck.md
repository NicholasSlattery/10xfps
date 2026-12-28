---
id: steam-deck
kind: device
title: Steam Deck (LCD)
names: [deck, steam deck, steamdeck, steam deck lcd]
products: [Jupiter]
gpu: AMD RDNA 2 with 8 units
vram: 16
shared: yes
cpu: AMD Zen 2 up to 3.5 GHz
cores: 4
screen: 1280x800
hz: 60
os: linux
handheld: yes
watts: 15
evidence: reported
checked: 2026-12-28
source: https://www.steamdeck.com/en/tech/deck
---

16 GB of memory for processor and graphics together, 4 to 15 W for both. The OLED model is a note of its own (`steam-deck-oled`): 90 Hz.

- Windows games run through Proton: Direct3D 8 to 11 through DXVK, Direct3D 12 through vkd3d-proton. "Put DXVK in" is done there already.
- A DLL next to the exe is only loaded with a launch option: `WINEDLLOVERRIDES="winmm=n,b" %command%`, with that DLL's own name.
- Frame times: MangoHud writes them as CSV, `fps bench import ... --on steam-deck` reads them.
- Ask the user which frame rate cap they use there: even frame times at 40 can feel better than an uneven 50.
- A patch DLL built by this skill was loaded by plain Wine 9 in a small test program on a PC: with that launch option it worked, without it the DLL was ignored without a word. Nobody has tried one in a game
  on a Deck yet: the first one who does should write it down.
- The lab does not run there: find the cures on a PC, measure them on the Deck.
