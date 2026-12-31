"""The door (templates/door): a d3d12.dll of our own between a Direct3D 12 game and Windows. In the lab it says what every step costs, what the frame gains without it, and saves a step with everything
it reads and writes, so that faster shaders are found with the game closed (search.py). Its helper thread and early upload are a first bold try for every Direct3D 12 game."""
from __future__ import annotations

import json
import os
import re
import shutil
import statistics as st
import struct
import threading
import time
from collections import defaultdict
from pathlib import Path

from . import Fail, bench, changes, door_calls, home, ledger, patch, pe, sensors, storage, win

SOURCES = ("door.c", "dxgi.c", "thread.h", "swap.h", "upload.h", "hand.h", "track.h", "grab.h", "sweep.h")
OURS = {"d3d12": {"D3D12CreateDevice": "my_device"}, "dxgi": {"CreateDXGIFactory": "my_f0", "CreateDXGIFactory1": "my_f1", "CreateDXGIFactory2": "my_f2"}}
KINDS = ("", "draw", "compute", "copy", "clear", "ray tracing build", "rays")
TAKES = 4  # saved moments of one step
SMALL = 0.01  # of the frame: below this a step only counts as part of a bundle


def folder(game: str) -> Path:
    return home() / "door" / (re.sub(r"[^a-z0-9]+", "-", game.lower()).strip("-") or "game")


def fingerprint() -> str:
    return patch.fingerprint(*(patch.TEMPLATES / "door" / x for x in SOURCES), Path(door_calls.__file__), Path(__file__))


def identity(code: bytes) -> str:
    """A shader's name everywhere in here: FNV-1a over all its bytes."""
    h = 0xcbf29ce484222325
    for b in code:
        h = (h ^ b) * 0x100000001b3 & 0xffffffffffffffff
    return f"{h:016x}"


# --- building ---------------------------------------------------------------------------------------------------------

def _exports(where: Path, dll: str, file: str) -> None:
    root = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    to = str(root / dll).replace("\\", "\\\\")
    (where / file).write_text("".join(f'#pragma comment(linker, "/export:{x}={OURS[dll].get(x) or f"{to}.{x}"},@{n}")\n' for x, n in patch._exports(root / f"{dll}.dll").items()), "utf-8")


def _bytes(name: str, b: bytes) -> str:
    return f"static const BYTE {name}[{len(b)}] = {{{','.join(map(str, b))}}};"


def build(where: Path, name: str, lab: bool, twins: dict[str, bytes] | None = None, wanted: tuple = (), renderer: str = "", toy: bool = False) -> list[Path]:
    """d3d12.dll and dxgi.dll. twins: {hash of the game's shader: our version}. wanted: originals the game should hand over at its next start."""
    where.mkdir(parents=True, exist_ok=True)
    for x in SOURCES:
        shutil.copyfile(patch.TEMPLATES / "door" / x, where / x)
    text = "".join((where / x).read_text("utf-8") for x in SOURCES if x != "dxgi.c")
    (where / "calls.inc").write_text(door_calls.write(door_calls.find_header(patch.compiler(64)["INCLUDE"]).read_text("latin1"), text), "utf-8")
    _exports(where, "d3d12", "exports.h")
    _exports(where, "dxgi", "exports-dxgi.h")
    d: dict = {"DOOR_NAME": f'"{name}"'} | ({"DOOR_LAB": ""} if lab else {}) | ({"DOOR_TOY": ""} if toy else {})
    if twins or wanted:
        d["DOOR_TWINS"] = ""
        got = twins or {}
        (where / "twins.inc").write_text("\n".join([*(_bytes(f"tw_{h}", b) for h, b in got.items()), "static const struct { UINT64 h; const BYTE *p; UINT n; } TWINS[] = {" +
                                                    (", ".join(f"{{0x{h}ull, tw_{h}, sizeof tw_{h}}}" for h in got) or "{0}") + "};",
                                                    "static const UINT64 WANTED[] = {" + (", ".join(f"0x{h}ull" for h in wanted) or "0") + "};"]) + "\n", "utf-8")
    a = patch.cl(where, "door.c", "d3d12.dll", 64, d)
    return [a, patch.cl(where, "dxgi.c", "dxgi.dll", 64, {"DOOR_RENDERER": f'"{renderer}"'} if renderer else {})]


# --- into the game ----------------------------------------------------------------------------------------------------

def fits(scan: dict) -> None:
    patch.allowed(scan)
    exe = Path(scan["exe"])
    p = pe.parse(exe)
    if not p or p["bits"] != 64:
        raise Fail("The door is for 64-bit games.")
    if "d3d12" not in [*scan.get("apis", []), *scan.get("apis_possible", [])]:
        raise Fail(f"{scan['name']} does not use Direct3D 12. For Direct3D 11 there is `fps lab new`.")


