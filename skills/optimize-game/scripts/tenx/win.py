"""What is on the screen: programs, windows, message boxes, pictures of the game. Read-only, and quick enough to ask every second."""
from __future__ import annotations

import ctypes as C
import re
import struct
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path

from . import Fail

BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe", "iexplore.exe"}
REPORTER = re.compile(r"crash|werfault|bugsplat|bugreport|errorreport|reporter", re.I)
KIND = C.WINFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p) if sys.platform == "win32" else None


class _Entry(C.Structure):
    _fields_ = [("size", C.c_uint32), ("usage", C.c_uint32), ("pid", C.c_uint32), ("heap", C.c_size_t), ("module", C.c_uint32), ("threads", C.c_uint32),
                ("parent", C.c_uint32), ("prio", C.c_int32), ("flags", C.c_uint32), ("name", C.c_wchar * 260)]


class _Rect(C.Structure):
    _fields_ = [(x, C.c_int) for x in ("l", "t", "r", "b")]


def processes() -> dict[int, str]:
    """pid -> name, lower case"""
    if sys.platform != "win32":
        return {}
    k = C.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = C.c_void_p
    for f in ("Process32FirstW", "Process32NextW"):
        getattr(k, f).argtypes = (C.c_void_p, C.c_void_p)
    k.CloseHandle.argtypes = (C.c_void_p,)
    snap, e, out = k.CreateToolhelp32Snapshot(2, 0), _Entry(), {}
    if not snap or snap == C.c_void_p(-1).value:
        return {}
    e.size = C.sizeof(e)
    ok = k.Process32FirstW(snap, C.byref(e))
    while ok:
        out[e.pid] = e.name.lower()
        ok = k.Process32NextW(snap, C.byref(e))
    k.CloseHandle(snap)
    return out


def pids(exe: str) -> set[int]:
    return {p for p, n in processes().items() if n == exe.lower()}


def _user():
    u = C.WinDLL("user32")
    for f, a in (("EnumWindows", (KIND, C.c_void_p)), ("EnumChildWindows", (C.c_void_p, KIND, C.c_void_p)), ("IsWindowVisible", (C.c_void_p,)),
                 ("GetWindowThreadProcessId", (C.c_void_p, C.c_void_p)), ("GetClassNameW", (C.c_void_p, C.c_wchar_p, C.c_int)), ("GetWindowTextW", (C.c_void_p, C.c_wchar_p, C.c_int)),
                 ("IsHungAppWindow", (C.c_void_p,)), ("GetClientRect", (C.c_void_p, C.c_void_p)), ("ClientToScreen", (C.c_void_p, C.c_void_p)), ("IsIconic", (C.c_void_p,)),
                 ("PostMessageW", (C.c_void_p, C.c_uint, C.c_size_t, C.c_size_t)), ("GetDC", (C.c_void_p,)), ("ReleaseDC", (C.c_void_p, C.c_void_p)), ("SetForegroundWindow", (C.c_void_p,))):
        getattr(u, f).argtypes = a
    u.GetForegroundWindow.restype = u.GetDC.restype = C.c_void_p
    return u


def _text(u, h, get="GetWindowTextW") -> str:
    b = C.create_unicode_buffer(400)
    getattr(u, get)(h, b, 400)
    return b.value.strip()


def _pid(u, h) -> int:
    p = C.c_uint32()
    u.GetWindowThreadProcessId(h, C.byref(p))
    return p.value


def windows(of: set[int] | None = None) -> list[dict]:
    """Visible top-level windows: handle, pid, class, title."""
    if sys.platform != "win32":
        return []
    u, out = _user(), []

    @KIND
    def look(h, _):
        if u.IsWindowVisible(h) and (of is None or _pid(u, h) in of):
            out.append({"h": h, "pid": _pid(u, h), "class": _text(u, h, "GetClassNameW"), "title": _text(u, h)})
        return 1
    u.EnumWindows(look, None)
    return out


def _parts(h) -> str:
    u, parts = _user(), []
    parts.append(_text(u, h))

    @KIND
    def child(c, _):
        parts.append(_text(u, c))
        return 1
    u.EnumChildWindows(h, child, None)
    return " | ".join(x for x in parts if x)


def dialogs(exe: str) -> list[str]:
    """Text of message boxes the game has open ("Previous launch was unsuccessful. Start in safe mode?")."""
    return [_parts(w["h"]) for w in windows(pids(exe)) if w["class"] == "#32770"]


