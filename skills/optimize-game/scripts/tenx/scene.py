"""A benchmark of your own, made of real play, for games that have none or one that does not draw what the game draws.

A scene has up to three parts: the way from the main menu to the start, the measured run, and the way back to the start. With a way back it repeats as
often as you like. Somebody plays it once, or an agent writes it down as steps. From then on it plays itself, and checks itself by pictures: does it
stand where it stood, is this menu the one the key belongs to, did the run go where the first one went? A run that went elsewhere is thrown away.

Alien: Isolation is why this is here. Its built-in benchmark ran effects that its own menu does not offer: +44% there was about +10% in play. And two runs of a
script that pressed Enter by the clock measured the options menu, at 480 fps."""
from __future__ import annotations

import ctypes as C
import json
import os
import re
import shutil
import statistics as st
import sys
import threading
import time
import zipfile
from pathlib import Path

from . import Fail, bench, hands, home, lab, storage, win
from .games import score

SAME = lab.SAME_PLACE
CALM = 0.9  # two looks half a second apart, no hand on anything, and this alike: a menu or a finished loading screen, not a walk
SHARE = 0.75  # so many of a run's looks must show what the first run showed
EVERY = 5.0  # seconds between two looks during a run: each costs a moment, and both sides of a comparison pay it
PATIENCE = 90.0  # a level can load slowly from a cold disk
PARTS = {"way": "from the main menu to the start", "run": "what is measured", "back": "from the end of the run to the start again"}
SAVE_LIMIT = 1 << 30


# --- keeping -------------------------------------------------------------------------------------------------------------

def folder(game: str) -> Path:
    return home() / "scenes" / (re.sub(r"[^a-z0-9]+", "-", game.lower()).strip("-") or "game")


def _path(game: str, name: str) -> Path:
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", name):
        raise Fail("Use a short lower-case name, such as dark-corridor.")
    return folder(game) / f"{name}.json"


def read(game: str, name: str) -> dict:
    p = _path(game, name)
    if not p.is_file():
        raise Fail(f"There is no scene called {name!r} for {game}. There are: " + (", ".join(names(game)) or "none") + ". Make one: fps scene record, or fps scene write.")
    return json.loads(p.read_text("utf-8"))


def names(game: str) -> list[str]:
    return sorted(p.stem for p in folder(game).glob("*.json"))


def keep(game: str, s: dict) -> None:
    p = _path(game, s["name"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s), "utf-8")
    os.replace(tmp, p)


def label(s: dict) -> str:
    """The scene's name in the books. Another version of the scene is another scene: its runs do not mix with the old ones."""
    return f"own scene {s['name']}, version {s['version']}: {s['text']}"


def allowed(scan: dict) -> None:
    if scan["anticheat"]:
        raise Fail(f"{scan['name']} uses {', '.join(scan['anticheat'])}. Keys pressed by a program look like a bot to it, and accounts get banned for that. Refused.")
    if sys.platform != "win32":
        raise Fail("Scenes are recorded and replayed on Windows only.")
    if not scan.get("exe"):
        raise Fail("No game exe found.")


# --- looking -------------------------------------------------------------------------------------------------------------

def _hex(grid: list[int]) -> str:
    return bytes(grid).hex()


def _grid(text: str) -> list[int]:
    return list(bytes.fromhex(text))


def look(exe: str) -> list[int] | None:
    """What the game shows now, small. None while it is behind another window or minimized."""
    try:
        return win.grid(*win.glance(exe)) if win.in_front(exe) else None
    except (Fail, OSError):
        return None


class Eyes(threading.Thread):
    """Looks at the game every so often, beside whatever else goes on."""

    def __init__(self, exe: str, every: float):
        super().__init__(daemon=True)
        self.exe, self.every, self.seen, self.over = exe, every, [], threading.Event()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.over.set()
        self.join(5)

    def run(self):
        begin, n = time.perf_counter(), 0
        while not self.over.wait(max(0.0, begin + n * self.every - time.perf_counter())):
            at = time.perf_counter()
            if g := look(self.exe):
                self.seen.append((at, g))
            n = max(n + 1, int((time.perf_counter() - begin) / self.every))

    def between(self, a: float, b: float) -> list[tuple[float, list[int]]]:
        return [(t - a, g) for t, g in self.seen if a <= t <= b]


