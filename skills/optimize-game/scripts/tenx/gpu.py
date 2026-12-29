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


def _title(label: str, detail: bool, parts: bool = False) -> str:
    """`parts`: also say which part of a shared picture is drawn. Not in the price list: the parts of a shadow map move with the camera, and
    one step would fall into dozens of names."""
    kind, shader, size = (label.split("|") + ["", "", ""])[:3]
    if detail:
        return f"{kind} {shader}"
    if kind == "draw":  # many shaders draw into one target: the target is the step
        m = re.match(r"(\d+x\d+) targets(\d+) fmt\d+ depth(\d+)(?: at (\d+),(\d+) (\d+)x(\d+))?", size)
        if parts and m and m[6] and int(m[6]):
            return f"draw into {m[1]}, part at {m[4]},{m[5]}" + (", depth only" if m[2] == "0" else "")
        if m:
            return f"draw into {m[1]}" + (", depth only" if m[2] == "0" else f", {m[2]} target" + "s" * (m[2] != "1"))
    return f"{kind} {shader}".strip()


def read(name: str, start: float = 0, end: float = 1e9, detail: bool = False, only: str = "", trial: int | None = None, during: list | None = None) -> dict:
    """Average per frame between two times (seconds after the first picture), for each side of a flip. `trial`: only that experiment of the
    lab; without it, only what ran while no experiment did. `during`: only these pieces, [from, to] in seconds since the trial began."""
    keys: dict[int, tuple[int, str]] = {}
    sums: dict = defaultdict(lambda: defaultdict(lambda: [0.0, 0, 0.0]))
    sides: dict = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    use, last, lost, now, wanted, began, first = False, 0.0, [], 0, trial or 0, None, None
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
                if use and during is not None:
                    first = last if first is None else first
                    use = any(a <= last - first < b for a, b in during)
                if use:
                    began = last if began is None else began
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
            if s not in sides:
                continue  # handed in between two experiments: no whole frame belongs to that side
            for i in range(3):
                rows[QUEUE[queue], _title(label, detail)][s][i] += x[i] / sides[s][0]
    return {
        "seconds": last, "began": began, "lost": lost[-1] - lost[0],
        "sides": [{"side": "ABCDEF"[s], "frames": int(v[0]), "fps": round(v[0] / v[3] * 1e6, 1), "graphics_ms": round(v[1] / v[0] / 1000, 2),
                   "compute_ms": round(v[2] / v[0] / 1000, 2)} for s, v in sorted(sides.items())],
        "steps": sorted(({"queue": q, "step": n, "ms": [round(by[s][0] / 1000, 3) for s in order], "commands": [round(by[s][1]) for s in order],
                          "triangles": [round(by[s][2]) for s in order]} for (q, n), by in rows.items()), key=lambda r: -max(r["ms"])),
    }


def timeline(name: str, trial: int, part: float) -> list[dict]:
    """The trial in pieces of `part` seconds: what every step cost in each of them, in ms per frame. One pass, also over an hour of play."""
    keys: dict[int, str] = {}
    out: list[dict] = []
    now, first, cur = 0, None, None
    for line in _file(name).read_text("utf-8", "replace").splitlines():
        t = line.split(" ", 3) if line[:1] == "K" else line.split()
        try:
            if t[0] == "K":
                keys[int(t[1])] = t[3]
            elif t[0] == "X":
                now, cur = int(t[1]), None
            elif t[0] == "S":
                cur = None
                if now == trial:
                    first = float(t[1]) if first is None else first
                    i = int((float(t[1]) - first) / part)
                    while len(out) <= i:
                        out.append({"frames": 0, "steps": defaultdict(float)})
                    cur = out[i]
                    cur["frames"] += int(t[2])
            elif t[0] == "T" and cur:
                cur["steps"][int(t[1])] += float(t[2]) / 1000
        except (IndexError, ValueError):
            continue
    for p in out:
        by: dict = defaultdict(float)
        for k, ms in p["steps"].items():
            by[_title(keys.get(k, "?"), True)] += ms / max(1, p["frames"])
        p["steps"] = dict(by)
    return out


def drawn(r: dict, most: int = 40) -> dict[str, float]:
    """What a run drew, for `mix`: its dearest steps and their share of the card's work."""
    return shares({s["step"]: s["ms"][0] for s in r["steps"]}, most)


def shares(steps: dict[str, float], most: int = 40) -> dict[str, float]:
    total = sum(steps.values())
    return {k: round(v / total, 4) for k, v in sorted(steps.items(), key=lambda x: -x[1])[:most]} if total else {}


