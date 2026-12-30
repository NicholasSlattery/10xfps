"""The lab: the game stays open, and ideas are tried inside the same run. A build takes under a second, a verdict about ten.

Two halves. The loader (templates/lab.c) sits in the game as a stand-in DLL; everything else lies in ~/.10xfps/lab/<game>, outside the game:
patch.c (yours), its builds, lab.ini (what to do now) and lab.txt (what came out). Both sides of a comparison see the same place at the same
temperature, which separate launches never do. What comes out here is for exploring; the proof is still 3 runs a side without the lab."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import statistics as st
import sys
import threading
import time
from pathlib import Path

from . import Fail, bench, caps, changes, gpu, home, patch, sensors, win

CURES = {"reuse": "keep last frame's result and refresh parts of it in turns", "half-rate": "every second frame, or half the resolution",
         "skip-hidden": "leave out what is off screen, covered, tiny or far", "cache": "work it out once, until its input changes",
         "rewrite": "a cheaper function or shader with the same result", "replace": "throw the whole step out: another method or library does its job",
         "parallel": "split what one thread does over all cores", "move": "to another thread, to the async compute queue, or to loading time", "batch": "many small jobs as one",
         "no-wait": "take out the lock, the sleep or the wait for the other side"}
BOLD = ("replace", "parallel")  # not a trim: the step is done in another way. UnhobbleX is both
EARLY, SURE, FLOOR = 5.0, 3.0, 0.005  # when to stop early, when to believe it, and what no flip can tell from nothing
SAME_PLACE = 0.8  # win.alike: 53 real pictures of one game gave 0.9 to 1.0 for the same spot, and mostly under 0.75 for another
DRIFT = 0.2  # side A this far from what the last tests here had: something else changed, not your key
NO_TIMER = "Leaving out graphics steps and swapping shaders needs the graphics timer in the lab: Direct3D 12 (64-bit) or Direct3D 11. If the game can use one of them: `fps lab off`, then `fps lab new --timer d3d11`."
KEYS = r'(?:on|amount|detour|patch|setting)\("([^"+]+)"'


def folder(game: str) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", game.lower()).strip("-") or "game"
    return home() / "lab" / slug


def state(game: str) -> dict:
    p = folder(game) / "state.json"
    if not p.is_file():
        raise Fail(f"There is no lab for {game} yet. Make it: fps lab new \"{game}\"")
    return json.loads(p.read_text("utf-8"))


def keep(game: str, s: dict) -> None:
    tmp = folder(game) / "state.tmp"
    tmp.write_text(json.dumps(s, indent=1), "utf-8")
    os.replace(tmp, folder(game) / "state.json")


def _saved(game: str) -> dict:
    p = folder(game) / "state.json"
    return json.loads(p.read_text("utf-8")) if p.is_file() else {}


def tries(game: str) -> list[dict]:
    return _saved(game).get("tries", [])


def active(game: str) -> dict | None:
    """The change that put the lab into the game's folder, if it is still there."""
    p = folder(game) / "state.json"
    if not p.is_file():
        return None
    cid = json.loads(p.read_text("utf-8")).get("change")
    return next((m for m in changes.history() if m["id"] == cid and not m["undone"]), None)


# --- making it -------------------------------------------------------------------------------------------------------

def _timer(s: dict) -> str:
    """The graphics timer in this lab: d3d12, d3d11 or none. Labs from before 0.12 only say True, which was Direct3D 12."""
    return "d3d12" if s.get("timer") is True else s.get("timer") or ""


def _loader(where: Path, scan: dict, proxy: str, bits: int, timer: str, behind: bool = True) -> Path:
    """Everything in `where` that the loader needs, built. Returns its DLL."""
    where.mkdir(parents=True, exist_ok=True)
    patch.forward(where, proxy, bits)
    for x in ("tenx.h", "behind.h"):
        shutil.copyfile(patch.TEMPLATES / x, where / x)
    text = (patch.TEMPLATES / "lab.c").read_text("utf-8").replace("@GAME@", scan["name"]).replace("@PROXY@", proxy)
    (where / "lab.c").write_text(text, "utf-8")
    extra = patch.timer_files(where, scan, proxy, "tenx-lab", timer) if timer else []
    patch.write_ini(where / "loader.ini", patch.timer_ini(where))
    patch.write_ini(where / "tenx-lab.ini", f"; the 10xfps lab. Everything else is in this folder:\n[lab]\nfolder={patch.plain(where)}\n; 1 = keep the game at full speed while another window is in front\nbehind={int(behind)}\n")
    b = patch.fingerprint(where / "lab.c", where / "tenx.h", where / "behind.h", *extra)
    more = {"TENX_TIMER": "", **({"TENX_TIMER11": ""} if timer == "d3d11" else {})} if timer else {}
    return patch.cl(where, "lab.c", f"{proxy}.dll", bits, {"TENX_NAME": '"tenx-lab"', "TENX_BUILD": f'"{b}"', "TENX_LAB": "", **more})


def new(scan: dict, proxy: str | None = None, timer: str | bool | None = None, finished: str | None = None, behind: bool = True) -> dict:
    patch.allowed(scan)
    game, where = scan["name"], folder(scan["name"])
    if active(game):
        raise Fail(f"The lab is in {game} already. Try something: fps lab try \"{game}\" ...")
    if win.is_running(Path(scan["exe"]).name):
        raise Fail("Close the game first. (Let the user do it, or `fps stop`.)")
    text, ini = patch.source(scan, finished)
    proxy, bits = patch.stand_in(scan, proxy)
    if timer is None:
        timer = patch.timer_for(scan, bits)
    timer = _timer({"timer": timer})
    if timer == "d3d12" and bits != 64:
        raise Fail("The Direct3D 12 timer is for 64-bit games.")
    dll = _loader(where, scan, proxy, bits, timer, behind)
    mine = where / "patch.c"
    kept = mine.is_file() and not finished
    if not kept:
        if mine.is_file():
            shutil.copyfile(mine, where / f"patch-before-{time.strftime('%Y%m%d-%H%M%S')}.c")
        mine.write_text(text, "utf-8")
        patch.write_ini(where / "patch.ini", ini)
    old = json.loads((where / "state.json").read_text("utf-8")) if (where / "state.json").is_file() else {}
    s = {"game": game, "exe": Path(scan["exe"]).name, "bits": bits, "proxy": proxy, "timer": timer, "tries": old.get("tries", []), "set": {}, "change": None, "mains": not win.on_battery(),
         **{k: old[k] for k in ("queue", "spot", "ceiling") if k in old}}
    # Your own patch.c from last time goes in from the first moment: some of its keys only count while the game starts.
    push(where, 0, [], build(where, bits)[0] if kept else None, {})
    m = changes.apply(scan, "lab", [str(dll), str(where / "tenx-lab.ini")], [])
    s["change"] = m["id"]
    keep(game, s)
    return {**s, "folder": str(where), "undo": m["id"]}


def build(where: Path, bits: int) -> tuple[Path, str]:
    """The newest build of patch.c. Every build has its own name, because the game keeps the old one open."""
    b = patch.fingerprint(*patch.build_inputs(where))
    dll = where / f"patch-{b}.dll"
    if not dll.is_file():
        patch.compile_patch(where, dll.name, bits, {"TENX_NAME": '"patch"', "TENX_BUILD": f'"{b}"', "TENX_LAB": ""})
        for x in sorted(where.glob("patch-*.dll"), key=lambda p: p.stat().st_mtime)[:-3]:
            try:
                x.unlink()
            except OSError:
                pass  # still loaded
    return dll, b


def source(where: Path) -> str:
    return "\n".join(p.read_text("utf-8", "replace") for p in patch.files(where))


def _told(where: Path) -> list[str]:
    """The keys the loader was told about last time."""
    if not (where / "lab.ini").is_file():
        return []
    out, part = [], ""
    for x in (where / "lab.ini").read_text("utf-8-sig", "replace").splitlines():
        if x.startswith("["):
            part = x.strip()
        elif part == "[patches]" and "=" in x:
            out.append(x.split("=", 1)[0])
        elif part == "[flip]" and x.partition("=")[2].startswith("p "):
            out.append(x.split()[1])
    return list(dict.fromkeys(out))


def push(where: Path, number: int, items: list[str], dll: Path | None, values: dict, hold: int = -1, every: int = 32, settle: int = 8, record: int = 0) -> None:
    """Tell the loader what to do. Written in one go, so it never reads half a file."""
    # A key keeps its last value in the game until it is told another one. What the last test switched on and nobody names now goes off again.
    named = {*values, *(x.split()[1] for x in items if x.startswith("p "))}
    values = {**{k: "0" for k in _told(where) if k not in named}, **values}
    text = f"[lab]\nid={number}\npatch={patch.plain(dll) if dll else ''}\nevery={every}\nsettle={settle}\nhold={hold}\nrecord={record}\n[patches]\n"
    text += "".join(f"{k}={v}\n" for k, v in values.items()) + "[flip]\n" + "".join(f"{i + 1}={x}\n" for i, x in enumerate(items))
    tmp = where / "lab.tmp"
    patch.write_ini(tmp, text)
    for _ in range(40):
        try:
            os.replace(tmp, where / "lab.ini")
            return
        except PermissionError:  # the loader is reading it this moment
            time.sleep(0.05)
    raise Fail("Could not write lab.ini.")


# --- reading it ------------------------------------------------------------------------------------------------------

def lines(where: Path) -> list[list[str]]:
    p = where / "lab.txt"
    if not p.is_file():
        return []
    text = p.read_text("utf-8", "replace")
    return [x.split() for x in text[:text.rfind("\n") + 1].splitlines() if x.strip()]


def blocks(rows: list[list[str]], number: int, build_id: str) -> list[tuple[int, int, float, float]]:
    """(side, frames, ms, longest frame). Only of this experiment and this build: an old result can never pass for a new one."""
    return [(int(r[3]), int(r[4]), float(r[5]), float(r[6])) for r in rows if r[0] == "B" and len(r) == 7 and int(r[1]) == number and r[2] == build_id]