def free(scan: dict, mine: str) -> None:
    """Two DLLs of the same name cannot both be in the game."""
    from . import lab
    for m in changes.history():
        if m["game"] == scan["name"] and not m["undone"] and m["name"] != mine and any(Path(f["path"]).name.lower() in ("d3d12.dll", "dxgi.dll") for f in m.get("files", [])):
            raise Fail(f"{m['name']} is in the game and stands at the same place. Take it out first, it can go back afterwards: fps undo {m['id']}")
    if (lab.active(scan["name"]) or {}) and lab._timer(lab._saved(scan["name"])) == "d3d12":
        raise Fail(f"The lab's own Direct3D 12 timer is in the game and sits in the same places. Take it out first: fps lab off \"{scan['name']}\"")
    if not any(m["game"] == scan["name"] and not m["undone"] and m["name"] == mine for m in changes.history()):
        for x in ("d3d12.dll", "dxgi.dll"):
            if (Path(scan["exe"]).parent / x).exists():
                raise Fail(f"There is a {x} in the game's folder already, from another mod or an upscaler. Both cannot be there.")


def active(game: str) -> dict | None:
    return next((m for m in changes.history() if m["game"] == game and m["name"] == "door" and not m["undone"]), None)


def state(game: str) -> dict:
    p = folder(game) / "state.json"
    if not active(game) or not p.is_file():
        raise Fail(f'The door is not in {game}. `fps door in "{game}"`')
    return json.loads(p.read_text("utf-8"))


def out(game: str) -> dict:
    s = state(game)
    if win.is_running(s["exe"]):
        raise Fail("Close the game first: its files are in use.")
    return changes.undo(s["change"])


def tested() -> bool:
    p = home() / "door" / "selftest.json"
    return p.is_file() and json.loads(p.read_text("utf-8")).get("of") == fingerprint()


def put(scan: dict, toy: bool = False) -> dict:
    fits(scan)
    if win.is_running(Path(scan["exe"]).name):
        raise Fail("Close the game first.")
    if not toy and not tested():
        raise Fail("The door was not tried on this PC yet. First, two minutes, a small window shows up: fps lab selftest --only door")
    free(scan, "door")
    where = folder(scan["name"])
    for m in changes.history():
        if m["game"] == scan["name"] and not m["undone"] and m["name"] == "door":
            changes.undo(m["id"])
    for x in ("shaders", "use", "grab"):
        (where / x).mkdir(parents=True, exist_ok=True)
    built = build(where / "build", "door", True, toy=toy)
    patch.write_ini(where / "door.ini", f"[door]\nout={patch.plain(where)}\n")
    live(scan["name"], start=True)
    m = changes.apply(scan, "door", [*map(str, built), str(where / "door.ini")], [])
    s = {"game": scan["name"], "exe": Path(scan["exe"]).name, "change": m["id"]}
    (where / "state.json").write_text(json.dumps(s), "utf-8")
    return {**s, "folder": str(where)}


# --- talking to it ----------------------------------------------------------------------------------------------------

def live(game: str, start: bool = False, **values) -> dict:
    """thread, upload: 1 or 0. twins: which of the shaders in use\\ count, -1 = all. Read by the running game within a second."""
    f = folder(game) / "live.json"
    v = {"thread": 0, "upload": 0, "twins": -1, "rounds": 4, "record": 0, **(json.loads(f.read_text("utf-8")) if f.is_file() and not start else {}), **values}
    f.write_text(json.dumps(v), "utf-8")
    patch.write_ini(folder(game) / "live.ini", "[door]\n" + "".join(f"{k}={x}\n" for k, x in v.items()))
    return v


def _ask(game: str, file: str, text: str, answer: str, seconds: float, focus: bool = True) -> Path:
    """Put a question into the lab's folder and wait for the game to answer it."""
    s, where = state(game), folder(game)
    if not win.is_running(s["exe"]):
        raise Fail(f"{s['exe']} is not running. Start it and load the save; the door is in it.")
    out = where / answer
    out.unlink(missing_ok=True)
    (where / "ask.tmp").write_text(text, "utf-8")
    os.replace(where / "ask.tmp", where / file)
    end = time.time() + seconds
    try:
        with win.Watchdog(s["exe"], focus) as dog:
            while not out.is_file():
                dog.check()
                if time.time() > end:
                    raise Fail(f"No answer from the game in {seconds:.0f} s. Its log: {where / 'door.log'}")
                time.sleep(0.3)
    finally:
        (where / file).unlink(missing_ok=True)
    return out


def read_steps(path: Path) -> dict:
    """gpu.bin: 60 frames, every step with a time stamp before and after it."""
    b, at, frames, busy = path.read_bytes(), 8, set(), defaultdict(float)
    hz, sums = struct.unpack_from("<Q", b)[0] or 1, defaultdict(lambda: [0.0, 0, 0])
    first, last = {}, {}
    while at + 20 <= len(b):
        frame, nq, queue, _ = struct.unpack_from("<iiQi", b, at)
        t = struct.unpack_from(f"<{nq}Q", b, at + 20)
        at += 20 + 8 * nq
        frames.add(frame)
        first[frame], last[frame] = min(first.get(frame, t[0]), t[0]), max(last.get(frame, 0), t[-1])
        for i in range(nq):
            kind, n, w, h, x, y, z, targets, key = struct.unpack_from("<8iQ", b, at + 40 * i)
            if i + 1 >= nq or not kind or not 0 <= t[i + 1] - t[i] < hz / 10:
                continue
            name = {1: f"draw @w{w}h{h}n{targets}", 2: f"compute {key:016x}"}.get(kind, KINDS[kind])
            s = sums[name]
            s[0] += (t[i + 1] - t[i]) * 1000 / hz
            s[1] += n
            s[2] += 1
            busy[queue] += (t[i + 1] - t[i]) * 1000 / hz
        at += 40 * nq
    n = len(frames)
    if n < 5:
        raise Fail("The game drew too little while its steps were timed. Is it in a menu or paused?")
    k = sorted(frames)
    return {"frames": n, "frame_ms": (first[k[-1]] - first[k[0]]) * 1000 / hz / (k[-1] - k[0]), "queues": sorted((v / n for v in busy.values()), reverse=True),
            "steps": sorted(({"step": x, "ms": v[0] / n, "calls": v[1] / n, "parts": v[2] / n} for x, v in sums.items()), key=lambda s: -s["ms"])}