def main_window(exe: str) -> int | None:
    u, best = _user(), (0, None)
    for w in windows(pids(exe)):
        r = _Rect()
        if not u.GetClientRect(w["h"], C.byref(r)):
            continue
        # Far Cry 6 reports a zero-sized client when minimized. Keep that
        # handle for show(), but prefer any window with a real picture.
        area = r.r * r.b
        if area > best[0] or (best[1] is None and u.IsIconic(w["h"])):
            best = area, w["h"]
    return best[1]


class Watchdog(threading.Thread):
    """Looks once a second while the game runs. `with Watchdog(exe) as w: ... w.check()` raises as soon as waiting makes no sense any more."""

    def __init__(self, exe: str, focus: bool = True):
        super().__init__(daemon=True)
        self.exe, self.focus, self.problem, self.notes = exe.lower(), focus, "", []
        self.over, self.away, self.hung = threading.Event(), 0, 0
        self.patience = 5 if focus else 60  # looks in a row. A game that is still loading often answers nobody for half a minute
        self.tabs = {(w["h"], w["title"]) for w in self._browsers()}
        self.old = set(processes())

    @staticmethod
    def _browsers() -> list[dict]:
        return windows({p for p, n in processes().items() if n in BROWSERS})

    def __enter__(self):
        if sys.platform == "win32":
            C.WinDLL("kernel32").SetThreadExecutionState(0x80000003)  # nobody touches the PC during a long test: with the display asleep the game stops drawing
            self.look()
            self.start()
        return self

    def __exit__(self, *_):
        if sys.platform == "win32":
            C.WinDLL("kernel32").SetThreadExecutionState(0x80000000)
        self.over.set()

    def run(self):
        while not self.over.wait(1):
            try:
                self.look()
            except OSError:
                continue

    def look(self) -> None:
        every = processes()
        mine = {p for p, n in every.items() if n == self.exe}
        crash = [n for p, n in every.items() if p not in self.old and REPORTER.search(n) and windows({p})]
        if crash:
            self.problem = f"The game crashed: {crash[0]} is open. Read the crash with `fps crash \"<game>\"`, and close that window."
        elif not mine:
            self.problem = f"{self.exe} is not running any more. Closed by the user, finished, or crashed? `fps crash \"<game>\"` shows the newest crash file."
        elif box := dialogs(self.exe):
            self.problem = f"The game waits for an answer: {box[0]}\n  Ask the user to answer it. Safe mode can reset settings."
        elif new := [w for w in self._browsers() if w["title"] and not any(w["h"] == h for h, _ in self.tabs)]:
            self.problem = f"A browser window opened: {new[0]['title']!r}. A sign-in page? Then the game was not started through its store. Ask the user."
        else:
            self.problem = ""
            u = _user()
            front = _pid(u, u.GetForegroundWindow())
            self.away = self.away + 1 if self.focus and front not in mine else 0
            h = main_window(self.exe)
            self.hung = self.hung + 1 if h and u.IsHungAppWindow(h) else 0
            if self.hung >= self.patience:
                self.problem = "The game's window does not answer any more (Windows would write 'not responding')."
            elif self.away >= 4:
                self.problem = (f"The game is not in front any more, {every.get(front, 'another program')} is. Many games stop or slow down in the background, so "
                                "these numbers would be wrong. Ask the user to click the game.")
        if self.problem and self.problem not in self.notes:
            self.notes.append(self.problem)

    def check(self) -> None:
        if self.problem:
            raise Fail("STOPPED EARLY. " + self.problem)

    def sleep(self, seconds: float) -> None:
        end = time.time() + seconds
        while (left := end - time.time()) > 0:
            self.check()
            time.sleep(min(0.5, left))


def close(exe: str, wait: int = 30) -> bool:
    """Ask the game to close, the way the X button does. Never by force: that costs saves, and safe-mode questions at the next start."""
    u = _user()
    for w in windows(pids(exe)):
        u.PostMessageW(w["h"], 0x10, 0, 0)
    end = time.time() + wait
    while time.time() < end:
        if not pids(exe):
            return True
        time.sleep(0.5)
    return False


# --- pictures --------------------------------------------------------------------------------------------------------

def png(path: Path, w: int, h: int, bgrx: bytes, stride: int = 0) -> None:
    """24-bit PNG from 32-bit rows, blue first."""
    stride, rows = stride or w * 4, bytearray()
    for y in range(h):
        row = bgrx[y * stride:y * stride + w * 4]
        rgb = bytearray(w * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[0::4]
        rows += b"\0" + rgb

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(rows), 1)) + chunk(b"IEND", b""))


