# Contributing

The best contribution is a note about a game you measured.

## Add a note
1. `fps kb new "<game>" --compare baseline final` drafts it with your numbers. `fps` is `python skills/optimize-game/scripts/fps.py`.
2. Fill in every TODO. The exact scene and what did **not** work matter most.
3. `fps kb check <file>`, then `fps kb share <file>` for a link that opens the pull request.

Or copy a file in `skills/optimize-game/knowledge/` by hand.

## Add what your machine gained
Somebody's patch or fix is in here, and you have another graphics card, a Steam Deck, another resolution? Three runs without it, three with it, then:

`fps kb result "<game>" --compare without with --what "<patch>" --settings "High, DLSS Quality"`, then `fps kb share <file>`.

Each result is a file of its own, so two people never collide. The next person with a machine like yours sees it first. "Nothing gained here" is just as useful.

In a game note, `## On another PC` says what to try on other machines: `- if vram<8: ...`, `- if vendor=amd+screen<2560x1440: ...`, `- if limit=cpu: ...`. Ideas are fine there, invented numbers are not.

## Evidence

| Word | Means |
|---|---|
| `measured` | You ran it, three runs or more per side, same scene, and the numbers are in the note |
| `reported` | A tool's developer, a publication or a creator says so. Link it, and say who in the text |
| `contested` | Good sources disagree |
| `untested` | It should work. Nobody checked |

Honest `untested` is welcome. Inflated `measured` is the one thing that ruins this project.

## Matching
`match` decides when a note shows up. Any rule in the list is enough; `a+b` needs both, `!a` needs its absence.
`fps scan "<game>" --facts` prints every fact available: `engine:unity`, `api:d3d9`, `bits:32`, `dll:physxloader.dll`,
`appid:49520`, `gpu:rtx50`, `laptop:yes`...

## Tools
New tools need a public source repo. Paste the output of `fps vet owner/repo` in the pull request. If you wrote the tool, say so.

## Not accepted
Anything that gets around anti-cheat or copy protection, helps in multiplayer against other people, lowers a PC's security, or
contains game files or decompiled game code. Paid tools are fine to mention, affiliate links are not.

## Code
Standard library only, Python 3.10+. Add a test. `python -m unittest discover tests`
