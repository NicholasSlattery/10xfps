"""Which code in the game eats the time, and which code is on the stack during a hitch. No admin rights, no injection.

A sampling profiler: a few hundred times a second it stops a thread for some microseconds, notes where it is, and lets it
go. The stack is unwound afterwards from the tables every 64-bit program carries. Read-only: it changes no memory.
Anti-cheat sees this as an attack, so games that have one are refused.
"""
from __future__ import annotations

import bisect
import ctypes as C
import json
import re
import struct
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import Fail, sensors

STACK = 48 << 10
NONVOL = ("rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15")


# --- names from the developers ---------------------------------------------------------------------------------------

class Symbols:
    """Function names from a .pdb that shipped next to the game. Read locally; no symbol server is asked."""

    made = 0

    def __init__(self):
        Symbols.made += 1  # dbghelp tells its users apart by this number
        self.d, self.h, self.loaded = C.WinDLL("dbghelp"), C.c_void_p(0x10F5 + 16 * Symbols.made), {}
        self.d.SymInitializeW.argtypes = (C.c_void_p, C.c_wchar_p, C.c_int)
        self.d.SymLoadModuleExW.argtypes = (C.c_void_p, C.c_void_p, C.c_wchar_p, C.c_wchar_p, C.c_uint64, C.c_uint32, C.c_void_p, C.c_uint32)
        self.d.SymLoadModuleExW.restype = C.c_uint64
        self.d.SymFromAddrW.argtypes = (C.c_void_p, C.c_uint64, C.c_void_p, C.c_void_p)
        self.d.SymCleanup.argtypes = (C.c_void_p,)

    def open(self, m: "Module") -> bool:
        """Only a .pdb with the same id as the module is accepted; one from another build would give wrong names."""
        if m.base not in self.loaded:
            pdb = Path(m.path).with_suffix(".pdb") if m.path else None
            ok = bool(pdb and pdb.is_file())
            if ok:
                if not any(self.loaded.values()):
                    self.d.SymSetOptions(0x2 | 0x200 | 0x400)  # readable names, no error boxes, exact match only
                    # an explicit folder also keeps _NT_SYMBOL_PATH, and with it any server, out of this
                    self.d.SymInitializeW(self.h, str(pdb.parent), False)
                ok = self.d.SymLoadModuleExW(self.h, None, m.path, None, m.base, m.size, None, 0)
            self.loaded[m.base] = ok  # where dbghelp put it: for a file that is not running, the address it was linked for
        return bool(self.loaded[m.base])

    def name(self, m: "Module", rva: int) -> str:
        name, off = self.near(m, rva)
        return "" if off else name

    def near(self, m: "Module", rva: int) -> tuple[str, int]:
        """The function at or before this address, and how far into it."""
        if not self.open(m):
            return "", 0
        buf, off = C.create_string_buffer(88 + 2 * 1024), C.c_uint64()
        struct.pack_into("<I", buf, 0, 88)
        struct.pack_into("<I", buf, 80, 1000)
        if not self.d.SymFromAddrW(self.h, self.loaded[m.base] + rva, C.byref(off), buf):
            return "", 0
        return buf.raw[84:84 + 2 * struct.unpack_from("<I", buf, 76)[0]].decode("utf-16-le", "replace").rstrip("\0"), off.value

    def find(self, m: "Module", pattern: str, most: int = 5000) -> list[tuple[int, int, str]]:
        """(address, size, name) of every function and variable whose name fits, * and ? as wildcards."""
        if not self.open(m):
            return []
        out, base = {}, self.loaded[m.base]
        kind = C.WINFUNCTYPE(C.c_int, C.c_void_p, C.c_uint32, C.c_void_p)

        @kind
        def one(info, _, __):
            head = C.string_at(info, 84)
            name = C.wstring_at(info + 84, struct.unpack_from("<I", head, 76)[0]).rstrip("\0")
            out[struct.unpack_from("<Q", head, 56)[0] - base, name] = struct.unpack_from("<I", head, 28)[0]
            return len(out) < most
        self.d.SymEnumSymbolsW.argtypes = (C.c_void_p, C.c_uint64, C.c_wchar_p, kind, C.c_void_p)
        self.d.SymEnumSymbolsW(self.h, base, pattern if set("*?") & set(pattern) else f"*{pattern}*", one, None)
        return sorted((a, n, name) for (a, name), n in out.items())

    def close(self):
        if any(self.loaded.values()):
            self.d.SymCleanup(self.h)
            self.loaded = {}


# --- reading modules -------------------------------------------------------------------------------------------------

