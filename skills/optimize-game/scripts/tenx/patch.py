"""The boring part of a native engine patch: a DLL the game loads by itself, that passes every call on and runs your code."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from . import SKILL_DIR, Fail, home, pe
from .profile import Module

# DLLs that programs find in their own folder first, and that are small and simple enough to stand in for.
PROXIES = ("version", "winmm", "dinput8", "xinput1_4", "xinput1_3", "xinput9_1_0", "dsound", "dbghelp", "winhttp", "wininet", "d3d9", "dxgi")


def _exports(dll: Path) -> list[str]:
    b = dll.read_bytes()
    e = int.from_bytes(b[0x3C:0x40], "little")
    n, opt = int.from_bytes(b[e + 6:e + 8], "little"), int.from_bytes(b[e + 20:e + 22], "little")
    image = bytearray(int.from_bytes(b[e + 24 + 56:e + 24 + 60], "little"))
    image[:0x1000] = b[:0x1000]
    for i in range(n):  # lay the file out as Windows would
        s = e + 24 + opt + i * 40
        va, size, raw = (int.from_bytes(b[s + o:s + o + 4], "little") for o in (12, 16, 20))
        image[va:va + size] = b[raw:raw + size]
    m = Module(dll.name, 0, len(image), lambda at, k: bytes(image[at:at + k]))
    return sorted({name for _, name in m.exports()})


def new(scan: dict, name: str, proxy: str | None = None) -> Path:
    if sys.platform != "win32":
        raise Fail("Native patches are built on Windows.")
    if scan["anticheat"]:
        raise Fail(f"{scan['name']} uses {', '.join(scan['anticheat'])}. A patch like this gets accounts banned, so this is refused.")
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,30}", name):
        raise Fail("Use a short lower-case name, such as fur-hitch-fix.")
    if not scan.get("exe"):
        raise Fail("No game exe found.")
    exe = Path(scan["exe"])
    p = pe.parse(exe)
    can = [x for x in PROXIES if f"{x}.dll" in p["imports"] and not (exe.parent / f"{x}.dll").exists()]
    proxy = (proxy or next(iter(can), "")).lower().removesuffix(".dll")
    if not proxy or proxy not in can:
        raise Fail(f"This exe can load a patch as: {', '.join(can) or 'none of the usual DLLs'}. "
                   + ("" if can else "Look at what its own DLLs import, or use Ultimate ASI Loader."))
    folder = home() / "patches" / name
    if folder.exists():
        raise Fail(f"{folder} exists already.")
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    real = root / ("System32" if p["bits"] == 64 else "SysWOW64") / f"{proxy}.dll"
    folder.mkdir(parents=True)
    # A 32-bit game that opens System32 is sent to SysWOW64 by Windows.
    target = str(root / "System32" / proxy).replace("\\", "\\\\")
    (folder / "exports.h").write_text("".join(f'#pragma comment(linker, "/export:{x}={target}.{x}")\n' for x in _exports(real)), "utf-8")
    text = (SKILL_DIR / "templates/patch.c").read_text("utf-8")
    for k, v in (("@GAME@", scan["name"]), ("@PROXY@", proxy), ("@NAME@", name)):
        text = text.replace(k, v)
    (folder / "patch.c").write_text(text, "utf-8")
    (folder / f"{name}.ini").write_text("; 1 = on, 0 = off\n[patches]\n", "utf-8")
    (folder / "target.txt").write_text(f"{proxy} {p['bits']}\n", "utf-8")
    return folder


def build(name: str) -> dict:
    folder = home() / "patches" / name
    if not (folder / "patch.c").is_file():
        raise Fail(f"No patch called {name!r}. Start one with `fps patch new`.")
    proxy, bits = (folder / "target.txt").read_text("utf-8").split()
    where = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.run([str(where), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                         "-property", "installationPath"], capture_output=True, text=True).stdout.strip() if where.is_file() else ""
    if not vs:
        raise Fail("Microsoft's C compiler is needed (free, several GB; ask the user first): "
                   'winget install Microsoft.VisualStudio.2022.BuildTools --override "--add Microsoft.VisualStudio.Workload.VCTools --passive"')
    script = folder / "build.cmd"
    script.write_text(f'@call "{vs}\\VC\\Auxiliary\\Build\\vcvars{bits if bits == "64" else "32"}.bat" >nul\n@cd /d "%~dp0"\n'
                      f"@cl /nologo /O2 /W3 /MT /LD /D_CRT_SECURE_NO_WARNINGS patch.c /Fe:{proxy}.dll /link user32.lib\n", "mbcs")
    r = subprocess.run(["cmd", "/c", str(script)], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    dll = folder / f"{proxy}.dll"
    if r.returncode or not dll.is_file():
        raise Fail("It does not compile:\n" + (r.stdout + r.stderr).strip()[-2500:])
    for f in folder.glob("*"):
        if f.suffix in (".obj", ".exp", ".lib"):
            f.unlink()
    return {"dll": str(dll), "ini": str(folder / f"{name}.ini"), "proxy": proxy, "bits": int(bits), "name": name}
