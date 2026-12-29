"""Keyboard and mouse: written down while somebody plays, and played again the same way.

Three rules. Nothing is written down while another window is in front: what is typed elsewhere is nobody's business. Nothing is sent while another
window is in front. And the moment a person touches the keyboard or the mouse, the replay lets go of every key and stops.

Windows tells real input from sent input: input sent by a program has no device. That is how a hand on the mouse is noticed."""
from __future__ import annotations

import ctypes as C
import struct
import sys
import threading
import time

from . import Fail, win

KEYS = {"esc": 0x01, "enter": 0x1C, "space": 0x39, "tab": 0x0F, "back": 0x0E, "shift": 0x2A, "ctrl": 0x1D, "alt": 0x38, "caps": 0x3A,
        "up": 0x148, "down": 0x150, "left": 0x14B, "right": 0x14D, "home": 0x147, "end": 0x14F, "pgup": 0x149, "pgdn": 0x151, "insert": 0x152, "delete": 0x153,
        "f11": 0x57, "f12": 0x58, **{f"f{i}": 0x3A + i for i in range(1, 11)}, **{str(i): i + 1 for i in range(1, 10)}, "0": 0x0B,
        **{k: 0x10 + i for i, k in enumerate("qwertyuiop")}, **{k: 0x1E + i for i, k in enumerate("asdfghjkl")}, **{k: 0x2C + i for i, k in enumerate("zxcvbnm")}}
BUTTONS = ("left", "right", "middle", "x1", "x2")
_DOWN, _UP = (0x2, 0x8, 0x20, 0x80, 0x80), (0x4, 0x10, 0x40, 0x100, 0x100)
BIN = 0.008  # a mouse reports up to a thousand times a second; movements this close together become one
TOUCH = 40  # counts of real mouse movement within a second that are a hand, not a trembling desk
LONGEST = 600.0


# --- steps written by hand, for whoever cannot be asked to play ---------------------------------------------------------

def parse(steps: list[str]) -> dict:
    """key:enter[:0.1]  hold:w+shift:2  look:900:0[:0.8]  click[:left[:0.5,0.4]]  wheel:-1  wait:2  -> {"seconds", "events"}.
    A place on the screen is a part of the game's window: 0.5,0.5 is its middle."""
    out, at = [], 0.0

    def number(x, what):
        try:
            v = float(x)
        except ValueError:
            raise Fail(f"{what!r}: {x!r} is no number.") from None
        if not -1e5 < v < 1e5:
            raise Fail(f"{what!r}: {x} is out of reach.")
        return v

    def key(name, what):
        if name.lower() not in KEYS:
            raise Fail(f"{what!r}: no key called {name!r}. There are: {', '.join(KEYS)}")
        return KEYS[name.lower()]
    for s in steps:
        kind, *p = s.split(":")
        if kind == "wait" and len(p) == 1:
            at += max(0.0, number(p[0], s))
        elif kind == "key" and 1 <= len(p) <= 2:
            k, long = key(p[0], s), number(p[1], s) if len(p) > 1 else 0.08
            out += [[at, "k", k, 0], [at + long, "k", k, 1]]
            at += long + 0.15
        elif kind == "hold" and len(p) == 2:
            keys, long = [key(x, s) for x in p[0].split("+")], number(p[1], s)
            out += [[at, "k", k, 0] for k in keys] + [[at + long, "k", k, 1] for k in keys]
            at += long
        elif kind == "look" and 2 <= len(p) <= 3:
            dx, dy, long = number(p[0], s), number(p[1], s), max(BIN, number(p[2], s) if len(p) > 2 else 0.5)
            n = max(1, round(long / BIN))
            x = y = 0
            for i in range(1, n + 1):  # whole counts, none lost to rounding
                a, b = round(dx * i / n), round(dy * i / n)
                out.append([at + long * (i - 1) / n, "m", a - x, b - y])
                x, y = a, b
            at += long
        elif kind == "click" and len(p) <= 2:
            name = (p[0] if p and p[0] else "left").lower()
            if name not in BUTTONS:
                raise Fail(f"{s!r}: the buttons are {', '.join(BUTTONS)}.")
            if len(p) == 2:
                x, _, y = p[1].partition(",")
                out.append([at, "c", number(x, s), number(y or "?", s)])
                at += 0.1
            out += [[at, "b", BUTTONS.index(name), 0], [at + 0.08, "b", BUTTONS.index(name), 1]]
            at += 0.25
        elif kind == "wheel" and len(p) == 1:
            out.append([at, "w", round(number(p[0], s) * 120)])
            at += 0.1
        else:
            raise Fail(f"{s!r} is no step. key:enter  hold:w+shift:2  look:900:0:0.8  click:left:0.5,0.4  wheel:-1  wait:2")
    if at > LONGEST:
        raise Fail(f"{at:.0f} seconds. At most {LONGEST:.0f} in one part.")
    return {"seconds": round(at, 3), "events": sorted(([round(e[0], 4), *e[1:]] for e in out), key=lambda e: e[0])}


