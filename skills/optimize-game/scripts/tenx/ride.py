"""More questions to the lab: several ideas in turns while a benchmark or a ride goes on, a shader's output compared byte by byte, and watts."""
from __future__ import annotations

import re
import statistics as st
import time
from pathlib import Path

from . import Fail, gpu, lab, patch, sensors, win

MOST = 5  # ideas at once: one side each, and the game as it is


# --- ideas in turns during something that moves ----------------------------------------------------------------------

def ideas(where: Path, texts: list[str], held: dict) -> tuple[list[dict], list[str], list[str]]:
    """"name: key=2 skip:4096x4096 shader:<hash> 0x1234:f=1,0.5" -> the ideas, the loader's items with a value for each side, and the keys.
    Idea n runs on side n; everything it changes is as in the game on all the others."""
    if not 1 <= len(texts) <= MOST:
        raise Fail(f"One to {MOST} ideas: each needs a side of its own, and more would make every turn too long.")
    out, sides, items, keys = [], len(texts) + 1, {}, []
    for n, text in enumerate(texts, 1):
        m = re.fullmatch(r"([^:=]+):\s+(.+)", text.strip())
        name, words = (m[1].strip(), m[2].split()) if m else (text.strip(), text.split())
        mine, flipped, free = [], [], False
        for w in words:
            kind, _, rest = w.partition(":")
            if kind == "skip" and rest:
                item, free = lab.wishes(where, skip=[rest])[0][0], True
                mine.append((item, "0", "1"))
            elif kind == "shader" and rest:
                mine += [(x, "0", "1") for x in lab.wishes(where, shaders=[rest])[0]]
            elif "0x" in w[:40].lower() and ":" in w:
                item = lab.wishes(where, mem=[w])[0][0].split(" ")
                if len(item) != 5:
                    raise Fail(f"{w!r}: two values, the game's own and yours.")
                mine.append((" ".join(item[:3]), item[3], item[4]))
            else:
                key, _, v = w.partition("=")
                lab.wishes(where, flips=[key])
                keys.append(key)
                mine.append((f"p {key}", str(held.get(key, "0")), v or "1"))
        for item, was, new in mine:
            row = items.setdefault(item, [was] * sides)
            if row[0] != was:
                raise Fail(f"{item}: two ideas give the game's own value differently.")
            row[n] = new
            flipped.append(f"{item} {was} {new}" if item[0] in "pm" else item)
        out.append({"what": name, "flipped": flipped, "free": free, "keys": [x[2:] for x, *_ in mine if x[0] == "p"], "drawn": any(x[0] in "sr" for x, *_ in mine)})
    if len({x["what"].lower() for x in out}) < len(out):
        raise Fail("Two ideas have the same name.")
    if len(items) > 16:
        raise Fail("At most 16 things at once.")
    if sum(x.startswith("s ") for x in items) > 8:
        raise Fail("At most 8 steps can be left out.")
    return out, [f"{k} {' '.join(v)}" for k, v in items.items()], list(dict.fromkeys(keys))


def timed(rows: list[list[str]], number: int, build: str) -> list[tuple]:
    """lab.blocks, with the second in which each one ended (from the loader's heartbeat)."""
    out, now, on = [], 0.0, False
    for r in rows:
        if r[0] == "H":
            now = float(r[1]) / 1000
        elif r[0] == "C":
            on = r[1] == str(number)
        elif on and r[0] == "B" and len(r) == 7 and int(r[1]) == number and r[2] == build:
            out.append((int(r[3]), int(r[4]), float(r[5]), float(r[6]), now))
    return out


def inside(got: list[tuple], sides: int, windows: list[tuple]) -> list[tuple]:
    """Only whole turns that lie inside a played round, with the time since that round began: then "at 20 s" is the same place in every round."""
    out = []
    for i in range(0, len(got) - sides + 1, sides):
        r = got[i:i + sides]
        for a, b in windows:
            if a / 1000 + 1 <= r[0][4] and r[-1][4] <= b / 1000:
                out.append([(*x[:4], x[4] - a / 1000) for x in r])
    return [x for r in sorted(out, key=lambda r: r[0][4]) for x in r]


