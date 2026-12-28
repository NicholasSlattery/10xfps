"""Read a crash file (.dmp): what went wrong, where, and who called it. So a crash costs a minute, not an evening."""
from __future__ import annotations

import os
import struct
import time
from pathlib import Path

from . import Fail
from .games import score
from .profile import NONVOL, Module, Symbols, frames, frames32

CODES = {0xC0000005: "reading or writing memory that is not there", 0xC000001D: "an instruction the CPU does not know (code overwritten in the middle?)", 0xC0000094: "a division by zero",
         0xC00000FD: "the stack is full (a function that calls itself for ever?)", 0xC0000374: "the heap is damaged (written past the end of something, or freed twice)",
         0xC0000409: "the program stopped itself (a check failed)", 0x80000003: "a breakpoint: the program stopped itself (an assertion)", 0xE06D7363: "a C++ exception nobody caught",
         0x887A0005: "the graphics device was removed"}


def newest(name: str, root: Path, exe: str, days: float = 2) -> list[Path]:
    """Crash files of this game from the last days, newest first."""
    local, homes = Path(os.environ.get("LOCALAPPDATA") or "/nonexistent"), Path.home()
    found = [p for p in (local / "CrashDumps").glob("*.dmp") if p.name.lower().startswith(exe.lower())] if (local / "CrashDumps").is_dir() else []
    stem = Path(exe).stem.lower().split("-")[0]
    folders = [root] + [d for b in (homes / "Saved Games", homes / "Documents", homes / "Documents/My Games", local, local / "Temp") if b.is_dir()
                        for d in b.iterdir() if d.is_dir() and (score(d.name, name) >= 0.85 or d.name.lower() == stem)]
    for d in folders:
        for at, dirs, files in os.walk(d):
            if len(Path(at).relative_to(d).parts) > 5:
                dirs[:] = []
            found += [Path(at) / f for f in files if f.lower().endswith((".dmp", ".mdmp"))]
    fresh = [p for p in set(found) if time.time() - p.stat().st_mtime < days * 86400]
    return sorted(fresh, key=lambda p: -p.stat().st_mtime)


def read(path: Path) -> dict:
    d = path.read_bytes()
    if d[:4] != b"MDMP":
        raise Fail(f"{path.name} is not a crash file.")
    n, at = struct.unpack_from("<II", d, 8)
    streams = {}
    for i in range(n):
        kind, size, rva = struct.unpack_from("<III", d, at + i * 12)
        streams.setdefault(kind, (size, rva))
    if 6 not in streams or 4 not in streams:
        raise Fail(f"{path.name} holds no crash, only a snapshot.")
    symbols, mods = Symbols() if hasattr(__import__("ctypes"), "WinDLL") else None, []

    def gone(*_):
        raise OSError
    rva = streams[4][1]
    for i in range(struct.unpack_from("<I", d, rva)[0]):
        base, size, _, _, name = struct.unpack_from("<QIIII", d, rva + 4 + i * 108)
        text = d[name + 4:name + 4 + struct.unpack_from("<I", d, name)[0]].decode("utf-16-le", "replace")
        m = Module(text.replace("/", "\\").rsplit("\\", 1)[-1], base, size, gone)
        m.path, m.system = (text if Path(text).is_file() else ""), "\\windows\\" in text.lower()
        m.symbols = None if m.system else symbols
        mods.append(m)

    def module_at(a):
        return next((m for m in mods if m.base <= a < m.base + m.size), None)

    def label(a, inner=True):
        m = module_at(a)
        if not m:
            return f"{a:#x} (no module: a wild jump, or code made at run time)"
        try:
            return m.label(a - m.base - (0 if inner else 1)) + (f"  [{m.name}+{a - m.base:#x}]" if inner else "")
        except (OSError, struct.error):
            return f"{m.name}+{a - m.base:#x}"
    rva = streams[6][1]
    thread = struct.unpack_from("<I", d, rva)[0]
    code, _, _, where, count = struct.unpack_from("<IIQQI", d, rva + 8)
    info = struct.unpack_from("<15Q", d, rva + 40)[:min(count, 15)]
    size, ctx = struct.unpack_from("<II", d, rva + 160)
    wide = size >= 1000  # the x64 register block has 1232 bytes, the x86 one 716
    stack, sp = b"", 0
    if wide:
        regs = dict(zip(NONVOL, struct.unpack_from("<16Q", d, ctx + 0x78)))
        regs["rip"] = struct.unpack_from("<Q", d, ctx + 0xF8)[0]
    else:
        bp, ip = struct.unpack_from("<II", d, ctx + 0xB4)
        regs = {"rip": ip, "rsp": struct.unpack_from("<I", d, ctx + 0xC4)[0], "rbp": bp}
    sp = regs["rsp"]
    if 3 in streams:
        rva = streams[3][1]
        for i in range(struct.unpack_from("<I", d, rva)[0]):
            tid, _, _, _, _, begin, n, at, _, _ = struct.unpack_from("<IIIIQQIIII", d, rva + 4 + i * 48)
            if tid == thread and begin <= sp < begin + n:
                stack = d[at + sp - begin:at + n]
    calls = []
    try:
        calls = (frames if wide else frames32)(regs, stack, module_at)
    except (OSError, struct.error, IndexError, KeyError, TypeError):
        pass
    if len(calls) < 3 and stack:  # no tables for that code: every address on the stack that lies in a module, in order. Some are leftovers
        w = 8 if wide else 4
        loose = [struct.unpack_from("<Q" if wide else "<I", stack, o)[0] for o in range(0, min(len(stack) - w, 0x3000), w)]
        calls += [a for a in loose if (m := module_at(a)) and a - m.base > 0x1000][:25]
    out = {"file": str(path), "code": f"{code:#010x}", "meaning": CODES.get(code, "unknown"), "at": label(where), "calls": [label(a, False) for a in calls[1:30]],
           "modules": [m.name for m in mods if not m.system]}
    if code == 0xC0000005 and len(info) > 1:
        out["meaning"] = f"{ {0: 'reading', 1: 'writing', 8: 'running'}.get(info[0], 'using')} memory at {info[1]:#x}, which is not there" + (" (an empty pointer)" if info[1] < 0x10000 else "")
    if symbols:
        symbols.close()
    return out


def ours(r: dict, puts: list[str]) -> list[str]:
    """Is something of ours in the crashing chain?"""
    names = {"patch-", *(x.lower() for x in puts)}
    return [x for x in [r["at"], *r["calls"]] if any(x.lower().startswith(n) for n in names)]


def describe(r: dict, puts: list[str]) -> str:
    mine = ours(r, puts)
    L = [f"{r['file']}", f"  {r['code']}: {r['meaning']}", f"  at {r['at']}"] + [f"  < {x}" for x in r["calls"][:14]]
    L.append(f"  YOUR patch is in the chain: {mine[0]}" if mine else "  None of what this tool installed is in the chain. It can still have caused it: undo it, and see if the crash stays."
             if puts else "  Nothing of this tool is installed.")
    return "\n".join(L)