def waits(events: list, views: list[tuple[float, list[int]]]) -> list[list]:
    """The presses that belong to a certain screen: [number of the event, how that screen looked]. Only where nobody was moving, and the picture was calm:
    a menu, a "press any key", the end of a loading screen. During a walk the clock decides."""
    out, busy, held = [], -1.0, set()
    for i, e in enumerate(events):
        if e[1] in "kb" and not e[3]:
            before = [v for v in views if e[0] - 1.6 <= v[0] <= e[0]]
            if not held and e[0] - busy >= 0.4 and len(before) >= 2 and win.alike(before[-1][1], before[-2][1]) >= CALM:
                out.append([i, _hex(before[-1][1])])
            held.add((e[1], e[2]))
        elif e[1] in "kb":
            held.discard((e[1], e[2]))
            continue  # letting go is not moving
        if e[1] != "c":
            busy = e[0]
    return out


def compare(first: list[list], now: list[tuple[float, list[int]]]) -> dict:
    """Did this run go where the first one went? Each look against the first run's look at the same time."""
    likes = []
    for at, text in first:
        near = min(now, key=lambda v: abs(v[0] - at), default=None)
        if near and abs(near[0] - at) <= EVERY / 2:
            likes.append(round(win.alike(_grid(text), near[1]), 2))
    share = sum(x >= SAME for x in likes) / len(likes) if likes else 0.0
    return {"likeness": likes, "share": round(share, 2), "same": bool(likes) and share >= SHARE}


# --- making --------------------------------------------------------------------------------------------------------------

def _new(game: str, exe: str, name: str, text: str) -> dict:
    old = json.loads(_path(game, name).read_text("utf-8")) if _path(game, name).is_file() else {}
    if len(text) < 10:
        raise Fail("Say what this scene is, so that somebody else could find it: which save or level, where, what happens.")
    return {"name": name, "text": text, "game": game, "exe": exe, "version": old.get("version", 0) + 1, "at": time.strftime("%Y-%m-%d %H:%M"), "start": "", "checked": None, "way": None, "run": None, "back": None}


def write(game: str, exe: str, name: str, text: str, way: list[str], run: list[str], back: list[str]) -> dict:
    """From steps. How it should look is learned the first time it is played: `scene check`."""
    s = _new(game, exe, name, text)
    for k, steps in (("way", way), ("run", run), ("back", back)):
        s[k] = {**hands.parse(steps), "steps": steps} if steps else None
    if not s["run"] or s["run"]["seconds"] < 5:
        raise Fail("--run: what is measured, at least 5 seconds. Standing still counts too: --run wait:20")
    keep(game, s)
    return s


def record(game: str, exe: str, name: str, text: str, mark: str = "f8", way: bool = False, back: bool = True, limit: float = hands.LONGEST, tell=lambda s: None, stop: threading.Event | None = None) -> dict:
    """The user plays, and says "here" with one key: at the start, at the end, and once more when they are back at the start."""
    s = _new(game, exe, name, text)
    if not win.is_running(exe):
        raise Fail(f"{exe} is not running.")
    book, wanted = hands.Notebook(mark), 3 if back else 2
    say = [f"Listening. {mark.upper()} at the start of the part that is to be measured.", f"Measured from here. {mark.upper()} at its end.",
           f"Now go back to the same start (load the save, or walk), stand and look exactly as before, and press {mark.upper()} once more."]
    pictures: dict = {}
    begun = time.perf_counter()
    with hands.Ears(book.hear), Eyes(exe, 0.5) as eyes:
        said, arrow = 0, None
        tell(say[0])
        while len(book.marks) < wanted:
            now = time.perf_counter()
            if stop and stop.is_set():
                raise Fail("Stopped. Nothing was saved.")
            if not win.is_running(exe):
                raise Fail("The game closed before the scene was complete. Nothing was saved.")
            if now - (book.marks[-1] if book.marks else begun) > limit:
                raise Fail(f"No {mark.upper()} for {limit:.0f} seconds. Nothing was saved.")
            book.front(win.in_front(exe), now)
            spot = hands.cursor_at(exe) if book.listening else None
            if spot and spot != arrow:
                book.cursor(now, *spot)
            arrow = spot
            if len(book.marks) > said:
                said = len(book.marks)
                C.WinDLL("user32").MessageBeep(0)  # heard; in a game nobody sees a text
                if said == 1:
                    try:
                        pictures["start"] = win.grab(exe)
                    except Fail:
                        pass
                if said < wanted:
                    tell(say[said])
            time.sleep(0.02)
        time.sleep(0.2)
    a, b, *c = book.marks
    if b - a < 5:
        raise Fail("The measured part is shorter than 5 seconds. Nothing was saved.")
    spans = {"run": (a, b), **({"way": (begun, a)} if way else {}), **({"back": (b, c[0])} if c else {})}
    for k, (x, y) in spans.items():
        s[k] = part(book.between(x, y), eyes.between(x, y), k)
    first = eyes.between(a - 1.5, a + 0.5)
    if not first or len(s["run"]["views"]) < 2:
        raise Fail("The pictures did not work: is the game in exclusive fullscreen? Borderless window, please. Nothing was saved.")
    s["start"] = _hex(min(first, key=lambda v: abs(v[0] - 1.5))[1])
    if c:
        end = eyes.between(c[0] - 1, c[0] + 1)
        s["closed"] = round(max((win.alike(_grid(s["start"]), g) for _, g in end), default=0), 2)
    keep(game, s)
    if "start" in pictures:
        w, h, raw = pictures["start"]
        win.png(folder(game) / f"{name}-start.png", w, h, raw)
    return s