def judge(got: list[tuple], sides: int) -> list[dict]:
    """Each side against A, from neighbouring pairs: what a scene does slowly (heat, clouds, a walk) hits both halves of a pair."""
    rounds = [{b[0]: b for b in got[i:i + sides]} for i in range(0, len(got) - sides + 1, sides)]
    rounds = [r for r in rounds if len(r) == sides]
    out = []
    for s in range(sides):
        mine = [b for b in got if b[0] == s]
        ms, n = sum(b[2] for b in mine), sum(b[1] for b in mine)
        row = {"side": "ABCDEF"[s], "frames": n, "fps": round(n * 1000 / ms, 1) if ms else 0.0, "ms": round(ms / n, 3) if n else 0.0,
               "longest_ms": round(max((b[3] for b in mine), default=0), 1), "rounds": len(rounds)}
        if s:
            d = sorted(math.log((r[0][2] / r[0][1]) / (r[s][2] / r[s][1])) for r in rounds)
            cut = len(d) // 10
            d = d[cut:len(d) - cut] if cut else d  # one hitch says nothing about the change
            mean = st.fmean(d) if d else 0.0
            err = max(st.stdev(d) / math.sqrt(len(d)), 1e-6) if len(d) > 2 else 1.0
            row.update(gain=round(math.exp(mean) - 1, 4), error=round(err, 4), sure=round(abs(mean) / err, 1))
            row["verdict"] = ("too short" if len(d) < 6 else ("faster" if mean > 0 else "slower") if abs(mean) >= FLOOR and abs(mean) >= SURE * err
                              else "nothing" if abs(mean) + 2 * err < 0.015 else "too noisy")
        out.append(row)
    return out


def clear(rows: list[dict], seconds: float) -> bool:
    """Is the answer plain enough to stop early?"""
    b = rows[1:]
    if seconds < 5 or not b or b[0]["rounds"] < 8:
        return False
    return all((r["verdict"] in ("faster", "slower") and r["sure"] >= EARLY) or (r["verdict"] == "nothing" and abs(r["gain"]) + 2 * r["error"] < 0.008) for r in b)


def connect(s: dict, where: Path) -> None:
    """Is the game running, with this lab in it?"""
    running = win.pids(s["exe"])
    if not running:
        raise Fail(f"{s['exe']} is not running. {comeback(s)}")
    rows = lines(where)
    if not rows or rows[0][0] != "I" or int(rows[0][1]) not in running:
        raise Fail("The game runs, but without the lab in it. Was it started before `fps lab new`? Then it has to be started again. If not: "
                   f"does {s['proxy']}.dll lie next to the exe, or does another mod load instead?")


def _wait(where: Path, dog: win.Watchdog, test, seconds: float, why: str):
    end = time.time() + seconds
    while time.time() < end:
        dog.check()
        if (r := test(lines(where))) is not None:
            return r
        time.sleep(0.1)
    raise Fail(why)


def wishes(where: Path, flips=(), mem=(), code=(), skip=(), shaders=()) -> tuple[list[str], int, list[str]]:
    """The command line's wishes in the loader's words, the number of sides, and the keys that need the patch."""
    out, sides, keys = [], 2, []
    src = source(where) if flips else ""
    for x in flips:
        k, _, v = x.partition("=")
        if f'"{k}"' not in src:
            raise Fail(f"patch.c never asks for \"{k}\". Its keys: " + (", ".join(sorted(set(re.findall(KEYS, src)))) or "none yet")
                       + f"\nWrite it in {where / 'patch.c'}")
        v = v.split(",") if v else ["0", "1"]
        out.append(f"p {k} {' '.join(v)}")
        keys.append(k)
        sides = max(sides, len(v))
    for x in mem:
        m = re.fullmatch(r"((?:[\w.\-]+\+)?0x[0-9a-fA-F]+):([fidb])=([-\d.,]+)", x)
        if not m or "," not in m[3]:
            raise Fail(f"{x!r}: write --mem 0x164f280:f=25,12.5 (address in the exe or name.dll+0x..., f/i/d/b, a value per side).")
        out.append(f"m {m[1]} {m[2]} {m[3].replace(',', ' ')}")
        sides = max(sides, m[3].count(",") + 1)
    for x in code:
        m = re.fullmatch(r"((?:[\w.\-]+\+)?0x[0-9a-fA-F]+)=([0-9a-fA-F]{2,32})", x.replace(" ", ""))
        if not m or len(m[2]) % 2:
            raise Fail(f"{x!r}: write --code 0x1234=C3 (address, then the bytes for side B, 16 at most).")
        out.append(f"c {m[1]} - {m[2]}")
    if len(skip) > 8:
        raise Fail("At most 8 steps can be left out at once.")
    mine = sorted(p.stem for p in (where / "replace").glob("*.cso"))
    shaders = list(dict.fromkeys(h for x in shaders for h in (mine if x == "all" else x.split(",")) if h))
    out += ["s " + re.sub(r"^(draw into|draw|compute) ", "", x).replace(" ", "") for x in skip] + [f"r {x}" for x in shaders]
    if not out:
        raise Fail("Nothing to flip: give --flip key, --mem, --code, --skip or --shader.")
    if sides > 6:
        raise Fail("At most 6 sides.")
    return out, sides, keys


def holds(s: dict) -> list[str]:
    """Values in memory that stay the same on both sides: a frozen clock, a fixed time of day."""
    return [f"m {at} {v}" for at, v in s.get("hold", {}).items()]


def _held_as(s: dict) -> str:
    return json.dumps([s["set"], s.get("hold", {})], sort_keys=True)


def drifted(s: dict, fps: float) -> str:
    """Side A is the game as the last tests here saw it. If it suddenly runs at another speed, a verdict says nothing about the idea."""
    before = s.get("base", {}).get(_held_as(s), [])
    usual = st.median(before[-3:]) if before else 0
    if not usual or abs(fps / usual - 1) <= DRIFT:
        return ""
    return (f"Side A ran at {fps:g} fps, the last tests here had {usual:g} with the same things held. Something else changed: another place, a menu or a loading screen, heat, the charger, a window "
            f"over the game, a key that stayed on. Find out what. If this is the right place and the new speed is real: fps lab spot \"{s['game']}\" --here")


def _usual(s: dict, fps: float) -> None:
    s.setdefault("base", {}).setdefault(_held_as(s), []).append(fps)
    s["base"] = {k: v[-5:] for k, v in list(s["base"].items())[-20:]}


def elsewhere(s: dict) -> str:
    """Does the screen show the saved spot? Asked only while the game is in front: otherwise the picture is of another window."""
    if not (s.get("spot") or {}).get("grid") or not win.in_front(s["exe"]):
        return ""
    try:
        same = win.alike(s["spot"]["grid"], win.grid(*win.grab(s["exe"])))
    except (Fail, OSError):
        return ""
    return "" if same >= SAME_PLACE else f"The picture is not the one of the saved spot (likeness {same:.2f}, the same place gives 0.9): {s['spot']['text']}"


def _ready_to_test(s: dict, where: Path) -> bool:
    """Things that make every number wrong. Returns whether the lab keeps the game running behind other windows."""
    if s.get("mains") and win.on_battery():
        raise Fail("NOT TESTED. The charger is out: on battery every number is another one. Ask the user to plug it in.")
    return any(x[0] == "W" for x in lines(where))