# --- listening ---------------------------------------------------------------------------------------------------------

def decode(raw: bytes, wide: bool = C.sizeof(C.c_void_p) == 8) -> tuple[bool, list[list]]:
    """One RAWINPUT record -> (did it come from a real device?, events without a time)."""
    head = 24 if wide else 16
    if len(raw) < head + 16:
        return False, []
    kind, _, device = struct.unpack_from("<IIQ" if wide else "<III", raw)
    if kind == 1:
        code, flags, _, vk = struct.unpack_from("<4H", raw, head)
        if flags & 4 or vk == 0xFF or (flags & 2 and code == 0x2A) or not code:
            return bool(device), []  # Pause, and the shifts Windows makes up around the arrow keys
        return bool(device), [["k", code | (0x100 if flags & 2 else 0), flags & 1]]
    if kind == 0 and len(raw) >= head + 20:
        flags, buttons, data, _, x, y = struct.unpack_from("<HxxHHIii", raw, head)
        out: list[list] = [["m", x, y]] if (x or y) and not flags & 1 else []
        for i in range(5):
            out += [["b", i, up] for up, bit in ((0, 1 << 2 * i), (1, 2 << 2 * i)) if buttons & bit]
        if buttons & 0x400:
            out.append(["w", data - 0x10000 if data > 0x7FFF else data])
        return bool(device), out
    return bool(device), []


class Ears(threading.Thread):
    """Calls hear(time, real, event) for everything keyboard and mouse do, whichever window is in front. The one who hears it has to throw away what is not the game's."""

    def __init__(self, hear):
        super().__init__(daemon=True)
        self.hear, self.ready, self.id, self.error = hear, threading.Event(), 0, ""

    def __enter__(self):
        if sys.platform != "win32":
            raise Fail("Keyboard and mouse are recorded and replayed on Windows only.")
        self.start()
        self.ready.wait(5)
        if self.error:
            raise Fail(self.error)
        return self

    def __exit__(self, *_):
        if self.id:
            C.WinDLL("user32").PostThreadMessageW(self.id, 0x12, 0, 0)
        self.join(3)

    def run(self):
        u, k = C.WinDLL("user32"), C.WinDLL("kernel32")
        proc = C.WINFUNCTYPE(C.c_ssize_t, C.c_void_p, C.c_uint, C.c_size_t, C.c_ssize_t)
        u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = (C.c_void_p, C.c_uint, C.c_size_t, C.c_ssize_t), C.c_ssize_t
        u.CreateWindowExW.argtypes = (C.c_uint32, C.c_wchar_p, C.c_wchar_p, C.c_uint32) + (C.c_int,) * 4 + (C.c_void_p,) * 4
        u.CreateWindowExW.restype = k.GetModuleHandleW.restype = C.c_void_p
        u.GetRawInputData.argtypes = (C.c_void_p, C.c_uint, C.c_void_p, C.c_void_p, C.c_uint)
        u.DestroyWindow.argtypes, u.UnregisterClassW.argtypes = (C.c_void_p,), (C.c_wchar_p, C.c_void_p)
        head, size, buf = 24 if C.sizeof(C.c_void_p) == 8 else 16, C.c_uint(), C.create_string_buffer(1024)

        @proc
        def window(h, m, a, b):
            if m == 0xFF:  # WM_INPUT
                size.value = 1024
                n = u.GetRawInputData(C.c_void_p(b), 0x10000003, buf, C.byref(size), head)
                if 0 < n <= 1024:
                    real, events = decode(buf.raw[:n])
                    now = time.perf_counter()
                    for e in events:
                        self.hear(now, real, e)
            return u.DefWindowProcW(h, m, a, b)

        class Class(C.Structure):
            _fields_ = [("style", C.c_uint), ("proc", proc), ("a", C.c_int), ("b", C.c_int), ("instance", C.c_void_p), ("icon", C.c_void_p), ("cursor", C.c_void_p), ("brush", C.c_void_p),
                        ("menu", C.c_wchar_p), ("name", C.c_wchar_p)]

        class Device(C.Structure):
            _fields_ = [("page", C.c_ushort), ("usage", C.c_ushort), ("flags", C.c_uint32), ("window", C.c_void_p)]
        me = k.GetModuleHandleW(None)
        c = Class(proc=window, instance=me, name=f"tenx-ears-{id(self)}")
        u.RegisterClassW(C.byref(c))
        h = u.CreateWindowExW(0, c.name, None, 0, 0, 0, 0, 0, C.c_void_p(-3), None, me, None)  # a window that only gets messages
        want = (Device * 2)(Device(1, 2, 0x100, h), Device(1, 6, 0x100, h))
        if not h or not u.RegisterRawInputDevices(want, 2, C.sizeof(Device)):
            self.error = "Windows does not let this program listen to keyboard and mouse."
        self.id = k.GetCurrentThreadId()
        self.ready.set()
        m = C.create_string_buffer(64)
        while not self.error and u.GetMessageW(m, None, 0, 0) > 0:
            u.DispatchMessageW(m)
        off = (Device * 2)(Device(1, 2, 1, None), Device(1, 6, 1, None))
        u.RegisterRawInputDevices(off, 2, C.sizeof(Device))
        if h:
            u.DestroyWindow(h)
        u.UnregisterClassW(c.name, me)


