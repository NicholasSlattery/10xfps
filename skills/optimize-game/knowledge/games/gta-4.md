---
id: gta-4
kind: game
title: Grand Theft Auto IV: The Complete Edition
match: [appid:12210]
evidence: reported
proof: GTA IV went from 57 to 123 fps on an Arc A750 by moving to Vulkan (one creator's test).
checked: 2026-12-27
source: https://github.com/ThirteenAG/GTAIV.EFLC.FusionFix
---

**Limit:** not measured for this note. The old Direct3D 9 path is the usual suspect.

## What works: FusionFix
`ThirteenAG/GTAIV.EFLC.FusionFix`. In its own menu:
- **Graphics API**: Direct3D 9, Vulkan (through DXVK) or Direct3D 12 (D3D9On12). Measure all three. One creator's
  DXVK test on an Arc A750 went from 57 to 123 fps; other cards will differ.
- **Shader precompilation**: prepares shaders before the menu, so effects do not hitch on first sight.
- **FPS limiter**, and fixes for the timers, cutscenes and cover behaviour that broke above 30 fps.

Do not add a separate DXVK on top: FusionFix installs and selects it.

`fps snapshot "Grand Theft Auto IV" --name fusionfix` first, then use the installer from its releases, then `fps snapshot --done <id>`.
