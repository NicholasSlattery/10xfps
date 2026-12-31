"""The boring part of a native engine patch: a DLL the game loads by itself, that passes every call on and runs your code."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import SKILL_DIR, Fail, home, pe

# DLLs that programs find in their own folder first, and that are small and simple enough to stand in for.
PROXIES = ("version", "winmm", "dinput8", "xinput1_4", "xinput1_3", "xinput9_1_0", "dsound", "dbghelp", "winhttp", "wininet", "d3d9", "dxgi")
TEMPLATES = SKILL_DIR / "templates"
ELEVEN = "/* Direct3D 11 */"  # first line of a shaders.inc
NO_NAMES = "static const char *name_of(void *pso) { (void)pso; return NULL; }\nstatic void names_install(HMODULE game) { (void)game; }\n"


def _exports(dll: Path) -> dict[str, int]:
    """Every function's name and number. Some programs ask by number (xinput1_3, wsock32)."""
    b = dll.read_bytes()

    def u(at: int, n: int = 4) -> int:
        return int.from_bytes(b[at:at + n], "little")
    e = u(0x3C)
    opt = e + 24
    parts = [[u(opt + u(e + 20, 2) + i * 40 + o) for o in (12, 8, 16, 20)] for i in range(u(e + 6, 2))]  # address, size, size in the file, place in the file

    def at(rva: int) -> int:
        return next(raw + rva - va for va, size, n, raw in parts if va <= rva < va + max(size, n))
    d = u(opt + (112 if u(opt, 2) == 0x20B else 96))
    if not d:
        return {}
    d = at(d)
    first, count, names, numbers = u(d + 16), u(d + 24), u(d + 32), u(d + 36)
    out = {}
    for i in range(count):
        s = at(u(at(names) + 4 * i))
        out[b[s:b.index(b"\0", s)].decode("ascii")] = first + u(at(numbers) + 2 * i, 2)
    return dict(sorted(out.items()))


def ready() -> dict[str, str]:
    """Finished patches that come with the skill: name -> the exe they are for."""
    return {p.stem: re.search(r"game: (\S+)", p.read_text("utf-8"))[1] for p in sorted((TEMPLATES / "ready").glob("*.c"))}


def allowed(scan: dict) -> None:
    """The wall in front of everything that puts code into a game, reads its memory or replaces its files."""
    if scan["anticheat"]:
        raise Fail(f"{scan['name']} uses {', '.join(scan['anticheat'])}. A patch like this gets accounts banned, so this is refused.")
    if sys.platform != "win32":
        raise Fail("Native patches are built on Windows.")
    if not scan.get("exe"):
        raise Fail("No game exe found.")


def stand_in(scan: dict, proxy: str | None) -> tuple[str, int]:
    """Which DLL can this game load as a patch? (name, bits)"""
    exe = Path(scan["exe"])
    p = pe.parse(exe)
    if not p:
        raise Fail(f"Cannot read the executable format of {exe.name}.")
    imports = set(p["imports"])
    # Far Cry 6 links its renderer directly. The game's D3D12 imports live there.
    if exe.name.lower() == "farcry6.exe" and "fc_m64d3d12.dll" in imports and not scan.get("anticheat"):
        renderer = pe.parse(exe.with_name("FC_m64d3d12.dll"))
        if renderer and renderer["bits"] == p["bits"] == 64:
            imports.update(renderer["imports"])
    can = [x for x in PROXIES if f"{x}.dll" in imports and not (exe.parent / f"{x}.dll").exists()]
    proxy = (proxy or next(iter(can), "")).lower().removesuffix(".dll")
    if not proxy or proxy not in can:
        raise Fail(f"This exe can load a patch as: {', '.join(can) or 'none of the usual DLLs'}. "
                   + ("" if can else "Look at what its own DLLs import, or use Ultimate ASI Loader."))
    return proxy, p["bits"]


def forward(folder: Path, proxy: str, bits: int) -> None:
    """exports.h: every function of the real DLL, passed on to it."""
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    real = root / ("System32" if bits == 64 else "SysWOW64") / f"{proxy}.dll"
    # A 32-bit game that opens System32 is sent to SysWOW64 by Windows.
    target = str(root / "System32" / proxy).replace("\\", "\\\\")
    (folder / "exports.h").write_text("".join(f'#pragma comment(linker, "/export:{x}={target}.{x},@{n}")\n' for x, n in _exports(real).items()), "utf-8")
    (folder / "target.txt").write_text(f"{proxy} {bits}\n", "utf-8")


