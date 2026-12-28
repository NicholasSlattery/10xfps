"""Reads what the graphics timer (templates/gpu-timer.c) wrote: what every graphics step of a frame costs."""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from . import Fail, home

QUEUE = ("graphics", "compute")


def _file(name: str) -> Path:
    p = Path(name)
    p = next((x for x in (p, home() / "gpu" / name / "gpu-steps.txt", home() / "lab" / name / "gpu-steps.txt") if x.is_file()), p)
    if not p.is_file():
        raise Fail(f"No graphics timing called {name!r}. Make one: `patch new \"<game>\" --name {name} --gpu-timer`, build, install, play.")
    return p


def _title(label: str, detail: bool) -> str:
    kind, shader, size = (label.split("|") + ["", "", ""])[:3]
    if detail:
        return f"{kind} {shader}"
    if kind == "draw":  # many shaders draw into one target: the target is the step
        m = re.match(r"(\d+x\d+) targets(\d+) fmt\d+ depth(\d+)(?: at (\d+),(\d+) (\d+)x(\d+))?", size)
        if m and m[6] and int(m[6]):
            return f"draw into {m[1]}, part at {m[4]},{m[5]}" + (", depth only" if m[2] == "0" else "")
        if m:
            return f"draw into {m[1]}" + (", depth only" if m[2] == "0" else f", {m[2]} target" + "s" * (m[2] != "1"))
    return f"{kind} {shader}".strip()


def read(name: str, start: float = 0, end: float = 1e9, detail: bool = False, only: str = "", trial: int | None = None) -> dict:
    """Average per frame between two times (seconds after the first picture), for each side of a flip. `trial`: only that experiment of the
    lab; without it, only what ran while no experiment did."""
    keys: dict[int, tuple[int, str]] = {}
    sums: dict = defaultdict(lambda: defaultdict(lambda: [0.0, 0, 0.0]))
    sides: dict = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    use, last, lost, now, wanted = False, 0.0, [], 0, trial or 0
    for line in _file(name).read_text("utf-8", "replace").splitlines():
        t = line.split(" ", 3) if line[:1] == "K" else line.split()
        try:
            if t[0] == "K":
                keys[int(t[1])] = (int(t[2]), t[3])
            elif t[0] == "X":
                now, use = int(t[1]), False
            elif t[0] == "S":
                last = float(t[1])
                use = start <= last < end and now == wanted
                if use:
                    s = sides[int(t[7])]
                    for i, v in enumerate((t[2], t[3], t[4], t[8])):
                        s[i] += float(v)
                    lost.append(int(t[5]) + int(t[6]))
            elif t[0] == "T" and use:
                x = sums[int(t[1])][int(t[6])]
                x[0] += float(t[2]); x[1] += int(t[4]); x[2] += float(t[5])
        except (IndexError, ValueError):
            continue  # the last line can be half written
    if not sides:
        raise Fail(f"Nothing was timed between {start:g} and {end:g} s; the file has {last:.0f} s.")
    order = sorted(sides)
    rows: dict = defaultdict(lambda: {s: [0.0, 0.0, 0.0] for s in order})
    for k, by in sums.items():
        queue, label = keys.get(k, (0, "?"))
        if only and only not in label:
            continue
        for s, x in by.items():
            for i in range(3):
                rows[QUEUE[queue], _title(label, detail)][s][i] += x[i] / sides[s][0]
    return {
        "seconds": last, "lost": lost[-1] - lost[0],
        "sides": [{"side": "ABCDEF"[s], "frames": int(v[0]), "fps": round(v[0] / v[3] * 1e6, 1), "graphics_ms": round(v[1] / v[0] / 1000, 2),
                   "compute_ms": round(v[2] / v[0] / 1000, 2)} for s, v in sorted(sides.items())],
        "steps": sorted(({"queue": q, "step": n, "ms": [round(by[s][0] / 1000, 3) for s in order], "commands": [round(by[s][1]) for s in order],
                          "triangles": [round(by[s][2]) for s in order]} for (q, n), by in rows.items()), key=lambda r: -max(r["ms"])),
    }


def drawn_at(r: dict) -> str:
    """The size the scene is really drawn at, before an upscaler: where many targets are filled at once."""
    big = [(s["ms"][0], m[1]) for s in r["steps"] if (m := re.match(r"draw into (\d+x\d+), ([3-9]) targets", s["step"]))]
    return max(big)[1] if big else ""


def describe(r: dict, top: int = 20) -> str:
    many = len(r["sides"]) > 1
    out = [(f"side {s['side']}: " if many else "") + f"{s['fps']} fps, graphics queue {s['graphics_ms']} ms, compute queue {s['compute_ms']} ms per frame"
           for s in r["sides"]]
    out.append("The queues run side by side, so do not add them. Milliseconds per frame, commands and million triangles:")
    for s in r["steps"][:top]:
        cells = "  ".join(f"{m:6.2f} ms {c:5} {t / 1e6:6.2f} M" for m, c, t in zip(s["ms"], s["commands"], s["triangles"]))
        out.append(f"  {cells}  {s['queue'][0].upper()} {s['step'][:110]}")
    if r["lost"]:
        out.append(f"{r['lost']} lists or steps did not fit and are missing.")
    return "\n".join(out)