class real_pixels:
    """with real_pixels(): places on the desktop in the screen's own pixels, whatever size Windows shows letters at."""

    def __enter__(self):
        self.u = C.WinDLL("user32")
        self.u.SetThreadDpiAwarenessContext.argtypes, self.u.SetThreadDpiAwarenessContext.restype = (C.c_void_p,), C.c_void_p
        self.old = self.u.SetThreadDpiAwarenessContext(C.c_void_p(-4))

    def __exit__(self, *_):
        self.u.SetThreadDpiAwarenessContext(self.old)


def place(exe: str) -> tuple[int, int, int, int] | None:
    """Where the game's picture is on the desktop: left, top, width, height, in the pixels of whoever asks."""
    h = main_window(exe)
    if not h:
        return None
    u, r, p = _user(), _Rect(), (C.c_int * 2)()
    u.GetClientRect(h, C.byref(r))
    u.ClientToScreen(h, p)
    return (p[0], p[1], r.r, r.b) if r.r and r.b else None


def clock_ms() -> float:
    """The same clock as the lab's now_ms()."""
    n, f, k = C.c_int64(), C.c_int64(), C.WinDLL("kernel32")
    k.QueryPerformanceFrequency(C.byref(f))
    k.QueryPerformanceCounter(C.byref(n))
    return n.value * 1000 / f.value


def show(exe: str) -> bool:
    """Bring the game to the front. Windows only lets a program do that shortly after the user used it, so ask what came out."""
    h = main_window(exe)
    if h and not in_front(exe):
        u = _user()
        if u.IsIconic(h):
            u.ShowWindow.argtypes = (C.c_void_p, C.c_int)
            u.ShowWindow(h, 9)
        u.SetForegroundWindow(h)
        time.sleep(0.5)
    return in_front(exe)


def glance(exe: str, w: int = 384, h: int = 216) -> tuple[int, int, bytes]:
    """A small picture, quick enough to take while a game is measured: Windows shrinks it before it is handed over."""
    return grab(exe, (w, h))


def grab(exe: str, small: tuple[int, int] | None = None) -> tuple[int, int, bytes]:
    """The game's picture as it is on the screen, real pixels."""
    h = main_window(exe)
    if not h:
        raise Fail(f"{exe} has no window on the screen.")
    u, g = _user(), C.WinDLL("gdi32")
    u.SetThreadDpiAwarenessContext.argtypes, u.SetThreadDpiAwarenessContext.restype = (C.c_void_p,), C.c_void_p
    old = u.SetThreadDpiAwarenessContext(C.c_void_p(-4))
    try:
        if u.IsIconic(h):
            raise Fail("The game is minimized.")
        r, p = _Rect(), (C.c_int * 2)()
        u.GetClientRect(h, C.byref(r))
        u.ClientToScreen(h, p)
        w, t = small or (r.r, r.b)
        for f, a in (("CreateCompatibleDC", (C.c_void_p,)), ("CreateCompatibleBitmap", (C.c_void_p, C.c_int, C.c_int)), ("SelectObject", (C.c_void_p, C.c_void_p)),
                     ("DeleteObject", (C.c_void_p,)), ("DeleteDC", (C.c_void_p,)), ("BitBlt", (C.c_void_p,) + (C.c_int,) * 4 + (C.c_void_p, C.c_int, C.c_int, C.c_uint32)),
                     ("SetStretchBltMode", (C.c_void_p, C.c_int)), ("StretchBlt", (C.c_void_p,) + (C.c_int,) * 4 + (C.c_void_p,) + (C.c_int,) * 4 + (C.c_uint32,)),
                     ("GetDIBits", (C.c_void_p, C.c_void_p, C.c_uint, C.c_uint, C.c_void_p, C.c_void_p, C.c_uint))):
            getattr(g, f).argtypes, getattr(g, f).restype = a, C.c_void_p if f.startswith(("Create", "Select")) else C.c_int
        screen = u.GetDC(None)
        dc, bmp = g.CreateCompatibleDC(screen), g.CreateCompatibleBitmap(screen, w, t)
        before = g.SelectObject(dc, bmp)
        if small:
            g.SetStretchBltMode(dc, 3)
            g.StretchBlt(dc, 0, 0, w, t, screen, p[0], p[1], r.r, r.b, 0x00CC0020 | 0x40000000)
        else:
            g.BitBlt(dc, 0, 0, w, t, screen, p[0], p[1], 0x00CC0020 | 0x40000000)
        g.SelectObject(dc, before)
        info = C.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, w, -t, 1, 32, 0, 0, 0, 0, 0, 0), 64)
        buf = C.create_string_buffer(w * t * 4)
        got = g.GetDIBits(screen, bmp, 0, t, buf, info, 0)
        g.DeleteObject(bmp)
        g.DeleteDC(dc)
        u.ReleaseDC(None, screen)
        if not got:
            raise Fail("Windows would not give a picture of the screen.")
        return w, t, buf.raw
    finally:
        u.SetThreadDpiAwarenessContext(old)