def part(p: dict, views: list, kind: str) -> dict:
    """What was done, with the looks that a replay is checked by."""
    if kind == "run":
        keepers, last = [], -EVERY
        for t, g in views:
            if t - last >= EVERY - 0.3:
                keepers.append([round(t, 2), _hex(g)])
                last = t
        return {**p, "views": keepers, "last": _hex(views[-1][1]) if views else ""}
    return {**p, "waits": waits(p["events"], views), "first": _hex(views[0][1]) if views else ""}


# --- playing -------------------------------------------------------------------------------------------------------------

class Driver:
    """with Driver(game, name) as d: d.to_start(); d.run() — as often as wanted."""

    def __init__(self, game: str, name: str, check=None, tell=lambda s: None):
        self.s = self._load(game, name)
        self.game, self.exe, self.check, self.tell = game, self.s["exe"], check, tell
        self.hands, self.at_end, self.windows = hands.Hands(self.exe), False, []
        self.seconds = (self.s["run"] or {}).get("seconds", 0)

    _load = staticmethod(read)

    def keep(self) -> None:
        keep(self.game, self.s)

    def __enter__(self):
        if not win.is_running(self.exe):
            raise Fail(f"{self.exe} is not running. Start it with `fps launch`.")
        win.show(self.exe)
        self.hands.__enter__()
        return self

    def __exit__(self, *_):
        self.hands.__exit__()

    def _alike(self, text: str) -> float:
        g = look(self.exe)
        return win.alike(_grid(text), g) if g and text else 0.0

    def _until(self, text: str, patience: float, what: str, times: int = 1) -> float:
        """Wait until the screen shows this. Returns how long it took."""
        began, right, best = time.perf_counter(), 0, 0.0
        while True:
            now = self._alike(text)
            best, right = max(best, now), right + 1 if now >= SAME else 0
            if right >= times:
                return time.perf_counter() - began
            if time.perf_counter() - began > patience:
                try:
                    got = f" Now: {win.shots(self.exe, folder(self.game), self.s['name'] + '-lost')[0]}"
                except (Fail, OSError):
                    got = ""
                raise Fail(f"LOST ON THE WAY. {what} (likeness {best:.2f} at best, the same place gives 0.9).{got}\nNothing was measured. Look at the picture: another menu, a question, a death? Then go to the start by hand, or record the scene again.")
            self.hands.wait(time.perf_counter() + 0.25, self.check)

    def _go(self, kind: str) -> None:
        p = self.s[kind]
        known = {i: g for i, g in p.get("waits") or []}
        count = iter(range(len(p["events"])))

        def before(e, _):
            i = next(count)
            return self._until(known[i], PATIENCE, f"Step {i + 1} of \"{PARTS[kind]}\" belongs to a screen that did not come up") if i in known else 0.0
        learn = "waits" not in p
        with Eyes(self.exe, 0.5) as eyes:
            began = self.hands.play(p["events"], p["seconds"], None if learn else before, self.check)
            if learn:
                self.s[kind] = part(p, eyes.between(began, time.perf_counter()), kind)
                self.keep()

    def to_start(self) -> None:
        """Back to where the run begins, whatever it takes: nothing, the way back, or the whole way from the main menu."""
        s, went = self.s, ""
        if not s["start"] and not self.at_end:  # never played before: this is how the start looks
            if s["way"]:
                self.tell("First time: from the main menu to the start.")
                self._go("way")
                self.hands.wait(time.perf_counter() + 1.5, self.check)
            if not (g := look(self.exe)):
                raise Fail("No picture of the game: exclusive fullscreen? Borderless window, please.")
            s["start"] = _hex(g)
            keep(self.game, s)
            win.shots(self.exe, folder(self.game), s["name"] + "-start")
            return
        if self.at_end and s["back"]:
            went = "back"
        elif self._alike(s["start"]) < SAME:  # the main menu, or where the last round of an earlier command ended?
            went = next((w for w, g in (("way", (s["way"] or {}).get("first", "")), ("back", s["run"].get("last", ""))) if s[w] and self._alike(g) >= SAME), "")
            if not went:
                raise Fail(f"The game does not show the start of this scene. Go there first: {s['text']}\n  {folder(self.game) / (s['name'] + '-start.png')}")
        if went:
            self.tell(f"Going {PARTS[went]}.")
            self._go(went)
        self._until(s["start"], PATIENCE, "The start did not come up", 2)
        self.at_end = False

    def run(self) -> dict:
        """The measured part, once. Says whether it went where the first run went."""
        p = self.s["run"]
        with Eyes(self.exe, EVERY if "views" in p else 1.0) as eyes:
            a = win.clock_ms()
            began = self.hands.play(p["events"], p["seconds"], None, self.check)
            self.windows.append((a, win.clock_ms()))
            seen = eyes.between(began - 0.2, time.perf_counter())
        self.at_end = True
        if "views" not in p:
            if g := look(self.exe):
                seen.append((time.perf_counter() - began, g))
            self.s["run"] = part(p, seen, "run")
            self.keep()
            return {"likeness": [1.0] * len(seen), "share": 1.0, "same": True, "first": True}
        return compare(p["views"], seen)

    def measured(self, take) -> dict:
        return measured(self, take)

    def loop(self, seconds: float) -> None:
        """Round after round for about this long. A round is never cut in half."""
        end, first = time.time() + seconds, True
        while first or time.time() + self.seconds / 2 < end:
            if not first and not self.s["back"]:
                break
            self.to_start()
            self.run()
            first = False


