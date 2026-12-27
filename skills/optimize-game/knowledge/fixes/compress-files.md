---
id: compress-files
kind: fix
title: Shrink the game on disk with Windows' own compression (what CompactGUI does)
match: [any:game]
repo: IridiumIO/CompactGUI
seen_version: v4.0.0-beta.12
bottleneck: [loading]
win: varies
risk: low
evidence: reported
loads_code: no
visuals: same
checked: 2026-12-27
source: https://github.com/IridiumIO/CompactGUI
---

This saves **disk space**. It is not a frame rate fix, so do it last, after the speed work, and measure that nothing got worse.
Windows 10 and 11 can keep files compressed and unpack them as they are read. Contents, names and dates stay the same.
On a slow hard disk loading can even get faster, because less is read. On a fast SSD it costs a little CPU time per read.

## Use
1. `fps compact "<game>"` compresses samples with the real algorithm and says what it would save. It changes nothing.
2. Worth it (say 5% or 2 GB)? Tell the user the number, then `fps compact "<game>" --apply`.
3. Measure again in the same scene. More hitches or longer loading than before: `fps undo <id>` unpacks it.

`xpress8k` is the default and CompactGUI's too. `xpress4k` is easiest on the CPU, `lzx` is smallest and slowest.

## Limits
- **Not for DirectStorage games** (`dstorage.dll` in the folder): refused, as CompactGUI's author advises.
- Many modern games are packed already and gain next to nothing. Old, indie and Unity games often gain a lot.
- A game update writes normal files again. Run it once more after a big patch. CompactGUI can do that by itself in the
  background, and is the one to install if the user wants a window: `winget install CompactGUI`.
- Undo needs the saved space to be free again. NTFS drives only.
