---
id: rimworld
kind: game
title: RimWorld
match: [appid:294100]
evidence: reported
checked: 2026-12-27
source: https://github.com/bbradson/Performance-Fish
---

**Limit:** one CPU thread, worse with every pawn and every mod. Judge it by ticks per second at the highest speed on
a late save, not by fps in a new colony.

## What works
- **Performance Fish** (`bbradson/Performance-Fish`): caches and rewrites hot methods, aims to keep behaviour the
  same. Needs Prepatcher and Fishery. Last updated March 2025, so check it supports the installed game version.
- **Dub's Performance Analyzer**: shows which mod eats the time. Start there with a big mod list.

Back up the save first. Change one mod at a time.