def mix(a: dict[str, float], b: dict[str, float]) -> dict:
    """How much of the card's work is the same work? 1 = the same steps in the same proportions. A benchmark with an effect that the game never
    draws shows up here, also when both happen to run at the same frame rate."""
    size = (sum(a.values()) + sum(b.values())) / 2
    both = sum(min(a.get(k, 0), b.get(k, 0)) for k in {*a, *b})

    def only(x, y):
        return sorted(((k, round(v, 3)) for k, v in x.items() if v >= 0.02 and y.get(k, 0) < v / 10), key=lambda t: -t[1])[:8]
    return {"same": round(both / size, 2) if size else 0.0, "only_a": only(a, b), "only_b": only(b, a)}


def frame(name: str, start: float = 0, end: float = 1e9) -> dict:
    """One whole frame in order, both queues on one clock: what runs when, where a queue stands still, and what it then waited for.
    The price list cannot show that: a step on the longer path costs its full time, one beside it may cost nothing."""
    keys: dict[int, str] = {}
    frames: dict[int, dict[int, list]] = {}
    now, seen, cur = 0, 0.0, 0
    for line in _file(name).read_text("utf-8", "replace").splitlines():
        t = line.split(" ", 3) if line[:1] == "K" else line.split()
        try:
            if t[0] == "K":
                keys[int(t[1])] = t[3]
            elif t[0] == "X":
                now = int(t[1])
            elif t[0] == "S":
                seen = float(t[1])
            elif t[0] == "Q" and len(t) == 8 and not now and start <= seen < end:
                cur = int(t[1])
                frames.setdefault(cur, {0: [], 1: []})[int(t[2])].append((float(t[3]), float(t[4]), int(t[5]), int(t[6]), float(t[7])))
        except (IndexError, ValueError):
            continue
    span = {f: max(x[0] + x[1] for q in by.values() for x in q) - min(x[0] for q in by.values() for x in q) for f, by in frames.items() if by[0]}
    if not span:
        raise Fail("The recording holds no whole frame yet. It writes one every five seconds while the game draws.")
    pick = sorted(span, key=span.get)[len(span) // 2]  # an ordinary frame, not the best or the worst
    begin = min(x[0] for q in frames[pick].values() for x in q)
    out: list[dict] = []
    for q, rows in frames[pick].items():
        mine: list[dict] = []
        for at, us, key, commands, triangles in sorted(rows):
            step, at = _title(keys.get(key, "?"), False, True), (at - begin) / 1000
            last = mine[-1] if mine else None
            if last and at - last["at"] - last["ms"] > 0.04:
                mine.append({"queue": QUEUE[q], "at": last["at"] + last["ms"], "ms": at - last["at"] - last["ms"], "step": "", "commands": 0, "triangles": 0})
                last = None
            if last and last["step"] == step:
                last.update(ms=max(last["ms"], at + us / 1000 - last["at"]), commands=last["commands"] + commands, triangles=last["triangles"] + triangles)
            else:
                mine.append({"queue": QUEUE[q], "at": at, "ms": us / 1000, "step": step, "commands": commands, "triangles": triangles})
        out += mine
    for w in out:
        if not w["step"]:  # the other queue's step that ended just before this one went on is what it waited for
            stop = w["at"] + w["ms"]
            ended = [x for x in out if x["queue"] != w["queue"] and x["step"] and w["at"] < x["at"] + x["ms"] <= stop + 0.02]
            w["waited_for"] = max(ended, key=lambda x: x["at"] + x["ms"])["step"] if ended else ""
    return {"frame": pick, "of": len(span), "ms": round(span[pick] / 1000, 2),
            "steps": [{**x, "at": round(x["at"], 3), "ms": round(x["ms"], 3)} for x in sorted(out, key=lambda x: x["at"])]}


def describe_frame(r: dict, least: float = 0.03) -> str:
    out = [f"One ordinary frame of {r['of']} recorded, {r['ms']} ms from its first step to its last. Left the graphics queue, right the compute queue:"]
    for x in r["steps"]:
        if x["ms"] < least:
            continue
        what = x["step"][:80] if x["step"] else "---- stands still" + (f", until this was done: {x['waited_for'][:50]}" if x["waited_for"] else ": it had no work yet")
        out.append(f"{x['at']:7.2f}  " + (" " * 44 if x["queue"] == "compute" else "") + f"{x['ms']:5.2f} ms  {what}")
    idle = {q: sum(x["ms"] for x in r["steps"] if not x["step"] and x["queue"] == q) for q in QUEUE}
    out.append(f"The graphics queue stood still for {idle['graphics']:.2f} ms, the compute queue for {idle['compute']:.2f} ms. A step counts in full only while "
               "the other queue waits for it; beside longer work it is nearly free.")
    return "\n".join(out)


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
