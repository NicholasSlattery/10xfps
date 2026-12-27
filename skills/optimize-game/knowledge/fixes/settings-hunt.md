---
id: settings-hunt
kind: fix
title: Find the two or three settings that matter
match: [any:game]
bottleneck: [cpu, gpu]
win: medium
risk: low
evidence: untested
loads_code: no
visuals: changes
checked: 2026-12-27
source: method, not a measured claim
---

Most graphics settings cost almost nothing. A few cost a third of the frame. Which ones depends on the game and on
the limit, so measure in the scene the user complained about.

1. `fps bench run ... --label baseline`, and look at the limit.
2. **GPU-bound**: record everything on the lowest preset. That is the ceiling. Then, from the user's own settings,
   lower one at a time: ray tracing, global illumination, volumetrics/fog, shadows, reflections, ambient occlusion.
   Then resolution scale or an upscaler. Textures cost memory, not frames, until video memory runs out.
3. **CPU-bound**: resolution and upscaling do nothing. Try crowd density, view distance, foliage distance, shadow
   distance (every caster is a draw call), physics quality and ray tracing (it costs CPU too).
4. Keep those where the picture looks the same to the user side by side. Put everything else back up.

A config-file value below the menu's lowest is allowed. Write down that it changes the picture.
