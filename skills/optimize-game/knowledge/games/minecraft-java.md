---
id: minecraft-java
kind: game
title: Minecraft: Java Edition
match: [exe:minecraft.exe, exe:minecraftlauncher.exe, exe:prismlauncher.exe]
evidence: reported
checked: 2026-12-27
source: https://github.com/CaffeineMC/sodium
---

**Limit:** usually the CPU: chunk building, entities, then garbage-collection hitches.

## What works, on Fabric or NeoForge
Take the versions that match the game version exactly, from Modrinth or the repos:
- `CaffeineMC/sodium`: a new renderer. Start here.
- `CaffeineMC/lithium`: game logic, same behaviour. Helps servers too.
- `malte0811/FerriteCore`: less memory with many mods.
- `tr7zw/EntityCulling`: skips entities you cannot see.
- `RaphiMC/ImmediatelyFast`: HUD, text and entity drawing.
- `RelativityMC/C2ME-fabric`: chunk loading on several cores. Test it with your mod list.
- `embeddedt/ModernFix`: fixes and start-up time in big packs.

Memory: more is not better, because each cleanup pause gets longer. Lower **simulation** distance before render
distance.

Measure flying in one line at a fixed speed in the same seed; standing still hides chunk hitches.
