"""Ready-made actions, so that no test waits for somebody to click through a menu: "load-save", "quit-to-menu", a graphics preset, and the way back after a freeze.

An action is a short scene (scene.py): what was pressed, and how the screen looked before each press, so it cannot run through the wrong menu. The user shows it once with `teach`, or the agent
writes it as steps. A preset is a saved set of config changes and goes through `fps apply`, with all of its questions and its undo."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

from . import Fail, hands, launch, scene, win

LOAD = "load-save"  # what `recover` plays after a start, if somebody taught it


def folder(game: str) -> Path:
    return scene.folder(game) / "actions"


def _path(game: str, name: str) -> Path:
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", name):
        raise Fail("Use a short lower-case name, such as load-save.")
    return folder(game) / f"{name}.json"


def names(game: str) -> list[str]:
    return sorted(p.stem for p in folder(game).glob("*.json"))


def read(game: str, name: str) -> dict:
    p = _path(game, name)
    if not p.is_file():
        raise Fail(f"No action {name!r} for {game}. There are: " + (", ".join(names(game)) or "none") + ". The user shows it once: fps act teach. Or from steps: fps act write.")
    return json.loads(p.read_text("utf-8"))


def keep(game: str, s: dict) -> dict:
    p = _path(game, s["name"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s), "utf-8")
    os.replace(tmp, p)
    return s


def _new(game: str, exe: str, name: str, text: str) -> dict:
    if len(text) < 10:
        raise Fail("--text: where it starts and where it ends, such as \"from the main menu into the newest save, until I can walk\".")
    return {"name": name, "text": text, "game": game, "exe": exe, "at": time.strftime("%Y-%m-%d %H:%M"), "way": None, "run": None, "back": None, "start": "", "end": ""}


def write(game: str, exe: str, name: str, text: str, steps: list[str]) -> dict:
    """From steps. The screens are learned the first time it is played."""
    return keep(game, {**_new(game, exe, name, text), "way": {**hands.parse(steps), "steps": steps}})


def teach(game: str, exe: str, name: str, text: str, mark: str = "f8", limit: float = hands.LONGEST, tell=lambda s: None) -> dict:
    """The user does it once, between two presses of one key. The screen at the second press is how it has to end."""
    s = _new(game, exe, name, text)
    if not win.is_running(exe):
        raise Fail(f"{exe} is not running.")
    book, began, said = hands.Notebook(mark), time.perf_counter(), 0
    tell(f"Listening. {mark.upper()} where it starts, then do it, then {mark.upper()} once more when the game stands still at the end.")
    with hands.Ears(book.hear), scene.Eyes(exe, 0.5) as eyes:
        while len(book.marks) < 2:
            now = time.perf_counter()
            if not win.is_running(exe):
                raise Fail("The game closed. Nothing was saved.")
            if now - began > limit:
                raise Fail(f"No {mark.upper()} for {limit:.0f} seconds. Nothing was saved.")
            book.front(win.in_front(exe), now)
            if book.listening and (spot := hands.cursor_at(exe)):
                book.cursor(now, *spot)
            if len(book.marks) > said:
                said, began = len(book.marks), now
                tell(f"Started. {mark.upper()} at the end.")
            time.sleep(0.02)
        time.sleep(0.6)
    a, b = book.marks
    s["way"] = scene.part(book.between(a, b), eyes.between(a, b), "way")
    end = eyes.between(b - 1, b + 0.6)
    if not s["way"]["events"] or not end:
        raise Fail("Nothing was pressed, or the pictures did not work (borderless window, please). Nothing was saved.")
    s["end"] = scene._hex(end[-1][1])
    return keep(game, s)


class Player(scene.Driver):
    _load = staticmethod(read)

    def keep(self) -> None:
        keep(self.game, self.s)

    def play(self) -> None:
        s, first = self.s, (self.s["way"] or {}).get("first", "")
        if first:
            self._until(first, 20, f"\"{s['name']}\" starts elsewhere: {s['text']}")
        self._go("way")
        if s["end"]:
            self._until(s["end"], scene.PATIENCE, f"\"{s['name']}\" was played, but the game does not show its end")
        else:
            self.hands.wait(time.perf_counter() + 2, self.check)
            if g := scene.look(self.exe):
                s["end"] = scene._hex(g)
                self.keep()


def do(game: str, name: str, tell=lambda s: None) -> dict:
    s = read(game, name)
    began = time.time()
    with win.Watchdog(s["exe"]) as dog, Player(game, name, dog.check, tell) as p:
        p.play()
    return {"name": name, "seconds": round(time.time() - began, 1), "first_time": not s["end"]}


def describe(s: dict) -> str:
    n = sum(e[1] in "kb" and not e[3] for e in s["way"]["events"])
    return f"{s['name']}: {s['text']} ({s['way']['seconds']:.0f} s, {n} presses, " + (f"{len(s['way']['waits'])} wait for their screen)" if s["way"].get("waits") is not None else "not played yet: the first time it learns the screens, so look at it)")


# --- presets ----------------------------------------------------------------------------------------------------------

def _presets(game: str) -> Path:
    return folder(game) / "presets"


def presets(game: str) -> list[str]:
    return sorted(p.stem for p in _presets(game).glob("*.json"))


def save_preset(game: str, name: str, inis: list[str], files: list[str], base: Path) -> dict:
    """inis: changes as `fps apply --ini` takes them. files: whole config files, saved as they are now, after somebody set the preset in the game's menu."""
    _path(game, name)  # only for the name
    if not inis and not files:
        raise Fail("What belongs to the preset? --ini \"<file>::<section>::<key>=<value>\", or --file <config file> to save it as it is now.")
    kept = []
    for i, x in enumerate(files):
        p = base / Path(os.path.expandvars(x)).expanduser()
        if not p.is_file() or p.stat().st_size > 4 << 20 or p.read_bytes()[:2] == b"MZ":
            raise Fail(f"{x} is not a config file.")
        to = _presets(game) / f"{name}-{i}{p.suffix}"
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(p.read_bytes())
        kept.append([str(to), str(p)])
    r = {"name": name, "ini": inis, "files": kept, "at": time.strftime("%Y-%m-%d %H:%M")}
    _presets(game).mkdir(parents=True, exist_ok=True)
    (_presets(game) / f"{name}.json").write_text(json.dumps(r, indent=1), "utf-8")
    return r