def repeats(s: dict) -> bool:
    return bool(s["back"]) or not s["run"]["events"]


def measured(d: Driver, take, again: int = 2) -> dict:
    """One counted run: to the start, `take(during)` measures while `during()` plays. A run that went elsewhere is done again, and never counted."""
    for i in range(again + 1):
        d.to_start()
        said: dict = {}
        m = take(lambda: said.update(d.run()))
        if said.get("same"):
            return {**m, "way": said["share"]}
        d.tell(f"This run went somewhere else ({said.get('share', 0):.0%} of its looks were like the first run). Not counted." + (" Again." if i < again and repeats(d.s) else ""))
        if not repeats(d.s):
            break
    raise Fail("The runs do not go the same way, so they cannot be compared. Shorter, away from enemies, from a save that stands still; or record the scene again.")


def frames(game: str, d: Driver, dog) -> dict | None:
    """One round's frame times, counted by the lab. None: there is no lab in the game."""
    if not lab.active(game):
        return None
    s, where = lab.state(game), lab.folder(game)
    lab.connect(s, where)
    dll = lab.build(where, s["bits"])[0] if s["set"] else None
    m = measured(d, lambda during: lab._measure(s, where, dog, dll, [], 0, d.seconds, during=during))
    m.pop("trial")
    return m


