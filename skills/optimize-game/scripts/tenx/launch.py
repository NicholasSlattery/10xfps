"""Start a game the way its store does. An exe started directly has no login: Epic games then open a sign-in page in the
browser on every launch, and Steam games restart themselves without your launch options."""
from __future__ import annotations

import ctypes as C
import os
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

from . import Fail, games


def _running(exe: str) -> bool:
    r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH"], capture_output=True, text=True, errors="replace")
    return exe.lower() in r.stdout.lower()


def dialogs(exe: str) -> list[str]:
    """Text of message boxes the game has open ("Previous launch was unsuccessful. Start in safe mode?")."""
    r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace")
    pids = {int(line.split('","')[1]) for line in r.stdout.splitlines() if line.lower().startswith(f'"{exe.lower()}"')}
    u, out = C.WinDLL("user32"), []
    kind = C.WINFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)
    for f, a in (("EnumWindows", (kind, C.c_void_p)), ("EnumChildWindows", (C.c_void_p, kind, C.c_void_p)), ("IsWindowVisible", (C.c_void_p,)),
                 ("GetWindowThreadProcessId", (C.c_void_p, C.c_void_p)), ("GetClassNameW", (C.c_void_p, C.c_wchar_p, C.c_int)),
                 ("GetWindowTextW", (C.c_void_p, C.c_wchar_p, C.c_int))):
        getattr(u, f).argtypes = a

    def text(h, get="GetWindowTextW"):
        b = C.create_unicode_buffer(400)
        getattr(u, get)(h, b, 400)
        return b.value.strip()

    @kind
    def look(h, _):
        pid = C.c_uint32()
        u.GetWindowThreadProcessId(h, C.byref(pid))
        if pid.value in pids and u.IsWindowVisible(h) and text(h, "GetClassNameW") == "#32770":
            parts = [text(h)]

            @kind
            def child(c, _):
                parts.append(text(c))
                return 1
            u.EnumChildWindows(h, child, None)
            out.append(" | ".join(x for x in parts if x))
        return 1
    u.EnumWindows(look, None)
    return out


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
    return [game["exe"], *args]


def start(game: dict, exe: str, args: list[str], wait: int = 90) -> dict:
    if sys.platform != "win32":
        raise Fail("Start the game from its launcher.")
    name = Path(exe).name
    if _running(name):
        raise Fail(f"{name} is running already.")
    c = command({**game, "exe": exe}, args)
    if isinstance(c, str):
        os.startfile(c)
    else:
        subprocess.Popen(c, cwd=str(Path(exe).parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + wait
    while time.time() < end:
        if _running(name):
            for _ in range(8):  # these boxes come up in the first seconds
                time.sleep(1)
                if box := dialogs(name):
                    return {"exe": name, "through": game["store"], "dialogs": box}
            return {"exe": name, "through": game["store"], "dialogs": []}
        time.sleep(1)
    raise Fail(f"{name} did not start within {wait} seconds. Is the store's launcher open and signed in?")
