"""Read a graphics shader the timer saved, and compile your own version of it. Uses fxc and dxc from the Windows SDK."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from . import Fail


def _tool(name: str) -> str:
    kits = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Windows Kits/10/bin"
    found = sorted(kits.glob(f"10.*/x64/{name}.exe"))
    if not found:
        raise Fail(f"{name}.exe is not here. It comes with the Windows SDK, part of the C++ build tools (ask the user first).")
    return str(found[-1])


def _run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    if r.returncode:
        raise Fail("That did not work:\n" + (r.stdout + r.stderr).strip()[-2500:])
    return r.stdout


def saved(folder: Path, h: str) -> Path:
    if Path(h).is_file():
        return Path(h)
    hit = sorted((folder / "shaders").glob(f"*{h}*.dxbc"))
    if len(hit) != 1:
        raise Fail(f"{len(hit)} saved shaders match {h!r} in {folder / 'shaders'}. To save them: dump=1 (compute) or dump=2 (all) in "
                   f"{folder / 'loader.ini'}, start the game once, then set it back to 0.")
    return hit[0]


def show(folder: Path, h: str) -> str:
    """Its instructions as text: what it reads, how long it is, whether it loops."""
    p = saved(folder, h)
    new = b"DXIL" in p.read_bytes()[:4096]  # shader model 6
    return _run([_tool("dxc"), "-dumpbin", str(p)] if new else [_tool("fxc"), "/nologo", "/dumpbin", str(p)])


def build(source: Path, h: str, target: str, replace: Path, entry: str = "main", half: bool = False, defines=()) -> Path:
    """HLSL -> <hash>.cso in the `replace` folder, where the lab and the timer look for it."""
    if not source.is_file():
        raise Fail(f"Not a file: {source}")
    replace.mkdir(parents=True, exist_ok=True)
    out = replace / f"{h}.cso"
    out.unlink(missing_ok=True)  # a failed build leaves nothing old behind
    if half and tuple(map(int, target.split("_")[1:3])) < (6, 2):
        raise Fail("Real 16-bit numbers need shader model 6.2 or newer: --target cs_6_2.")
    if target.split("_")[1] >= "6":
        _run([_tool("dxc"), "-nologo", "-T", target, "-E", entry, "-O3", *(["-enable-16bit-types"] if half else []), *(f"-D{d}" for d in defines), "-Fo", str(out), str(source)])
    else:
        _run([_tool("fxc"), "/nologo", "/T", target, "/E", entry, "/O3", *(f"/D{d}" for d in defines), "/Fo", str(out), str(source)])
    if not out.is_file():
        raise Fail("The compiler wrote nothing.")
    return out
