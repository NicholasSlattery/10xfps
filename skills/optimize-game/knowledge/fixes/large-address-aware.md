---
id: large-address-aware
kind: fix
title: Let a 32-bit game use 4 GB of memory
match: [laa:no+bits:32]
bottleneck: [memory, stutter]
win: low
risk: medium
evidence: untested
loads_code: yes
visuals: same
checked: 2026-12-27
source: https://learn.microsoft.com/en-us/cpp/build/reference/largeaddressaware-handle-large-addresses
---

A 32-bit exe without the large-address-aware flag stops at 2 GB. With texture mods, high resolutions or long
sessions that shows up as stutter, missing textures and crashes. The flag raises it to 4 GB on 64-bit Windows.

It does not raise average fps by itself. It matters when memory is what is failing: check the process in Task
Manager. If it stays below about 1.5 GB at its worst, skip this.

## How
- `fps scan` says whether the flag is missing.
- Copy the exe, set the flag on the copy (`editbin /LARGEADDRESSAWARE` from Visual Studio's tools), then
  `fps apply "<game>" --name laa --put "<patched.exe>=<original name>"`.
- Many games have a dedicated patcher that also handles their store protection. Prefer it.

## Traps
- Protected or packed executables (Steam DRM, old disc protection) can refuse to start when changed. Undo.
- A few old games misread addresses above 2 GB and crash more, not less.
