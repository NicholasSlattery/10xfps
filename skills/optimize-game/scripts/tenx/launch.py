"""Start a game the way its store does. An exe started directly has no login: Epic games then open a sign-in page in the
browser on every launch, and Steam games restart themselves without your launch options."""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

from . import Fail, games, win


def command(game: dict, args: list[str]) -> list[str] | str:
    """A list to run, or a link to open."""
    if game["store"] == "steam":
        steam = games._reg("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamExe")
        if not steam:
            raise Fail("Steam was not found.")
        return [str(Path(steam)), "-applaunch", game["appid"], *args]
    if game["store"] == "epic":
        if not game.get("epic_id"):
            raise Fail("Epic's id for this game was not found. Start it from the Epic launcher.")
        if args:
            raise Fail("Epic takes launch options only from its own window: Library > the three dots at the game > Manage > Launch Options > "
                       f"{subprocess.list2cmdline(args)}\nAsk the user to paste that, then run this again without options, and to remove it afterwards.")
        return f"com.epicgames.launcher://apps/{urllib.parse.quote(game['epic_id'], safe='')}?action=launch&silent=true"
    if game["store"] == "ubisoft":
        uid = game.get("ubisoft_id") or ""
        if not (uid.isascii() and uid.isdecimal()):
            raise Fail("Could not find a numeric Ubisoft Connect game ID. Start it from Ubisoft Connect.")
        if args:
            raise Fail("Set launch options in Ubisoft Connect, then run this again without options.")
        return f"uplay://launch/{uid}/0"
    return [game["exe"], *args]


def start(game: dict, exe: str, args: list[str], wait: int = 90, settle: int = 20) -> dict:
    """Returns once the game has a window and has asked nothing for a while. A question, a crash or a sign-in page ends the wait at once."""
    if sys.platform != "win32":
        raise Fail("Start the game from its launcher.")
    name = Path(exe).name
    if win.is_running(name):
        raise Fail(f"{name} is running already.")
    c = command({**game, "exe": exe}, args)
    dog = win.Watchdog(name, focus=False)  # what was open before
    if isinstance(c, str):
        os.startfile(c)
    else:
        subprocess.Popen(c, cwd=str(Path(exe).parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    begun = time.time()
    while not win.is_running(name):
        if time.time() - begun > wait:
            raise Fail(f"{name} did not start within {wait} seconds. Is the store's launcher open and signed in?")
        time.sleep(0.5)
    seen = 0
    while time.time() - begun < wait and seen < settle:
        time.sleep(1)
        dog.look()
        if dog.problem:
            if not win.is_running(name) and "is not running any more" in dog.problem:
                # Ubisoft Connect can spend half a minute syncing between the
                # bootstrap process and the real game. Never request a second launch.
                grace = 45 if game["store"] == "ubisoft" and not seen else 3
                for _ in range(grace):
                    if time.time() - begun >= wait or win.is_running(name):
                        break
                    time.sleep(1)
                if win.is_running(name):
                    seen = 0
                    continue
            return {"exe": name, "through": game["store"], "problem": dog.problem, "seconds": round(time.time() - begun)}
        seen += 1 if win.main_window(name) else 0
    return {"exe": name, "through": game["store"], "problem": "" if seen else f"No window yet for {name}. Check the launcher before trying again.", "seconds": round(time.time() - begun)}
