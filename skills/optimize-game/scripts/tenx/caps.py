"""Frame caps: notice one in the frame times, find the setting behind it, and word the question for the user."""
from __future__ import annotations

import os
import re
import statistics as st
from pathlib import Path

from .games import score

COMMON = (24, 25, 29, 30, 31, 40, 48, 50, 60, 62, 72, 75, 90, 100, 120, 141, 144, 158, 160, 165, 180, 200, 225, 237, 240, 280, 300, 360)
KEY = re.compile(r"^\s*[\"<]?(bSmoothFrameRate|MaxSmoothedFrameRate|MinSmoothedFrameRate|FrameRateLimit|t\.MaxFPS|fps_max|"
                 r"com_maxfps|MaxFPS|FPSLimit|FPS_?Cap|MaxFrameRate|TargetFrameRate|FrameLimit(?:er)?|LimitFPS|"
                 r"bUseVSync|r\.VSync|VSync|VerticalSync|iPresentInterval)\"?\s*[=:>\s]\s*\"?([\w.]+)", re.I | re.M)


def detect(ft: list[float], limit: str | None) -> int | None:
    """The cap in fps, if frames keep landing on a well-known rate and the graphics card is not the reason."""
    if limit == "gpu" or len(ft) < 100:
        return None
    mid = st.median(ft)
    near = min(COMMON, key=lambda c: abs(1000 / c - mid))
    steady = sum(abs(f - mid) <= max(0.06 * mid, 0.5) for f in ft) / len(ft)
    sure = 0.8 if limit == "cap-or-wait" else 0.9  # a quiet scene that is simply CPU-bound is steady too
    return near if abs(1000 / near - mid) <= 0.015 * mid and steady >= sure else None


def settings(name: str, root: Path, files) -> list[dict]:
    """Cap and V-Sync settings in the game's config files, in its folder and where the user's settings live."""
    paths = [files.at(f) for f in files if f.endswith((".ini", ".cfg")) and files[f] < 1 << 20][:400]
    home, local = Path.home(), Path(os.environ.get("LOCALAPPDATA") or "/nonexistent")
    projects = {f.split("/binaries/")[0].split("/")[-1] for f in files if f.endswith("-shipping.exe") and "/binaries/" in f}
    folders = [local / p / "Saved/Config" for p in projects]
    for base in (home / "Documents/My Games", home / "Documents", home / "OneDrive/Documents/My Games", local):
        try:
            folders += [d for d in base.iterdir() if d.is_dir() and score(d.name, name) >= 0.95] if base.is_dir() else []
        except OSError:
            continue
    for d in folders:
        for ext in ("*.ini", "*.cfg"):
            paths += [p for p in list(d.rglob(ext))[:100] if p.stat().st_size < 1 << 20] if d.is_dir() else []
    out = []
    for p in dict.fromkeys(paths):
        try:
            raw = p.read_bytes()
        except OSError:
            continue
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace")
        out += [{"file": str(p), "key": m[1], "value": m[2]} for m in KEY.finditer(text)]
    return out[:40]


def question(fps: int, gpu_busy: float | None, wiki: dict | None = None) -> str:
    """What the agent should put to the user. It is their choice: caps are often there on purpose."""
    L = [f"FRAME CAP, by the look of it: this holds at about {fps} fps. ASK THE USER before going on:",
         f'  "Your game is stuck at {fps} fps, and that looks like a cap, not your PC. Is it on purpose (V-Sync, a driver or RTSS limit, '
         'the monitor)? I can (1) lift it only while measuring, (2) lift it for good, or (3) leave it and work on hitches."']
    if gpu_busy:
        L.append(f"  Tell them the room above it: the graphics card is busy {gpu_busy:.0%} of each frame, so it alone would allow "
                 f"at most about {fps / gpu_busy:.0f} fps. The CPU may stop earlier.")
    c = (wiki or {}).get("cap")
    if c:
        notes = " ".join(filter(None, (c[k]["notes"] for k in ("60 fps", "120 fps"))))
        if notes:
            L.append(f"  Tell them what is known to break above it: {notes[:500]}")
    L.append("  How to lift it, in order: fps kb show beat-the-cap")
    return "\n".join(L)