def black(raw: bytes) -> bool:
    some = raw[::4099]
    return max(some[i] for i in range(len(some)) if (i * 4099) % 4 != 3) < 8 if some else True


def shots(exe: str, folder: Path, name: str, count: int = 1, every: float = 0.5) -> list[Path]:
    """Several pictures, quickly: first grabbed, then written."""
    folder.mkdir(parents=True, exist_ok=True)
    got = []
    for i in range(count):
        began = time.time()
        got.append(grab(exe))
        if i + 1 < count:
            time.sleep(max(0.0, every - (time.time() - began)))
    if all(black(x[2]) for x in got):
        raise Fail("The pictures are black. The game runs in exclusive fullscreen: ask the user to switch it to borderless window, or to press Win+PrtScn.")
    out = []
    for i, (w, h, raw) in enumerate(got):
        out.append(folder / f"{name}-{i + 1}.png")
        png(out[-1], w, h, raw)
    return out


def average(exe: str, count: int = 16, every: float = 0.06) -> tuple[int, int, bytes]:
    """Many pictures in one (16 becomes a power of two): film grain, noise and small movements fade, a real difference stays."""
    count, piles, size, mask = 1 << (count.bit_length() - 1), [], None, 0
    for i in range(count):
        began = time.time()
        w, h, raw = grab(exe)
        if size not in (None, (w, h)):
            raise Fail("The game's window changed its size while the pictures were taken.")
        if size is None:
            size, mask = (w, h), int.from_bytes(b"\xfe" * len(raw), "little")
        new, level = int.from_bytes(raw, "little"), 0
        while piles and piles[-1][0] == level:  # two piles of the same height become one
            other = piles.pop()[1]
            new, level = (new & other) + (((new ^ other) & mask) >> 1), level + 1
        piles.append((level, new))
        if i + 1 < count:
            time.sleep(max(0.0, every - (time.time() - began)))
    return *size, piles[0][1].to_bytes(size[0] * size[1] * 4, "little")


def grid(w: int, h: int, raw: bytes, across: int = 48, down: int = 27) -> list[int]:
    """How bright each part of the picture is: enough to say whether two pictures show the same place."""
    out = []
    for y in range(down):
        for x in range(across):
            t = n = 0
            for dy in range(1, 8, 2):
                row = (y * 8 + dy) * h // (down * 8) * w
                for dx in range(1, 8, 2):
                    t += raw[(row + (x * 8 + dx) * w // (across * 8)) * 4 + 1]
                    n += 1
            out.append(t // n)
    return out


def alike(a: list[int], b: list[int], across: int = 48) -> float:
    """1 = the same view, around 0 = another one. The mean of every row is taken out first: bright sky above dark ground says nothing about the place."""
    def flat(g):
        rows = [g[i:i + across] for i in range(0, len(g), across)]
        return [v - sum(r) / len(r) for r in rows for v in r]
    x, y = flat(a), flat(b)
    size = (sum(v * v for v in x) * sum(v * v for v in y)) ** 0.5
    return sum(p * q for p, q in zip(x, y)) / size if size else float(not any(x) and not any(y))


def in_front(exe: str) -> bool:
    u = _user()
    return _pid(u, u.GetForegroundWindow()) in pids(exe)


def on_battery() -> bool:
    if sys.platform != "win32":
        return False
    b = (C.c_ubyte * 12)()
    return bool(C.WinDLL("kernel32").GetSystemPowerStatus(b)) and b[0] == 0


def is_running(exe: str) -> bool:
    if sys.platform == "win32":
        return bool(pids(exe))
    return subprocess.run(["pgrep", "-f", exe], capture_output=True).returncode == 0
