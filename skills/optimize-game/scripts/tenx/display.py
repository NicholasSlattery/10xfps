"""What the screens can show: real resolution and highest refresh rate. That is the target; a game below it is not done."""
from __future__ import annotations

import ctypes as C
import struct
import sys


def read() -> list[dict]:
    """[{name, main, internal, native: [w, h], now: [w, h], hz, max_hz}], main screen first."""
    if sys.platform != "win32":
        return []
    try:
        return sorted(_read(), key=lambda d: not d["main"])
    except (OSError, AttributeError, struct.error):
        return []


def _modes(u, device: str) -> tuple[tuple, set]:
    def ask(which):
        b = C.create_string_buffer(220)  # DEVMODEW
        struct.pack_into("<H", b, 68, 220)
        if not u.EnumDisplaySettingsW(C.c_wchar_p(device), C.c_uint32(which & 0xFFFFFFFF), b):
            return None
        x, y = struct.unpack_from("<ii", b, 76)
        w, h, _, hz = struct.unpack_from("<4I", b, 172)
        return w, h, hz, x, y
    all_, i = set(), 0
    while m := ask(i):
        all_.add(m[:3])
        i += 1
    return ask(-2) or ask(-1), all_  # -2: the desktop's own mode, also while a fullscreen game has switched it


def _read() -> list[dict]:
    u = C.WinDLL("user32")
    paths_n, modes_n = C.c_uint32(), C.c_uint32()
    if u.GetDisplayConfigBufferSizes(2, C.byref(paths_n), C.byref(modes_n)):
        return []
    paths, modes = C.create_string_buffer(72 * paths_n.value), C.create_string_buffer(64 * modes_n.value)
    if u.QueryDisplayConfig(2, C.byref(paths_n), paths, C.byref(modes_n), modes, None):
        return []

    def info(kind: int, size: int, luid: bytes, id_: int) -> bytes:
        b = C.create_string_buffer(size)
        struct.pack_into("<II8sI", b, 0, kind, size, luid, id_)
        return b"" if u.DisplayConfigGetDeviceInfo(b) else b.raw

    def text(raw: bytes) -> str:
        return raw.decode("utf-16-le", "replace").split("\0")[0]
    out = []
    for i in range(paths_n.value):
        p = paths.raw[i * 72:i * 72 + 72]
        luid, source = struct.unpack_from("<8sI", p, 0)
        luid2, target = struct.unpack_from("<8sI", p, 20)
        device = text(info(1, 84, luid, source)[20:])
        name, best = info(2, 420, luid2, target), info(3, 80, luid2, target)
        now, all_ = _modes(u, device)
        if not device or not now:
            continue
        native = struct.unpack_from("<II", best, 20) if best else ()  # the panel's own size; driver-made larger modes do not count
        if not native or not all(native):
            native = max((m[:2] for m in all_), default=now[:2], key=lambda m: m[0] * m[1])
        tech = struct.unpack_from("<I", name, 24)[0] if name else 0
        out.append({"name": text(name[36:164]) or ("Built-in screen" if tech in (0x80000000, 11, 13) else "Screen"),
                    "internal": tech in (0x80000000, 11, 13), "main": now[3:] == (0, 0), "native": list(native), "now": list(now[:2]),
                    "hz": now[2], "max_hz": max([m[2] for m in all_ if m[:2] == tuple(native)] or [now[2]])})
    return out


def line(d: dict) -> str:
    return (f"{d['name']}: {d['native'][0]}x{d['native'][1]}, up to {d['max_hz']} Hz ({1000 / d['max_hz']:.1f} ms per frame); "
            f"Windows uses {d['now'][0]}x{d['now'][1]} at {d['hz']} Hz")


def findings(displays: list[dict]) -> list[tuple[str, str, str]]:
    out = []
    for d in displays:
        if d["hz"] < d["max_hz"] * 0.95:
            out.append(("fix", f"{d['name']} runs at {d['hz']} Hz but can do {d['max_hz']} Hz.",
                        "Settings > System > Display > Advanced display > Choose a refresh rate."))
        if d["now"][0] * d["now"][1] < d["native"][0] * d["native"][1] * 0.98 and d["now"][0] < d["native"][0] + 1:
            out.append(("fix", f"{d['name']}: Windows uses {d['now'][0]}x{d['now'][1]}, its real resolution is {d['native'][0]}x{d['native'][1]}.",
                        "Settings > System > Display > Display resolution: the one marked Recommended."))
    return out


def fit(game_sizes: list[dict], displays: list[dict]) -> str | None:
    """Does the game's resolution fit the main screen?"""
    if not displays or not game_sizes:
        return None
    (w, h), (sw, sh) = (game_sizes[0]["w"], game_sizes[0]["h"]), displays[0]["native"]
    if (w, h) == (sw, sh):
        return None
    if abs(w / h - sw / sh) > 0.02:
        return f"The game is set to {w}x{h}, but the screen is {sw}x{sh}: wrong shape, so black bars or a stretched picture."
    return f"The game is set to {w}x{h}, but the screen is {sw}x{sh}: " + ("blurry; render lower with an upscaler and output the full size."
                                                                           if w * h < sw * sh else "more pixels than it can show (supersampling).")


def target(displays: list[dict], sizes: list[dict]) -> str:
    if not displays:
        return "The screen could not be read. Ask for its resolution and refresh rate, then aim for that rate."
    d = displays[0]
    s = (f"**{d['max_hz']} real fps at {d['native'][0]}x{d['native'][1]}**, what {d['name']} can show: {1000 / d['max_hz']:.1f} ms per frame. "
         "After the baseline, write down how many ms are missing and which code or pass could give them. 60 is not the goal here."
         if d["max_hz"] > 65 else f"**{d['max_hz']} fps without a single hitch at {d['native'][0]}x{d['native'][1]}**: {d['name']} cannot show more.")
    f = fit(sizes, displays)
    return s + (f"\n  {f}" if f else "")