def by_part(got: list[tuple], sides: int, parts: int) -> list[dict]:
    """The way cut into equal pieces of time, each judged on its own. Rounds stay whole."""
    rounds = [got[i:i + sides] for i in range(0, len(got) - sides + 1, sides)]
    if not rounds or parts < 2:
        return []
    begin, end = rounds[0][0][4], rounds[-1][-1][4]
    long, out = max(1e-6, (end - begin) / parts), []
    for p in range(parts):
        mine = [b for r in rounds if p == min(parts - 1, int((r[0][4] - begin) / long)) for b in r]
        if mine:
            out.append({"at": round(p * long), "sides": lab.judge([b[:4] for b in mine], sides)})
    return out


def _reached(rows: list, number: int, build: str, n: int, idea: dict) -> bool | None:
    """Was anything of this idea reached? None: the lab had no time to say."""
    at = lab._after(rows, number)
    after = rows[at:]
    seen: list[bool] = []
    for k in idea["keys"]:
        first = next((x for x in reversed(rows[:at]) if x[0] == "K" and x[1] == build and x[2] == k), None)
        last = next((x for x in reversed(after) if x[0] in "Zz" and x[1] == build and x[2] == k), None)
        if last:
            seen.append(int(last[5]) > 0 or int(last[4]) > (int(first[4]) if first else 0))
    if idea["drawn"]:
        if last := next((x for x in reversed(after) if x[0] in "Nn" and x[1] == str(number) and len(x) >= 9), None):
            seen.append(int(last[3 + n]) > 0)
    return any(seen) if seen else None