def ready_ini(name: str) -> str:
    return "[patches]\n" + "".join(x + "\n" for x in re.findall(r"ini: (.+)", (TEMPLATES / "ready" / f"{name}.c").read_text("utf-8")))


def source(scan: dict, finished: str | None = None) -> tuple[str, str]:
    """patch.c and its ini: the empty skeleton, or a finished patch."""
    exe = Path(scan["exe"]).name.lower()
    if finished and ready().get(finished) != exe:
        raise Fail(f"No finished patch {finished!r} for {exe}. There are: " + (", ".join(f"{k} ({v})" for k, v in ready().items()) or "none"))
    text, ini = (TEMPLATES / "patch.c").read_text("utf-8").replace("@GAME@", scan["name"]), "; one key per patch: 1 = on, 0 = off\n[patches]\n"
    if finished:
        mine, ini = (TEMPLATES / "ready" / f"{finished}.c").read_text("utf-8"), ready_ini(finished)
        if "\n * door: " in mine:
            raise Fail(f"{finished} has no code of its own to go on from: it is the door (templates/door) with faster shaders. Install it with `fps install`, or go on with `fps door in`.")
        start, end = text.index("/* ---- your patches ---- */"), text.index("/* ---------------------- */")
        text = text[:start] + mine + "\n" + text[end:]
    return text, ini


TIMERS = {"d3d12": ("gpu-timer.c", "hooks.h"), "d3d11": ("gpu-timer11.c", "hooks.h", "doors11.h")}


def timer_for(scan: dict, bits: int) -> str:
    """Which stopwatch for graphics steps fits this game: d3d12 (64-bit only), d3d11, or none."""
    sure, maybe = scan.get("apis", []), scan.get("apis_possible", [])
    if bits == 64 and "d3d12" in [*sure, *maybe]:
        return "d3d12"
    return "d3d11" if "d3d11" in sure or ("d3d11" in maybe and "d3d9" not in sure) else ""


def timer_files(where: Path, scan: dict, proxy: str, name: str, api: str) -> list[Path]:
    """The stopwatch's source files, put into `where`. The first one is the program."""
    first, *more = TIMERS[api]
    (where / first).write_text(timer_source(scan, proxy, name, api), "utf-8")
    for x in more:
        shutil.copyfile(TEMPLATES / x, where / x)
    return [where / first, *(where / x for x in more)]


def timer_source(scan: dict, proxy: str, name: str, api: str = "d3d12") -> str:
    """The stopwatch for every graphics step. For some games there is a file that knows the engine's own names."""
    exe = Path(scan["exe"]).name.lower()
    names = next((t for p in (TEMPLATES / "gpu-names").glob("*.c") if f"exe: {exe}" in (t := p.read_text("utf-8"))), NO_NAMES)
    t = (TEMPLATES / TIMERS[api][0]).read_text("utf-8").replace("@NAMES@", names)
    # In these builds the graphics imports belong to a static dependency,
    # not the process executable. Never scan arbitrary modules for candidates.
    renderers = {"farcry6.exe": "FC_m64d3d12.dll", "tenxsplit.exe": "tenxrenderer.dll"}
    if api == "d3d12" and exe in renderers and not scan.get("anticheat"):
        t = f'#define TENX_D3D12_RENDERER "{renderers[exe]}"\n' + t
    for k, v in (("@GAME@", scan["name"]), ("@PROXY@", proxy), ("@NAME@", name)):
        t = t.replace(k, v)
    return t


def timer_ini(out: Path) -> str:
    (out / "replace").mkdir(parents=True, exist_ok=True)
    return ("[gpu]\n; fine = 1: every material a step of its own. dump = 1: save the compute shaders, 2: all\n"
            f"time=1\nfine=0\ndump=0\nout={plain(out)}\nreplace={plain(out / 'replace')}\n")


def plain(path: Path) -> str:
    """A path the C side can open: Windows' short name when the user name has letters outside the PC's code page."""
    s = str(path)
    try:
        s.encode("mbcs")
        if s.encode("mbcs").decode("mbcs") == s:
            return s
    except (UnicodeError, LookupError):
        pass
    import ctypes
    b = ctypes.create_unicode_buffer(600)
    return b.value if ctypes.windll.kernel32.GetShortPathNameW(s, b, 600) else s


