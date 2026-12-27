---
id: kerbal-space-program
kind: game
title: Kerbal Space Program
match: [appid:220200]
evidence: reported
checked: 2026-12-27
source: https://github.com/KSPModdingLibs/KSPCommunityFixes
---

**Limit:** one CPU thread, by part count, and by contracts and tracked objects in long careers.

## What works: KSPCommunityFixes
`KSPModdingLibs/KSPCommunityFixes` patches the stock code. The parts that matter for speed: ProgressTrackingSpeedBoost
(long careers), CommNetThrottling, DisableMapUpdateInFlight, OnDemandPartBuoyancy (big ships near water),
PQSCoroutineLeak (slowdown after scene changes) and faster ConfigNode reading (loading).

Check in its settings file that the ones you want are on.