def attempt(game: str, what: str, seconds: float = 20, step: str = "", cure: str = "", free: bool = False, tell=lambda s: None, focus: bool = True, whole: bool = False, **wish) -> dict:
    """One idea, start to verdict. `whole`: this key leaves out the entire step, not a part of it."""
    s, where = state(game), folder(game)
    connect(s, where)
    if (wish.get("skip") or wish.get("shaders")) and not s["timer"]:
        raise Fail(NO_TIMER)
    items, sides, keys = wishes(where, **wish)
    focus = focus and not _ready_to_test(s, where)
    dll, b = build(where, s["bits"]) if keys or s["set"] else (None, "none")
    lost, silent = patch.unused(where) if keys else ([], [])
    if dead := sorted({*keys, *s["set"]} & set(silent)):
        raise Fail(f"NOT TESTED. \"{', '.join(dead)}\" is only asked for in code that nothing calls ({', '.join(lost[:6])}). Wire it up in install().")
    free = bool(free or wish.get("skip") or wish.get("code"))
    still = holds(s)
    if len(items) + len(still) > 16:
        raise Fail("At most 16 things at once, held values included.")
    number = max([t["id"] for t in s["tries"]] + [s.get("last", 0)]) + 1
    keep(game, {**s, "last": number})

    def calm():
        push(where, 0, [], dll, s["set"])
    try:
        with win.Watchdog(s["exe"], focus) as dog:
            push(where, number, items + still, dll, s["set"])

            def taken(rows):
                for x in rows:
                    if x[0] == "P" and x[1] == "failed" and dll and dll.name in " ".join(x):
                        raise Fail("The game cannot load the patch: " + " ".join(x[2:]))
                return next((x for x in rows if x[0] == "C" and x[1] == str(number) and x[2] == b), None)
            _wait(where, dog, taken, 15, f"The lab in the game does not answer. See lab.log and lab.txt in {where}")
            log = (where / "patch.log").read_text("utf-8", "replace").splitlines() if keys and (where / "patch.log").is_file() else []
            rows = lines(where)
            wrong = [f"{x[2]} cannot be reached in the game's memory" for x in rows if x[0] == "U" and x[1] == str(number)] + [x for x in log if "NOT active" in x]
            wrong += [f"shader {x[2]}: " + {"-1": f"there is no {x[2]}.cso in {where / 'replace'}", "-2": "Direct3D refused it (see lab.log)"}.get(x[3], "no pipeline uses it")
                      for x in rows if x[0] == "R" and x[1] == str(number) and int(x[3]) <= 0]
            if wrong:
                raise Fail("NOT TESTED. " + "; ".join(wrong))
            tell(f"Flipping for up to {seconds:.0f} s. Build {b}.")
            begin, got, table = time.time(), [], []
            while time.time() - begin < seconds:
                dog.sleep(0.5)
                got = blocks(lines(where), number, b)
                if time.time() - begin > 6 and not got:
                    h = next((x for x in reversed(lines(where)) if x[0] == "H"), None)
                    if h is None or h[3] == "0":
                        raise Fail("The lab counts no frames in this game. Vulkan? Call frame_done() in patch.c from a function that runs once per frame.")
                table = judge(got, sides)
                if clear(table, time.time() - begin):
                    break
            took = time.time() - begin
            calm()
            drawn = wish.get("skip") or wish.get("shaders")
            rows = _wait(where, dog, lambda r: r if (not keys or any(x[0] == "Z" for x in r[_after(r, number):])) and (not drawn or any(x[0] == "N" and x[1] == str(number) for x in r)) else None,
                         8, "The lab did not finish the experiment.")
    except BaseException:
        calm()  # stopped early: the game must not go on flipping
        raise
    if not table or table[0]["rounds"] < 2:
        raise Fail(f"Only {len(got)} blocks in {took:.0f} s: too few frames. Is the game paused, or in a loading screen?")
    out = {"id": number, "what": what, "step": step, "cure": cure, "free": free, "whole": whole, "flipped": items, "build": b, "seconds": round(took, 1), "sides": table,
           "at": time.strftime("%Y-%m-%d %H:%M"), "notes": _notes(rows, number, b, keys, table)}
    best = max(table[1:], key=lambda r: r["gain"])
    out.update(verdict=best["verdict"], gain=best["gain"], best=best["side"])
    s = state(game)
    if any(x.startswith("NEVER RUN") for x in out["notes"]):
        out["verdict"] = "never run"
    elif moved := drifted(s, table[0]["fps"]):
        out["verdict"] = "not comparable"
        out["notes"].append(moved)
    else:
        _usual(s, table[0]["fps"])
    if place := elsewhere(s):
        out["notes"].append(place)
    if lost:
        out["notes"].append(f"Nothing calls {', '.join(lost[:8])}. Forgotten in install()?")
    if s["timer"]:
        try:
            out["gpu"] = gpu.read(str(where / "gpu-steps.txt"), trial=number)
        except Fail:
            pass
    s["tries"].append({k: v for k, v in out.items() if k != "gpu"})
    keep(game, s)
    return out


def _measure(s: dict, where: Path, dog: win.Watchdog, dll: Path | None, items: list[str], side: int, seconds: float, frames: list | None = None, during=None) -> dict:
    """One run: every frame's time while one side is held. The lab counts the frames itself, so Windows' recording permission is not needed.
    `during`: what goes on meanwhile, for example a scene that plays itself. The run is as long as that takes."""
    number = state(s["game"]).get("last", 0) + 1
    keep(s["game"], {**state(s["game"]), "last": number})
    csv = where / f"frames-{number}.csv"

    def ready(rows):
        return next((x for x in rows if x[0] == "C" and x[1] == str(number)), None)
    items = items + holds(s)
    push(where, number, items, dll, s["set"], hold=side)
    _wait(where, dog, ready, 15, "The lab in the game does not answer.")
    dog.sleep(2)
    push(where, number, items, dll, s["set"], hold=side, record=number)
    try:
        with sensors.Watch() as load:
            during() if during else dog.sleep(seconds)
    finally:
        push(where, 0, [], dll, s["set"])
    _wait(where, dog, lambda _: True if csv.is_file() and csv.read_text("utf-8", "replace").rstrip().endswith("// complete") else None, 8, "The lab did not finish the recording.")
    try:
        m = bench.load(csv)
        if frames is not None:
            frames += [float(x) for x in csv.read_text("utf-8").splitlines() if x[:1].isdigit()]
    finally:
        csv.unlink(missing_ok=True)
    if _timer(s) == "d3d12":  # a Direct3D 11 step also counts the moments in which the card waits for the processor
        try:
            g = gpu.read(str(where / "gpu-steps.txt"), trial=number)["sides"][0]
            m["gpu_busy"] = round(min(1.0, g["graphics_ms"] * m["avg_fps"] / 1000), 2)
            if m["gpu_busy"] >= 0.9:
                m["cap"] = None
            m["limit"] = "cap-or-wait" if m["cap"] else "gpu" if m["gpu_busy"] >= 0.9 else "unknown"
        except (Fail, IndexError):
            pass
    if s["timer"]:
        try:
            m["drawn"] = gpu.drawn(gpu.read(str(where / "gpu-steps.txt"), trial=number, detail=True))
        except Fail:
            pass
    m["trial"], m["load"] = number, load.summary()
    return m


def held(s: dict, where: Path) -> list[str]:
    """What the lab adds to the list of installed things, for the books."""
    b = f" (build {build(where, s['bits'])[1]})" if s["set"] else ""
    return ["lab"] + [f"{k}={v}{b}" for k, v in s["set"].items()] + [f"{at} held at {v.split()[1]}" for at, v in s.get("hold", {}).items()]


def run(game: str, seconds: float, delay: float, focus: bool, during=None) -> dict:
    """`bench run` with the lab in the game."""
    s, where = state(game), folder(game)
    connect(s, where)
    dll = build(where, s["bits"])[0] if s["set"] else None
    with win.Watchdog(s["exe"], False) as dog:
        dog.sleep(delay)
        dog.focus = focus
        m = _measure(s, where, dog, dll, [], 0, seconds, during=during)
        m.pop("trial")
        return m


