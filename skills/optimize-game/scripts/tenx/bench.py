"""Frame-time measurement. The rule that matters: no win is claimed that run-to-run noise could explain."""
from __future__ import annotations

import csv
import json
import re
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

from . import Fail, caps, gpu, home

PRESENTMON = {
    "url": "https://github.com/GameTechDev/PresentMon/releases/download/v2.6.1/PresentMon-2.6.1-x64.exe",
    "sha256": "809c339627136cb618b1c702a330045614d90bed42a9a4c74f0d817d8142845a",
}
FRAME = ("msbetweenpresents", "frametime", "msbetweenappstart")
GPU = ("msgpubusy", "gpubusy", "msgpuactive")
CPU = ("mscpubusy", "cpubusy")
MIN_CHANGE = 0.03
MIN_RUNS = 3
METRICS = (("avg_fps", "Average fps", True), ("low1_fps", "1% low fps", True),
           ("low01_fps", "0.1% low fps", True), ("hitches_per_min", "Hitches per minute", False))


def presentmon() -> Path:
    from .github import download
    exe = home() / "bin" / "PresentMon-2.6.1-x64.exe"
    if not exe.is_file():
        download(PRESENTMON["url"], exe, PRESENTMON["sha256"])
    return exe


ACCESS_HELP = """Windows only lets administrators or members of "Performance Log Users" read frame timings.
One-time setup, by the user, in a terminal opened with "Run as administrator":
  net localgroup "Performance Log Users" "%USERNAME%" /add      (in PowerShell: "$env:USERNAME")
Then sign out of Windows and back in. Or start this one command from an administrator terminal.
Without it: with the lab in the game (`fps lab new`), `fps bench run` and `fps lab prove` count the frames themselves, no permission needed.
Anti-cheat in the game, so no lab? Record with CapFrameX or the game's own benchmark and use `fps bench import`."""