def ride(game: str, texts: list[str], seconds: float = 60, parts: int = 6, every: int = 16, wait: float = 0, focus: bool = True, steps: dict | None = None, play=None, tell=lambda s: None) -> dict:
    """Up to five ideas and the game as it is, in turns of a few frames, while the picture moves. Every idea meets every part of the way.
    `wait`: the game is not running yet; wait this long for it. `steps`: {name of the idea: (step, cure)} for the books.
    `play`: a scene.Driver. Round after round of the same way; what happens between two rounds does not count."""
    s, where = lab.state(game), lab.folder(game)
    plan, items, keys = ideas(where, texts, s["set"])
    if any(x["drawn"] for x in plan) and not s["timer"]:
        raise Fail(lab.NO_TIMER)
    still, sides = lab.holds(s), len(plan) + 1
    if len(items) + len(still) > 16:
        raise Fail("At most 16 things at once, held values included.")
    dll, b = lab.build(where, s["bits"]) if keys or s["set"] else (None, "none")
    lost, silent = patch.unused(where) if keys else ([], [])
    if dead := sorted(set(keys) & set(silent)):
        raise Fail(f"NOT TESTED. \"{', '.join(dead)}\" is only asked for in code that nothing calls ({', '.join(lost[:6])}). Wire it up in install().")
    end = time.time() + wait
    if wait and not win.pids(s["exe"]):
        tell(f"Waiting up to {wait:.0f} s for {s['exe']}.")
    while time.time() < end:
        rows, running = lab.lines(where), win.pids(s["exe"])
        if running and rows and rows[0][0] == "I" and int(rows[0][1]) in running and any(x[0] == "H" and x[3] != "0" for x in rows):
            break
        time.sleep(0.3)
    lab.connect(s, where)
    focus = focus and not lab._ready_to_test(s, where)
    number = max([t["id"] for t in s["tries"]] + [s.get("last", 0)]) + 1
    lab.keep(game, {**lab.state(game), "last": number + len(plan) - 1})
    over = ""
    try:
        with win.Watchdog(s["exe"], focus) as dog:
            lab.push(where, number, items + still, dll, s["set"], every=every)
            try:
                lab._wait(where, dog, lambda r: next((x for x in r if x[0] == "C" and x[1] == str(number) and x[2] == b), None), 15, f"The lab in the game does not answer. See lab.log and lab.txt in {where}")
                rows = lab.lines(where)
                wrong = [f"{x[2]} cannot be reached" for x in rows if x[0] == "U" and x[1] == str(number)] + [f"shader {x[2]}: not in the game now, or refused" for x in rows if x[0] == "R" and x[1] == str(number) and int(x[3]) <= 0]
                if wrong:
                    raise Fail("NOT TESTED. " + "; ".join(wrong))
                tell(f"{len(plan)} ideas in turns for up to {seconds:.0f} s, or until the game ends.")
                play.loop(seconds) if play else dog.sleep(seconds)
            except Fail:
                if win.pids(s["exe"]) or len(timed(lab.lines(where), number, b)) < 6 * sides:
                    raise
                over = "The game ended during the ride. What was measured until then counts. That was no benchmark that ends by itself? Then it crashed: `fps crash`."
    finally:
        lab.push(where, 0, [], dll, s["set"])
    if not over:
        time.sleep(1)  # the last words of the experiment
    rows = lab.lines(where)
    got = timed(rows, number, b)
    if play:
        got = inside(got, sides, play.windows)
    table = lab.judge([x[:4] for x in got], sides)
    if table[0]["rounds"] < 2:
        raise Fail(f"Only {len(got)} blocks: too few frames. Paused, or in a loading screen?")
    pieces = by_part(got, sides, parts)
    out = {"id": number, "seconds": round(got[-1][4] - got[0][4], 1), "build": b, "sides": table, "parts": pieces, "note": over, "ideas": []}
    s = lab.state(game)
    for n, idea in enumerate(plan, 1):
        reached, row = _reached(rows, number, b, n, idea), table[n]
        step, cure = (steps or {}).get(idea["what"], ("", ""))
        notes = [] if reached is not None else ["The lab could not say whether this idea's code was reached."]
        if reached is False:
            notes = ["NEVER RUN: nothing of this idea was reached. This says nothing about it."]
        t = {"id": number + n - 1, "what": idea["what"], "step": step, "cure": cure, "free": idea["free"], "whole": False, "flipped": idea["flipped"], "build": b, "seconds": out["seconds"],
             "sides": [table[0], {**row, "side": "B"}], "at": time.strftime("%Y-%m-%d %H:%M"), "notes": notes, "verdict": "never run" if reached is False else row["verdict"], "gain": row["gain"], "best": "B",
             "ride": True, "parts": [{"at": p["at"], "gain": p["sides"][n]["gain"], "verdict": p["sides"][n]["verdict"]} for p in pieces]}
        s["tries"].append(t)
        out["ideas"].append(t)
    if s["timer"]:
        try:
            out["gpu"] = gpu.read(str(where / "gpu-steps.txt"), trial=number)
        except Fail:
            pass
    lab.keep(game, s)
    return out


def describe(r: dict) -> str:
    L = [f"{r['seconds']:.0f} s on the way, {r['sides'][0]['rounds']} rounds. The game as it is: {r['sides'][0]['fps']} fps, {r['sides'][0]['ms']} ms."]
    for t in r["ideas"]:
        b = t["sides"][1]
        saved = r["sides"][0]["ms"] - r["sides"][0]["ms"] / (1 + t["gain"])
        L.append(f"  try {t['id']}  {t['gain']:+6.1%} (give or take {2 * b['error']:.1%}, {saved:+.2f} ms a frame)  {t['verdict'].upper():<9} {'IF FREE: ' if t['free'] else ''}{t['what']}")
        if t["parts"]:
            L.append("      by part of the way: " + "  ".join(f"{p['at']}s {p['gain']:+.0%}" + ("" if p["verdict"] in ("faster", "slower") else "?" if p["verdict"] != "nothing" else "") for p in t["parts"]))
        L += [f"      ! {x}" for x in t["notes"]]
    L += [r["note"]] if r["note"] else []
    return "\n".join(L + ["EXPLORED, not proven: the proof is 3 whole runs a side. Gains of ideas that touch the same step do not add up; ride once more with all winners as one idea."])


