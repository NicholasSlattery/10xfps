"""A recording of real play: every frame's time, what the graphics card drew, load, heat, and small pictures, while the user plays as always.

This is what a benchmark has to live up to. It says where the game is slow in the user's own hands, what is dear there, which places a benchmark of
your own should cover (`fps scene`), and whether the game's built-in benchmark draws the same thing at all. Nothing is changed in the picture, no key is
written down, and it all stays on this PC."""
from __future__ import annotations

import json
import re
import shutil
import statistics as st
import threading
import time
from pathlib import Path

from . import Fail, bench, gpu, hands, home, lab, patch, sensors, win

PART = 5.0  # seconds: long enough for a number, short enough to be one place
LOADING = 1000.0  # ms: a frame that long is a loading screen, no hitch
DEAR = 0.05  # share of the card's work from which on a step deserves a place in the benchmark


def folder(game: str) -> Path:
    return home() / "sessions" / (re.sub(r"[^a-z0-9]+", "-", game.lower()).strip("-") or "game")


def names(game: str) -> list[str]:
    return sorted(p.parent.name for p in folder(game).glob("*/session.json"))


def read(game: str, name: str = "") -> dict:
    there = names(game)
    if not there or (name and name not in there):
        raise Fail(f"No recorded session{' ' + name if name else ''} of {game}. " + (f"There are: {', '.join(there)}" if there else f"Record one while the user plays: fps session record \"{game}\""))
    return json.loads((folder(game) / (name or there[-1]) / "session.json").read_text("utf-8"))


def end(game: str) -> None:
    """From another terminal: enough recorded."""
    folder(game).mkdir(parents=True, exist_ok=True)
    (folder(game) / "stop").write_text("", "utf-8")


def prepare(scan: dict, tell=lambda s: None) -> dict:
    """The recorder into the game. It is the lab's loader without an experiment: it counts frames and reads the graphics card's clock."""
    patch.allowed(scan)
    if lab.active(scan["name"]):
        return {"already": True, "timer": lab._timer(lab.state(scan["name"]))}
    if win.is_running(Path(scan["exe"]).name):
        raise Fail("Close the game first.")
    from . import switch
    timer = "" if switch.installed(scan["name"]) else patch.timer_for(scan, patch.stand_in(scan, None)[1])
    if not timer and patch.timer_for(scan, 64):
        tell("A finished patch is in the game, so the graphics timer stays out: two programs in the same places of Direct3D get in each other's way.")
    lab.recorder_test(patch.stand_in(scan, None)[1], timer, tell)
    r = lab.new(scan, None, timer or False)
    return {"already": False, "timer": r["timer"], "undo": r["undo"], "proxy": r["proxy"]}


# --- recording -------------------------------------------------------------------------------------------------------

def external(game: str, exe: str, minutes: float, tell=lambda s: None) -> dict:
    """Frame times only, for an already running game. No in-game recorder or GPU pass claims."""
    if not win.in_front(exe):
        raise Fail("Bring the running game to the front first.")
    out = folder(game) / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    flag, csv = out.parent / "stop", out / "presentmon.csv"
    flag.unlink(missing_ok=True)
    marks, shots = [], []

    def tick():
        now = time.monotonic() - start
        front = win.in_front(exe)
        marks.append((now, front, front and hands.cursor_shown()))
        if front and (not shots or now - shots[-1][0] >= 20):
            try:
                w, h, raw = win.glance(exe, 640, 360)
                if not win.black(raw):
                    path = out / f"{len(shots):04d}.png"
                    win.png(path, w, h, raw)
                    shots.append((round(now, 1), path.name, []))
            except (Fail, OSError):
                pass
        return flag.is_file()

    try:
        with sensors.Watch() as load:
            tell("Recording with PresentMon. No graphics step timing. Close the game or use session stop to finish.")
            start = time.monotonic()
            bench.capture(exe, max(1, round(minutes * 60)), 0, csv, tick=tick)
        rows, ignored = bench.samples(csv, exe)
        r = digest([row[0] for row in rows], marks, [], shots)
        r.update(game=game, name=out.name, folder=str(out), at=time.strftime("%Y-%m-%d %H:%M"),
                 held=[], load=load.summary(), api="", source="PresentMon", generated_frames_ignored=ignored)
        (out / "session.json").write_text(json.dumps(r), "utf-8")
        return r
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)
        raise
    finally:
        csv.unlink(missing_ok=True)
        flag.unlink(missing_ok=True)