def capture(process: str, seconds: int, delay: int, out: Path, dog=None, during=None, tick=None) -> None:
    """`dog`: a win.Watchdog; when it finds the game gone or asking something, the recording ends at once.
    `during`: what plays meanwhile, begun one second into the recording."""
    if sys.platform != "win32":
        raise Fail("Live capture is Windows-only. On Linux, log with MangoHud and use `fps bench import`.")
    cmd = [str(presentmon()), "--process_name", process, "--output_file", str(out), "--timed", str(seconds),
           "--terminate_after_timed", "--no_console_stats", "--stop_existing_session", "--session_name", "tenxfps"]
    r, said = None, ""
    if delay:
        cmd += ["--delay", str(delay)]
    if tick:
        cmd.append("--terminate_on_proc_exit")
    try:
        r = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL)
        end = time.time() + seconds + delay + 60
        if during:
            time.sleep(1)
            during()
        while True:
            try:
                said = "".join(x or "" for x in r.communicate(timeout=0.5))
                break
            except subprocess.TimeoutExpired:
                if tick and tick():
                    subprocess.run([str(presentmon()), "--terminate_existing_session", "--session_name", "tenxfps"],
                                   capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
                    tick = None
                if dog:
                    dog.check()
                if time.time() > end:
                    raise
    except BaseException as e:  # a killed PresentMon leaves its Windows trace running, also after Ctrl+C
        if isinstance(r, subprocess.Popen):
            r.kill()
        subprocess.run([str(presentmon()), "--terminate_existing_session", "--session_name", "tenxfps"],
                       capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        out.unlink(missing_ok=True)
        if isinstance(e, subprocess.TimeoutExpired):
            raise Fail("PresentMon did not finish. The recording was stopped and thrown away.") from e
        raise
    text = said
    if "access denied" in text.lower() or "access is denied" in text.lower():
        raise Fail(ACCESS_HELP)
    if not out.is_file():
        raise Fail(f"No frames recorded for {process}. Is the game running, in the foreground and rendering? "
                   + text.strip()[-300:])


def _column(header: list[str], names: tuple[str, ...]) -> int | None:
    low = [re.sub(r"[^a-z0-9]", "", h.lower()) for h in header]
    return next((low.index(n) for n in names if n in low), None)


def _num(row, i):
    try:
        return float(row[i])
    except (TypeError, ValueError, IndexError):
        return None


def samples(path: Path, process: str | None = None) -> tuple[list, int]:
    """Application frames from the busiest swap chain, plus the count filtered out."""
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        rows = [r for r in csv.reader(f) if r and not r[0].startswith("//")]
    head = next((i for i, r in enumerate(rows[:20]) if _column(r, FRAME) is not None), None)
    if head is None:
        raise Fail(f"{path.name}: no frame-time column found. Expected a PresentMon, CapFrameX or MangoHud CSV.")
    header, body = rows[head], rows[head + 1:]
    app, chain, kind = (_column(header, (n,)) for n in ("application", "swapchainaddress", "frametype"))
    if process and app is not None:
        body = [r for r in body if len(r) > app and r[app].lower() == process.lower()]
    generated = 0
    if kind is not None:
        real = [r for r in body if len(r) > kind and r[kind].lower() in ("application", "unspecified", "na", "")]
        generated, body = len(body) - len(real), real
    if chain is not None and body:  # keep the swap chain the game renders to, not a launcher's or overlay's
        chains = [r[chain] for r in body if len(r) > chain]
        busiest = max(set(chains), key=chains.count)
        body = [r for r in body if len(r) > chain and r[chain] == busiest]
    fi, gi, ci = _column(header, FRAME), _column(header, GPU), _column(header, CPU)
    keep = [(ft, _num(r, gi), _num(r, ci)) for r in body if (ft := _num(r, fi)) and ft > 0]
    if len(keep) < 100:
        raise Fail(f"{path.name}: only {len(keep)} frames. Record at least 30 seconds of real gameplay.")
    return keep, generated


def load(path: Path, process: str | None = None) -> dict:
    """Metrics from a PresentMon (1.x or 2.x), CapFrameX or MangoHud CSV."""
    keep, generated = samples(path, process)
    return {**metrics([k[0] for k in keep], [k[1] for k in keep], [k[2] for k in keep]),
            "generated_frames_ignored": generated}


def load_all(path: Path, process: str | None = None) -> list[dict]:
    """One result per run. 4A's benchmark (Metro) keeps all passes in one XML file, in microseconds."""
    head = path.read_bytes()[:400]
    if b"<benchmark_results" not in head:
        return [load(path, process)]
    text = path.read_text("utf-8", "replace")
    runs = [[int(x) / 1000 for x in re.findall(r"<unsignedInt>(\d+)<", part)] for part in text.split("<_delta_frames>")[1:]]
    return [metrics([x for x in r if x > 0]) for r in runs if len(r) >= 100]


def low(frames: list[float], share: float) -> float:
    """fps of the average frame among the slowest `share` of frames."""
    worst = sorted(frames, reverse=True)[:max(1, round(len(frames) * share))]
    return 1000 / st.fmean(worst)


def metrics(ft: list[float], gpu=None, cpu=None) -> dict:
    total = sum(ft)
    hitches, window, spots, at = 0, [], [], 0.0
    for f in ft:
        at += f
        if len(window) >= 15:
            mid = st.median(window)
            hitches += f > 2 * mid and f - mid > 8
            if f > 1.8 * mid and f - mid > 8:
                spots.append([round(at / 1000, 1), round(f), round(mid)])
        window = (window + [f])[-31:]
    out = {"frames": len(ft), "seconds": round(total / 1000, 1), "avg_fps": round(len(ft) * 1000 / total, 1),
           "low1_fps": round(low(ft, 0.01), 1), "low01_fps": round(low(ft, 0.001), 1),
           "p99_ms": round(sorted(ft)[min(len(ft) - 1, int(len(ft) * 0.99))], 2), "worst_ms": round(max(ft), 1),
           "hitches_per_min": round(hitches * 60000 / total, 1)}
    g = [x for x in gpu or [] if x is not None]
    c = [x for x in cpu or [] if x is not None]
    if len(g) > len(ft) / 2:
        gs = sum(g) / total
        cs = sum(c) / total if len(c) > len(ft) / 2 else None
        out["gpu_busy"] = round(min(gs, 1), 2)
        out["cpu_busy"] = round(min(cs, 1), 2) if cs is not None else None
        out["limit"] = ("gpu" if gs >= 0.9 else "unknown" if cs is None else "cpu" if cs >= 0.85 else "cap-or-wait")
    out["spots"] = sorted(spots, key=lambda x: x[2] - x[1])[:60]  # [second, ms, usual ms]
    out["cap"] = caps.detect(ft, out.get("limit"))
    if out["cap"]:  # a limiter inside the game looks like CPU work, so the steady rate decides
        out["limit"] = "cap-or-wait"
    return out


LIMITS = {"gpu": "GPU-bound: the graphics card is the limit. Resolution, upscaling and graphics settings move this.",
          "cpu": "CPU-bound: the processor (usually one thread) is the limit. Lower resolution will not help; "
                 "engine fixes, draw calls, crowds, physics and draw distance will.",
          "cap-or-wait": "Neither is busy: a frame cap, V-Sync, the display, or the game waiting on something. "
                         "Remove the cap before drawing any conclusion.",
          "unknown": "GPU time was recorded but not CPU time, and the GPU is not the limit."}


def repeated(runs: list[dict], within: float = 0.7) -> list[dict]:
    """Hitches at the same moment in most runs of the same path. Chance does not do that: the game does something there."""
    if len(runs) < 2:
        return []
    out: list[dict] = []
    for t, ms, usual in sorted((s for r in runs for s in r.get("spots", [])), key=lambda s: -s[1]):
        if any(abs(o["at"] - t) <= 2 * within for o in out):
            continue
        hit = [max((s[1] for s in r.get("spots", []) if abs(s[0] - t) <= within), default=None) for r in runs]
        seen = [h for h in hit if h]
        if len(seen) >= max(2, len(runs) * 0.6):
            out.append({"at": t, "ms": seen, "runs": len(runs)})
    return out[:8]


def repeated_text(found: list[dict]) -> list[str]:
    if not found:
        return []
    return ["SAME-SPOT HITCHES: these come back at the same moment, so the game's own code causes them. That is a bug to find, not a "
            "setting to pick:"] + [f"  at {h['at']} s: {', '.join(map(str, h['ms']))} ms ({len(h['ms'])} of {h['runs']} runs)" for h in found] + [
            "  Next: `fps profile` over that moment (references/write-your-own-fix.md)."]


def runs_dir(game: str) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", game.lower()).strip("-") or "game"
    d = home() / "runs" / slug
    d.mkdir(parents=True, exist_ok=True)
    return d


def save(game: str, label: str, m: dict, scene: str | None, installed: list[str] | None = None, trade: bool = False, built_in: bool = False, on: str = "") -> None:
    """`installed`: the changes in the game during this run, so that a comparison can say what it compares. `on`: another machine, if it was not this PC."""
    path = runs_dir(game) / f"{label}.json"
    data = json.loads(path.read_text("utf-8")) if path.is_file() else {"game": game, "label": label, "runs": []}
    if scene and data.get("scene") and scene != data["scene"]:
        raise Fail(f"Label {label!r} was recorded in the scene {data['scene']!r}. Use the same scene or a new label.")
    if data["runs"] and data.get("on", "") != on:
        raise Fail(f"Label {label!r} was recorded on {data.get('on') or 'this PC'}, these runs are from {on or 'this PC'}. Use a new label.")
    data["on"] = on
    data["scene"] = scene or data.get("scene")
    if installed is not None:
        if data["runs"] and "installed" in data and sorted(data["installed"]) != sorted(installed):
            raise Fail(f"Label {label!r} was recorded with {', '.join(data['installed']) or 'nothing'} installed, now it is {', '.join(installed) or 'nothing'}. Use a new label.")
        data["installed"] = installed
    data["trade"], data["built_in"] = trade or data.get("trade", False), built_in or data.get("built_in", False)
    data["runs"].append({**m, "at": time.strftime("%Y-%m-%d %H:%M")})
    path.write_text(json.dumps(data, indent=1), "utf-8")


def read(game: str, label: str) -> dict:
    path = runs_dir(game) / f"{label}.json"
    if not path.is_file():
        have = ", ".join(sorted(p.stem for p in path.parent.glob("*.json"))) or "none"
        raise Fail(f"No runs called {label!r} for this game (have: {have}).")
    return json.loads(path.read_text("utf-8"))


def judge(a: list[float], b: list[float], higher_is_better: bool) -> tuple[str, float]:
    """better / worse / no change / not enough runs.

    With 3 runs each, 'every B run beats every A run' happens by luck 1 time in 20. Below 3 runs nothing is claimed.
    """
    ma, mb = st.fmean(a), st.fmean(b)
    change = (mb - ma) / ma if ma else (0.0 if mb == ma else float("inf"))
    if min(len(a), len(b)) < MIN_RUNS:
        return "not enough runs", change
    apart = min(b) > max(a) or max(b) < min(a)
    if not apart or abs(change) < MIN_CHANGE:
        return "no change", change
    return ("better" if (change > 0) == higher_is_better else "worse"), change


OTHER, HALF = 0.6, 0.75  # gpu.mix. Metro Exodus: 0.80 to 0.94 between runs of one way, 0.66 with one dear step cured, 0.05 to 0.2 against a menu


def same_place(game: str, built_in: str, real: str) -> dict:
    """Does the built-in benchmark behave like the real game? Some draw far more, or less, than any level does. The frame rate alone can hide it:
    Alien: Isolation's benchmark ran effects that its own menu does not offer, and a patch gave +44% there and about a third of that in play."""
    a, b = read(game, built_in), read(game, real)
    fa, fb = (st.fmean(r["avg_fps"] for r in x["runs"]) for x in (a, b))
    la, lb = ({r.get("limit") for r in x["runs"]} - {None} for x in (a, b))
    off = fa / fb - 1
    da, db = (_drawn(x["runs"]) for x in (a, b))
    mix = gpu.mix(da, db) if da and db else None
    ok = abs(off) <= 0.1 and (not la or not lb or la == lb) and (not mix or mix["same"] >= OTHER)
    return {"built_in": built_in, "real": real, "fps": [round(fa, 1), round(fb, 1)], "limit": [sorted(la), sorted(lb)], "off": round(off, 3), "drawn": mix, "ok": ok}


def _drawn(runs: list[dict]) -> dict[str, float]:
    """What these runs drew, on average. Only runs with the graphics timer know."""
    know = [r["drawn"] for r in runs if r.get("drawn")]
    return {k: st.fmean(d.get(k, 0) for d in know) for k in {k for d in know for k in d}}


def describe_same(r: dict) -> list[str]:
    L = [f"Built-in benchmark {r['fps'][0]} fps ({', '.join(r['limit'][0]) or 'limit unknown'}), real game {r['fps'][1]} fps ({', '.join(r['limit'][1]) or 'limit unknown'}): {r['off']:+.0%}."]
    if m := r["drawn"]:
        L.append(f"What the card draws is {m['same']:.0%} the same work" + (": ANOTHER PICTURE." if m["same"] < OTHER else ", so some of it differs:" if m["same"] < HALF else "."))
        for who, steps in (("the benchmark", m["only_a"]), ("the real game", m["only_b"])):
            L += [f"  only in {who}: {share:.0%} of its time, {name[:90]}" for name, share in steps]
    else:
        L.append("Not known: whether both draw the same. That takes the lab with its graphics timer in the game during both. Same settings on both sides? A benchmark may bring its own.")
    L.append("Close enough: use the benchmark, and check the final result once in the real spot." if r["ok"] else
             "NOT THE SAME WORK. Do not tune for this benchmark: it does something the real game does not. Make your own from real play (`fps scene`, references/own-benchmark.md), and measure with that.")
    return L


def _power(a: list[dict], b: list[dict]) -> list[dict]:
    """Watts, and energy for one frame. Apart from the other rows: fewer watts are no speed, and from one start of a game to the next they vary a lot."""
    def of(runs, what):
        out = []
        for r in runs:
            load = r.get("load") or {}
            w = load.get("watts") or (load.get("gpu") or {}).get("watts")
            if w and r["avg_fps"]:
                out.append(w if what == "w" else 1000 * w / r["avg_fps"])
        return out if len(out) == len(runs) else []
    both = all((r.get("load") or {}).get("watts") for r in a + b)
    if not both and any((r.get("load") or {}).get("watts") for r in a + b):
        return []
    rows = []
    for what, name in (("w", "Watts, card and processor" if both else "Watts, card only"), ("mj", "Millijoules a frame")):
        va, vb = of(a, what), of(b, what)
        if va and vb:
            verdict, change = judge(va, vb, False)
            rows.append({"metric": name, "before": round(st.fmean(va), 1), "after": round(st.fmean(vb), 1), "change": change, "verdict": {"better": "less", "worse": "more"}.get(verdict, verdict)})
    return rows


def compare(game: str, before: str, after: str) -> dict:
    a, b = read(game, before), read(game, after)
    notes = []
    if a.get("scene") != b.get("scene"):
        notes.append(f"Different scenes ({a.get('scene')!r} and {b.get('scene')!r}): these numbers are not comparable.")
    if a.get("on", "") != b.get("on", ""):
        notes.append(f"Two different machines ({a.get('on') or 'this PC'} and {b.get('on') or 'this PC'}): these numbers are not comparable.")
    ia, ib = a.get("installed"), b.get("installed")
    if ia is not None and ib is not None:
        more, less = [x for x in ib if x not in ia], [x for x in ia if x not in ib]
        between = "Between the two: " + ("; ".join([f"+ {x}" for x in more] + [f"- {x}" for x in less]) or "nothing that this tool installed. Something changed by hand? Write it down with `fps manual`.")
        extra = [between] + (["More than one change at once: this does not say which of them did it."] if len(more) + len(less) > 1 else [])
    else:
        extra = []
    rows = []
    for key, name, up in METRICS:
        va, vb = [r[key] for r in a["runs"]], [r[key] for r in b["runs"]]
        verdict, change = judge(va, vb, up)
        rows.append({"metric": name, "before": round(st.fmean(va), 1), "after": round(st.fmean(vb), 1),
                     "change": change, "verdict": verdict if not notes else "not comparable",
                     "range_before": [min(va), max(va)], "range_after": [min(vb), max(vb)]})
    top = max(r["avg_fps"] for x in (a, b) for r in x["runs"])
    for r in (r for x in (a, b) for r in x["runs"] if r.get("cap") and top > 1.05 * r["cap"]):  # one side went past it, so it was none
        r["cap"], r["limit"] = None, "unknown" if r.get("limit") == "cap-or-wait" else r.get("limit")
    la, lb = ({r.get("limit") for r in x["runs"]} - {None} for x in (a, b))
    if "cap-or-wait" in la | lb:
        notes.append("At least one run was held back by a cap or wait. Lift it and record again.")
    capped = {r["cap"] for x in (a, b) for r in x["runs"] if r.get("cap")}
    if capped:
        notes.append(f"Capped at {', '.join(str(c) for c in sorted(capped))} fps: average fps says nothing here. "
                     "Ask the user about the cap (fps kb show beat-the-cap).")
    notes += extra
    power = _power(a["runs"], b["runs"])
    allowed = [{round(w) for r in x["runs"] if (w := ((r.get("load") or {}).get("gpu") or {}).get("watts_allowed"))} for x in (a, b)]
    if all(allowed) and abs(st.fmean(allowed[0]) - st.fmean(allowed[1])) > 0.05 * st.fmean(allowed[0]):
        notes.append(f"NOT THE SAME MACHINE STATE: the card was allowed {st.fmean(allowed[0]):.0f} W before and {st.fmean(allowed[1]):.0f} W after (power plan, charger, the laptop's fan or performance mode). Record both sides in the same mode.")
    if any(((r.get("load") or {}).get("gpu") or {}).get("encoding") for r in a["runs"]) != any(((r.get("load") or {}).get("gpu") or {}).get("encoding") for r in b["runs"]):
        notes.append("Video was recorded or streamed on one side only. Record both sides the same way.")
    if any(r.get("generated_frames_ignored") for x in (a, b) for r in x["runs"]):
        notes.append("Generated frames were left out: these are frames the game really rendered.")
    return {"game": game, "scene": a.get("scene"), "before": before, "after": after, "on": a.get("on", ""), "runs": [len(a["runs"]), len(b["runs"])],
            "rows": rows, "power": power, "limit_before": sorted(la), "limit_after": sorted(lb), "notes": notes}