def tour(game: str, seconds: float = 60, part: float = 5, focus: bool = True) -> dict:
    """Ride or walk through the level while the lab writes along: where is it slowest, and what is dear there? A spot picked by hand is often one of the
    good ones, and a cure for it leaves the bad places as they were."""
    s, where = state(game), folder(game)
    connect(s, where)
    focus = focus and not _ready_to_test(s, where)
    dll, shown = build(where, s["bits"])[0] if s["set"] else None, []
    with win.Watchdog(s["exe"], focus) as dog:
        class Eyes:  # the same waiting, with a picture in every part of the way
            check = dog.check

            @staticmethod
            def sleep(n):
                began = time.time()
                while n > 2 * part and len(shown) < int(n / part):
                    dog.sleep(max(0.0, began + (len(shown) + 0.5) * part - time.time()))
                    try:
                        shown.append(win.grab(s["exe"]) if win.in_front(s["exe"]) and len(shown) < 40 else None)
                    except Fail:
                        shown.append(None)
                dog.sleep(max(0.0, began + n - time.time()))
        frames: list[float] = []
        m = _measure(s, where, Eyes, dll, [], 0, seconds, frames)
    parts, at = [], 0.0
    for f in frames:
        i = int(at // (part * 1000))
        while len(parts) <= i:
            parts.append([])
        parts[i].append(f)
        at += f
    if len(parts) > 1 and sum(parts[-1]) < part * 500:
        parts.pop()
    rows = [{"at": round(i * part), "fps": round(len(p) * 1000 / sum(p), 1), "worst_ms": round(max(p), 1)} for i, p in enumerate(parts) if p]
    out = {"avg_fps": m["avg_fps"], "low1_fps": m["low1_fps"], "parts": rows, "worst": [], "at": time.strftime("%Y-%m-%d %H:%M")}
    steps = None
    if s["timer"]:
        try:
            steps = gpu.read(str(where / "gpu-steps.txt"), trial=m["trial"])
        except Fail:
            pass
    usual = {x["step"]: x["ms"][0] for x in steps["steps"]} if steps else {}
    for old in where.glob("tour-*.png"):
        old.unlink()
    for r in sorted(rows, key=lambda r: r["fps"])[:3]:
        w = dict(r)
        if steps:
            try:  # the recording began two seconds after the trial
                here = gpu.read(str(where / "gpu-steps.txt"), steps["began"] + 2 + r["at"], steps["began"] + 2 + r["at"] + part, trial=m["trial"])["steps"]
                w["dear"] = [{"step": x["step"], "ms": x["ms"][0], "more": round(x["ms"][0] - usual.get(x["step"], 0), 2)} for x in here[:6]]
            except Fail:
                pass
        i = int(r["at"] / part)
        if i < len(shown) and shown[i] and not win.black(shown[i][2]):
            p = where / f"tour-{r['at']}s.png"
            win.png(p, *shown[i])
            w["picture"] = str(p)
        out["worst"].append(w)
    s = state(game)
    s["tour"] = out
    keep(game, s)
    return out


def describe_tour(r: dict) -> str:
    L = [f"{r['avg_fps']} fps on the whole way, 1% low {r['low1_fps']}. Every part: " + " ".join(f"{x['at']}s:{x['fps']:.0f}" for x in r["parts"]), "Slowest:"]
    for w in r["worst"]:
        L.append(f"  at {w['at']} s: {w['fps']} fps, longest frame {w['worst_ms']} ms" + (f"  {w['picture']}" if "picture" in w else ""))
        L += [f"      {x['ms']:.2f} ms ({x['more']:+.2f} against the whole way)  {x['step'][:90]}" for x in w.get("dear", [])]
    return "\n".join(L + ["Work where it is slowest: let the user go there, and save it with `fps lab spot`. Prove the result there and in one more place."])


def prove(game: str, name: str, runs: int, seconds: float, installed: list[str], scene: str, focus: bool = True, tell=lambda s: None, trade: bool = False, everything: bool = False, verify=None, play=None, **wish) -> dict:
    """The 3-run check without a restart: off on on off off on, each a run of its own, judged like any other runs. `everything`: all keys that are
    held against none of them, the number for the whole package. `play`: a scene.Driver, which goes to the start and plays the same way in every run."""
    s, where = state(game), folder(game)
    connect(s, where)
    if everything:
        if not s["set"] and not wish.get("shaders"):
            raise Fail("--everything means all held keys against none, and nothing is held: `fps lab set` first.")
        wish["flips"] = [f"{k}=0,{v}" for k, v in s["set"].items() if float(v)] + [x for x in wish.get("flips") or [] if x.partition("=")[0] not in s["set"]]
        s = {**s, "set": {}}
    if not scene:
        if not s.get("spot"):
            raise Fail("Which place is this? `fps lab spot` saves it, or say it with --scene.")
        if place := elsewhere(s):
            raise Fail(place + "\nGo back there, or name this place with --scene.")
        scene = s["spot"]["text"]
    items, sides, keys = wishes(where, **wish)
    refs = verify(items) if verify else []
    if len(items) + len(holds(s)) > 16:
        raise Fail("At most 16 things at once, held values included.")
    focus = focus and not _ready_to_test(s, where)
    if sides != 2:
        raise Fail("Two sides here: off and on.")
    if wish.get("skip") or wish.get("code"):
        raise Fail("Leaving work out is a question (`lab try`), not a cure: nobody can play like that, so there is nothing to prove. Write the cure in patch.c.")
    if wish.get("shaders") and not s["timer"]:
        raise Fail(NO_TIMER)
    dll, b = build(where, s["bits"]) if keys or s["set"] else (None, "none")
    labels = (f"{name}-off", f"{name}-on")
    if any((bench.runs_dir(game) / f"{x}.json").is_file() for x in labels):
        raise Fail(f"There are runs called {name} already. Take another --name.")
    base = [*installed, *(x for x in held(s, where) if x not in installed)]
    order = [k for i in range(runs) for k in ((0, 1) if i % 2 == 0 else (1, 0))]
    with win.Watchdog(s["exe"], focus) as dog:
        for i, side in enumerate(order):
            tell(f"Run {i + 1} of {len(order)}, {'on' if side else 'off'}: {seconds:.0f} s")
            m = play.measured(lambda during: _measure(s, where, dog, dll, items, side, seconds, during=during)) if play else _measure(s, where, dog, dll, items, side, seconds)
            if i == 0 and (moved := drifted(state(game) if not everything else s, m["avg_fps"])) and not play:
                raise Fail("STOPPED after the first run, nothing was saved. " + moved)
            m.pop("trial")
            if side:
                m.update(fidelity="trade" if trade else "exact" if refs else "visual", replays=refs, whole=everything)
            bench.save(game, labels[side], m, scene, sorted(base + ([f"{x} (build {b})" for x in items] if side else [])), trade and bool(side))
    return bench.compare(game, *labels)


def _after(rows: list, number: int) -> int:
    return next((i for i, x in enumerate(rows) if x[0] == "C" and x[1] == str(number)), len(rows))


def _notes(rows: list, number: int, b: str, keys: list[str], table: list[dict]) -> list[str]:
    out, at = [], _after(rows, number)
    for k in keys:  # a hook that is never reached looks exactly like a cure that does nothing
        before = next((x for x in reversed(rows[:at]) if x[0] == "K" and x[1] == b and x[2] == k), None)
        after = next((x for x in rows[at:] if x[0] == "Z" and x[1] == b and x[2] == k), None)
        if after and int(after[5]) == 0 and int(after[4]) - (int(before[4]) if before else 0) <= 0:
            out.append(f"NEVER RUN: nothing asked for \"{k}\" during the test, so your code was not reached. This says nothing about the idea.")
    if any(x[0] == "N" and x[1] == str(number) and x[2] == "0" for x in rows):
        out.append("NEVER RUN: no graphics step matched, so nothing was left out or swapped. Take the name, the size or the shader hash from `fps gpu <game> --detail`.")
    out += [f"The game wrote its own value back to {x[2]} {x[3]} times; it was overruled each time." for x in rows if x[0] == "F" and x[1] == str(number) and int(x[3]) > 2]
    fps = table[0]["fps"]
    near = min(caps.COMMON, key=lambda c: abs(c - fps))
    if all(r["verdict"] == "nothing" for r in table[1:]) and abs(near - fps) < 0.01 * fps:
        out.append(f"Both sides sit at {near} fps. That looks like a cap: a gain could not show. Lift it, or read the milliseconds of the graphics steps.")
    return out


def describe(r: dict) -> str:
    L = [f"Try {r['id']}: {r['what']}  ({r['seconds']} s, build {r['build']})"]
    for s in r["sides"]:
        L.append(f"  {s['side']}  {s['fps']:7.1f} fps  {s['ms']:7.2f} ms" + (f"  {s['gain']:+.1%} (give or take {2 * s['error']:.1%})  {s['verdict'].upper()}" if "gain" in s else "  as it was"))
    if r.get("gpu"):
        L.append("  Graphics queue: " + ", ".join(f"{x['side']} {x['graphics_ms']} ms" for x in r["gpu"]["sides"]))

        def shift(x):
            return max((abs(m - x["ms"][0]) for m in x["ms"][1:]), default=0)
        L += [f"    {' -> '.join(f'{m:.2f}' for m in x['ms'])} ms  {x['step'][:100]}" for x in sorted(r["gpu"]["steps"], key=shift, reverse=True)[:6] if shift(x) >= 0.05]
    L += ["  ! " + x for x in r["notes"]]
    if r["verdict"] == "never run":
        L.append("NOT TESTED.")
    elif r["verdict"] == "not comparable":
        L.append("NOT COMPARABLE, so no verdict. Nothing goes into the books.")
    elif r["free"]:
        L.append("IF IT WERE FREE: " + (f"{r['gain']:+.1%}. That is the most that doing THIS step cheaper can give. It says nothing about the rest of the game." if r["verdict"] == "faster" else
                                        "nothing, as things are now. Take the next one." if r["verdict"] == "nothing" else f"{r['verdict']}. Try longer, or a calmer spot."))
    elif r["verdict"] in ("faster", "slower"):
        L.append(f"{r['verdict'].upper()} by {abs(r['gain']):.1%} on side {r['best']}. EXPLORED, not proven" + (
            ": check the picture with `fps lab look`, then prove it with `fps lab prove`, in this same start of the game." if r["verdict"] == "faster" else "."))
    else:
        L.append({"nothing": "NO DIFFERENCE.", "too noisy": "TOO NOISY to say. Stand still, or give it more --seconds."}.get(r["verdict"], "TOO SHORT to say."))
    return "\n".join(L)


# --- living with it --------------------------------------------------------------------------------------------------

def status(game: str) -> dict:
    s, where = state(game), folder(game)
    rows, running = lines(where), win.pids(s["exe"])
    inside = bool(rows and rows[0][0] == "I" and int(rows[0][1]) in running)
    beats = [x for x in rows if x[0] == "H"][-2:]
    fps = None
    if inside and len(beats) == 2 and float(beats[1][1]) > float(beats[0][1]):
        fps = round((int(beats[1][2]) - int(beats[0][2])) * 1000 / (float(beats[1][1]) - float(beats[0][1])), 1)
    out = {"game": game, "installed": bool(active(game)), "running": bool(running), "lab_inside": inside, "fps": fps, "build": beats[-1][4] if beats else "none",
           "folder": str(where), "patch": str(where / "patch.c"), "set": s["set"], "tries": len(s["tries"]), "timer": s["timer"], "dialogs": win.dialogs(s["exe"]) if running else []}
    if rows and not running:
        ended = any(x[0] == "E" for x in rows)
        out["last_errors"] = [] if ended else [f"{x[1]} at {x[2]}" for x in rows if x[0] == "X"][-3:]
        out["ended"] = "normally" if ended else "without saying goodbye: it crashed, or was killed"
    return out


def set_values(game: str, pairs: list[str], reset: bool = False) -> dict:
    """Keep a key at a value while playing, to look at it. 0x1234:f=0.001 holds a value in memory during every test, on both sides."""
    s, where = state(game), folder(game)
    if any("=" not in x for x in pairs):
        raise Fail("Write key=value.")
    if reset:
        s["set"], s["hold"] = {}, {}
    for x in pairs:
        if x.lower().startswith("0x") or "+0x" in x.lower():
            m = re.fullmatch(r"((?:[\w.\-]+\+)?0x[0-9a-fA-F]+):([fidb])=(-?[\d.]+)", x)
            if not m:
                raise Fail(f"{x!r}: write 0x164f280:f=0.001")
            s.setdefault("hold", {})[m[1]] = f"{m[2]} {m[3]}"
        else:
            s["set"].update([x.split("=", 1)])
    if not pairs and not reset:  # only asked
        return {"set": s["set"], "hold": s.get("hold", {}), "build": ""}
    keep(game, s)
    dll, b = build(where, s["bits"])
    push(where, 0, [], dll, s["set"])
    return {"set": s["set"], "hold": s.get("hold", {}), "build": b}


def calm(game: str) -> None:
    """Before a start of the game: no half-finished experiment may be waiting in there. What is held stays."""
    s, where = state(game), folder(game)
    try:
        dll = build(where, s["bits"])[0] if s["set"] else None
    except Fail:
        dll = None  # patch.c is half-written: start without it
    push(where, 0, [], dll, s["set"])


# --- the spot: how to get back to the same place after a crash -------------------------------------------------------

def spot(game: str, text: str = "", here: bool = False) -> dict:
    """With text: this is where everything is measured. Without: what was it, and does it look the same now? `here`: yes, this is it, take today's speed."""
    s, where = state(game), folder(game)
    now = status(game)
    if text:
        s["spot"] = {"text": text, "fps": now["fps"], "at": time.strftime("%Y-%m-%d %H:%M")}
        s["base"] = {}
    elif not s.get("spot"):
        raise Fail("No spot saved yet: fps lab spot \"<game>\" \"<which save, where to go, where to stand and look>\"")
    if here:
        s["base"] = {}
    out = {**{k: v for k, v in s["spot"].items() if k != "grid"}, "now_fps": now["fps"], "running": now["running"], "pictures": []}
    if now["running"]:
        name = "spot" if text else "spot-now"
        try:
            win.shots(s["exe"], where, name)
            if win.in_front(s["exe"]):
                view = win.grid(*win.grab(s["exe"]))
                if text or here:
                    s["spot"]["grid"] = view
                elif s["spot"].get("grid"):
                    out["likeness"] = round(win.alike(s["spot"]["grid"], view), 2)
                    out["same"] = out["likeness"] >= SAME_PLACE
        except Fail as e:
            out["no_picture"] = str(e)
    out["pictures"] = [str(p) for x in ("spot", "spot-now") if (p := where / f"{x}-1.png").is_file()]
    keep(game, s)
    return out


def comeback(s: dict) -> str:
    """How to go on after the game closed or crashed."""
    left = len([q for q in s.get("queue", []) if q["state"] == "waiting"])
    L = "Start it with `fps launch`, " + (f"go back to the saved spot ({s['spot']['text']}), check it with `fps lab spot`." if s.get("spot") else "let the user go to the bad spot and stand still there. Then save it with `fps lab spot`.")
    return L + (f" {left} ideas are still in the queue: `fps lab run` goes on where it stopped." if left else "")


# --- the queue: no idea gets lost, the most promising goes first -----------------------------------------------------

def waiting(game: str) -> list[dict]:
    """Ideas nobody tested yet, in the order they will be tested: what may crash last, then by what it could give."""
    s = _saved(game)
    out = [q for q in s.get("queue", []) if q["state"] == "waiting"]
    zero = {_plain(t["step"]) for t in s.get("tries", []) if t["free"] and t["verdict"] == "nothing" and t.get("step") and any(_plain(x[2:]) in _plain(t["step"]) for x in t["flipped"] if x.startswith("s "))}
    for q in out:
        q["worth_now"] = 0.0 if q["step"] and _plain(q["step"]) in zero else q["worth"]
    return sorted(out, key=lambda q: (q["crashes"] > 0, q["risky"], not q["ready"], -q["worth_now"], not q["free"], q["id"]))


def _plain(x: str) -> str:
    return re.sub(r"^(draw into|draw|compute) ", "", x).replace(" ", "").lower()


def add(game: str, what: str, step: str = "", cure: str = "", free: bool = False, worth: float | None = None, price: float | None = None, by: str = "", risky: bool = False, seconds: float = 20, **wish) -> dict:
    """`worth`: what the idea could give, in percent. `price`: the step's share of a frame, for ideas nobody put a number on."""
    s = state(game)
    q = s.setdefault("queue", [])
    wish = {k: v for k, v in wish.items() if v}
    if any(x["what"].lower() == what.lower() for x in q):
        raise Fail("An idea with that name is in the queue already.")
    if wish and not wish.get("flips"):  # keys may still have to be written; everything else must be right now
        items = wishes(folder(game), **wish)[0]
        if t := next((t for t in reversed(s["tries"]) if t["flipped"] == items and t["verdict"] in ("faster", "slower", "nothing")), None):
            raise Fail(f"Try {t['id']} was exactly this: {t['verdict']} ({t['gain']:+.1%}).")
    if worth is None:
        worth = 3.0 if not price else 100 * (1 / (1 - min(0.9, price)) - 1) * (1 if free or cure in BOLD else 0.5)
    q.append({"id": max([x["id"] for x in q], default=0) + 1, "what": what, "step": step, "cure": cure, "free": bool(free or wish.get("skip") or wish.get("code")), "worth": round(worth, 1), "by": by,
              "risky": risky, "seconds": seconds, "wish": wish, "ready": bool(wish), "state": "waiting", "crashes": 0, "note": ""})
    keep(game, s)
    return q[-1]


def mark(game: str, number: int, **new) -> dict:
    s = state(game)
    q = next((x for x in s.get("queue", []) if x["id"] == number), None)
    if not q:
        raise Fail(f"There is no idea {number} in the queue.")
    q.update(new)
    keep(game, s)
    return q


def recover(game: str) -> list[dict]:
    """Ideas that were running when everything ended. The game is gone too: they crashed it, and go to the end. After the second time they are out."""
    s, out = _saved(game), []
    alive = bool(s) and bool(win.pids(s["exe"]))
    for q in s.get("queue", []):
        if q["state"] == "running":
            crashed = q["crashes"] + (not alive)
            out.append(mark(game, q["id"], crashes=crashed, state="crashes the game" if crashed > 1 else "waiting", note="the game closed during it" if not alive else q["note"]))
    return out


def ceiling(game: str, steps: list[str], seconds: float = 12, tell=lambda s: None, focus: bool = True) -> dict:
    """The dearest graphics steps left out, all at once. A wall for these steps, and only for these."""
    r = attempt(game, f"ceiling: {len(steps)} dearest graphics steps left out", seconds, free=True, tell=tell, focus=focus, skip=steps)
    s = state(game)
    s["ceiling"] = {"steps": steps, "fps": r["sides"][1]["fps"], "from": r["sides"][0]["fps"], "verdict": r["verdict"], "at": r["at"]}
    keep(game, s)
    return r


def look(game: str, **wish) -> dict:
    """The same spot with and without the change, judged by Butteraugli. Each side twice, every picture the average of 16: single pictures of a game with
    film grain and moving grass differ more from each other than from the change."""
    from . import look as eyes
    s, where = state(game), folder(game)
    connect(s, where)
    items, _, keys = wishes(where, **wish)
    dll, _ = build(where, s["bits"]) if keys or s["set"] else (None, "")
    out, spot, number = {}, home() / "looks" / f"{time.strftime('%Y%m%d-%H%M%S')}-{where.name}", s.get("last", 0)
    try:
        with win.Watchdog(s["exe"]) as dog:
            for turn, k in enumerate((0, 1, 1, 0)):  # A B B A: a scene that drifts slowly then differs as much without the change
                side = "AB"[k]
                number += 1
                push(where, number, items + holds(s), dll, s["set"], hold=k)
                _wait(where, dog, lambda r: next((x for x in r if x[0] == "C" and x[1] == str(number)), None), 15, "The lab in the game does not answer.")
                dog.sleep(1.5)  # filters that work over time need some frames to settle
                w, h, raw = win.average(s["exe"])
                if win.black(raw):
                    raise Fail("The pictures are black. The game runs in exclusive fullscreen: ask the user to switch it to borderless window.")
                spot.mkdir(parents=True, exist_ok=True)
                p = spot / f"{side}-{turn // 2 + 1}.png"
                win.png(p, w, h, raw)
                out.setdefault(side, []).append(p)
    finally:
        push(where, 0, [], dll, s["set"])
    keep(game, {**state(game), "last": number})
    return {"shots": {k: [str(p) for p in v] for k, v in out.items()}, **eyes.compare(out["A"], out["B"], True)}


def to_patch(scan: dict, name: str, values: dict, shaders: list[str] = ()) -> dict:
    """The lab's code as a DLL of its own, for the 3-run proof and for the user to keep. Without values: what is held now. `shaders`: changed shaders
    from the lab's replace folder that go into the DLL, under the key `shaders`."""
    game = scan["name"]
    s, where, out = state(game), folder(game), home() / "patches" / name
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,30}", name):
        raise Fail("Use a short lower-case name, such as sun-shadow-turns.")
    if out.exists():
        raise Fail(f"{out} exists already.")
    patch.allowed(scan)
    # the lab's own place is free again once the lab is out
    proxy, bits = (s["proxy"], s["bits"]) if active(game) else patch.stand_in(scan, None)
    values = values or dict(s["set"])
    src = source(where)
    keys = sorted(set(re.findall(KEYS, src)) | set(values))
    if missing := [k for k in values if f'"{k}"' not in src]:
        raise Fail(f"patch.c never asks for {', '.join(missing)}.")
    out.mkdir(parents=True)
    patch.forward(out, proxy, bits)
    for x in ("tenx.h", "patch.c"):
        shutil.copyfile(where / x, out / x)
    if (where / "parts").is_dir():
        shutil.copytree(where / "parts", out / "parts")
    if shaders:
        hashes = [x.split()[1] for x in wishes(where, shaders=shaders)[0]]
        if missing := [h for h in hashes if not (where / "replace" / f"{h}.cso").is_file()]:
            shutil.rmtree(out)
            raise Fail(f"No {', '.join(missing)}.cso in {where / 'replace'}.")
        patch.write_shaders(out, [("shaders", h, (where / "replace" / f"{h}.cso").read_bytes()) for h in hashes], api=_timer(s) or "d3d12")
        values, keys = {**values, "shaders": 1}, [*keys, "shaders"]
    patch.write_ini(out / f"{name}.ini", "; 0 = off\n[patches]\n" + "".join(f"{k}={values.get(k, 0)}\n" for k in keys))
    try:
        return patch.build(name)
    except Fail:
        shutil.rmtree(out, ignore_errors=True)
        raise