class Notebook:
    """What a player does, in the order it happened. `mark`: this key is not the game's, it says "here"."""

    def __init__(self, mark: str = "f8"):
        if mark.lower() not in KEYS:
            raise Fail(f"No key called {mark!r}.")
        self.mark, self.events, self.marks, self.down, self.listening = KEYS[mark.lower()], [], [], set(), False
        self.marking = False
        self.lock = threading.Lock()

    def front(self, yes: bool, now: float) -> None:
        """The game came to the front, or went away. What was held is let go: nobody hears about it later."""
        with self.lock:
            if self.listening and not yes:
                self.events += [[now, *d, 1] for d in sorted(self.down)]
                self.down.clear()
            self.listening = yes

    def cursor(self, now: float, x: float, y: float) -> None:
        with self.lock:
            if self.listening:
                self.events.append([now, "c", round(x, 4), round(y, 4)])

    def hear(self, now: float, real: bool, e: list) -> None:
        with self.lock:
            if not self.listening:
                return
            if e[0] == "k" and e[1] == self.mark:
                if not e[2] and not self.marking:
                    self.marks.append(now)
                self.marking = not e[2]
                return
            if e[0] in "kb":
                d = (e[0], e[1])
                if e[2]:
                    if d not in self.down:
                        return  # was pressed before the recording began
                    self.down.discard(d)
                elif d in self.down:
                    return  # the keyboard repeats a held key
                else:
                    self.down.add(d)
            last = self.events[-1] if self.events else None
            if e[0] == "m" and last and last[1] == "m" and now - last[0] < BIN:
                last[2] += e[1]
                last[3] += e[2]
            else:
                self.events.append([now, *e])

    def between(self, a: float, b: float) -> dict:
        """The part from a to b, with its own clock. Keys still held at its end are let go there; those held from before are pressed at its start."""
        with self.lock:
            every = [list(e) for e in self.events]
        held: dict = {}
        for e in every:
            if e[0] >= a:
                break
            if e[1] in "kb":
                held.pop((e[1], e[2]), None) if e[3] else held.update({(e[1], e[2]): 1})
        out = [[0.0, *d, 0] for d in held]
        for e in every:
            if a <= e[0] < b:
                out.append([round(e[0] - a, 4), *e[1:]])
                if e[1] in "kb":
                    held.pop((e[1], e[2]), None) if e[3] else held.update({(e[1], e[2]): 1})
        out += [[round(b - a, 4), *d, 1] for d in held]
        return {"seconds": round(b - a, 3), "events": out}


# --- playing -----------------------------------------------------------------------------------------------------------

class _Mouse(C.Structure):
    _fields_ = [("dx", C.c_int32), ("dy", C.c_int32), ("data", C.c_uint32), ("flags", C.c_uint32), ("time", C.c_uint32), ("extra", C.c_size_t)]


class _Key(C.Structure):
    _fields_ = [("vk", C.c_uint16), ("scan", C.c_uint16), ("flags", C.c_uint32), ("time", C.c_uint32), ("extra", C.c_size_t)]


class _Both(C.Union):
    _fields_ = [("mouse", _Mouse), ("key", _Key)]


class _Input(C.Structure):
    _fields_ = [("kind", C.c_uint32), ("u", _Both)]