def check(game: str, name: str, times: int = 4, tell=lambda s: None) -> dict:
    """The benchmark on trial, before anything is measured with it: does it go the same way every time, and what is the smallest gain it could prove?"""
    s = read(game, name)
    if times > 1 and not repeats(s):
        raise Fail("This scene has no way back to its start, so it plays once for each start of the game. Record it with a way back (loading the save again is enough), or --times 1.")
    rounds = []
    with win.Watchdog(s["exe"]) as dog, Driver(game, name, dog.check, tell) as d:
        for i in range(times):
            tell(f"Round {i + 1} of {times}: {d.seconds:.0f} s")
            if m := frames(game, d, dog):
                rounds.append({k: m[k] for k in ("avg_fps", "low1_fps", "hitches_per_min", "way")})
            else:
                rounds.append({"way": measured(d, lambda during: during() or {})["way"]})
        s = d.s
    s["checked"] = {"at": time.strftime("%Y-%m-%d %H:%M"), "rounds": rounds, **verdict(rounds)}
    keep(game, s)
    return s


def verdict(rounds: list[dict]) -> dict:
    fps = [r["avg_fps"] for r in rounds if "avg_fps" in r]
    if len(fps) < 3:
        return {"proves": None}
    spread = (max(fps) - min(fps)) / st.fmean(fps)
    warm = fps[1:]  # the first round loads and compiles
    calm = (max(warm) - min(warm)) / st.fmean(warm)
    return {"spread": round(spread, 4), "calm": round(calm, 4), "proves": round(max(bench.MIN_CHANGE, calm), 4), "warms_up": spread > 2 * calm and spread > 0.03}


def describe(s: dict) -> str:
    L = [f"{s['name']} (version {s['version']}): {s['text']}"]
    L += [f"  {k:<5}{s[k]['seconds']:6.1f} s  {PARTS[k]}, {sum(e[1] in 'kb' and not e[3] for e in s[k]['events'])} presses" + (f", {n} of them wait for their screen" if (n := len(s[k].get("waits") or [])) else "") for k in PARTS if s[k]]
    if s.get("closed", 1) < SAME:
        L.append(f"  ! The way back did not end at the start (likeness {s['closed']}). Record it again: stand and look exactly as at the beginning.")
    c = s["checked"]
    if not c:
        return "\n".join(L + ["  Not checked yet. Before you believe it: fps scene check"])
    for i, r in enumerate(c["rounds"]):
        L.append(f"  round {i + 1}: " + (f"{r['avg_fps']} fps, 1% low {r['low1_fps']}, {r['hitches_per_min']} hitches a minute, " if "avg_fps" in r else "") + f"{r['way']:.0%} of the looks like the first run")
    if c["proves"] is None:
        L.append("  It goes the same way. How steady its numbers are is not known: that takes the lab in the game, and three rounds.")
    else:
        L.append(f"  The same game, {c['calm']:.1%} apart after the first round. SMALLEST GAIN IT CAN PROVE: about {c['proves']:.0%}." + (" The first round is slower: always throw one away." if c["warms_up"] else "")
                 + (" That is a lot. Shorter, calmer, no enemies, or more runs a side." if c["proves"] > 0.1 else ""))
    return "\n".join(L)


# --- saves ---------------------------------------------------------------------------------------------------------------

def save_folders(name: str, appid: str | None = None) -> list[Path]:
    """Where this game probably keeps its saves: folders with its name in the usual places, up to one publisher deep."""
    h, out = Path.home(), []
    roots = [h / "Documents/My Games", h / "Documents", h / "OneDrive/Documents/My Games", h / "OneDrive/Documents", h / "Saved Games", *(h / "AppData" / x for x in ("Roaming", "Local", "LocalLow"))]

    def inside(d):
        try:
            return [x for x in d.iterdir() if x.is_dir()]
        except OSError:
            return []
    for r in roots:
        for d in inside(r):
            if score(d.name, name) >= 0.9:
                out.append(d)
            elif r.name not in ("Documents", "My Games"):
                out += [x for x in inside(d) if score(x.name, name) >= 0.9]
    if appid:
        from .games import _reg
        if steam := _reg("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"):
            out += [d for u in inside(Path(steam) / "userdata") if (d := u / str(appid)).is_dir()]
    return [d for d in dict.fromkeys(out) if storage.size(d)]


def _listing(folders: list[Path]) -> dict:
    out = {}
    for d in folders:
        for base, _, files in os.walk(d):
            for f in files:
                p = Path(base) / f
                try:
                    i = p.stat()
                except OSError:
                    continue
                out[str(p)] = [i.st_size, int(i.st_mtime)]
    return out