def off(game: str) -> dict:
    s = state(game)
    if win.is_running(s["exe"]):
        raise Fail("Close the game first: its files are in use.")
    if not (m := active(game)):
        raise Fail(f"The lab is not in {game}.")
    r = changes.undo(m["id"])
    keep(game, {**s, "change": None})
    return r


# --- does the lab itself work on this PC? ----------------------------------------------------------------------------

TOY = r"""
typedef void (__cdecl *Work)(void (*)(void)); static Work real_work;
static void __cdecl my_work(void (*f)(void)) { static unsigned n; if (on("half") && n++ % 2) return; (void)on("nothing"); real_work(f); frame_done(); }
static void ghost(void) { (void)on("ghost"); }
static void install(void) {
    BYTE *at = (BYTE *)GetProcAddress(GetModuleHandleA(NULL), "work");
    detour("+work", at, sizeof(void *) == 8 ? "\x48\x83\xEC\x28\x90" : "\x8B\x44\x24\x04\x90", 5, my_work, &real_work);
    if (!at) ghost();
}
"""


def _print() -> str:
    return patch.fingerprint(*sorted(p for x in ("*.[ch]", "*.cpp") for p in patch.TEMPLATES.glob(x)), *sorted((patch.TEMPLATES / "toy").glob("*.c")))