# --- does my shader draw the same? -----------------------------------------------------------------------------------

def weigh(rows: list[list[str]], number: int) -> dict:
    """The `V` lines of one comparison. Two controls come first: a draw that changes nothing makes any two shaders look alike, and a draw that
    differs from itself makes any two look different."""
    v = [x for x in rows if x[0] == "V" and x[1] == str(number)]
    if cannot := next((x for x in v if x[3] == "cannot"), None):
        return {"verdict": "cannot", "why": " ".join(cannot[4:]), "draws": 0, "useful": 0, "outputs": []}
    out: dict = {}
    draws: dict = {}
    for x in v:
        if len(x) != 13:
            continue
        o = out.setdefault((x[4], x[5], x[6], x[7]), {"kind": {"c": "colour", "z": "depth", "u": "buffer or image"}[x[4]], "size": f"{x[5]}x{x[6]}", "format": int(x[7]), "all": 0, "touched": 0, "unsteady": 0, "differs": 0, "worst": 0.0})
        for k, i in (("all", 8), ("touched", 9), ("unsteady", 10), ("differs", 11)):
            o[k] += int(x[i])
        w = float(x[12])
        o["worst"] = -1.0 if w < 0 or o["worst"] < 0 else max(o["worst"], w)
        draws[int(x[3])] = draws.get(int(x[3]), 0) + int(x[9])
    outs = list(out.values())
    r = {"draws": len(draws), "useful": sum(v > 0 for v in draws.values()), "outputs": outs}
    if not draws:
        return {**r, "verdict": "not seen", "why": "no draw used this shader while the lab looked"}
    if not r["useful"]:
        return {**r, "verdict": "nothing drawn", "why": "none of these draws changed a single pixel, so any shader would pass"}
    if any(o["unsteady"] for o in outs):
        return {**r, "verdict": "not repeatable", "why": "the game's own shader does not give the same output twice (it reads its own target, a counter or an append buffer)"}
    if any(o["differs"] for o in outs):
        return {**r, "verdict": "different", "why": ""}
    return {**r, "verdict": "identical", "why": ""}


def same(game: str, shader: str, times: int = 12, seconds: float = 30, focus: bool = True) -> dict:
    s, where = lab.state(game), lab.folder(game)
    lab.connect(s, where)
    if lab._timer(s) != "d3d11":
        raise Fail("This comparison is there for Direct3D 11. In Direct3D 12: `fps lab look` for the picture, and `fps rewrite` for a replay of recorded input.")
    h = shader.rpartition(":")[2].lower()
    if not re.fullmatch(r"[0-9a-f]{16}", h) or not (where / "replace" / f"{h}.cso").is_file():
        raise Fail(f"No {h}.cso in {where / 'replace'}. Build yours first: fps shader build ... --source <file.hlsl>")
    focus = focus and not lab._ready_to_test(s, where)
    number = s.get("last", 0) + 1
    lab.keep(game, {**s, "last": number})
    dll = lab.build(where, s["bits"])[0] if s["set"] else None
    try:
        with win.Watchdog(s["exe"], focus) as dog:
            lab.push(where, number, [f"v {h} {times}"] + lab.holds(s), dll, s["set"])
            lab._wait(where, dog, lambda r: next((x for x in r if x[0] == "C" and x[1] == str(number)), None), 15, "The lab in the game does not answer.")
            code = next((int(x[3]) for x in lab.lines(where) if x[0] == "R" and x[1] == str(number)), 0)
            if code <= 0:
                raise Fail("NOT COMPARED. " + {-1: "Its file cannot be read.", -2: "Direct3D refused your shader (see lab.log).", -3: "A vertex shader has no picture of its own. Compare the picture: `fps lab look`."}.get(code, "The game has not made a shader with this hash."))
            end = time.time() + seconds
            while time.time() < end:
                dog.sleep(0.5)
                r = weigh(lab.lines(where), number)
                if r["verdict"] == "cannot" or r["draws"] >= times:
                    break
    finally:
        lab.push(where, 0, [], dll, s["set"])
    r = {"shader": h, "at": time.strftime("%Y-%m-%d %H:%M"), "code": patch.fingerprint(where / "replace" / f"{h}.cso"), **r}
    s = lab.state(game)
    s.setdefault("same", {})[h] = r
    lab.keep(game, s)
    return r