def write_ini(path: Path, text: str) -> None:
    path.write_bytes(text.replace("\n", "\r\n").encode("mbcs" if sys.platform == "win32" else "utf-8", "replace"))


def new(scan: dict, name: str, proxy: str | None = None, finished: str | None = None, gpu: bool = False) -> Path:
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,30}", name):
        raise Fail("Use a short lower-case name, such as fur-hitch-fix.")
    allowed(scan)
    text, ini = source(scan, finished)
    proxy, bits = stand_in(scan, proxy)
    folder = home() / "patches" / name
    if folder.exists():
        raise Fail(f"{folder} exists already.")
    folder.mkdir(parents=True)
    forward(folder, proxy, bits)
    if gpu:
        if timer_for(scan, bits) == "d3d11":
            raise Fail("For Direct3D 11 the graphics timer is part of the lab: fps lab new \"" + scan["name"] + "\"")
        timer_files(folder, scan, proxy, name, "d3d12")
        text = (folder / "gpu-timer.c").read_text("utf-8")
        (folder / "gpu-timer.c").unlink()
        ini = timer_ini(home() / "gpu" / name) + ("[flip]\n; compare values in memory inside one run: every=32 and 1=<address in the exe, hex> <f or i> "
                                                  "<value A> <value B>\nevery=0\n")
    shutil.copyfile(TEMPLATES / "tenx.h", folder / "tenx.h")
    (folder / "patch.c").write_text(text, "utf-8")
    write_ini(folder / f"{name}.ini", ini)
    return folder


# --- the compiler ----------------------------------------------------------------------------------------------------

def compiler(bits: int) -> dict:
    """The environment of Microsoft's compiler. Asking for it takes seconds, so the answer is kept for a day."""
    if sys.platform != "win32":
        raise Fail("Native patches are built on Windows.")
    kept = home() / "cache" / f"compiler{bits}.json"
    if kept.is_file() and time.time() - kept.stat().st_mtime < 86400:
        env = json.loads(kept.read_text("utf-8"))
        if shutil.which("cl.exe", path=env.get("PATH", "")):
            return {**os.environ, **env}
    where = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.run([str(where), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                         "-property", "installationPath"], capture_output=True, text=True).stdout.strip() if where.is_file() else ""
    if not vs:
        raise Fail("Microsoft's C compiler is needed (free, several GB; ask the user first): "
                   'winget install Microsoft.VisualStudio.2022.BuildTools --override "--add Microsoft.VisualStudio.Workload.VCTools --includeRecommended --passive"')
    bat = f"{vs}\\VC\\Auxiliary\\Build\\vcvars{64 if bits == 64 else 32}.bat"
    r = subprocess.run(f'cmd /u /s /c ""{bat}" >nul && set"', capture_output=True, stdin=subprocess.DEVNULL)
    env = dict(x.split("=", 1) for x in r.stdout.decode("utf-16-le", "replace").splitlines() if "=" in x[1:])
    env = {("PATH" if k.upper() == "PATH" else k): v for k, v in env.items()}
    if not shutil.which("cl.exe", path=env.get("PATH", "")):
        raise Fail("Microsoft's compiler is installed, but its setup script does not work: " + bat)
    keep = {k: v for k, v in env.items() if k in ("PATH", "INCLUDE", "LIB", "LIBPATH", "WindowsSdkVerBinPath", "WindowsSdkDir")}
    kept.parent.mkdir(exist_ok=True)
    kept.write_text(json.dumps(keep), "utf-8")
    return {**{k: v for k, v in os.environ.items() if k.upper() != "PATH"}, **keep}


