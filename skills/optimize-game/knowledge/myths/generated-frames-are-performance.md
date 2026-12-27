---
id: generated-frames-are-performance
kind: myth
title: Frame generation counted as a performance win
match: [dll:nvngx_dlssg.dll, dll:libxess_fg.dll]
evidence: untested
checked: 2026-12-27
source: own reasoning, not measured yet: send numbers
---

Generated frames make motion look smoother. The game still thinks and reads input at the rendered rate, minus the
cost of generating. 60 rendered fps shown as 120 responds like 60 or a bit less.

It is a fine thing to offer the user once the real frame rate is about 60 or more. It is never the number to report.
`fps bench` leaves out frames a log marks as generated, but not every log marks them: turn frame generation off to
measure.