def back_up(game: str, folders: list[Path], using: Path | None = None) -> dict:
    """A copy of the saves before a program plays. The newest five stay, and always the first one: from before any program played."""
    files = _listing(folders)
    need = sum(x[0] for x in files.values())
    if not files:
        raise Fail("No saves found. Where does the game keep them? --saves \"<folder>\". It has none, or they are only in the cloud? --no-saves \"<how you know>\"")
    if need > SAVE_LIMIT:
        raise Fail(f"{', '.join(map(str, folders))}: {storage.human(need)}. That is more than saves. Name the folder of the saves: --saves \"<folder>\"")
    storage.room(need)
    where = folder(game) / "saves"
    where.mkdir(parents=True, exist_ok=True)
    out = where / f"{time.strftime('%Y%m%d-%H%M%S')}.zip"
    with zipfile.ZipFile(out.with_suffix(".tmp"), "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.replace(":", "", 1).replace("\\", "/").lstrip("/"))
        z.writestr("listing.json", json.dumps({"files": files, "folders": [str(d) for d in folders]}))
    os.replace(out.with_suffix(".tmp"), out)
    for old in sorted(where.glob("*.zip"))[1:-5]:
        if old != using:
            old.unlink()
    return {"zip": str(out), "files": len(files), "size": need, "folders": [str(d) for d in folders]}


def guard(scan: dict, saves: list[str] = (), none: str = "") -> dict:
    """Before a program plays: is it allowed at all, and are the saves safe? The answer about the folders is kept, so this asks only once."""
    allowed(scan)
    where = folder(scan["name"]) / "saves.txt"
    if none:
        if len(none) < 15:
            raise Fail("--no-saves: one real sentence. How do you know that there is nothing to lose?")
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text(f"none: {none}\n", "utf-8")
    elif saves:
        if missing := [x for x in saves if not Path(x).is_dir()]:
            raise Fail(f"No such folder: {', '.join(missing)}")
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text("".join(f"{Path(x).resolve()}\n" for x in saves), "utf-8")
    said = where.read_text("utf-8").splitlines() if where.is_file() else []
    if said and said[0].startswith("none: "):
        return {"zip": "", "files": 0, "folders": [], "why": said[0][6:]}
    folders = [Path(x) for x in said if Path(x).is_dir()] or save_folders(scan["name"], scan.get("appid"))
    newest = next(iter(sorted((folder(scan["name"]) / "saves").glob("*.zip"), reverse=True)), None)
    if newest and folders and not changed_saves(str(newest)):
        return {"zip": str(newest), "files": 0, "folders": [str(d) for d in folders]}
    return back_up(scan["name"], folders)


def changed_saves(z: str) -> list[str]:
    """Which saves are not what they were before the program played."""
    with zipfile.ZipFile(z) as f:
        was = json.loads(f.read("listing.json"))
    now = _listing([Path(d) for d in was["folders"]])
    return sorted(k for k in {*was["files"], *now} if was["files"].get(k) != now.get(k))


def put_back(game: str, exe: str, which: str = "") -> dict:
    """The saves as they were. What is there now is copied first: this can be taken back too."""
    if win.is_running(exe):
        raise Fail("Close the game first.")
    there = sorted((folder(game) / "saves").glob("*.zip"))
    z = next((p for p in reversed(there) if not which or p.stem == which), None)
    if not z:
        raise Fail(f"No copy of the saves{' called ' + which if which else ''}. There are: " + (", ".join(p.stem for p in there) or "none"))
    with zipfile.ZipFile(z) as f:
        was = json.loads(f.read("listing.json"))
        folders = [Path(d) for d in was["folders"]]
        now = back_up(game, folders, z) if _listing(folders) else None
        n = 0
        for path in was["files"]:
            to = Path(path)
            if not any(d in to.parents for d in folders):
                raise Fail(f"{z.name} names a file outside its own folders. Nothing more was put back.")
            to.parent.mkdir(parents=True, exist_ok=True)
            with f.open(path.replace(":", "", 1).replace("\\", "/").lstrip("/")) as a, open(to, "wb") as b:
                shutil.copyfileobj(a, b)
            os.utime(to, (was["files"][path][1],) * 2)
            n += 1
    return {"from": z.stem, "files": n, "before": now["zip"] if now else ""}