class Hands:
    """with Hands(exe) as h: h.play(events). Every key that is down is let go at the end, however it ends."""

    def __init__(self, exe: str):
        self.exe, self.down, self.touched, self._moved, self._since = exe, set(), "", 0, 0.0
        self.ears = Ears(self._hear)
        self._looked, self._mine = 0.0, False

    def __enter__(self):
        self.ears.__enter__()
        C.WinDLL("winmm").timeBeginPeriod(1)
        return self

    def __exit__(self, *_):
        self.release()
        C.WinDLL("winmm").timeEndPeriod(1)
        self.ears.__exit__()

    def _hear(self, now, real, e):
        if not real:
            return
        if e[0] == "m":
            if now - self._since > 1:
                self._since, self._moved = now, 0
            self._moved += abs(e[1]) + abs(e[2])
            if self._moved > TOUCH:
                self.touched = "the mouse was moved"
        elif not (e[0] in "kb" and e[2]):
            self.touched = "a key was pressed" if e[0] == "k" else "a mouse button was used"

    def _send(self, i: _Input) -> None:
        u = C.WinDLL("user32")
        u.SendInput.argtypes = (C.c_uint, C.c_void_p, C.c_int)
        if u.SendInput(1, C.byref(i), C.sizeof(_Input)) != 1:
            raise Fail("Windows did not take the key. Does the game run as administrator? Then a normal program may not press keys in it.")

    def do(self, e: list) -> None:
        kind, i = e[0], _Input()
        if kind == "k":
            i.kind, i.u.key = 1, _Key(0, e[1] & 0xFF, 0x8 | (1 if e[1] & 0x100 else 0) | (2 if e[2] else 0), 0, 0)
        elif kind == "b":
            i.u.mouse = _Mouse(0, 0, max(0, e[1] - 2) if e[1] > 2 else 0, (_UP if e[2] else _DOWN)[e[1]], 0, 0)
        elif kind == "m":
            i.u.mouse = _Mouse(e[1], e[2], 0, 1, 0, 0)
        elif kind == "w":
            i.u.mouse = _Mouse(0, 0, e[1] & 0xFFFFFFFF, 0x800, 0, 0)
        elif kind == "c":
            self._point(e[1], e[2])
            return
        if kind in "kb":
            (self.down.discard if e[2] else self.down.add)((kind, e[1]))
        self._send(i)

    def _point(self, x: float, y: float) -> None:
        with win.real_pixels():
            if box := win.place(self.exe):
                C.WinDLL("user32").SetCursorPos(int(box[0] + x * box[2]), int(box[1] + y * box[3]))

    def release(self) -> None:
        for kind, code in sorted(self.down):
            try:
                self.do([kind, code, 1])
            except Fail:
                pass
        self.down.clear()

    def guard(self) -> None:
        """Asked before every step: is it still the game, and are the user's hands off?"""
        if self.touched:
            raise Fail(f"STOPPED EARLY. Somebody is at the PC: {self.touched}. All keys are let go. Go on when the user says so.")
        now = time.perf_counter()
        if now - self._looked > 0.05:
            self._looked, self._mine = now, win.in_front(self.exe)
        if not self._mine:
            raise Fail("STOPPED EARLY. Another window is in front of the game, so no keys are sent. Ask the user to click the game.")

    def wait(self, until: float, check=None) -> None:
        while (left := until - time.perf_counter()) > 0:
            self.guard()
            if check:
                check()
            time.sleep(min(0.02, left) if left > 0.003 else 0.0005)

    def play(self, events: list, seconds: float = 0, before=None, check=None) -> float:
        """At the times they were recorded. `before(event, time)` may hold the clock: it returns the seconds it took. Returns when it began."""
        self.guard()
        began = time.perf_counter()
        for at, *e in events:
            self.wait(began + at, check)
            if before:
                began += before(e, at)
            self.guard()
            self.do(e)
        self.wait(began + seconds, check)
        return began


def cursor_shown() -> bool:
    """Is the arrow on the screen? In most games that means a menu."""
    class Info(C.Structure):
        _fields_ = [("size", C.c_uint32), ("flags", C.c_uint32), ("cursor", C.c_void_p), ("x", C.c_int32), ("y", C.c_int32)]
    i = Info(size=C.sizeof(Info))
    return bool(C.WinDLL("user32").GetCursorInfo(C.byref(i))) and bool(i.flags & 1)


def cursor_at(exe: str) -> tuple[float, float] | None:
    """Where the arrow is, as a part of the game's window. None while it is hidden or outside."""
    if not cursor_shown():
        return None
    p = (C.c_int32 * 2)()
    with win.real_pixels():
        box = win.place(exe)
        C.WinDLL("user32").GetCursorPos(p)
    if not box:
        return None
    x, y = (p[0] - box[0]) / box[2], (p[1] - box[1]) / box[3]
    return (x, y) if 0 <= x <= 1 and 0 <= y <= 1 else None