def describe_same(r: dict) -> str:
    head = {"identical": f"IDENTICAL in {r['useful']} draws, byte for byte.", "different": "DIFFERENT."}.get(r["verdict"], f"{r['verdict'].upper()}: {r['why']}. This says NOTHING about your shader.")
    L = [head]
    for o in r["outputs"]:
        part = f"  {o['kind']} {o['size']}, format {o['format']}: these draws changed {o['touched'] / max(1, o['all']):.0%} of it"
        if o["differs"]:
            part += f"; yours differs in {o['differs'] / max(1, o['touched']):.2%} of that" + (f", by {o['worst'] * 255:.2f} of 255 at most" if 0 <= o["worst"] < 1e8 else "")
        L.append(part)
    if r["verdict"] == "identical":
        L.append(f"Only for what was on the screen now ({r['draws']} draws, {r['useful']} of them drew something). Do it again in other places: other lights, other materials, other settings.")
        L.append("Never seen this check fail? Then spoil your shader on purpose once (add 0.01 to its output). It has to say DIFFERENT.")
    if r["verdict"] == "nothing drawn":
        L.append("Go where this step is visible, and do it again.")
    if r["verdict"] == "different" and all(0 <= o["worst"] <= 1.01 / 255 for o in r["outputs"] if o["differs"]):
        L.append("At most one step of an 8-bit picture: rounding. Visually equivalent, not exact. If the user wants exact, find where the order of the arithmetic changed.")
    return "\n".join(L)


# --- watts -----------------------------------------------------------------------------------------------------------

def _during(w: sensors.Watch, a: float, b: float) -> dict:
    def mean(xs):
        return st.fmean(xs) if xs else None
    card = mean([r["power.draw"] for r in w.nv if a <= r["at"] <= b and r.get("power.draw") and r["power.draw"] <= 1.6 * (r.get("enforced.power.limit") or 1e9)])
    cpu = mean([x for r in w.rows if a <= r["at"] <= b and (x := sensors.package(r.get("power") or {}))])
    return {"card": card, "cpu": cpu}


def settle(turns: list[dict]) -> dict:
    """Off and on from neighbouring turns: watts drift with heat for minutes, so a side is only held against the one next to it."""
    out: dict = {"turns": len(turns), "rows": []}
    for k, unit in (("fps", "fps"), ("card", "W, graphics card"), ("cpu", "W, processor"), ("total", "W, both"), ("mj", "mJ a frame")):
        pairs = [(a[k], b[k]) if a["side"] == 0 else (b[k], a[k]) for a, b in zip(turns[::2], turns[1::2]) if a.get(k) and b.get(k)]
        if not pairs:
            continue
        d = [b / a - 1 for a, b in pairs]
        steady = len(d) >= 3 and (min(d) > 0 or max(d) < 0) and abs(st.fmean(d)) >= 0.01
        out["rows"].append({"what": unit, "off": round(st.fmean(a for a, _ in pairs), 1), "on": round(st.fmean(b for _, b in pairs), 1), "change": round(st.fmean(d), 4), "range": [round(min(d), 4), round(max(d), 4)],
                            "verdict": "too few turns" if len(d) < 3 else ("more" if st.fmean(d) > 0 else "less") if steady else "no clear difference"})
    return out