def tested() -> bool:
    p = home() / "lab" / "selftest.json"
    return p.is_file() and json.loads(p.read_text("utf-8")).get("of") == _print()


def recorder_test(bits: int, timer: str, tell=lambda s: None) -> dict:
    """Half a minute instead of five: is the loader fine in a pretend game of this kind, and does it count its frames? Enough before a recording, in which
    no code of the game is changed. For everything else the full selftest is still due."""
    import subprocess
    kind, done = f"{bits}-{timer or 'none'}", home() / "lab" / "recorder.json"
    said = json.loads(done.read_text("utf-8")) if done.is_file() else {}
    if tested() or said.get(kind) == _print():
        return {"ok": True, "already": True}
    tell("First time on this PC: the recorder is tried on a small pretend game. Half a minute, a small window will show up.")
    src, exe, libs, args = {"d3d12": ("gpu", "tenxgpu.exe", ("user32.lib", "winmm.lib", "d3dcompiler.lib", "dxguid.lib"), ["hw", "0"]),
                            "d3d11": ("gpu11", "tenxgpu11.exe", ("user32.lib", "winmm.lib", "d3d11.lib", "dxguid.lib", "d3dcompiler.lib"), ["hw", "0"])}.get(
                                timer, ("frames", "tenxtoy.exe", ("user32.lib", "gdi32.lib", "winmm.lib"), ["d3d11", "60"]))
    root, name, p = home() / "lab" / f"selftest-{os.getpid()}-r", f"tenx recorder test {os.getpid()}", None
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    try:
        shutil.copyfile(patch.TEMPLATES / "toy" / f"{src}.c", root / f"{src}.c")
        patch.cl(root, f"{src}.c", exe, bits, dll=False, libs=libs)
        new({"name": name, "exe": str(root / exe), "path": str(root), "anticheat": [], "apis": [timer or "d3d11"]}, "winmm", timer or False)
        p = subprocess.Popen([str(root / exe), *args], cwd=root, stdout=subprocess.DEVNULL)
        time.sleep(5)
        s, where = state(name), folder(name)
        connect(s, where)
        with win.Watchdog(s["exe"], False) as dog:
            m = _measure(s, where, dog, None, [], 0, 4)
        if p.poll() is not None or m["frames"] < 60 or (timer and not m.get("drawn")):
            raise Fail(f"The recorder does not work on this PC: {m['frames']} frames counted" + ("" if m.get("drawn") or not timer else ", no graphics steps") + ". Nothing was put into a real game.")
        done.write_text(json.dumps({**said, kind: _print()}), "utf-8")
        return {"ok": True, "fps": m["avg_fps"]}
    finally:
        if p:
            p.kill()
            p.wait()
        for m in [m for m in changes.history() if m["game"] == name]:
            if not m["undone"]:
                changes.undo(m["id"], force=True)
            shutil.rmtree(home() / "changes" / m["id"], ignore_errors=True)
        shutil.rmtree(folder(name), ignore_errors=True)
        shutil.rmtree(root, ignore_errors=True)


def _export(exe: Path, name: str) -> int:
    from .profile import Module

    def nothing(*_):
        raise OSError
    m = Module(exe.name, 0, 1 << 30, nothing)
    m.path = str(exe)
    return next(a for a, x in m.exports() if x == name)


PICTURE = "float4 main(float4 p:SV_Position):SV_Target{float a=0; for(int k=0;k<20;k++) a+=sin(p.x*0.01+k)*cos(p.y*0.02+k); return float4(frac(a),p.x/320,p.y/200,1)%s;}\n"


def _selftest11(game, go, expect, notes: list, procs: list, card: str) -> None:
    """Direct3D 11: prices, steps left out, changed shaders, several ideas in turns, the comparison of a shader's output, and a finished patch."""
    import subprocess
    from . import ride, shader
    name, exe, start = game("gpu11", "tenxgpu11.exe", "d3d11", ("user32.lib", "winmm.lib", "d3d11.lib", "dxguid.lib", "d3dcompiler.lib"), [card, "0"], "d3d11")
    if not start():
        notes.append("The Direct3D 11 test program does not start on this PC: that graphics timer was not tested.")
        return
    where, own = folder(name), f"selftest-{os.getpid()}"
    steps = gpu.read(str(where / "gpu-steps.txt"), detail=True)["steps"]
    work, draws = ([x for x in steps if x["step"].startswith(k)] for k in ("compute", "draw"))
    expect("Direct3D 11: every graphics step has its price", len(work) == 2 and len(draws) == 2 and work[0]["ms"][0] > 2 * work[1]["ms"][0], [x["ms"][0] for x in work + draws])
    dear = work[0]["step"].rsplit(":", 1)[-1]
    t = go(name, "a step that is not there", skip=["1234x567"])
    expect("Direct3D 11: a step that does not exist is noticed", t["verdict"] == "never run", t["verdict"])
    t = go(name, "the dear step left out", skip=[work[0]["step"]])
    expect("Direct3D 11: a step is left out", t["free"] and t["verdict"] == "faster", f"{t['gain']:+.0%}")
    (where / "mine.hlsl").write_text("RWByteAddressBuffer o:register(u0);\n[numthreads(64,1,1)] void main(uint i:SV_DispatchThreadID){o.Store(i*4,i);}\n", "utf-8")
    shader.build(where / "mine.hlsl", dear, "cs_5_0", where / "replace")
    t = go(name, "the dear shader rewritten", shaders=[dear])
    expect("Direct3D 11: a rewritten shader is swapped into the running game", not t["free"] and t["verdict"] == "faster", f"{t['gain']:+.0%}")
    r = ride.ride(name, [f"left out: skip:{dear}", f"rewritten: shader:{dear}", "not there: skip:1234x567"], 12, 3, focus=False)
    said = [x["verdict"] for x in r["ideas"]]
    expect("several ideas in turns, each with its own verdict", said == ["faster", "faster", "never run"] and len(r["parts"]) == 3, said)
    try:
        r = {x["what"]: x for x in ride.watts(name, 4, 3, False, shaders=[dear])["rows"]}
        expect("watts are compared in turns", r["fps"]["change"] > 0.2 and len(r) >= 3, ", ".join(f"{x['off']:g} -> {x['on']:g} {k}" for k, x in r.items()))
    except Fail as e:
        if "does not say how much power" not in str(e):
            raise
        notes.append("This PC does not tell its watts: `lab watts` was not tested, and does not work here.")
    said = {}
    for x in draws:
        h = x["step"].rsplit(":", 1)[-1]
        (where / "mine.hlsl").write_text(PICTURE % "+0.01", "utf-8")
        shader.build(where / "mine.hlsl", h, "ps_5_0", where / "replace")
        said[ride.same(name, h, 4, 10, False)["verdict"]] = h
    expect("a shader that draws something else is noticed, and so is a draw that changes nothing", set(said) == {"different", "nothing drawn"}, list(said))
    if h := said.get("different"):
        (where / "mine.hlsl").write_text(PICTURE % "", "utf-8")
        shader.build(where / "mine.hlsl", h, "ps_5_0", where / "replace")
        r = ride.same(name, h, 4, 10, False)
        expect("a shader that draws the same is called identical", r["verdict"] == "identical", r["verdict"])
    r = ride.same(name, dear, 4, 10, False)
    expect("a compute shader's output is compared too", r["verdict"] == "different", r["verdict"])
    time.sleep(4)
    rest = gpu.read(str(where / "gpu-steps.txt"))
    expect("Direct3D 11: after the experiments the price list goes on", len(rest["steps"]) > 2 and procs[-1].poll() is None, f"{len(rest['steps'])} steps")
    procs[-1].kill()
    procs[-1].wait()
    scanned = {"name": name, "exe": str(exe), "path": str(exe.parent), "anticheat": [], "apis": ["d3d11"]}
    built = to_patch(scanned, own, {}, [dear])
    off(name)
    m = changes.apply(scanned, own, [built["dll"], built["ini"]], [], leaves=[f"{own}.log"])
    procs.append(subprocess.Popen([str(exe), card, "0"], cwd=exe.parent, stdout=subprocess.DEVNULL))
    time.sleep(24)
    log = exe.parent / f"{own}.log"
    said = log.read_text("utf-8", "replace") if log.is_file() else "no log"
    expect("Direct3D 11: a finished patch brings its changed shader along", procs[-1].poll() is None and "shader 1 of 1 in place" in said and "not used yet: none" in said, said.strip().splitlines()[-1])
    procs[-1].kill()
    procs[-1].wait()
    changes.undo(m["id"], force=True)
    shutil.rmtree(home() / "patches" / own, ignore_errors=True)


def _to_front(exe: str) -> None:
    """Only for the pretend games. Windows lets nobody push a window to the front, but a click on it does it."""
    from . import hands
    if win.show(exe):
        return
    with win.real_pixels():
        box = win.place(exe)
        win._user().SetCursorPos(box[0] + box[2] - 40, box[1] + 20)
    h = hands.Hands(exe)
    for up in (0, 1):
        h.do(["b", 0, up])
        time.sleep(0.05)
    time.sleep(0.5)


