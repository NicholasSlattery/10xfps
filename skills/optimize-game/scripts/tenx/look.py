"""Does it still look the same? Butteraugli on screenshots, with the same rule as for speed: beat the noise first.

Butteraugli compares pixel by pixel. Moving a picture by one pixel, which nobody would see, scores worse than rendering
it at half resolution. So two or more shots of the *unchanged* game come first: how much do they differ anyway?
"""
from __future__ import annotations

import itertools
import re
import shutil
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from . import Fail, home

# 0.12 and 0.13 are zipped with Deflate64, which neither Python nor Windows' own tools can unpack.
JXL = {
    "url": "https://github.com/libjxl/libjxl/releases/download/v0.11.2/jxl-x64-windows-static.zip",
    "sha256": "97dc815bdd99ba243d8502050357342cf649251a5df069f8c3daee6828cbe0ce",
}
# On a 2560x1600 test picture: 3-norm 0.40 at 90% resolution, 0.66 at 67%, 0.94 at 50%, 4.4 moved by one pixel.
# Repeat shots that differ by more than this could hide a real loss of quality.
MAX_NOISE = 0.5
UNSEEN = 1.0  # Butteraugli's own scale: a peak below about 1 is a difference people do not notice


def tool() -> str:
    exe = home() / "bin" / "butteraugli_main.exe"
    if exe.is_file():
        return str(exe)
    found = shutil.which("butteraugli_main")
    if found:
        return found
    if sys.platform != "win32":
        raise Fail("Install libjxl's tools (they include butteraugli_main) and try again.")
    from .github import download
    pack = home() / "downloads" / "jxl-0.11.2.zip"
    download(JXL["url"], pack, JXL["sha256"])
    exe.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(pack) as z:
        exe.write_bytes(z.read("bin/butteraugli_main.exe"))
    pack.unlink()
    return str(exe)


def size(path: Path) -> tuple[int, int]:
    try:
        b = path.read_bytes()
    except OSError as e:
        raise Fail(f"Cannot read {path}") from e
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", b[16:24])
    i = 2
    while b[:2] == b"\xff\xd8" and i + 9 < len(b) and b[i] == 0xFF:
        if 0xC0 <= b[i + 1] <= 0xCF and b[i + 1] not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", b[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    raise Fail(f"{path.name} is not a PNG or JPEG.")


def distance(a: Path, b: Path, heatmap: Path | None = None) -> tuple[float, float]:
    """(peak, 3-norm): the worst spot, and the whole picture."""
    cmd = [tool(), str(a), str(b)] + (["--distmap", str(heatmap)] if heatmap else [])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    m = re.search(r"([\d.]+)\s+3-norm:\s*([\d.]+)", r.stdout)
    if not m:
        raise Fail(f"Butteraugli could not compare {a.name} and {b.name}: {(r.stderr or r.stdout).strip()[:200]}")
    return float(m[1]), float(m[2])


def judge(noise: list[tuple[float, float]], change: list[tuple[float, float]]) -> tuple[str, str]:
    floor = max(n for _, n in noise)
    if max(p for p, _ in change) <= UNSEEN:
        return "same", "Every difference is below what people notice."
    if floor > MAX_NOISE:
        return "cannot tell", (f"The unchanged shots already differ from each other by {floor:.2f}. The camera moved, or something in the "
                               "scene does. Use a pause or photo mode, a fixed save or a static menu scene, and hide clouds, water and grass.")
    if min(c for _, c in change) > floor:
        return "different", "The change alters the picture by more than two shots of the same settings differ. Look at the heatmap."
    return "same", "The changed game differs from the original no more than the original differs from itself."


def compare(before: list[Path], after: list[Path], both: bool = False) -> dict:
    """`both`: the pictures with the change were taken at two moments as well, so how much they differ from each other is noise too."""
    if len(before) < 2 or not after:
        raise Fail("Needs at least two --before shots (same settings, same spot) and one --after shot. "
                   "The first two show how much shots differ when nothing changed.")
    sizes = {size(p) for p in before + after}
    if len(sizes) > 1:
        raise Fail(f"The screenshots have different sizes: {sorted(sizes)}. Compare at the same output resolution.")
    noise = [distance(a, b) for side in ((before, after) if both else (before,)) for a, b in itertools.combinations(side, 2)]
    out = home() / "looks"
    out.mkdir(exist_ok=True)
    pairs = [(a, b) for a in before for b in after]
    change = [distance(a, b) for a, b in pairs]
    worst = max(range(len(pairs)), key=lambda i: change[i][1])
    heat = out / f"{time.strftime('%Y%m%d-%H%M%S')}-heatmap.png"
    distance(*pairs[worst], heat)
    verdict, why = judge(noise, change)
    notes = ["Still pictures only: shimmer, ghosting and flicker, which upscalers can add, need to be watched in motion."]
    if any(p.suffix.lower() in (".jpg", ".jpeg") for p in before + after):
        notes.append("JPEG adds differences of its own. PNG is better (Win+PrtScn, or Steam's uncompressed copy).")
    return {"verdict": verdict, "why": why, "noise": noise, "change": change, "heatmap": str(heat), "notes": notes}