def record(game: str, minutes: float = 60, wait: float = 600, every: float = 20, tell=lambda s: None, stop: threading.Event | None = None) -> dict:
    """Until the game closes, the time is up, or somebody says stop. What was recorded until then counts in every case."""
    s, where = lab.state(game), lab.folder(game)
    flag = folder(game) / "stop"
    flag.unlink(missing_ok=True)

    def over() -> bool:
        return bool(stop and stop.is_set()) or flag.is_file()
    if not win.pids(s["exe"]):
        tell("Waiting for the game. Start it and play as always.")
    until = time.time() + wait
    while True:
        rows, running = lab.lines(where), win.pids(s["exe"])
        if running and rows and rows[0][0] == "I" and int(rows[0][1]) in running and any(x[0] == "H" and x[3] != "0" for x in rows):
            break
        if over():
            raise Fail("Stopped before the game drew a picture. Nothing was recorded.")
        if time.time() > until:
            lab.connect(s, where)  # says what is missing
            raise Fail("The game runs, but the recorder counts no frames in it. Vulkan? Then `fps bench run` with PresentMon is the way.")
        time.sleep(0.5)
    out = folder(game) / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    number = max([t["id"] for t in s["tries"]] + [s.get("last", 0)]) + 1
    lab.keep(game, {**lab.state(game), "last": number})
    dll = lab.build(where, s["bits"])[0] if s["set"] else None
    csv, marks, shots = where / f"frames-{number}.csv", [], []
    lab.push(where, number, lab.holds(s), dll, s["set"], hold=0)
    for _ in range(150):
        if any(x[0] == "C" and x[1] == str(number) for x in lab.lines(where)):
            break
        time.sleep(0.1)
    else:
        lab.push(where, 0, [], dll, s["set"])
        shutil.rmtree(out, ignore_errors=True)
        raise Fail("The recorder in the game does not answer.")
    lab.push(where, number, lab.holds(s), dll, s["set"], hold=0, record=number)
    began, looked = time.time(), 0.0
    tell("Recording. Play as always; close the game or press stop when you are done.")
    try:
        with sensors.Watch() as load:
            while time.time() - began < minutes * 60 and not over() and win.pids(s["exe"]):
                now = time.time() - began
                front = win.in_front(s["exe"])
                marks.append((now, front, front and hands.cursor_shown()))
                if front and now - looked >= every:
                    looked = now
                    try:
                        w, h, raw = win.glance(s["exe"], 640, 360)
                        if not win.black(raw):
                            win.png(out / f"{len(shots):04d}.png", w, h, raw)
                            shots.append((round(now, 1), f"{len(shots):04d}.png", win.grid(w, h, raw)))
                    except (Fail, OSError):
                        pass
                time.sleep(0.5)
    finally:
        lab.push(where, 0, [], dll, s["set"])
        flag.unlink(missing_ok=True)
    tell("Reading the recording…")
    for _ in range(40):
        if not win.pids(s["exe"]) or (csv.is_file() and csv.read_text("utf-8", "replace").rstrip().endswith("// complete")):
            break
        time.sleep(0.1)
    frames = [float(x) for x in csv.read_text("utf-8", "replace").splitlines()[1:] if re.fullmatch(r"\d+\.\d{4}", x)] if csv.is_file() else []
    csv.unlink(missing_ok=True)
    steps = str(where / "gpu-steps.txt") if s["timer"] else ""
    try:
        r = digest(frames, marks, gpu.timeline(steps, number, PART) if steps else [], shots)
    except Fail:
        shutil.rmtree(out, ignore_errors=True)
        raise
    r.update(game=game, name=out.name, folder=str(out), at=time.strftime("%Y-%m-%d %H:%M"), held=lab.held(s, where), load=load.summary(), api=lab._timer(s))
    if steps:
        try:  # what everything cost in play alone, menus and loading left out: this goes into the books
            r["price"] = gpu.read(steps, trial=number, during=[(p["at"], p["at"] + PART) for p in r["parts"] if p["what"] == "play"])
            r["price"]["steps"] = r["price"]["steps"][:60]
        except Fail:
            pass
    (out / "session.json").write_text(json.dumps(r), "utf-8")
    return r


# --- what it says ----------------------------------------------------------------------------------------------------