def cl(folder: Path, src: str, out: str, bits: int, defines: dict | None = None, dll: bool = True, libs: tuple = ("user32.lib",), more: tuple = ()) -> Path:
    """Compile one C or C++ file. The old result goes first, so that a failed build can never be mistaken for a new one."""
    target = folder / out
    target.unlink(missing_ok=True)
    args = ["cl", "/nologo", "/O2", "/W3", "/MT", "/D_CRT_SECURE_NO_WARNINGS", *(["/LD"] if dll else []), *more,
            *(f"/D{k}={v}" if v else f"/D{k}" for k, v in (defines or {}).items()), src, f"/Fe:{out}", f"/Fo:{Path(out).stem}.obj", "/link", *libs]
    env = compiler(bits)
    r = subprocess.run([shutil.which("cl.exe", path=env["PATH"]), *args[1:]], cwd=folder, env=env, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    for x in (".obj", ".exp", ".lib"):
        (folder / f"{Path(out).stem}{x}").unlink(missing_ok=True)
    if r.returncode or not target.is_file():
        target.unlink(missing_ok=True)
        text = (r.stdout + r.stderr).strip()  # the first errors matter, the rest follows from them
        raise Fail("It does not compile, and nothing old was kept:\n" + (text if len(text) < 3000 else text[:2500] + "\n..."))
    return target


def files(folder: Path) -> list[Path]:
    """C translation units scanned for patch keys and install functions."""
    return [folder / "patch.c", *sorted((folder / "parts").glob("*.c"))]


def build_inputs(folder: Path) -> list[Path]:
    """Include local headers and native dependencies in the build ID. Linking stays explicit in C."""
    return [folder / "patch.c", *sorted(p for p in (folder / "parts").rglob("*") if p.is_file()), folder / "tenx.h"]


def let_live(dll: Path, seconds: float = 0) -> None:
    """An antivirus may take a program away moments after it was built: new, unsigned, named like a Windows file, so it guesses. That is its right.
    Say so and stop. Never build around it, and never tell anyone to switch it off."""
    end = time.monotonic() + seconds
    while True:
        try:
            with open(dll, "rb") as f:
                f.read(2)
        except PermissionError:
            pass  # being looked at right now
        except OSError as e:
            raise Fail(f"The antivirus on this PC blocked {dll.name}, which was just built here from {dll.with_name('patch.c')}. It guesses, because the file is new, unsigned and named like a file of Windows. "
                       "Do not switch the antivirus off, add an exception or rewrite the code until it passes. The source can be read, and the file can be sent to the antivirus maker as a false alarm "
                       "(for Windows Defender: https://www.microsoft.com/wdsi/filesubmission). Try again after its answer.") from e
        if time.monotonic() >= end:
            return
        time.sleep(0.25)


def compile_patch(folder: Path, out: str, bits: int, defines: dict) -> Path:
    """patch.c, every parts/<name>.c with its own install_<name>(), and changed shaders if there are any."""
    parts, src, defines = files(folder)[1:], "patch.c", dict(defines)
    if parts:
        for p in parts:
            if not re.fullmatch(r"[a-z][a-z0-9_]*", p.stem) or not re.search(rf"\binstall_{p.stem}\s*\(\s*void\s*\)", p.read_text("utf-8", "replace")):
                raise Fail(f"parts/{p.name}: needs a lower-case name with letters, digits and _, and its own `static void install_{p.stem}(void)`.")
        src = "all.c"
        (folder / src).write_text('#include "patch.c"\n' + "".join(f'#include "parts/{p.name}"\n' for p in parts)
                                  + "static void install_parts(void) { " + " ".join(f"install_{p.stem}();" for p in parts) + " }\n", "utf-8")
        defines["TENX_PARTS"] = ""
    if (folder / "shaders.inc").is_file() and "TENX_LAB" not in defines:
        defines["TENX_SHADERS"] = ""
        old = (folder / "shaders.inc").read_text("utf-8").startswith(ELEVEN)
        for x in ("shaders11.h", "hooks.h", "doors11.h") if old else ("shaders.h",):
            shutil.copyfile(TEMPLATES / x, folder / x)
        if old:
            defines["TENX_SHADERS11"] = ""
    return cl(folder, src, out, bits, defines)


def write_shaders(folder: Path, entries: list[tuple], roles: dict[str, int] | None = None, api: str = "d3d12") -> None:
    """shaders.inc for templates/shaders.h or, in Direct3D 11, shaders11.h: (key, hash of the game's shader, our version). None instead of a version: only save the original.
    roles: {hash: number}, for shaders that only work together. Two with the same number are the same step at different settings."""
    L = [f"static const BYTE sx_{h}[{len(b)}] = {{{','.join(map(str, b))}}};" for _, h, b in entries if b]
    L.append("static const Changed changed[] = {" + ", ".join(f'{{"{k}", 0x{h}ull, ' + (f"sx_{h}, sizeof sx_{h}" if b else "NULL, 0") + f", {(roles or {}).get(h, -1)}}}" for k, h, b in entries) + "};")
    if api == "d3d11":
        if roles:
            raise Fail("Shaders that only work together (roles) are for Direct3D 12.")
        L.insert(0, ELEVEN)
    (folder / "shaders.inc").write_text("\n".join(L) + "\n", "utf-8")


def _functions(text: str) -> tuple[dict[str, tuple[int, int]], str]:
    """Every function's body in C code, and the code without comments and strings (same length, so that places fit)."""
    bare = re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', lambda m: re.sub(r"[^\n]", " ", m[0]), text, flags=re.S)
    out, depth, start, name = {}, 0, 0, ""
    for m in re.finditer(r"[{}]", bare):
        if m[0] == "{":
            if not depth:
                head = re.search(r"(\w+)\s*\([^;{}]*\)\s*$", bare[start:m.start()])
                name, at = (head[1], start + head.start()) if head else ("", 0)
            depth += 1
        elif depth:
            depth -= 1
            if not depth:
                was = out.get(name, (0, 0))
                if name and m.end() - at > was[1] - was[0]:  # there twice, under #ifdef and #else: the longer one is the one that does something
                    out[name] = (at, m.end())
                start = m.end()
    return out, bare


def unused(folder: Path) -> tuple[list[str], list[str]]:
    """Functions of yours that nothing leads to from install(), and the keys that are only asked for in there. Code that was pasted in and never wired
    up compiles without a word (Microsoft's compiler says nothing about it in C) and then measures as "does nothing"."""
    text = "\n".join(p.read_text("utf-8", "replace") for p in files(folder))
    spans, bare = _functions(text)
    outside, at = "", 0
    for a, b in sorted(spans.values()):
        outside, at = outside + bare[at:a] + " ", b
    # At file level a name counts as used only in a table or a macro, not in its own declaration.
    outside = re.sub(r"(?m)^[^\n={}#]*\)\s*;", "", outside + bare[at:])
    live, new = set(), [n for n in spans if n == "install" or n.startswith("install_") or re.search(rf"\b{n}\b", outside)]
    while new:
        n = new.pop()
        if n not in live:
            live.add(n)
            new += [x for x in set(re.findall(r"\w+", bare[slice(*spans[n])])) if x in spans and x not in live]
    dead = [n for n in spans if n not in live]
    asked: dict[str, list[bool]] = {}
    for m in re.finditer(r'\b(?:on|amount|setting)\("([^"+]+)"', text):
        if bare[m.start()] != " ":  # not in a comment
            asked.setdefault(m[1], []).append(any(spans[n][0] <= m.start() < spans[n][1] for n in dead))
    return dead, sorted(k for k, x in asked.items() if all(x))


def fingerprint(*files: Path) -> str:
    """Names a build after its source, so that every result says which code it belongs to."""
    h = hashlib.sha256()
    for f in files:
        h.update(f.read_bytes() if f.is_file() else b"")
    return h.hexdigest()[:8]


def build(folder: str, name: str = "") -> dict:
    """`name`: what it is called in the game, if its folder has another name for now."""
    name = name or folder
    if not re.fullmatch(r"[\w.-]+", name):  # it becomes the name of the ini and the log: with a path in it the patch never finds its keys, and measures as "does nothing"
        raise Fail(f"{name!r} is no name for a patch. Give the name of its folder in {home() / 'patches'}, not a path.")
    folder = home() / "patches" / folder
    if not (folder / "patch.c").is_file():
        raise Fail(f"No patch called {name!r}. Start one with `fps patch new`.")
    proxy, bits = (folder / "target.txt").read_text("utf-8").split()
    b = fingerprint(*build_inputs(folder), folder / "shaders.inc")
    dll = compile_patch(folder, f"{proxy}.dll", int(bits), {"TENX_NAME": f'"{name}"', "TENX_BUILD": f'"{b}"'})
    let_live(dll)
    return {"unused": unused(folder)[0], "dll": str(dll), "ini": str(folder / f"{name}.ini"), "proxy": proxy, "bits": int(bits), "name": name, "build": b}
