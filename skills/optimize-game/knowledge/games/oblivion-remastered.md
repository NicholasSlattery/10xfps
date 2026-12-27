---
id: oblivion-remastered
kind: game
title: The Elder Scrolls IV: Oblivion Remastered
match: [appid:2623190]
evidence: reported
proof: Oblivion Remastered's 1% low went from 18 to 46 fps with one DLL (developer's test).
checked: 2026-12-27
source: https://github.com/LTSharpe/OblivionRemasteredPerformanceFix
---

**Limit:** CPU and traversal hitches. Engine.ini tweak packs do nothing here (see `unreal-engine-ini-packs`).

## What works: OblivionPerfFix
`LTSharpe/OblivionRemasteredPerformanceFix`, one `version.dll` that patches the engine in memory. Same picture.

| Test | | Before | After |
|---|---|---|---|
| Developer: 5800X, RX 9070 XT, 4K, FSR Performance, ray tracing, Imperial City at noon | average | 51 | 64 |
| | 1% low | 18 | 46 |
| | frames of 33 ms or more | 302 | 0 |
| Press: i7-12700H, RTX 4060 Laptop, 1080p Medium, DLSS Quality | average | 77.2 | 79.1 |
| | 1% low | 30.6 | 47.5 |
| | 0.1% low | 13.9 | 34.4 |

On the laptop the average hardly moves; the hitches go away. Judge it by the lows.

## Install
`fps get LTSharpe/OblivionRemasteredPerformanceFix "OblivionPerfFix-?.?.?.zip"`, then put `version.dll` and
`OblivionPerfFix.ini` into `OblivionRemastered/Binaries/Win64`. `OblivionPerfFix.log` appears there when it is loaded.
- With OBSE64 or another `version.dll` mod: use the `-OBSE.zip`. Game Pass: `-GamePass.zip`, experimental.
- Linux: launch options `WINEDLLOVERRIDES="version=n,b" %command%`

Developer's benchmark kit: the `-Benchmark.zip` in the same release.
