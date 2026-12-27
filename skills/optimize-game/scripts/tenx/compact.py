"""Make a game smaller on disk with the compression built into Windows 10 and 11 (what CompactGUI uses).

Files keep their names, contents and dates; Windows unpacks them as they are read. The estimate compresses samples with
the real algorithm, because most modern games are packed already and guessing by file type is wrong both ways.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import Fail, changes, home, storage

ALGOS = ("xpress4k", "xpress8k", "xpress16k", "lzx")
WORTH = 0.10  # a group must shrink by this much, or it costs CPU time for nothing
GROUPS, SAMPLE = 120, 4 << 20


def on_disk(path: Path) -> int:
    if sys.platform != "win32":
        return path.stat().st_size
    import ctypes
    high = ctypes.c_ulong(0)
    fn = ctypes.windll.kernel32.GetCompressedFileSizeW
    fn.restype, fn.argtypes = ctypes.c_ulong, [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)]
    low = fn("\\\\?\\" + str(path), ctypes.byref(high))
    return path.stat().st_size if low == 0xFFFFFFFF and high.value == 0 else (high.value << 32) + low


def _run(args: list[str], paths: list[Path]) -> None:
    batch, length = [], 0
    for p in [*paths, None]:
        if p is None or length + len(str(p)) > 20000:  # Windows' limit is 32767 characters
            if batch:
                subprocess.run(["compact.exe", *args, "/A", "/I", "/Q", *batch], capture_output=True, stdin=subprocess.DEVNULL)
            batch, length = [], 0
        if p is not None:
            batch.append(str(p))
            length += len(str(p)) + 3


def _files(root: Path) -> list[tuple[Path, int, int]]:
    """(path, size, size on disk)"""
    out = []
    for d, _, names in os.walk(root):
        for f in names:
            p = Path(d) / f
            try:
                n = p.stat().st_size
                out.append((p, n, on_disk(p)))
            except OSError:
                continue
    return out


def _sample(paths: list[Path], dest: Path) -> int:
    """Pieces spread over the files, so one compressible header does not speak for a packed archive."""
    piece, n = 256 << 10, 0
    with open(dest, "wb") as out:
        each = max(1, SAMPLE // piece // len(paths))
        for p in paths:
            size = p.stat().st_size
            with open(p, "rb") as f:
                for i in range(each):
                    f.seek(max(0, size - piece) * i // max(1, each - 1) if each > 1 else 0)
                    n += out.write(f.read(piece))
    return n


def estimate(scan: dict, algo: str) -> dict:
    if sys.platform != "win32":
        raise Fail("This uses Windows' own file compression. On Linux, use a file system that compresses, such as btrfs.")
    files = _files(Path(scan["path"]))
    groups: dict[str, list] = {}
    for f in files:
        p, n, disk = f
        if n > 4096 and disk >= n * 0.98:  # leave alone what is compressed already
            groups.setdefault(str(p) if n >= 64 << 20 else f"*{p.suffix.lower()}", []).append(f)
    top = sorted(groups.items(), key=lambda g: -sum(f[1] for f in g[1]))[:GROUPS]
    storage.room(len(top) * SAMPLE)
    picked, saving = [], 0.0
    work = Path(tempfile.mkdtemp(dir=home(), prefix="sample-"))
    try:
        samples = []
        for i, (_, members) in enumerate(top):
            s = work / f"{i}.bin"
            try:
                samples.append((s, _sample([f[0] for f in sorted(members, key=lambda f: -f[1])[:8]], s), members))
            except OSError:
                continue
        _run(["/C", f"/EXE:{algo}"], [s for s, _, _ in samples])
        for s, n, members in samples:
            share = 1 - on_disk(s) / n if n else 0
            if share >= WORTH:
                picked += [str(f[0]) for f in members]
                saving += share * sum(f[1] for f in members)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"game": scan["name"], "algo": algo, "size": sum(f[1] for f in files), "on_disk": sum(f[2] for f in files),
            "saving": int(saving), "files": picked,
            "directstorage": any(p.name.lower() in ("dstorage.dll", "dstoragecore.dll") for p, _, _ in files)}


def apply(scan: dict, algo: str, force: bool = False) -> dict:
    e = estimate(scan, algo)
    if e["directstorage"] and not force:
        raise Fail("This game ships DirectStorage, which reads files past Windows' compression. Compressing it can make loading "
                   "slower, so it is refused.")
    if not e["files"]:
        raise Fail("Nothing in this game shrinks by 10% or more: its files are packed already. Nothing was changed.")
    m = changes.record(scan["name"], f"compact-{algo}", "compact", root=scan["path"], algo=algo, packed=e["files"])
    _run(["/C", f"/EXE:{algo}"], [Path(p) for p in e["files"]])
    after = sum(f[2] for f in _files(Path(scan["path"])))
    m.update(before=e["on_disk"], now=after)
    changes.update(m)
    if after >= e["on_disk"]:
        changes.undo(m["id"])
        raise Fail("Windows did not compress anything. Is the drive NTFS, and the game closed? Nothing was changed.")
    return m


def unpack(paths: list[str]) -> list[str]:
    """Back to normal files. Returns the ones that did not work, for example because the game is running."""
    there = [Path(p) for p in paths if Path(p).is_file()]
    storage.room(sum(max(0, p.stat().st_size - on_disk(p)) for p in there), there[0] if there else None)
    _run(["/U", "/EXE"], there)
    return [str(p) for p in there if on_disk(p) < p.stat().st_size * 0.98]