def _selftest_turns(game, expect, notes: list, procs: list) -> None:
    """A finished patch in the game, the recorder beside it, and the patch switched on and off by its ini while the game runs."""
    import subprocess
    from . import switch
    name, exe, start = game("frames", "tenxtoy.exe", "d3d11", ("user32.lib", "gdi32.lib", "winmm.lib"), ["d3d11", "120"], False)
    own, scanned = f"selftest-{os.getpid()}", {"name": name, "exe": str(exe), "path": str(exe.parent), "anticheat": [], "apis": ["d3d11"]}
    built = to_patch(scanned, own, {"half": 1})
    off(name)
    changes.apply(scanned, own, [built["dll"], built["ini"]], [], leaves=[f"{own}.log"])
    shutil.rmtree(folder(name))
    new(scanned, "dbghelp", False)
    procs.append(subprocess.Popen([str(exe), "d3d11", "120"], cwd=exe.parent, stdout=subprocess.DEVNULL))
    time.sleep(5)
    _to_front(exe.name)
    keys = {k["key"]: k["value"] for k in switch.installed(name)[0]["keys"]}
    old, switch.TURN, switch.SETTLE = (switch.TURN, switch.SETTLE), 4.0, 1.5
    try:
        r = switch.turns(name, 48)
    finally:
        switch.TURN, switch.SETTLE = old
    b = r["sides"][1]
    expect("a finished patch is switched on and off while the game runs, and its gain is seen", b["verdict"] == "faster" and b["gain"] > 0.3, f"{b['gain']:+.0%}, {b['rounds']} pairs")
    expect("afterwards it is as the user had it", {k["key"]: k["value"] for k in switch.installed(name)[0]["keys"]} == keys and keys["half"] == "1", keys)


def _selftest_scene(game, expect, notes: list, procs: list, tell) -> None:
    """Keys, pictures and a session on a pretend game with a menu, a loading screen of random length and a street to walk down."""
    import subprocess
    from . import hands, ride, scene, session
    name, exe, start = game("walk", "tenxwalk.exe", "d3d11", ("user32.lib", "winmm.lib", "dxguid.lib"), [], "d3d11")
    if not start():
        notes.append("The walking game does not start on this PC.")
        return
    _to_front(exe.name)
    expect("the pretend game is in front", win.in_front(exe.name), win.in_front(exe.name))
    way, run = ["wait:1", "key:enter", "wait:3.5"], ["hold:w:3", "look:600:0:1", "hold:w:2"]
    try:
        scene.write(name, exe.name, "street", "the street of the pretend game, walk and look", way, run, ["wait:0.5", "key:esc", "wait:1", "key:enter", "wait:3.5"])
        s = scene.check(name, "street", 4, tell)
        c = s["checked"]
        expect("a scene from steps plays itself four times, the same way", len(c["rounds"]) == 4 and all(r["way"] >= scene.SHARE for r in c["rounds"]), [r["way"] for r in c["rounds"]])
        expect("its frames are counted, and it knows the smallest gain it can prove", c["proves"] and c["proves"] < 0.1, c["proves"])
        expect("the keys of the menu wait for their screen", len(s["back"]["waits"]) >= 1 and len(s["way"]["waits"]) == 1, [len(s[k]["waits"]) for k in ("way", "back")])
        with win.Watchdog(exe.name) as dog, scene.Driver(name, "street", dog.check) as d:
            d.to_start()
            d.hands.play(hands.parse(["key:esc", "wait:0.6", "key:down", "wait:0.3", "key:enter", "wait:0.6"])["events"], 1.8)  # into the options, where that key does something else
            d.at_end = True
            try:
                old, scene.PATIENCE = scene.PATIENCE, 2.0
                d.to_start()
                expect("lost in a menu: noticed, nothing measured", False, "it went on")
            except Fail as e:
                expect("lost in a menu: noticed, nothing measured", "LOST" in str(e), str(e)[:60])
            finally:
                scene.PATIENCE = old
            d.hands.play(hands.parse(["key:back", "wait:0.6"])["events"], 0.8)
        def beside(steps):
            """scene.record in a program of its own, while keys are pressed here: Windows tells only one listener in a program about the keyboard."""
            code = f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r}); from tenx import scene; scene.record({name!r}, {exe.name!r}, 'played', 'the same street, recorded from keys', limit=40)"
            procs.append(subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True))
            time.sleep(2)
            p = hands.parse(steps)
            with hands.Hands(exe.name) as h:
                h.play(p["events"], p["seconds"])
            try:
                return procs[-1].communicate(timeout=5)[1].strip()[-200:]
            except subprocess.TimeoutExpired:
                return "it still waits for a mark"
        there = ["key:f8", "wait:0.5"]
        wrong = beside([*way, *there, *run, *there, "key:esc", "wait:1.2", "key:enter", "wait:3.5", *there])
        got = {} if wrong else scene.read(name, "played")
        expect("a scene is recorded from play, with one key for its marks", not wrong and got["closed"] >= scene.SAME and got["run"]["seconds"] > 6, wrong or got["closed"])
        if not wrong:
            c = scene.check(name, "played", 3, tell)["checked"]
            expect("and plays itself the same way", all(r["way"] >= scene.SHARE for r in c["rounds"]), [r["way"] for r in c["rounds"]])
        flip = f"{_export(exe, 'quality'):#x}:f=1,0.7"
        with win.Watchdog(exe.name) as dog, scene.Driver(name, "street", dog.check) as d:
            r = prove(name, "walk", 3, 0, [], "street", True, play=d, mem=[flip])
            expect("three runs a side, all the same way", r["rows"][0]["verdict"] == "better" and r["runs"] == [3, 3], f"{r['rows'][0]['change']:+.0%}")
            r = ride.ride(name, [f"faster: {flip}"], 20, 2, play=d)
            expect("ideas in turns while a scene plays, judged by the place on the way", r["ideas"][0]["verdict"] == "faster" and len(r["parts"]) == 2 and r["seconds"] < 7, f"{r['ideas'][0]['gain']:+.0%}, {r['seconds']} s of way")
        with hands.Hands(exe.name) as h:
            h.play(hands.parse(["key:esc", "wait:0.6"])["events"], 0.8)
        stop = threading.Event()
        got: dict = {}
        t = threading.Thread(target=lambda: got.update(session.record(name, 2, 5, 4, stop=stop)), daemon=True)
        t.start()
        time.sleep(1)
        with hands.Hands(exe.name) as h:
            p = hands.parse([*way, "wait:9", "hold:w:12"])
            h.play(p["events"], p["seconds"])
        stop.set()
        t.join(20)
        whats = [p["what"] for p in got.get("parts", [])]
        expect("a session says where it was slow, and has pictures", got and "play" in whats and got["scenes"] and any("picture" in p for p in got["parts"]) and (min(p["fps"] for p in got["parts"] if p["what"] == "play") < 0.75 * max(p["fps"] for p in got["parts"] if p["what"] == "play")),
               [(p["what"], p.get("fps")) for p in got.get("parts", [])])
        procs[-2 if procs[-1].args[0] == sys.executable else -1].kill()
        time.sleep(1)
        procs.append(subprocess.Popen([str(exe), "strange"], cwd=exe.parent, stdout=subprocess.DEVNULL))
        time.sleep(4)
        _to_front(exe.name)
        said: list = []
        scene.write(name, exe.name, "strange", "a street that is another one every second time", way, run, ["wait:0.5", "key:esc", "wait:1", "key:enter", "wait:3.5"])
        scene.check(name, "strange", 2, said.append)
        expect("a run that goes another way is not counted, but done again", sum("somewhere else" in x for x in said) == 1, [x for x in said if "else" in x])
    finally:
        shutil.rmtree(scene.folder(name), ignore_errors=True)
        shutil.rmtree(session.folder(name), ignore_errors=True)