class Module:
    """A loaded DLL or EXE, seen through `read(address, size)`, so a decrypted-in-memory exe works as well."""

    def __init__(self, name: str, base: int, size: int, read):
        self.name, self.base, self.size, self._live, self._disk = name, base, size, read, None
        self._funcs = self._exports = None
        self._unwind: dict[int, tuple] = {}
        self.bits = 64
        self.path, self.symbols = "", None
        self.named: dict[str, int] = {}

    def read(self, addr: int, n: int) -> bytes:
        """From the running game; from its file once the game has closed, so a recording is never lost."""
        try:
            return self._live(addr, n)
        except OSError:
            if not self.path:
                raise
        if self._disk is None:
            raw = Path(self.path).read_bytes()
            pe = struct.unpack_from("<I", raw, 0x3C)[0]
            count, opt = struct.unpack_from("<H", raw, pe + 6)[0], struct.unpack_from("<H", raw, pe + 20)[0]
            parts = [struct.unpack_from("<4I", raw, pe + 24 + opt + i * 40 + 8) for i in range(count)]
            self._disk = raw, [(0, 0x1000, 0, 0x1000)] + [(va, max(vs, rs), at, rs) for vs, va, rs, at in parts]
        raw, parts = self._disk
        rva = addr - self.base
        for va, size, at, there in parts:
            if va <= rva < va + size and rva - va + n <= there:
                return raw[at + rva - va:at + rva - va + n]
        raise OSError(f"cannot read {addr:#x}")

    def _dir(self, index: int) -> tuple[int, int]:
        head = self.read(self.base, 0x1000)
        pe = struct.unpack_from("<I", head, 0x3C)[0]
        plus = struct.unpack_from("<H", head, pe + 24)[0] == 0x20B
        self.bits = 64 if plus else 32
        return struct.unpack_from("<II", head, pe + 24 + (112 if plus else 96) + index * 8)

    def functions(self) -> list[tuple[int, int, int]]:
        """(start, end, unwind info), sorted."""
        if self._funcs is None:
            try:
                rva, size = self._dir(3)
                raw = self.read(self.base + rva, size) if rva and self.bits == 64 else b""
                self._funcs = sorted(f for f in struct.iter_unpack("<III", raw[:len(raw) // 12 * 12]) if f[0])
            except (OSError, struct.error):
                self._funcs = []
        return self._funcs

    def exports(self) -> list[tuple[int, str]]:
        if self._exports is None:
            self._exports = []
            try:
                rva, size = self._dir(0)
                if rva:
                    d = self.read(self.base + rva, size)
                    n, funcs, names, ords = struct.unpack_from("<IIII", d, 24)
                    for i in range(n):
                        at = struct.unpack_from("<I", d, names - rva + i * 4)[0] - rva
                        o = struct.unpack_from("<H", d, ords - rva + i * 2)[0]
                        addr = struct.unpack_from("<I", d, funcs - rva + o * 4)[0]
                        self._exports.append((addr, d[at:d.index(b"\0", at)].decode("ascii", "replace")))
                    self._exports.sort()
            except (OSError, struct.error, ValueError):
                pass
        return self._exports

    def entry(self, rva: int) -> tuple[int, int, int] | None:
        f = self.functions()
        i = bisect.bisect_right(f, (rva, 1 << 40, 0)) - 1
        return f[i] if i >= 0 and f[i][0] <= rva < f[i][1] else None

    def unwind(self, info: int) -> tuple:
        """(prolog size, frame register, frame offset, codes, chained entry)"""
        if info not in self._unwind:
            h = self.read(self.base + info, 4)
            flags, prolog, count, frame = h[0] >> 3, h[1], h[2], h[3]
            raw = self.read(self.base + info + 4, (count + 1 & ~1) * 2 + 12)
            codes = [(raw[i * 2], raw[i * 2 + 1] & 15, raw[i * 2 + 1] >> 4) for i in range(count)]
            slots = struct.unpack_from(f"<{count}H", raw) if count else ()
            chain = struct.unpack_from("<III", raw, (count + 1 & ~1) * 2) if flags & 4 else None
            self._unwind[info] = prolog, frame & 15, (frame >> 4) * 16, codes, slots, chain
        return self._unwind[info]

    def start(self, rva: int) -> int:
        """The first byte of the function this address belongs to; optimizers split functions into chained pieces."""
        e = self.entry(rva)
        if self.bits != 64 and self.symbols and (near := self.symbols.near(self, rva))[0]:
            return rva - near[1]
        for _ in range(8):
            if not e:
                return self._leaf(rva)[0] if self.bits == 64 else self._near(rva)[0]
            chain = self.unwind(e[2])[5]
            if not chain:
                return e[0]
            e = chain
        return e[0]

    def whole(self, rva: int) -> tuple[int, int] | None:
        """(start, end) of the function whose first piece begins here, with the chained pieces that follow it."""
        f, first = self.functions(), self.entry(rva)
        if not first:
            return None
        i, end = bisect.bisect_left(f, first) + 1, first[1]
        while i < len(f) and f[i][0] == end and self.start(end) == first[0]:
            i, end = i + 1, f[i][1]
        return first[0], end

    def _leaf(self, rva: int) -> tuple[int, int]:
        """Small functions that call nothing have no table entry. They sit between two that do, split by INT3 padding."""
        f = self.functions()
        i = bisect.bisect_right(f, (rva, 1 << 40, 0))
        low, high = max(f[i - 1][1] if i else 0, rva - 8192), min(f[i][0] if i < len(f) else rva + 4096, rva + 4096)
        try:
            code = self.read(self.base + low, high - low)
        except OSError:
            return rva, rva + 1
        at = rva - low
        starts = [m.end() for m in re.finditer(rb"\xcc+", code[:at + 1]) if (low + m.end()) % 16 == 0]
        end = code.find(b"\xcc", at)
        return low + (starts[-1] if starts else 0), low + (end if end >= 0 else len(code))

    def guess(self, rva: int) -> tuple[int, int]:
        """32-bit code has no table of its functions. This one goes on to its first return with padding behind it."""
        for size in (6000, 1024, 128):
            try:
                code = self.read(self.base + rva, size)
            except OSError:
                continue
            end = re.search(rb"(?:\xc3|\xc2..)(?=\xcc)", code, re.S)
            return rva, rva + (end.end() if end else size)
        return rva, rva

    def _near(self, rva: int) -> tuple[int, str]:
        x = self.exports()
        i = bisect.bisect_right(x, (rva, "\xff")) - 1
        return x[i] if i >= 0 else (rva & ~0xFFF, "")

    def label(self, rva: int) -> str:
        s = self.start(rva)
        at, name = self._near(s)
        if self.symbols and (real := self.symbols.name(self, s)):
            text = f"{self.name}!{real}"
            if self.named.setdefault(text, s) != s:  # overloads and templates can share a name
                text += f" @{s:#x}"
                self.named[text] = s
            return text
        if name and at == s:
            return f"{self.name}!{name}"
        if name and self.system:
            return f"{self.name}!{name}+{s - at:#x}"
        return f"{self.name}+{s:#x}"

    system = False


def frames(regs: dict, stack: bytes, module_at, limit: int = 64) -> list[int]:
    """Walk one stopped thread's stack with the x64 unwind tables. Returns addresses, innermost first."""
    regs, base, out = dict(regs), regs["rsp"], []

    def word(addr):
        o = addr - base
        return struct.unpack_from("<Q", stack, o)[0] if 0 <= o <= len(stack) - 8 else None
    while len(out) < limit:
        rip = regs["rip"]
        m = module_at(rip)
        if not m:
            break
        out.append(rip)
        rva = rip - m.base - (1 if len(out) > 1 else 0)  # a return address can already belong to the next function
        e, first = m.entry(rva), True
        while e:
            _, frame, off, codes, slots, chain = m.unwind(e[2])
            into = rva - e[0] if first else 1 << 30
            if frame and any(op == 3 and at <= into for at, op, _ in codes) and regs[NONVOL[frame]] is not None:
                regs["rsp"] = regs[NONVOL[frame]] - off  # alloca moved the stack pointer; the frame register did not
            i = 0
            while i < len(codes):
                at, op, info = codes[i]
                used = {1: 3 if info else 2, 4: 2, 5: 3, 8: 2, 9: 3}.get(op, 1)
                if at <= into:
                    if op == 0:
                        regs[NONVOL[info]] = word(regs["rsp"])
                        regs["rsp"] += 8
                    elif op == 1:
                        regs["rsp"] += slots[i + 1] * 8 if not info else slots[i + 1] | slots[i + 2] << 16
                    elif op == 2:
                        regs["rsp"] += info * 8 + 8
                    elif op == 3:
                        if regs[NONVOL[frame]] is None:
                            return out
                        regs["rsp"] = regs[NONVOL[frame]] - off
                    elif op in (4, 5):
                        where = slots[i + 1] * 8 if op == 4 else slots[i + 1] | slots[i + 2] << 16
                        regs[NONVOL[info]] = word(regs["rsp"] + where)
                    elif op == 10:
                        return out  # an interrupt frame: never in normal game code
                i += used
            e, first = chain, False
        ret = word(regs["rsp"])
        if not ret:
            break
        regs["rip"], regs["rsp"] = ret, regs["rsp"] + 8
    return out


def frames32(regs: dict, stack: bytes, module_at, limit: int = 48) -> list[int]:
    """32-bit code has no tables; follow the frame pointers as far as the compiler kept them."""
    out, base, bp = [regs["rip"]], regs["rsp"], regs["rbp"]
    while len(out) < limit and 0 <= bp - base <= len(stack) - 8:
        nxt, ret = struct.unpack_from("<II", stack, bp - base)
        if not module_at(ret) or nxt <= bp:
            break
        out.append(ret)
        bp = nxt
    return out


# --- talking to Windows ----------------------------------------------------------------------------------------------

class Process:
    def __init__(self, exe: str):
        if sys.platform != "win32":
            raise Fail("Profiling is Windows-only here. On Linux use `perf record -g -p <pid>`.")
        self.k = k = C.WinDLL("kernel32", use_last_error=True)
        for f in ("OpenProcess", "OpenThread", "CreateToolhelp32Snapshot"):
            getattr(k, f).restype = C.c_void_p
        for f, a in (("ReadProcessMemory", (C.c_void_p, C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p)),
                     ("SuspendThread", (C.c_void_p,)), ("ResumeThread", (C.c_void_p,)), ("CloseHandle", (C.c_void_p,)),
                     ("GetThreadContext", (C.c_void_p, C.c_void_p)), ("Wow64GetThreadContext", (C.c_void_p, C.c_void_p)),
                     ("Wow64SuspendThread", (C.c_void_p,)), ("Module32FirstW", (C.c_void_p, C.c_void_p)),
                     ("Module32NextW", (C.c_void_p, C.c_void_p)), ("Thread32First", (C.c_void_p, C.c_void_p)),
                     ("Thread32Next", (C.c_void_p, C.c_void_p)), ("Process32FirstW", (C.c_void_p, C.c_void_p)),
                     ("Process32NextW", (C.c_void_p, C.c_void_p)), ("IsWow64Process", (C.c_void_p, C.c_void_p)),
                     ("GetThreadTimes", (C.c_void_p,) + (C.c_void_p,) * 4), ("GetThreadDescription", (C.c_void_p, C.c_void_p)),
                     ("LocalFree", (C.c_void_p,))):
            getattr(k, f).argtypes = a
        self.pid = self._find(exe)
        self.h = k.OpenProcess(0x0410, False, self.pid)  # query and read: no right to write
        if not self.h:
            raise Fail(f"Windows does not allow reading {exe}. Is it running as administrator, or protected?")
        wow = C.c_int()
        k.IsWow64Process(self.h, C.byref(wow))
        self.wow = bool(wow.value)
        self.symbols = Symbols()
        self.modules = self._modules()
        self._bases = [m.base for m in self.modules]

    def _walk(self, flags: int, pid: int, entry, first: str, nxt: str):
        for _ in range(20):
            snap = self.k.CreateToolhelp32Snapshot(flags, pid)
            if snap and snap != C.c_void_p(-1).value:
                break
            time.sleep(0.05)
        else:
            return
        try:
            e = entry()
            C.memset(C.byref(e), 0, C.sizeof(e))
            C.cast(C.byref(e), C.POINTER(C.c_uint32))[0] = C.sizeof(e)
            ok = getattr(self.k, first)(snap, C.byref(e))
            while ok:
                yield e
                ok = getattr(self.k, nxt)(snap, C.byref(e))
        finally:
            self.k.CloseHandle(snap)

    def close(self) -> None:
        self.k.CloseHandle(self.h)
        self.symbols.close()

    def _find(self, exe: str) -> int:
        class E(C.Structure):
            _fields_ = [("size", C.c_uint32), ("usage", C.c_uint32), ("pid", C.c_uint32), ("heap", C.c_size_t), ("module", C.c_uint32),
                        ("threads", C.c_uint32), ("parent", C.c_uint32), ("prio", C.c_int32), ("flags", C.c_uint32), ("name", C.c_wchar * 260)]
        hits = [(e.threads, e.pid) for e in self._walk(2, 0, E, "Process32FirstW", "Process32NextW") if e.name.lower() == exe.lower()]
        if not hits:
            raise Fail(f"{exe} is not running. Start the game, get to the bad spot, then run this.")
        return max(hits)[1]

    def _modules(self) -> list[Module]:
        class E(C.Structure):
            _fields_ = [("size", C.c_uint32), ("id", C.c_uint32), ("pid", C.c_uint32), ("g", C.c_uint32), ("p", C.c_uint32),
                        ("base", C.c_void_p), ("bytes", C.c_uint32), ("h", C.c_void_p), ("name", C.c_wchar * 256), ("path", C.c_wchar * 260)]
        out = []
        for e in self._walk(0x18, self.pid, E, "Module32FirstW", "Module32NextW"):
            m = Module(e.name, e.base, e.bytes, self.read)
            m.system, m.path = "\\windows\\" in e.path.lower(), e.path
            m.symbols = None if m.system else self.symbols
            out.append(m)
        return sorted(out, key=lambda m: m.base)

    def read(self, addr: int, n: int) -> bytes:
        buf, got = C.create_string_buffer(n), C.c_size_t()
        if not self.k.ReadProcessMemory(self.h, addr, buf, n, C.byref(got)) or got.value != n:
            raise OSError(f"cannot read {addr:#x}")
        return buf.raw

    def module_at(self, addr: int) -> Module | None:
        i = bisect.bisect_right(self._bases, addr) - 1
        return self.modules[i] if i >= 0 and addr < self.modules[i].base + self.modules[i].size else None

    def threads(self) -> dict[int, int]:
        class E(C.Structure):
            _fields_ = [("size", C.c_uint32), ("usage", C.c_uint32), ("tid", C.c_uint32), ("pid", C.c_uint32), ("p", C.c_int32),
                        ("d", C.c_int32), ("flags", C.c_uint32)]
        out = {}
        for e in self._walk(4, 0, E, "Thread32First", "Thread32Next"):
            if e.pid == self.pid:
                h = self.k.OpenThread(0x004A, False, e.tid)  # suspend, get context, query
                if h:
                    out[e.tid] = h
        return out

    def gone(self) -> bool:
        code = C.c_uint32()
        return not self.k.GetExitCodeProcess(C.c_void_p(self.h), C.byref(code)) or code.value != 259

    def cpu(self, h: int) -> float:
        t = [C.c_uint64() for _ in range(4)]
        self.k.GetThreadTimes(h, *(C.byref(x) for x in t))
        return (t[2].value + t[3].value) / 1e7

    def name(self, h: int) -> str:
        p = C.c_wchar_p()
        if self.k.GetThreadDescription(h, C.byref(p)) >= 0 and p.value:
            text = p.value
            self.k.LocalFree(p)
            return text
        return ""

    def top(self, h: int) -> int:
        """Where this thread's stack begins, so that only the used part is copied."""
        info = C.create_string_buffer(48)
        try:
            if self.wow or C.WinDLL("ntdll").NtQueryInformationThread(C.c_void_p(h), 0, info, 48, None):
                return 0
            return struct.unpack("<Q", self.read(struct.unpack_from("<Q", info, 8)[0] + 8, 8))[0]
        except OSError:
            return 0

    def stop(self, h: int, buf, top: int = 0) -> tuple[dict, bytes] | None:
        """Registers and stack of one thread. The thread is stopped only while they are copied."""
        k, ctx = self.k, C.addressof(buf)
        if self.wow:
            struct.pack_into("<I", buf, 0, 0x10003)
            if k.Wow64SuspendThread(h) == 0xFFFFFFFF:
                return None
        else:
            struct.pack_into("<I", buf, 0x30, 0x100003)
            if k.SuspendThread(h) == 0xFFFFFFFF:
                return None
        try:
            if not (k.Wow64GetThreadContext if self.wow else k.GetThreadContext)(h, ctx):
                return None
            sp = struct.unpack_from("<I", buf, 0xC4)[0] if self.wow else struct.unpack_from("<Q", buf, 0x98)[0]
            n = min(STACK, top - sp) if top > sp else STACK
            stack, got = C.create_string_buffer(n), C.c_size_t()
            while n >= 512 and not k.ReadProcessMemory(self.h, sp, stack, n, C.byref(got)):
                n //= 2  # past the end of a shallow stack
        finally:
            k.ResumeThread(h)
        if self.wow:
            bp, ip = struct.unpack_from("<II", buf, 0xB4)
            return {"rip": ip, "rsp": sp, "rbp": bp}, stack.raw[:got.value]
        regs = dict(zip(NONVOL, struct.unpack_from("<16Q", buf, 0x78)))
        regs["rip"] = struct.unpack_from("<Q", buf, 0xF8)[0]
        return regs, stack.raw[:got.value]


# --- recording and reading the result --------------------------------------------------------------------------------

def record(exe: str, seconds: float, hz: int = 250, count: int = 8) -> dict:
    p = Process(exe)
    handles = p.threads()
    first = {t: p.cpu(h) for t, h in handles.items()}
    time.sleep(1)
    load = {t: p.cpu(h) - first[t] for t, h in handles.items()}
    chosen = sorted(load, key=load.get, reverse=True)[:count]
    raw = C.create_string_buffer(1232 + 16)
    ctx = (C.c_char * 1232).from_buffer(raw, -C.addressof(raw) % 16)  # Windows wants it aligned to 16 bytes
    winmm = C.WinDLL("winmm")
    winmm.timeBeginPeriod(1)
    shots, begin, cost, last = [], time.perf_counter(), 0.0, {}
    tops = {t: p.top(handles[t]) for t in chosen}
    before = {t: p.cpu(handles[t]) for t in chosen}
    watch = sensors.Watch().__enter__()
    try:
        while (now := time.perf_counter() - begin) < seconds:
            if len(shots) % 500 < count and p.gone():
                break
            for t in chosen:
                s = p.stop(handles[t], ctx, tops[t])
                if s:
                    if s == last.get(t):
                        s = last[t]  # still at the same spot: keep one copy
                    last[t] = s
                    shots.append((now, t, *s))
            cost += time.perf_counter() - begin - now
            time.sleep(max(0.0, 1 / hz - (time.perf_counter() - begin - now)))
    finally:
        winmm.timeEndPeriod(1)
        watch.__exit__()
    took = time.perf_counter() - begin
    if not shots:
        raise Fail("The game stopped before anything was recorded.")
    walk = frames32 if p.wow else frames
    samples, done = defaultdict(list), {}
    for now, t, regs, stack in shots:
        try:
            if done.get(t, (None,))[0] is not stack:
                done[t] = stack, walk(regs, stack, p.module_at)
            samples[t].append((now, done[t][1]))
        except (OSError, struct.error, IndexError):
            continue
    threads = [{"id": t, "name": p.name(handles[t]), "cpu": min(1.0, (p.cpu(handles[t]) - before[t]) / took), "samples": samples[t]}
               for t in chosen if samples[t]]
    out = analyse(threads, p.module_at)
    out["costs"], out["tree"] = costs(threads, p.module_at)
    out["load"] = watch.summary()
    out.update(exe=exe, bits=32 if p.wow else 64, seconds=round(took, 1), overhead=round(cost / took, 2))
    _attach_code(out, p)
    for h in handles.values():
        p.k.CloseHandle(h)
    p.k.CloseHandle(p.h)
    out["symbols"] = [m.name for m in p.modules if p.symbols.loaded.get(m.base)]
    p.symbols.close()
    return out


WAIT = re.compile(r"^(nt|zw)(wait|remove|delay|yield|signaland|alpc)|^ntuser(getmessage|msgwait|peek|waitmessage)|^ntdxgkwait", re.I)


def analyse(threads: list[dict], module_at) -> dict:
    out = {"threads": [], "functions": {}}
    labels: dict[int, str] = {}

    def label(addr, inner):
        a = addr if inner else addr - 1
        if a not in labels:
            m = module_at(a)
            labels[a] = m.label(a - m.base) if m else f"unknown+{a & ~0xFFF:#x}"
        return labels[a]
    heat = out["functions"]
    for th in threads:
        self_, total, waits, runs, last, trail = Counter(), Counter(), Counter(), defaultdict(list), {}, []
        n, step = len(th["samples"]), 0.0
        for i, (now, stack) in enumerate(th["samples"]):
            names = [label(a, not j) for j, a in enumerate(stack)]
            if not names:
                continue
            step = now - th["samples"][i - 1][0] if i else 0
            waiting = WAIT.match(names[0].split("!")[-1])
            if waiting:  # who is it that waits: the first frame that is the game's own
                own = next((x for a, x in zip(stack, names) if (m := module_at(a)) and not m.system), names[-1])
                waits[f"{own} (in {names[0].split('!')[-1]})"] += 1
            else:
                self_[names[0]] += 1
                m = module_at(stack[0])
                f = heat.setdefault(names[0], {"hits": {}})
                key = f"{stack[0] - m.base:#x}" if m else "?"
                f["hits"][key] = f["hits"].get(key, 0) + 1
            trail.append((now, names, bool(waiting)))
            for x in set(names):
                total[x] += 1
                if x in last and last[x][3] == i - 1:
                    last[x] = (last[x][0], last[x][1], last[x][2] + step, i)
                else:
                    if x in last:
                        runs[x].append(last[x][:3])
                    last[x] = (now, len(trail) - 1, 0.0, i)
        for x, r in last.items():
            runs[x].append(r[:3])
        if not trail:
            continue
        out["threads"].append({
            "id": th["id"], "name": th["name"], "cpu": round(th["cpu"], 2), "waiting": round(sum(waits.values()) / n, 2),
            "self": [[x, round(c / n, 3)] for x, c in self_.most_common(12)],
            "total": [[x, round(c / n, 3)] for x, c in total.most_common(60) if 0.005 < c / n < 0.98][:15],
            "waits": [[x, round(c / n, 3)] for x, c in waits.most_common(5)],
            "stuck": _stuck(runs, trail)})
    return out


def costs(threads: list[dict], module_at) -> tuple[list, list]:
    """Everything the game does, by price. The list: each function's own time, all recorded threads together, as a share of the
    recorded time (1.0 = one CPU core all the time). The tree: who calls whom on the busiest thread, with what it all costs."""
    own: Counter = Counter()
    names: dict = {}

    def label(a, inner):
        a -= 0 if inner else 1
        if a not in names:
            m = module_at(a)
            names[a] = (m.label(a - m.base) if m and not m.system else m.name if m else "?")
        return names[a]
    asleep: dict = {}

    def waits(a):
        if a not in asleep:
            m = module_at(a)
            asleep[a] = bool(m and WAIT.match(m.label(a - m.base).split("!")[-1]))
        return asleep[a]
    for t in threads:
        n = len(t["samples"])
        for _, stack in t["samples"]:
            if stack and not waits(stack[0]):
                own[label(stack[0], True)] += 1 / n
    root: dict = {}
    main = max(threads, key=lambda t: t["cpu"], default={"samples": []})
    n = len(main["samples"]) or 1
    for _, stack in main["samples"]:
        x, last = root, None
        for j, a in reversed(list(enumerate(stack))):
            name = label(a, not j)
            if name == last:  # recursion and chains inside one system DLL
                continue
            node = x.setdefault(name, [0, {}])
            node[0] += 1
            x, last = node[1], name
    out: list = []

    def walk(x, depth):
        for name, (c, below) in sorted(x.items(), key=lambda kv: -kv[1][0]):
            if c / n >= 0.01 and depth < 40:
                out.append([depth, round(c / n, 4), name])
                walk(below, depth + 1)
    walk(root, 0)
    return [[k, round(v, 4)] for k, v in own.most_common(60)], out


def cost_text(r: dict, fps: float | None, lines: int = 70) -> str:
    """`fps` turns shares into milliseconds per frame, the unit that matters."""
    ms = 1000 / fps if fps else None

    def price(share):
        return f"{share * ms:6.2f} ms" if ms else f"{share:6.1%}"
    L = [f"Most expensive functions, their own time, all recorded threads together{f' (a frame takes {ms:.1f} ms)' if ms else ', as a share of one core'}:"]
    L += [f"  {price(v)}  {k}" for k, v in r["costs"][:25]]
    L += ["", "What the main thread spends its time on, and who asked for it:"]
    skip = min((d for d, s, _ in r["tree"] if s < 0.9), default=0)  # the start-up frames everything runs under
    L += [f"  {price(s)}  {'  ' * max(0, d - skip)}{n.split('!')[-1][:100]}" for d, s, n in r["tree"] if d >= skip][:lines]
    return "\n".join(L)


def _stuck(runs: dict, trail: list[tuple[float, list[str], bool]]) -> list[dict]:
    """What was on the stack during a hitch.

    First the moments: a function that normally returns within a frame did not, for 40 ms or more. Then the culprit: the
    innermost function that was there for most of that moment. It may be slow every time and simply be called rarely."""
    seconds = trail[-1][0] - trail[0][0]
    moments = []
    present = Counter(x for _, names, _ in trail for x in set(names))
    for x, r in runs.items():
        if present[x] > 0.5 * len(trail):  # there most of the time: short gaps between calls get missed, and it looks like one long call
            continue
        usual = sorted(q[2] for q in r)[len(r) // 2]
        rare = len(r) <= 3 * seconds and not WAIT.match(x.split("!")[-1])  # slow every time, but seldom called
        moments += [(long, start, i0) for start, i0, long in r if 0.04 <= long < seconds * 0.5 and (rare or long > 4 * usual)]
    out: list[dict] = []
    for long, start, i0 in sorted(moments, key=lambda m: m[0]):  # shortest first: the tightest frame around the hitch
        if any(o["at"] - 0.03 <= start + long and start <= o["at"] + o["ms"] / 1000 + 0.03 for o in out):
            continue
        inside = []
        for t, names, waiting in trail[i0:]:
            if t > start + long:
                break
            inside.append((names, waiting))
        share, depth = Counter(x for names, _ in inside for x in set(names)), {}
        for names, _ in inside:
            for d, x in enumerate(reversed(names)):
                depth[x] = max(depth.get(x, 0), d)
        there = [x for x, c in share.items() if c >= 0.7 * len(inside)]
        if there:
            top = max(there, key=depth.get)
            own = [x for x in sorted(there, key=depth.get, reverse=True) if x != top][:3]
            out.append({"at": round(start, 2), "ms": round(long * 1000), "function": top, "called_by": own,
                        "waiting": sum(w for _, w in inside) > len(inside) / 2})
    return sorted(out, key=lambda o: -o["ms"])[:12]


def _attach_code(out: dict, p: Process) -> None:
    """Keep the machine code of what matters, read from memory: an exe can be packed on disk."""
    want = [x for th in out["threads"] for x, _ in th["self"][:8] + th["total"][:8]] + [s["function"] for t in out["threads"] for s in t["stuck"]]
    by_name = {m.name: m for m in p.modules}
    for x in dict.fromkeys(want):
        m = by_name.get(re.split(r"[!+]", x)[0])
        if not m or m.system:
            continue
        rva = m.named[x] if x in m.named else int(x.rsplit("+", 1)[1], 16) if "!" not in x and "+" in x else next((a for a, n in m.exports() if x.endswith("!" + n)), None)
        e = (m.whole(rva) or m._leaf(rva)) if rva is not None and m.bits == 64 else m.guess(rva) if rva is not None else None
        if e and e[1] > e[0]:
            f = out["functions"].setdefault(x, {"hits": {}})
            try:
                f.update(rva=e[0], size=e[1] - e[0], code=m.read(m.base + e[0], min(e[1] - e[0], 6000)).hex(), bits=m.bits)
            except OSError:
                continue


def describe(r: dict) -> str:
    L = [f"{r['exe']}, {r['seconds']} s, {r['bits']}-bit. Recording used {r['overhead']:.0%} of one CPU core."]
    if r.get("symbols"):
        L.append(f"Real function names, from the .pdb shipped with {', '.join(r['symbols'])}.")
    if r["threads"] and max(t["cpu"] for t in r["threads"]) < 0.02:
        L += ["", "The game is doing nothing. A dialog box, a login or a pause menu? Look at the screen. Its threads wait here:"]
        L += [f"  {t['id']} {t['name']}: {t['waits'][0][0]}" for t in r["threads"] if t["waits"]]
    if r.get("load"):
        L += ["", sensors.describe(r["load"])]
    for t in r["threads"]:
        if t["cpu"] < 0.02 and not t["stuck"]:
            continue
        L += ["", f"Thread {t['id']} {t['name']}: busy {t['cpu']:.0%}, waiting {t['waiting']:.0%} of samples"]
        L += ["  runs itself:"] + [f"  {s:6.1%}  {x}" for x, s in t["self"][:8]]
        L += ["  including what it calls:"] + [f"  {s:6.1%}  {x}" for x, s in t["total"][:8]]
        L += (["  waits:"] + [f"  {s:6.1%}  {x}" for x, s in t["waits"][:3]]) if t["waits"] else []
        L += (["  STUCK far longer than usual (hitch suspects):"]
              + [f"  {s['ms']:5} ms at {s['at']} s  {s['function']}{'  (waiting)' if s['waiting'] else ''}  < {' < '.join(s['called_by'])}" for s in t["stuck"][:6]]) if t["stuck"] else []
    return "\n".join(L)


def disassemble(r: dict, function: str) -> str:
    hits = [x for x in r["functions"] if function.lower() in x.lower() and r["functions"][x].get("code")]
    if len(hits) != 1:
        raise Fail(f"{len(hits)} recorded functions match {function!r}. Choose one: " + ", ".join(x for x, f in r["functions"].items() if f.get("code")))
    try:
        import capstone
    except ImportError as e:
        raise Fail("This needs capstone: `python -m pip install capstone` (ask the user first).") from e
    f = r["functions"][hits[0]]
    n = sum(f["hits"].values()) or 1
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32 if f.get("bits") == 32 else capstone.CS_MODE_64)
    L = [f"{hits[0]}: {f['size']} bytes, {sum(f['hits'].values())} samples in it. The time stands left of the instruction after the slow one."]
    for i in md.disasm(bytes.fromhex(f["code"]), f["rva"]):
        c = f["hits"].get(f"{i.address:#x}", 0)
        L.append(f"{f'{c / n:5.0%}' if c else '     '}  {i.address:#x}  {i.bytes.hex():<20}  {i.mnemonic} {i.op_str}")
    return "\n".join(L)


def load(folder: Path, label: str) -> dict:
    path = folder / f"profile-{label}.json"
    if not path.is_file():
        raise Fail(f"No profile called {label!r}. Record one with `fps profile`.")
    return json.loads(path.read_text("utf-8"))