def steps(game: str, focus: bool = True) -> dict:
    r = read_steps(_ask(game, "gpu.txt", "1", "gpu.bin", 60, focus))
    (folder(game) / "steps.json").write_text(json.dumps(r), "utf-8")
    ledger.price_gpu(game, _book(r), "the door", drawn_by="d3d12")
    return r


def judge(rows: list[list[str]]) -> dict:
    """sweep.csv: base and one group in turns. What a group is worth = the untouched frame before and after it, minus the frame without it."""
    gain, left, base = defaultdict(list), defaultdict(list), [float(r[3]) for r in rows if r[2] == "base"]
    for i, r in enumerate(rows):
        if r[2] == "out":
            near = [float(rows[j][3]) for j in (i - 1, i + 1) if 0 <= j < len(rows)]
            gain[r[1]].append(st.fmean(near) - float(r[3]))
            left[r[1]].append(float(r[3]))
    out = {}
    for name, g in gain.items():
        error = st.stdev(g) / len(g) ** 0.5 if len(g) > 1 else float("inf")
        out[name] = {"ms": st.fmean(g), "error": error, "left": st.median(left[name]), "sure": len(g) > 2 and abs(st.fmean(g)) > 2.5 * error}
    return {"base": st.median(base), "groups": out}


def sweep(game: str, groups: list[str], rounds: int = 4, focus: bool = True) -> dict:
    live(game, rounds=rounds)
    time.sleep(1.5)
    out = _ask(game, "sweep.txt", "\n".join(groups) + "\n", "sweep.csv", 60 + len(groups) * rounds * 2 * 52 / 15, focus)
    return judge([x.split(",") for x in out.read_text("utf-8").splitlines() if x.count(",") == 3])


def groups(r: dict, most: int = 40) -> list[str]:
    """What to leave out, from the price list: every step that costs something, then the kinds of work, then everything."""
    L = []
    for s in r["steps"]:
        kind, _, x = s["step"].partition(" ")
        if kind in ("draw", "compute") and s["ms"] >= SMALL * r["frame_ms"] / 2 and len(L) < most:
            L.append(f"{kind}-{x.lstrip('@')} {x}")
    has = {s["step"] for s in r["steps"]}
    return L + ["waits-between-steps @waits"] + (["ray-tracing-builds @builds"] if "ray tracing build" in has else []) + (["rays @rays"] if "rays" in has else []) + \
        ["helper-thread-and-early-upload @thread=1 @upload=1", "everything @all"]


def walls(game: str, rounds: int = 4, focus: bool = True) -> dict:
    """The first hour's question: what holds the frame up? Every step is left out once, then all of them. What is left then is the processor and the waiting."""
    r = steps(game, focus)
    w = sweep(game, groups(r), rounds, focus)
    w.update(at=time.time(), frame_ms=r["frame_ms"])
    (folder(game) / "walls.json").write_text(json.dumps(w), "utf-8")
    ledger.walls(game, w)
    return w


def known_walls(game: str) -> dict | None:
    p = folder(game) / "walls.json"
    return json.loads(p.read_text("utf-8")) if p.is_file() else None


def describe_walls(w: dict) -> str:
    b, g = w["base"], w["groups"]
    L = [f"The frame: {b:.2f} ms ({1000 / b:.0f} fps). What it gains when a step is left out:"]
    rest = {k: v for k, v in g.items() if k not in ("everything", "helper-thread-and-early-upload")}
    for k, v in sorted(rest.items(), key=lambda x: -x[1]["ms"]):
        if v["ms"] >= 0.002 * b:
            L.append(f"  {v['ms']:6.2f} ms  {100 * v['ms'] / b:4.1f}%{'' if v['sure'] else '  (inside the noise)'}  {k}")
    if e := g.get("everything"):
        fast = 1000 / e["left"]
        L += ["", f"With every draw, compute step and ray left out: {e['left']:.2f} ms ({fast:.0f} fps). That is the wall of the processor side: no shader gets the game past it, only work on the engine's own code does."
              if e["left"] > 0.5 * b else f"With every draw, compute step and ray left out: {e['left']:.2f} ms ({fast:.0f} fps). The graphics card holds the frame up: the steps above are where the time is."]
    if h := g.get("helper-thread-and-early-upload"):
        # this group switches something on, so its gain is a real one
        L += ["", f"Helper thread and early upload, on in this game right now: {h['ms']:+.2f} ms a frame ({100 * h['ms'] / b:+.1f}%)" + ("" if h["sure"] else ", inside the noise") + ". The picture stays the same."]
    big = [k for k, v in rest.items() if v["ms"] >= 0.15 * b]
    L += ["", "Steps worth a rewrite of their own (15% of the frame and more): " + (", ".join(big) or "none. Then a bundle of many, or the processor's side."),
          "A step's number is its ceiling: what it would give if it cost nothing. A faster version gives a part of that."]
    return "\n".join(L)