def selftest(tell=lambda s: None, api: str = "d3d11", bits: int = 64, card: str = "hw", only: str = "") -> dict:
    """The lab on pretend games whose answers are known. A tool that has not passed this does not go near a real game. `only`: code, d3d11 or d3d12,
    while working on that part; it does not count as passed then. `scene` is apart: it presses keys, so nobody may touch the PC meanwhile."""
    import subprocess
    root = home() / "lab" / f"selftest-{os.getpid()}"
    shutil.rmtree(root, ignore_errors=True)
    done, notes, procs, games = [], [], [], []

    def expect(name, ok, got):
        done.append({"test": name, "ok": bool(ok), "got": str(got)})
        tell(f"  {'ok  ' if ok else 'FAIL'}  {name}: {got}")

    def game(src, exe, api, libs, args, timer):
        place = root / src
        place.mkdir(parents=True)
        source = "gpu" if src == "split" else src
        shutil.copyfile(patch.TEMPLATES / "toy" / f"{source}.c", place / f"{src}.c")
        if exe == "tenxsplit.exe":
            # Exercise the static renderer path using the system's actual ordinal.
            env = patch.compiler(bits)
            ordinal = patch._exports(Path(os.environ["SystemRoot"]) / "System32" / "d3d12.dll")["D3D12CreateDevice"]
            (place / "device.def").write_text(f"LIBRARY d3d12.dll\nEXPORTS\nD3D12CreateDevice @{ordinal} NONAME\n", "ascii")
            subprocess.run([shutil.which("lib.exe", path=env["PATH"]), "/nologo", "/machine:x64",
                            "/def:device.def", "/out:device.lib"], cwd=place, env=env, check=True)
            patch.cl(place, "split.c", "tenxrenderer.dll", bits, {"TENX_SPLIT": "1"},
                     libs=(*libs, "device.lib", "dxgi.lib", "/IMPLIB:renderer.lib"))
            (place / "host.c").write_text("#include <windows.h>\n#include <mmsystem.h>\n"
                                         "__declspec(dllimport) int render(int,char**);\n"
                                         "int main(int n,char** v){timeGetTime();return render(n,v);}\n", "ascii")
            path = patch.cl(place, "host.c", exe, bits, dll=False, libs=("renderer.lib", "winmm.lib"))
        else:
            path = patch.cl(place, f"{src}.c", exe, bits, dll=False, libs=libs)
        name = f"tenx selftest {src} {os.getpid()}"
        games.append(name)
        new({"name": name, "exe": str(path), "path": str(place), "anticheat": [], "apis": [api]}, "winmm", timer)
        if not timer:
            t = (patch.TEMPLATES / "patch.c").read_text("utf-8")
            (folder(name) / "patch.c").write_text(t[:t.index("/* 1. Time the suspect")] + TOY + t[t.index("/* ---------------------- */"):], "utf-8")

        def start():
            procs.append(subprocess.Popen([str(path), *args], cwd=place, stdout=subprocess.DEVNULL))
            time.sleep(5)
            return procs[-1].poll() is None
        return name, path, start

    def go(name, what, **k):
        return attempt(name, what, seconds=12, focus=False, **k)
    try:
        tell("Building pretend games, then trying the lab on them. About five minutes; small windows will show up.")
        if only == "scene":
            _selftest_scene(game, expect, notes, procs, tell)
            _selftest_turns(game, expect, notes, procs)
        if only in ("", "code"):
            name, exe, start = game("frames", "tenxtoy.exe", api, ("user32.lib", "gdi32.lib", "winmm.lib"), [api, "120"], False)
        if only not in ("", "code"):
            pass
        elif start():
            src = folder(name) / "patch.c"
            t = go(name, "every second frame", flips=["half"])
            expect("a patch goes into the running game, and its gain is seen", t["verdict"] == "faster" and t["gain"] > 0.3, f"{t['gain']:+.0%}")
            a = t["build"]
            t = go(name, "a key without effect", flips=["nothing"])
            expect("a key that does nothing is not called a gain", t["verdict"] in ("nothing", "too noisy"), f"{t['gain']:+.1%}, {t['verdict']}")
            r = prove(name, "test", 3, 3, [], "toy", False, flips=["half"])
            expect("three runs a side in one start", r["rows"][0]["verdict"] == "better" and r["runs"] == [3, 3], f"{r['rows'][0]['change']:+.0%}")
            src.write_text(src.read_text("utf-8").replace("n++ % 2", "n++ % 4"), "utf-8")
            t = go(name, "three of four frames", flips=["half"])
            expect("a changed patch is swapped in without a restart", t["build"] != a and t["gain"] > 0.8, f"build {a} -> {t['build']}, {t['gain']:+.0%}")
            t = go(name, "a value in memory", mem=[f"{_export(exe, 'quality'):#x}:f=4,3"])
            expect("a value in memory is flipped", t["verdict"] == "faster" and 0.05 < t["gain"] < 0.6, f"{t['gain']:+.0%}")
            set_values(name, [f"{_export(exe, 'quality'):#x}:f=9"])
            t = go(name, "a key, with a value held on both sides", flips=["half"])
            expect("a value held during a test holds on both sides", t["verdict"] == "faster" and t["sides"][0]["ms"] > 8.5, f"{t['sides'][0]['ms']} ms, was {r['rows'][0]['before']} fps")
            set_values(name, [], True)
            t = go(name, "the function left out", code=[f"{_export(exe, 'work'):#x}=C3"])
            expect("a function is left out: what if it were free?", t["free"] and t["gain"] > 0.8, f"{t['gain']:+.0%}")
            t = go(name, "a key nobody asks for", flips=["ghost"])
            expect("code that is never reached is noticed", t["verdict"] == "never run", t["verdict"])
            src.write_text(src.read_text("utf-8").replace("static void install(void) {", "static void lost(void) { (void)on(\"lost\"); }\nstatic void install(void) {"), "utf-8")
            try:
                go(name, "a key in code nobody calls", flips=["lost"])
                expect("code that nothing calls is refused before the test", False, "it was tested")
            except Fail as e:
                expect("code that nothing calls is refused before the test", "nothing calls" in str(e), str(e)[:60])
        else:
            notes.append(f"The {api} test program does not start on this PC.")
        if done and only in ("", "code"):
            procs[-1].kill()
            procs[-1].wait()
            calm(name)
            procs.append(subprocess.Popen([str(exe), api, "40", "polite"], cwd=exe.parent, stdout=subprocess.DEVNULL))
            time.sleep(12)
            rate = status(name)["fps"] or 0
            expect("a game that stops behind other windows keeps running", rate > 60, f"{rate:.0f} fps, 10 without help")
        if only in ("", "d3d11"):
            _selftest11(game, go, expect, notes, procs, card)
        if bits == 64 and only in ("", "d3d12"):
            name, exe, start = game("split", "tenxsplit.exe", "d3d12", ("user32.lib", "winmm.lib", "d3dcompiler.lib", "dxguid.lib"), [card, "0"], True)
            live = start()
            path = folder(name) / "gpu-steps.txt"
            measured = gpu.read(str(path), detail=True)["steps"] if live and path.is_file() else []
            expect("renderer DLL with ordinal D3D12 import", sum(x["step"].startswith("compute") for x in measured) == 2,
                   f"{len(measured)} steps")
            procs[-1].kill()
            procs[-1].wait()
            off(name)
            name, exe, start = game("gpu", "tenxgpu.exe", "d3d12", ("user32.lib", "winmm.lib", "d3dcompiler.lib", "dxguid.lib"), [card, "0"], True)
            if start():
                where = folder(name)
                steps = [x for x in gpu.read(str(where / "gpu-steps.txt"), detail=True)["steps"] if x["step"].startswith("compute")]
                expect("every graphics step has its price", len(steps) == 2 and steps[0]["ms"][0] > 2 * steps[1]["ms"][0], [x["ms"][0] for x in steps])
                dear = steps[0]["step"].rsplit(":", 1)[-1]
                t = go(name, "a step that is not there", skip=["1234x567"])
                expect("a graphics step that does not exist is noticed", t["verdict"] == "never run", t["verdict"])
                t = go(name, "the dear step left out", skip=[dear])
                expect("a graphics step is left out: what if it were free?", t["free"] and t["verdict"] == "faster", f"{t['gain']:+.0%}")
                from . import shader
                (where / "mine.hlsl").write_text("RWByteAddressBuffer o:register(u0);\n[numthreads(64,1,1)] void main(uint i:SV_DispatchThreadID){o.Store(i*4,i);}\n", "utf-8")
                shader.build(where / "mine.hlsl", dear, "cs_5_0", where / "replace")
                t = go(name, "the dear shader rewritten", shaders=[dear])
                expect("a rewritten shader is swapped into the running game", not t["free"] and t["verdict"] == "faster", f"{t['gain']:+.0%}")
                time.sleep(4)
                rest = gpu.read(str(where / "gpu-steps.txt"), start=gpu.read(str(where / "gpu-steps.txt"), trial=t["id"])["seconds"] - 1.5)
                expect("after an experiment the price list goes on", bool(rest["steps"]), f"{len(rest['steps'])} steps")
            else:
                notes.append("No Direct3D 12 here: the graphics timer was not tested.")
            if done[-1]["test"].startswith("after an"):
                procs[-1].kill()
                p = subprocess.Popen([str(exe), card, "0", "11"], cwd=exe.parent, stdout=subprocess.DEVNULL)
                procs.append(p)
                time.sleep(20)
                n = next((int(x[2]) for x in reversed(lines(where)) if x[0] == "H"), 0)
                expect("a long silence at the start, then a new swap chain: no crash", p.poll() is None and n > 100, f"{n} frames")
                p.kill()
                p.wait()
                scanned = {"name": name, "exe": str(exe), "path": str(exe.parent), "anticheat": [], "apis": ["d3d12"]}
                own = f"selftest-{os.getpid()}"
                built = to_patch(scanned, own, {}, ["all"])
                off(name)
                m = changes.apply(scanned, own, [built["dll"], built["ini"]], [], leaves=[f"{own}.log"])
                p = subprocess.Popen([str(exe), card, "0"], cwd=exe.parent, stdout=subprocess.DEVNULL)
                procs.append(p)
                time.sleep(24)
                log = exe.parent / f"{own}.log"
                said = log.read_text("utf-8", "replace") if log.is_file() else "no log"
                expect("a finished patch brings its changed shader along, and says that it is used", p.poll() is None and "shader 1 of 1 in place" in said and "not used yet: none" in said, said.strip().splitlines()[-1])
                p.kill()
                p.wait()
                changes.undo(m["id"], force=True)
                ours, cheap = (where / "replace" / f"{dear}.cso").read_bytes(), steps[1]["step"].rsplit(":", 1)[-1]
                for title, second, want in (("shaders that belong together are used while all of them are", cheap, "all of its shaders are in use"), ("half a set is never used", "00000000000000aa", "NOT in use")):
                    patch.write_shaders(home() / "patches" / own, [("shaders", dear, ours), ("shaders", second, ours)], {dear: 0, second: 1})
                    built = patch.build(own)
                    m = changes.apply(scanned, own, [built["dll"], built["ini"]], [], leaves=[f"{own}.log"])
                    p = subprocess.Popen([str(exe), card, "0"], cwd=exe.parent, stdout=subprocess.DEVNULL)
                    procs.append(p)
                    time.sleep(12)
                    said = log.read_text("utf-8", "replace") if log.is_file() else "no log"
                    expect(title, p.poll() is None and want in said and ("NOT in use" in said) == ("NOT" in want), said.strip().splitlines()[-1])
                    p.kill()
                    p.wait()
                    changes.undo(m["id"], force=True)
    finally:
        for x in procs:
            x.kill()
            x.wait()
        for g in games:
            if m := active(g):
                changes.undo(m["id"], force=True)
                shutil.rmtree(home() / "changes" / m["id"], ignore_errors=True)
            for m in [m for m in changes.history() if m["game"] == g]:
                if not m["undone"]:
                    changes.undo(m["id"], force=True)
                shutil.rmtree(home() / "changes" / m["id"], ignore_errors=True)
            shutil.rmtree(folder(g), ignore_errors=True)
            shutil.rmtree(bench.runs_dir(g), ignore_errors=True)
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(home() / "patches" / f"selftest-{os.getpid()}", ignore_errors=True)
    ok = bool(done) and all(x["ok"] for x in done)
    if ok and not only:
        (home() / "lab" / "selftest.json").write_text(json.dumps({"of": _print(), "at": time.strftime("%Y-%m-%d %H:%M")}), "utf-8")
    return {"ok": ok, "tests": done, "notes": notes}