def watts(game: str, turns: int = 8, seconds: float = 10, focus: bool = True, tell=lambda s: None, **wish) -> dict:
    """What a change does to power, in one start of the game: off on on off off on on off. From one start to the next the same game drew 17 and 22 W."""
    s, where = lab.state(game), lab.folder(game)
    lab.connect(s, where)
    items, sides, keys = lab.wishes(where, **wish)
    if sides != 2:
        raise Fail("Two sides here: off and on.")
    if (wish.get("skip") or wish.get("shaders")) and not s["timer"]:
        raise Fail(lab.NO_TIMER)
    focus = focus and not lab._ready_to_test(s, where)
    dll = lab.build(where, s["bits"])[0] if keys or s["set"] else None
    turns, got, number = max(2, turns // 2 * 2), [], s.get("last", 0)
    try:
        with sensors.Watch(0.5) as w, win.Watchdog(s["exe"], focus) as dog:
            for i in range(turns):
                side, number = (i + 1) // 2 % 2, number + 1
                tell(f"Turn {i + 1} of {turns}, {'on' if side else 'off'}")
                lab.push(where, number, items + lab.holds(s), dll, s["set"], hold=side)
                lab._wait(where, dog, lambda r: next((x for x in r if x[0] == "C" and x[1] == str(number)), None), 15, "The lab in the game does not answer.")
                dog.sleep(3)  # clocks and the sensors' own averaging follow slowly
                a = time.time()
                dog.sleep(seconds)
                b = time.time()
                beats = [x for x in lab.lines(where) if x[0] == "H"]
                beats = beats[-max(2, int(seconds)):]
                span = float(beats[-1][1]) - float(beats[0][1]) if len(beats) > 1 else 0
                t = {"side": side, "fps": (int(beats[-1][2]) - int(beats[0][2])) * 1000 / span if span else None, **_during(w, a, b)}
                t["total"] = t["card"] + t["cpu"] if t["card"] and t["cpu"] else None
                t["mj"] = 1000 * (t["total"] or t["card"] or t["cpu"] or 0) / t["fps"] if t["fps"] else None
                got.append(t)
    finally:
        lab.push(where, 0, [], dll, s["set"])
        lab.keep(game, {**lab.state(game), "last": number})
    if not any(t["card"] or t["cpu"] for t in got):
        raise Fail("This PC does not say how much power the card or the processor draws (an NVIDIA card, or Windows 11 with an energy counter in the processor, does).")
    out = settle(got)
    out["capped"] = max(t["fps"] or 0 for t in got) < 1.02 * min(t["fps"] or 1e9 for t in got)
    out["parts"] = "both" if any(t["total"] for t in got) else "card" if any(t["card"] for t in got) else "cpu"
    return out


def describe_watts(r: dict) -> str:
    L = [f"{r['turns']} turns in one start of the game:"]
    L += [f"  {x['off']:8.1f} -> {x['on']:8.1f}  {x['change']:+6.1%}  (from {x['range'][0]:+.1%} to {x['range'][1]:+.1%})  {x['what']}: {x['verdict']}" for x in r["rows"]]
    if r["parts"] != "both":
        L.append(f"Only the {'graphics card' if r['parts'] == 'card' else 'processor'} says its watts here. The other part is not in these numbers.")
    L.append("Both sides ran at the same frame rate, so the watts can be compared directly." if r["capped"] else
             "The frame rates differ, so a faster side may well draw as many watts: compare mJ a frame. For fewer watts at the same speed, cap both sides at one frame rate and do it again.")
    return "\n".join(L)