def dearest(game: str, most: int = 48) -> list[str]:
    """The compute steps worth saving, the dearest first."""
    p = folder(game) / "steps.json"
    if not p.is_file():
        raise Fail(f'No price list yet: fps door steps "{game}"')
    return [s["step"].split()[1] for s in json.loads(p.read_text("utf-8"))["steps"] if s["step"].startswith("compute") and s["ms"] >= 0.02][:most]


def _grabs_done(game: str) -> int:
    log = folder(game) / "door.log"
    return log.read_text("utf-8", "replace").count("grab done") if log.is_file() else 0


def _ask_grab(game: str, wanted: list[str]) -> None:
    where = folder(game)
    storage.room(1 << 30)
    (where / "grab").mkdir(exist_ok=True)
    (where / "ask.tmp").write_text("".join(f"{h} 0\n" for h in wanted), "utf-8")
    os.replace(where / "ask.tmp", where / "grab.txt")


def _keep_takes(game: str) -> list[Path]:
    """The game writes <hash>-0.bin. Every take gets a number of its own; the oldest go, because each is one moment of the game and a few different ones prove more."""
    out = []
    for p in (folder(game) / "grab").glob("*-0.bin"):
        h = p.name[:16]
        takes = sorted(p.parent.glob(f"{h}-t*.bin"), key=lambda x: x.stat().st_mtime)
        for x in takes[:max(0, len(takes) - TAKES + 1)]:
            x.unlink(missing_ok=True)
        to = p.with_name(f"{h}-t{int(takes[-1].stem.split('-t')[1]) + 1 if takes else 1}.bin")
        os.replace(p, to)
        out.append(to)
    return sorted(out)


def saved_of(game: str) -> list[Path]:
    return sorted((folder(game) / "grab").glob("*-t*.bin"))


def grab(game: str, wanted: list[str], focus: bool = True) -> list[Path]:
    """Save compute steps with everything they read and write. Without a wish: the dearest ones."""
    wanted, s, before = wanted or dearest(game), state(game), _grabs_done(game)
    if not win.is_running(s["exe"]):
        raise Fail(f"{s['exe']} is not running. Start it and load the save; the door is in it.")
    _ask_grab(game, wanted)
    end = time.time() + 120
    with win.Watchdog(s["exe"], focus) as dog:
        while _grabs_done(game) == before:
            dog.check()
            if time.time() > end:
                raise Fail(f"The game saved nothing in two minutes. Its log: {folder(game) / 'door.log'}")
            time.sleep(0.5)
    return _keep_takes(game)


def why_not(game: str) -> list[str]:
    return [x for x in (folder(game) / "door.log").read_text("utf-8", "replace").splitlines() if x.startswith("grab: ") and "things" not in x]