def digest(frames: list[float], marks: list[tuple], line: list[dict], shots: list[tuple]) -> dict:
    """Pieces of five seconds, each with its speed, what was dear in it, and what it was: play, a menu, loading, or the user was elsewhere."""
    parts, at = [], 0.0
    for f in frames:
        i = int(at // (PART * 1000))
        while len(parts) <= i:
            parts.append([])
        parts[i].append(f)
        at += f
    arrow = [m[2] for m in marks if m[1]]
    always = len(arrow) > 20 and sum(arrow) > 0.9 * len(arrow)  # strategy games show it all the time: then it says nothing
    rows = []
    for i, p in enumerate(parts):
        a = i * PART
        here = [m for m in marks if a <= m[0] < a + PART]
        steps = line[i]["steps"] if i < len(line) else {}
        what = ("loading" if not p or max(p) > LOADING else "away" if here and sum(m[1] for m in here) < 0.8 * len(here) else
                "menu" if here and not always and sum(m[2] for m in here) > len(here) / 2 else "play")
        r = {"at": round(a), "what": what}
        if p:
            m, usual = bench.metrics(p), st.median(p)
            r.update(fps=m["avg_fps"], low1=round(bench.low(p, 0.01), 1), worst_ms=round(max(p), 1), hitches=len([1 for x in p if x > 2 * usual and x - usual > 8]))
        if steps:
            r.update(gpu_ms=round(sum(steps.values()), 2), steps={k: round(v, 3) for k, v in sorted(steps.items(), key=lambda x: -x[1])[:25]})
        if near := min((x for x in shots if a - PART <= x[0] <= a + 2 * PART), key=lambda x: abs(x[0] - a - PART / 2), default=None):
            r["picture"] = near[1]
        rows.append(r)
    play = [f for r, p in zip(rows, parts) if r["what"] == "play" for f in p]
    if len(play) < 100:
        raise Fail("There is no real play in this recording: only menus, loading, or another window in front." if frames else "No frames were recorded.")
    m = bench.metrics(play)
    for k in ("spots", "limit"):
        m.pop(k, None)
    out = {"seconds": round(sum(frames) / 1000), "play_seconds": round(sum(play) / 1000), **{k: m[k] for k in ("avg_fps", "low1_fps", "low01_fps", "hitches_per_min", "cap")}, "parts": rows}
    mine = [r for r in rows if r["what"] == "play" and "steps" in r]
    if mine:
        every: dict = {}
        for r in mine:
            for k, v in r["steps"].items():
                every[k] = every.get(k, 0) + v / len(mine)
        out["drawn"] = gpu.shares(every)
    out["slowest"] = apart(sorted((r for r in rows if r["what"] == "play"), key=lambda r: r["fps"])[:max(1, len(mine or rows) // 4)], 5)
    out["scenes"] = cover(rows, out.get("drawn", {}))
    return out


def apart(rows: list[dict], most: int, gap: float = 20) -> list[int]:
    """The first few that are not the same moment."""
    got: list[int] = []
    for r in rows:
        if len(got) < most and all(abs(r["at"] - x) >= gap for x in got):
            got.append(r["at"])
    return got


def cover(rows: list[dict], drawn: dict[str, float], most: int = 4) -> list[dict]:
    """Which moments should a benchmark of your own contain? The slowest, an ordinary one, and then whatever shows a dear step that the others do not."""
    play = sorted((r for r in rows if r["what"] == "play"), key=lambda r: r["fps"])
    if not play:
        return []
    out = [{"at": play[0]["at"], "why": f"the slowest: {play[0]['fps']} fps"}]
    if len(play) > 5:
        usual = play[len(play) // 2]
        if abs(usual["at"] - play[0]["at"]) >= PART:
            out.append({"at": usual["at"], "why": f"ordinary play: {usual['fps']} fps"})

    def dear(r):
        total = sum(r.get("steps", {}).values())
        return {k: v / total for k, v in r.get("steps", {}).items() if total and v / total >= DEAR}
    seen = {k for x in out for r in play if r["at"] == x["at"] for k in dear(r)}
    while len(out) < most:
        r = max(play, key=lambda r: sum(v for k, v in dear(r).items() if k not in seen))
        new = {k: v for k, v in dear(r).items() if k not in seen}
        if not new:
            break
        name = max(new, key=new.get)
        out.append({"at": r["at"], "why": f"{len(new)} dear steps that the others do not show, such as {name[:70]} ({new[name]:.0%})"})
        seen |= set(new)
    return out


def describe(r: dict) -> str:
    by = {p["at"]: p for p in r["parts"]}

    def picture(at):
        return f"  {Path(r['folder']) / by[at]['picture']}" if by[at].get("picture") else ""

    def clock(at):
        return f"{at // 60}:{at % 60:02d}"
    L = [f"Session {r['name']}: {r['play_seconds'] / 60:.1f} minutes of play in {r['seconds'] / 60:.1f} minutes. {r['avg_fps']} fps, 1% low {r['low1_fps']}, {r['hitches_per_min']} hitches a minute" + (f", capped at {r['cap']}" if r["cap"] else "") + ".",
         sensors.describe(r["load"]), "Slowest places:"]
    for at in r["slowest"]:
        p = by[at]
        L.append(f"  {clock(at)}  {p['fps']} fps, longest frame {p['worst_ms']} ms{picture(at)}")
        L += [f"          {ms:.2f} ms  {k[:90]}" for k, ms in list(p.get("steps", {}).items())[:4]]
    if r["hitches_per_min"] >= 1:
        worst = sorted((p for p in r["parts"] if p["what"] == "play" and p["hitches"]), key=lambda p: -p["worst_ms"])[:5]
        L.append("Hitches at " + ", ".join(f"{clock(p['at'])} ({p['worst_ms']:.0f} ms)" for p in worst))
    L.append("A benchmark of your own should contain (references/own-benchmark.md):")
    L += [f"  {clock(x['at'])}  {x['why']}{picture(x['at'])}" for x in r["scenes"]]
    return "\n".join(L)


def against(game: str, label: str, name: str = "", ranges=()) -> dict:
    """The built-in benchmark, or a scene of your own, against a session of real play."""
    s, b = read(game, name), bench.read(game, label)
    drawn = bench._drawn(b["runs"])
    fps = st.fmean(r["avg_fps"] for r in b["runs"])
    rows = [p for p in s["parts"] if p["what"] == "play"]
    avg, work = s["avg_fps"], s.get("drawn")
    if ranges:
        # An in-engine movie can hide the cursor just like play. Use only full
        # five-second pieces checked against pictures and leave the original intact.
        if any(not 0 <= a < b <= s["seconds"] for a, b in ranges):
            raise Fail("Give start and end seconds inside the recording.")
        rows = [p for p in rows if any(a <= p["at"] and p["at"] + PART <= b for a, b in ranges)]
        if not rows:
            raise Fail("No complete five-second pieces of play in that range.")
        avg = round(st.fmean(p["fps"] for p in rows), 1)
        totals = {}
        for p in rows:
            for key, ms in p.get("steps", {}).items():
                totals[key] = totals.get(key, 0) + ms
        work = gpu.shares(totals) if all(p.get("steps") for p in rows) else None
    play = sorted(p["fps"] for p in rows)
    mix = gpu.mix(drawn, work) if drawn and work else None
    # Compare averages. A single fast five-second slice must not validate an optimistic benchmark.
    return {"label": label, "session": s["name"], "fps": round(fps, 1), "play": [play[len(play) // 20], avg, play[-1 - len(play) // 20]], "drawn": mix,
            "ranges": ranges, "pieces": len(rows),
            "delta_pct": round(100 * (fps - avg) / avg, 1),
            "ok": bool(mix) and mix["same"] >= bench.OTHER and avg * 0.9 <= fps <= avg * 1.1}


def describe_against(r: dict) -> str:
    L = [f"Real play in session {r['session']}: {r['play'][1]} fps, mostly between {r['play'][0]} and {r['play'][2]}. "
         f"{r['label']}: {r['fps']} fps ({r['delta_pct']:+.1f}% vs play)."]
    if r.get("ranges"):
        L.append(f"Estimated from {r['pieces']} complete five-second samples in " +
                 ", ".join(f"{a}-{b}s" for a, b in r["ranges"]) + ".")
    if m := r["drawn"]:
        L.append(f"What the card draws is {m['same']:.0%} the same work.")
        for who, steps in ((r["label"], m["only_a"]), ("real play", m["only_b"])):
            L += [f"  only in {who}: {share:.0%} of its time, {n[:90]}" for n, share in steps]
        L.append("It stands for real play." if r["ok"] else "IT DOES NOT STAND FOR REAL PLAY. Make your own from the places in the session: fps scene record.")
    else:
        L.append("Whether both draw the same is not known: it takes the graphics timer in both.")
    return "\n".join(L)