def preset(game: str, name: str) -> dict:
    p = _presets(game) / f"{name}.json"
    if not p.is_file():
        raise Fail(f"No preset {name!r} saved for {game}. There are: " + (", ".join(presets(game)) or "none") + ". Set it in the game's menu, close the game, then: fps act preset ... --save --file <config file>")
    return json.loads(p.read_text("utf-8"))


# --- after a freeze ---------------------------------------------------------------------------------------------------

def frozen(exe: str, seconds: float = 8) -> bool:
    """Its window answers nobody, look after look."""
    end = time.time() + seconds
    while time.time() < end:
        h = win.main_window(exe)
        if not h or not win._user().IsHungAppWindow(h):
            return False
        time.sleep(1)
    return True


def recover(g: dict, exe: str, words: str = "", tell=lambda s: None) -> dict:
    """From frozen, crashed or closed back to the same place: end it, start it through its store, load the save. By force only when it is really frozen AND the user allowed that."""
    name, game, forced = Path(exe).name, g["name"], False
    if win.is_running(name):
        stuck = frozen(name)
        if not stuck and not win.close(name):
            raise Fail(f"{name} answers, but it did not close when asked. It may be asking something ({'; '.join(win.dialogs(name)) or 'look at the screen'}). Never by force while it answers.")
        if stuck and not win.close(name, 15):
            if len(words) < 8:
                raise Fail(f"{name} is frozen and does not close. Ending it by force can cost what was not saved, so that is the user's decision: --end-frozen \"<their words>\". Did they start it themselves and play? Then ask them first, always.")
            for p in win.pids(name):
                subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True, stdin=subprocess.DEVNULL)
            time.sleep(3)
            forced = True
            if win.is_running(name):
                raise Fail(f"{name} cannot be ended. Restart the PC, says Windows.")
    tell("Starting it again.")
    r = launch.start(g, exe, [])
    if r["problem"]:
        return {**r, "forced": forced, "loaded": False}
    loaded = LOAD in names(game)
    if loaded:
        tell(f"Playing {LOAD}.")
        do(game, LOAD, tell)
    return {**r, "forced": forced, "loaded": loaded}