def bundle(game: str, rounds: int = 8, focus: bool = True, tell=lambda s: None) -> dict:
    """All faster shaders at once against none of them, in turns inside this start. Only when that is no gain: halves, to find the ones that lose."""
    files = sorted(p.name for p in (folder(game) / "use").glob("*.cso"))[:31]
    if not files:
        raise Fail("No faster shaders yet: fps search")
    everything = (1 << len(files)) - 1
    live(game, twins=everything)
    time.sleep(3)  # new files are built into pipelines now
    asked = [0]

    def worth(mask: int) -> dict:
        live(game, twins=mask)
        r = sweep(game, ["without @twins=0"], rounds, focus)
        g = r["groups"]["without"]
        asked[0] += 1
        # the group is the frame WITHOUT them: what it loses is what they give
        r = {"ms": -g["ms"], "error": g["error"], "sure": g["sure"], "percent": -100 * g["ms"] / g["left"]}
        tell(f"  {bin(mask).count('1')} shaders: {r['ms']:+.3f} ms, {r['percent']:+.1f}%" + ("" if r["sure"] else " (inside the noise)"))
        return r

    def good(mask: int) -> int:
        """Keep a part unless it surely loses; look closer only where it does."""
        if worth(mask)["ms"] > 0:
            return mask
        bits = [i for i in range(len(files)) if mask >> i & 1]
        if len(bits) == 1:
            return 0
        half = sum(1 << i for i in bits[: len(bits) // 2])
        return good(half) | good(mask & ~half)
    all_ = worth(everything)
    keep = everything if all_["ms"] > 0 else good(everything) if len(files) > 1 else 0
    final = all_ if keep == everything else worth(keep) if keep else {"ms": 0.0, "error": 0.0, "sure": False, "percent": 0.0}
    live(game, twins=keep)
    r = {**final, "files": [f for i, f in enumerate(files) if keep >> i & 1], "dropped": [f for i, f in enumerate(files) if not keep >> i & 1], "asked": asked[0], "at": time.time()}
    (folder(game) / "bundle.json").write_text(json.dumps(r), "utf-8")
    return r


# --- the proof, and the build to keep ---------------------------------------------------------------------------------

def held(game: str) -> dict:
    """What is on now: the parts of the finished build and the faster shaders."""
    f = folder(game) / "live.json"
    v = json.loads(f.read_text("utf-8")) if f.is_file() else {}
    files = sorted(p.stem for p in (folder(game) / "use").glob("*.cso"))[:31]
    b = json.loads((folder(game) / "bundle.json").read_text("utf-8")) if (folder(game) / "bundle.json").is_file() else {}
    mine = {x[:16] for x in b.get("files", [])}  # what won in the running game, also when `use` got new files since
    return {"thread": v.get("thread", 0), "upload": v.get("upload", 0), "shaders": [h for h in files if h in mine]}


def on(game: str) -> list[str]:
    """What the door adds to the list of installed things, for the books."""
    h = held(game)
    return ["door", *(f"{k}=1" for k in ("thread", "upload") if h[k]), *h["shaders"]]


def mask(game: str, wanted: list[str]) -> int:
    files = sorted(p.stem for p in (folder(game) / "use").glob("*.cso"))[:31]
    return sum(1 << i for i, h in enumerate(files) if h in wanted)


def evidence(game: str, shaders: list[str]) -> tuple[str, list[dict]]:
    """(exact or near, one entry per shader): what the replay of saved frames says about each."""
    refs, level = [], "exact"
    for h in shaders:
        p = folder(game) / "found" / f"{h}.json"
        r = json.loads(p.read_text("utf-8")) if p.is_file() else {}
        if not r:
            raise Fail(f"Nothing says that {h} keeps the picture. `fps search` replays it.")
        level = level if r["same"] else "near"
        refs.append({"name": h, "step": f"compute {h}", "target": f"shader {h}", "counts": {"saved frames": r["frames"]}, "steps_off": r["most_steps"], "gain": round(r["gain"], 4)})
    return level, refs


def _frames(game: str, dog, seconds: float, during=None) -> dict:
    """One run, every frame counted by the door."""
    where = folder(game)
    live(game, record=0)
    dog.sleep(1.5)
    (where / "frames.bin").unlink(missing_ok=True)
    live(game, record=1)
    end = time.time() + 15
    while not (where / "frames.bin").is_file():
        dog.check()
        if time.time() > end:
            live(game, record=0)
            raise Fail(f"The door in the game does not answer. Its log: {where / 'door.log'}")
        time.sleep(0.1)
    try:
        with sensors.Watch() as load:
            during() if during else dog.sleep(seconds)
    finally:
        live(game, record=0)
    dog.sleep(1.5)
    raw = (where / "frames.bin").read_bytes()
    m = bench.metrics([x[0] for x in struct.iter_unpack("<f", raw[: len(raw) // 4 * 4])])
    m["load"] = load.summary()
    return m


def run(game: str, seconds: float, delay: float = 0, focus: bool = True, during=None) -> dict:
    """`bench run` with the door in the game."""
    s = state(game)
    if not win.is_running(s["exe"]):
        raise Fail(f"{s['exe']} is not running.")
    with win.Watchdog(s["exe"], False) as dog:
        dog.sleep(delay)
        dog.focus = focus
        return _frames(game, dog, seconds, during)


def prove(game: str, name: str, runs: int, seconds: float, scene: str, installed: list[str], focus: bool = True, tell=lambda s: None, play=None) -> dict:
    """Everything that is on against nothing, off on on off off on, in this one start. Each run is judged like any other run."""
    s, on = state(game), held(game)
    if not (on["thread"] or on["upload"] or on["shaders"]):
        raise Fail("Nothing is on, so there is nothing to prove. `fps door bundle`, or `fps door set thread=1 upload=1`.")
    if not scene:
        raise Fail('Which place is this? --scene "<save, place, where you look>"')
    level, refs = evidence(game, on["shaders"])
    labels = (f"{name}-off", f"{name}-on")
    if any((bench.runs_dir(game) / f"{x}.json").is_file() for x in labels):
        raise Fail(f"There are runs called {name} already. Take another --name.")
    if not win.is_running(s["exe"]):
        raise Fail(f"{s['exe']} is not running.")
    sides = ({"thread": 0, "upload": 0, "twins": 0}, {"thread": on["thread"], "upload": on["upload"], "twins": mask(game, on["shaders"])})
    what = [f"{k}=1" for k in ("thread", "upload") if on[k]] + ([f"{len(on['shaders'])} faster shaders"] if on["shaders"] else [])
    order = [k for i in range(runs) for k in ((0, 1) if i % 2 == 0 else (1, 0))]
    try:
        with win.Watchdog(s["exe"], focus) as dog:
            for i, side in enumerate(order):
                tell(f"Run {i + 1} of {len(order)}, {'on' if side else 'off'}: {seconds:.0f} s")
                live(game, **sides[side])
                dog.sleep(3)
                m = play.measured(lambda during: _frames(game, dog, seconds, during)) if play else _frames(game, dog, seconds)
                if side:
                    m.update(fidelity=level, replays=refs, whole=True, parts=_alone(game, refs))
                bench.save(game, labels[side], m, scene, sorted([*installed, "door", *(what if side else [])]))
    finally:
        live(game, **sides[1])
    return bench.compare(game, *labels)


def _alone(game: str, refs: list[dict]) -> dict:
    """What each shader should give by itself: its price times what the replay took off it."""
    p = folder(game) / "steps.json"
    r = json.loads(p.read_text("utf-8")) if p.is_file() else {"steps": [], "frame_ms": 1}
    price = {s["step"]: s["ms"] for s in r["steps"]}
    return {x["step"]: round(1 / max(0.1, 1 - price.get(x["step"], 0) * x["gain"] / r["frame_ms"]) - 1, 4) for x in refs}


def keep(scan: dict, name: str) -> dict:
    """What is on now as a build of its own, without the lab: for the user."""
    game, where = scan["name"], home() / "patches" / name
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,30}", name):
        raise Fail("Use a short lower-case name, such as my-game-faster.")
    if where.exists():
        raise Fail(f"{where} exists already.")
    fits(scan)
    on = held(game)
    level, refs = evidence(game, on["shaders"])
    if not (on["thread"] or on["upload"] or on["shaders"]):
        raise Fail("Nothing is on, so there is nothing to keep.")
    try:
        dlls = build(where, name, False, {h: (folder(game) / "use" / f"{h}.cso").read_bytes() for h in on["shaders"]})
        patch.write_ini(where / f"{name}.ini", f"; 0 = off. Counts from the next start of the game\n[patches]\nthread={on['thread']}\nupload={on['upload']}\nshaders={int(bool(on['shaders']))}\n")
        for x in dlls:
            patch.let_live(x, 4)
    except BaseException:
        shutil.rmtree(where, ignore_errors=True)
        raise
    r = {"name": name, "dlls": [str(x) for x in dlls], "ini": str(where / f"{name}.ini"), "level": level, "shaders": len(refs), "folder": str(where)}
    (where / "kept.json").write_text(json.dumps({**r, "refs": refs, "files": {x.name: patch.fingerprint(x) for x in [*dlls, where / f"{name}.ini"]}}, indent=1), "utf-8")
    return r


def kept(name: str, puts: list[str]) -> bool:
    """Are these exactly the files that `keep` built out of replayed shaders with every bit the same?"""
    p = home() / "patches" / name / "kept.json"
    if not p.is_file() or any("=" in x for x in puts):
        return False
    m = json.loads(p.read_text("utf-8"))
    return m["level"] == "exact" and {str(Path(x).resolve()) for x in puts} == {str(Path(x).resolve()) for x in [*m["dlls"], m["ini"]]} and all(patch.fingerprint(Path(x)) == m["files"][Path(x).name] for x in puts)


# --- everything in one go, while the user plays -----------------------------------------------------------------------

LOOK, SAVE, SAMPLE = 25.0, 45.0, 120.0  # seconds between two price lists, two saved steps, two looks at the processor. All of it light: a recorder that slows the game down records itself


def record(game: str, minutes: float = 10, wait: float = 600, tell=lambda s: None, stop=None, own: bool = False) -> dict:
    """Frame times, what every graphics step costs along the way, where the processor's time goes, pictures, and the dearest steps with their data from different places. Until so many minutes
    of REAL PLAY are together: menus, loading and other windows do not count. own: nobody is in front of it, the self test."""
    from . import hands, profile, session
    s, where, flag = state(game), folder(game), session.folder(game) / "stop"
    flag.unlink(missing_ok=True)
    over = lambda: bool(stop and stop.is_set()) or flag.is_file()  # noqa: E731
    if not win.is_running(s["exe"]):
        tell("Waiting for the game. Start it, load the save and play as always.")
    until = time.time() + wait
    while not win.is_running(s["exe"]):
        if over() or time.time() > until:
            raise Fail("The game was not started. Nothing was recorded.")
        time.sleep(0.5)
    out = session.folder(game) / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    (where / "frames.bin").unlink(missing_ok=True)
    (where / "gpu.bin").unlink(missing_ok=True)
    live(game, record=1)
    while not (where / "frames.bin").is_file():
        if over() or time.time() > until or not win.is_running(s["exe"]):
            live(game, record=0)
            shutil.rmtree(out, ignore_errors=True)
            raise Fail(f"The door in the game does not answer. Its log: {where / 'door.log'}")
        time.sleep(0.2)
    began, marks, shots, lists, saved, sampled, played = time.time(), [], [], [], [], [], 0.0
    last = {"look": -LOOK + 10, "save": -30.0 if own else 0.0, "sample": 0.0, "shot": -99.0}
    asked = grabbing = None

    def sample():
        try:
            sampled.append(profile.record(s["exe"], 8, 40, 5))  # 200 looks a second; five times that slowed a real game to a quarter
        except (Fail, OSError):
            pass
    tell(f"Recording until {minutes:g} minutes of real play are together. Menus and loading do not count. Close the game any time.")
    try:
        with sensors.Watch() as load:
            while played < minutes * 60 and not over() and win.is_running(s["exe"]) and time.time() - began < minutes * 60 * 4 + wait:
                now = time.time() - began
                front = own or win.in_front(s["exe"])
                menu = front and not own and hands.cursor_shown()
                marks.append((now, front, menu))
                if front and not menu:
                    played += 0.5
                    if now - last["shot"] >= 20:
                        last["shot"] = now
                        try:
                            w, h, raw = win.glance(s["exe"], 640, 360)
                            if not win.black(raw):
                                win.png(out / f"{len(shots):04d}.png", w, h, raw)
                                shots.append((round(now, 1), f"{len(shots):04d}.png", win.grid(w, h, raw)))
                        except (Fail, OSError):
                            pass
                    if asked is None and grabbing is None and now - last["look"] >= LOOK:
                        (where / "ask.tmp").write_text("1", "utf-8")
                        os.replace(where / "ask.tmp", where / "gpu.txt")
                        last["look"] = asked = now
                    elif asked is None and grabbing is None and lists and now - last["save"] >= SAVE:
                        mean = _mean(lists)
                        h = next((x["step"].split()[1] for x in mean["steps"] if x["step"].startswith("compute") and x["ms"] >= 0.02 and saved.count(x["step"].split()[1]) == min(
                            (saved.count(y["step"].split()[1]) for y in mean["steps"] if y["step"].startswith("compute") and y["ms"] >= 0.02), default=0)), None)
                        if h and saved.count(h) < TAKES:
                            _ask_grab(game, [h])
                            saved.append(h)
                            last["save"], grabbing = now, _grabs_done(game)
                    elif now - last["sample"] >= SAMPLE and not own and asked is None:
                        last["sample"] = now
                        threading.Thread(target=sample, daemon=True).start()
                if asked is not None and (where / "gpu.bin").is_file():
                    try:
                        lists.append({**read_steps(where / "gpu.bin"), "at": asked})
                    except (Fail, struct.error):
                        pass
                    (where / "gpu.bin").unlink(missing_ok=True)
                    asked = None
                elif asked is not None and now - asked > 30:
                    asked = None
                if grabbing is not None and (_grabs_done(game) > grabbing or now - last["save"] > 30):
                    _keep_takes(game)
                    grabbing = None
                time.sleep(0.5)
    finally:
        live(game, record=0)
        for x in ("gpu.txt", "grab.txt", "stop"):
            (where / x).unlink(missing_ok=True)
        flag.unlink(missing_ok=True)
    time.sleep(1.5)
    raw = (where / "frames.bin").read_bytes()
    frames = [x[0] for x in struct.iter_unpack("<f", raw[: len(raw) // 4 * 4])]
    line = [{"steps": {}} for _ in range(int((time.time() - began) // session.PART) + 2)]
    for x in lists:
        line[int(x["at"] // session.PART)]["steps"] = {y["step"]: y["ms"] for y in x["steps"]}
    try:
        r = session.digest(frames, marks, line, shots)
    except Fail:
        shutil.rmtree(out, ignore_errors=True)
        raise
    r.update(game=game, name=out.name, folder=str(out), at=time.strftime("%Y-%m-%d %H:%M"), held=[], load=load.summary(), api="d3d12", source="the door", saved=len(saved))
    if lists:
        mean = _mean(lists)
        (where / "steps.json").write_text(json.dumps(mean), "utf-8")
        r["price"] = _book(mean)
    (out / "session.json").write_text(json.dumps(r), "utf-8")
    if sampled:  # for the hunt and the price list
        (bench.runs_dir(game) / "profile-play.json").write_text(json.dumps(sampled[-1]), "utf-8")
        ledger.price_cpu(game, sampled[-1], "play", r["avg_fps"])
        r["profile"] = "play"
    return r


def _mean(lists: list[dict]) -> dict:
    """One price list out of several moments."""
    sums: dict = {}
    for x in lists:
        for y in x["steps"]:
            t = sums.setdefault(y["step"], {"step": y["step"], "ms": 0.0, "calls": 0.0, "parts": 0.0})
            for k in ("ms", "calls", "parts"):
                t[k] += y[k] / len(lists)
    n = max(len(x["queues"]) for x in lists)
    return {"frames": sum(x["frames"] for x in lists), "frame_ms": st.fmean(x["frame_ms"] for x in lists), "queues": [st.fmean(x["queues"][i] if i < len(x["queues"]) else 0 for x in lists) for i in range(n)],
            "steps": sorted(sums.values(), key=lambda y: -y["ms"])}


def _book(r: dict) -> dict:
    """The price list in the shape the books want."""
    return {"sides": [{"fps": round(1000 / r["frame_ms"], 1), "graphics_ms": r["queues"][0]}], "steps": [{"step": s["step"], "ms": [round(s["ms"], 3)], "queue": ""} for s in r["steps"]]}


# --- does it work on this PC? -----------------------------------------------------------------------------------------

def toy(where: Path) -> Path:
    """A small game whose answers are known: a cheap step, a dear one whose work is mostly multiplied by zero, and a number at the end that one wrong bit changes."""
    from . import shader
    where.mkdir(parents=True, exist_ok=True)
    for x in ("door.c", "door.hlsl"):
        shutil.copyfile(patch.TEMPLATES / "toy" / x, where / x)
    exe = patch.cl(where, "door.c", "tenxdoor.exe", 64, dll=False, libs=("user32.lib", "d3d12.lib", "dxgi.lib", "dxguid.lib"))
    for name, more in (("cheap", []), ("dear", ["-DDEAR"])):
        shader._run([shader._tool("dxc"), "-nologo", "-T", "cs_6_0", "-O3", *more, "-Fo", str(where / f"{name}.cso"), str(where / "door.hlsl")])
    return exe


def selftest(tell=lambda s: None) -> list[dict]:
    """The finished build and the lab build on the pretend game, then the search on what was grabbed from it. Nothing goes near a real game before this passed."""
    import subprocess

    from . import search, session, shader
    done, name = [], f"tenx door {os.getpid()}"
    root, where, p = home() / "door" / f"selftest-{os.getpid()}", folder(name), None

    def expect(what, ok, got):
        done.append({"test": f"door: {what}", "ok": bool(ok), "got": str(got)})
        tell(f"  {'ok  ' if ok else 'FAIL'}  door: {what}: {got}")

    def run_toy(frames=2000):
        r = subprocess.run([str(exe), str(frames)], cwd=root, capture_output=True, text=True, timeout=120)
        return r.stdout.strip() if r.returncode == 0 else f"closed with {r.returncode:#x}"
    try:
        exe = toy(root)
        right, right_long = run_toy(), run_toy(6000)
        for ini in ("thread=0\nupload=0", "thread=1\nupload=1"):
            for x in build(root / "built", "door", False):
                shutil.copyfile(x, root / x.name)
            (root / "door.ini").write_text(f"[patches]\n{ini}\nshaders=1\n", "utf-8")
            got, log = run_toy(), (root / "door.log").read_text("utf-8", "replace")
            on = "Present on the helper" in log and "upload: ready (00000000)" in log
            expect("the finished build draws the same, " + ("with" if "=1" in ini else "without") + " its helper thread", got == right and on == ("=1" in ini), f"{got}, plain {right}")
        for x in ("d3d12.dll", "dxgi.dll", "door.ini"):
            (root / x).unlink()
        put({"name": name, "exe": str(exe), "path": str(root), "anticheat": [], "apis": ["d3d12"]}, toy=True)
        p = subprocess.Popen([str(exe), "0"], cwd=root, stdout=subprocess.DEVNULL)
        time.sleep(4)
        cheap, dear = (identity((root / f"{x}.cso").read_bytes()) for x in ("cheap", "dear"))
        r = steps(name, False)
        by = {s["step"]: s for s in r["steps"]}
        a, b = by.get(f"compute {dear}"), by.get(f"compute {cheap}")
        expect("every step has a price, the dear one first", a and b and a["ms"] > 3 * b["ms"] and 0.9 < a["calls"] < 1.1, {k: round(v["ms"], 3) for k, v in by.items()})
        w = walls(name, 3, False)
        g = w["groups"]
        d = g.get(f"compute-{dear}", {"ms": 0})
        expect("left out in turns, the dear step gives its price back", 0.5 * a["ms"] < d["ms"] < 1.5 * a["ms"] and d["sure"], f"{d['ms']:.3f} of {a['ms']:.3f} ms")
        got = record(name, 0.6, 10, own=True)
        expect("one recording holds frame times, prices and a saved step", got["play_seconds"] > 20 and got.get("price") and got["saved"] and saved_of(name), f"{got['play_seconds']} s, {got['avg_fps']} fps, {got['saved']} saved")
        got = grab(name, [dear], False)
        expect("a step is saved with everything it reads and writes", len(got) == 1, [f"{x.name} {x.stat().st_size >> 10} KB" for x in got] or why_not(name))
        s = search.one(where, dear, tell=tell)
        expect("the search finds the reads that are multiplied by zero, with every bit the same", s["gain"] > 0.2 and s["same"], f"{s['gain']:.0%} less time in {s['tried']} tries")
        v = bundle(name, 4, False, tell)
        expect("the faster shader goes into the running game and gives it time back", v["files"] and v["sure"] and v["ms"] > 0, f"{v['percent']:+.1f}%")
        live(name, thread=1, upload=1)
        r = prove(name, "both", 3, 6, "the pretend game", [], False)
        expect("three runs a side prove it", r["rows"][0]["verdict"] == "better", f"{r['rows'][0]['before']} -> {r['rows'][0]['after']} fps, {r['rows'][0]['verdict']}")
        p.kill()
        p.wait(10)
        scanned = {"name": name, "exe": str(exe), "path": str(root), "anticheat": [], "apis": ["d3d12"]}
        k = keep(scanned, f"selftest-{os.getpid()}")
        out(name)
        m = changes.apply(scanned, k["name"], [*k["dlls"], k["ini"]], [], leaves=[f"{k['name']}.log"])
        got, log = run_toy(6000), (root / f"{k['name']}.log").read_text("utf-8", "replace")
        used = "helper thread on, early upload on, 1 faster shaders" in log
        expect("the build to keep draws the same, with all of it in use", got == right_long and used, got if used else f"{got}, plain {right_long}, its log: {log[-600:]}")
        expect("it may go in as an exact build", kept(k["name"], [*k["dlls"], k["ini"]]), k["level"])
        changes.undo(m["id"], force=True)
        put(scanned, toy=True)
        (root / "door.ini").write_text(f"[door]\nout={patch.plain(where)}\n[patches]\nthread=1\nupload=1\n", "utf-8")
        live(name, thread=1, upload=1, twins=-1)
        got = run_toy(6000)
        expect("the lab with the faster shader, helper thread and early upload draws the same", got == right_long, got)
    finally:
        if p and p.poll() is None:
            p.kill()
            p.wait(10)
        for m in changes.history():
            if m["game"] == name and not m["undone"]:
                changes.undo(m["id"])
            if m["game"] == name:
                shutil.rmtree(home() / "changes" / m["id"], ignore_errors=True)
        for x in (root, where, bench.runs_dir(name), session.folder(name), home() / "patches" / f"selftest-{os.getpid()}"):
            shutil.rmtree(x, ignore_errors=True)
    if all(t["ok"] for t in done):
        (home() / "door" / "selftest.json").write_text(json.dumps({"of": fingerprint(), "at": time.strftime("%Y-%m-%d %H:%M")}), "utf-8")
    return done
