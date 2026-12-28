"""Look into the running game: values in memory, where a setting lives, a function's code and who calls it. Read-only.

Changing a value is the lab's job (`fps lab try --mem`), so that it is measured and put back."""
from __future__ import annotations

import json
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from . import Fail, home, pe
from .profile import Module, Process, Symbols

TYPES = {"f": ("<f", 4), "i": ("<i", 4), "d": ("<d", 8), "b": ("<B", 1)}
RELATIVE = re.compile(rb"(?=((?:[\x8b\x89\x8d\x3b\x39\x83\x81\xc7\xff]|\x0f[\x10\x11\x28\x29\x2e\x2f\x51\x54\x57-\x5f\xb6\xb7])[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]))", re.S)


def from_file(exe: Path) -> Module:
    """The exe as it lies on disk. Packed games (Denuvo, some Steam ones) hold scrambled code there: read those while they run."""
    def nothing(*_):
        raise OSError
    m = Module(exe.name, 0, 1 << 30, nothing)
    m.path = str(exe)
    p = pe.parse(exe) or {}
    m.bits = p.get("bits", 64)
    m.size = max((a + n for _, a, n, _ in sections(m)), default=0)
    return m


def sections(m: Module) -> list[tuple[str, int, int, int]]:
    """(name, address, size, flags)"""
    head = m.read(m.base, 0x1000)
    e = struct.unpack_from("<I", head, 0x3C)[0]
    n, opt = struct.unpack_from("<H", head, e + 6)[0], struct.unpack_from("<H", head, e + 20)[0]
    out = []
    for i in range(n):
        name, size, at, raw, _, _, _, _, _, flags = struct.unpack_from("<8sIIIIIIHHI", head, e + 24 + opt + i * 40)
        out.append((name.rstrip(b"\0").decode("ascii", "replace"), at, size or raw, flags))
    return out


def _bytes(m: Module, at: int, n: int) -> bytes:
    """A whole section, holes filled with zeros."""
    out = bytearray(n)
    for o in range(0, n, 1 << 20):
        k = min(1 << 20, n - o)
        try:
            out[o:o + k] = m.read(m.base + at + o, k)
        except OSError:
            for q in range(o, o + k, 4096):
                try:
                    out[q:q + min(4096, o + k - q)] = m.read(m.base + q + at, min(4096, o + k - q))
                except OSError:
                    continue
    return bytes(out)


def main_module(p: Process, exe: str) -> Module:
    return next(m for m in p.modules if m.name.lower() == exe.lower())


def address(text: str, modules: list[Module], main: Module) -> tuple[Module, int]:
    """0x1234 in the exe, or engine.dll+0x1234"""
    name, plus, at = text.rpartition("+")
    m = next((m for m in modules if m.name.lower() == name.lower()), None) if plus else main
    try:
        return m or _none(name), int(at, 16)
    except ValueError as e:
        raise Fail(f"{text!r} is not an address. Write 0x1234 or engine.dll+0x1234.") from e


def _none(name):
    raise Fail(f"The game has no module {name!r}.")


def peek(p: Process, main: Module, wanted: list[str]) -> list[dict]:
    """["0x164f280:f", ...]"""
    out = []
    for x in wanted:
        a, _, t = x.partition(":")
        if (t or "i") not in TYPES:
            raise Fail(f"{x!r}: the type is f, i, d or b.")
        m, rva = address(a, p.modules, main)
        fmt, n = TYPES[t or "i"]
        try:
            v = struct.unpack(fmt, m.read(m.base + rva, n))[0]
        except OSError as e:
            raise Fail(f"{a} cannot be read.") from e
        out.append({"at": a, "type": t or "i", "value": round(v, 6) if t in ("f", "d") else v})
    return out


def search(p: Process, main: Module, value: float, kind: str, slug: str, again: bool) -> list[int]:
    """Find a setting by its value: read, change it in the game's menu, search `--again` with the new value, until a few places are left."""
    fmt, n = TYPES[kind]
    kept = home() / "cache" / f"live-{slug}.json"
    want = struct.pack(fmt, int(value) if kind in "ib" else value)
    if again:
        if not kept.is_file():
            raise Fail("There is no earlier search.")
        old = json.loads(kept.read_text("utf-8"))
        if old["kind"] != kind:
            raise Fail(f"The earlier search was for type {old['kind']}.")
        hits = []
        for a in old["at"]:
            try:
                if main.read(main.base + a, n) == want:
                    hits.append(a)
            except OSError:
                continue
    else:
        hits = []
        for _, at, size, flags in sections(main):
            if not flags & 0x80000000:  # not writable: no live value in there
                continue
            raw, i = _bytes(main, at, size), -1
            while (i := raw.find(want, i + 1)) >= 0 and len(hits) < 2_000_000:
                if i % n == 0:
                    hits.append(at + i)
    kept.parent.mkdir(exist_ok=True)
    kept.write_text(json.dumps({"kind": kind, "at": hits}), "utf-8")
    return hits


def names(m: Module, pattern: str, running: bool) -> list[dict]:
    """The developers' own names for functions and variables, from the .pdb they left in the folder. For a variable, its value now."""
    if not m.symbols:
        raise Fail("There is no .pdb next to the exe, so nobody knows the names. `--settings` lists the names of settings that are written in the exe itself.")
    parts, out = sections(m), []
    for at, size, name in m.symbols.find(m, pattern):
        flags = next((f for _, a, n, f in parts if a <= at < a + n), 0)
        if name.endswith("$initializer$"):
            continue  # not the value, only the note to make it at the start
        x = {"at": at, "size": size, "name": name, "kind": "function" if flags & 0x20000000 else "value" if flags & 0x80000000 else "constant"}
        if running and x["kind"] == "value":
            try:
                raw = m.read(m.base + at, 4)
                f = struct.unpack("<f", raw)[0]
                x["i"], x["f"] = struct.unpack("<i", raw)[0], round(f, 5) if 1e-6 < abs(f) < 1e7 else None
            except OSError:
                pass
        out.append(x)
    return out


SETTING = rb"[A-Za-z][A-Za-z0-9]{0,15}[_.][A-Za-z0-9_.]{2,50}"


def settings(m: Module, start: str = "") -> list[dict]:
    """Names that look like an engine's settings (r_shadow_dist, r.ShadowQuality) and stand in a table with their values. No menu shows most of them."""
    word, base, parts, found = 8 if m.bits == 64 else 4, linked(m), [], {}
    for _, a, size, flags in sections(m):
        if not flags & 0x20000000:
            parts.append((a, _bytes(m, a, size)))
    for a, raw in parts:
        for x in re.finditer(rb"(?<=\0)" + SETTING + rb"(?=\0)", raw):
            found[base + a + x.start()] = x[0].decode()
        for x in re.finditer(rb"(?<=\0)(?:[A-Za-z0-9_.]\0){4,60}(?=\0\0)", raw):
            if x.start() % 2 == 0 and re.fullmatch(SETTING, t := x[0][::2]):
                found[base + a + x.start()] = t.decode()
    found = {k: v for k, v in found.items() if v.lower().startswith(start.lower())}
    used: dict = {}
    for a, raw in parts:
        for i, ptr in enumerate(memoryview(raw[:len(raw) // word * word]).cast("Q" if word == 8 else "I")):
            if ptr in found:
                used.setdefault(found[ptr], a + i * word)
    return [{"name": n, "table": used.get(n)} for n in sorted(set(found.values()), key=lambda n: (n not in used, n.lower()))]


def linked(m: Module) -> int:
    """The base that pointers inside this module count from: where it is loaded, or, in the file, what it was linked for."""
    if m.base:
        return m.base
    head = m.read(0, 0x1000)
    e = struct.unpack_from("<I", head, 0x3C)[0]
    return struct.unpack_from("<Q" if m.bits == 64 else "<I", head, e + 24 + (24 if m.bits == 64 else 28))[0]


def text(m: Module, name: str) -> list[dict]:
    """Where a setting's name stands, who points at it, and the values next to that pointer. Engines keep name, value and limits together."""
    out, word = [], 8 if m.bits == 64 else 4
    parts = [(n, a, f, _bytes(m, a, s)) for n, a, s, f in sections(m)]
    base = linked(m)
    for _, a, _, raw in parts:
        i = -1
        while (i := raw.find(name.encode() + b"\0", i + 1)) >= 0 and len(out) < 20:
            if i and raw[i - 1]:
                continue  # the end of a longer name
            at, near = a + i, []
            ptr = (base + at).to_bytes(word, "little")
            for _, b, flags, data in parts:
                k = -1
                while not flags & 0x20000000 and (k := data.find(ptr, k + 1)) >= 0 and len(near) < 8:
                    if k % word == 0:
                        row = data[max(0, k - 16):k + 64]
                        near.append({"at": b + k, "values": [{"at": b + max(0, k - 16) + j, "i": v, "f": round(f, 5) if 1e-6 < abs(f) < 1e7 else None}
                                                              for j in range(0, len(row) - 3, 4) for v, f in [struct.unpack_from("<i", row, j) + struct.unpack_from("<f", row, j)]]})
            out.append({"text": name, "at": at, "pointers": near, "code": users(m, at)[:12]})
    return out


def users(m: Module, target: int) -> list[dict]:
    """Every place in the code that calls, jumps to, reads or writes this address, with the function it is in."""
    out = []
    for _, a, size, flags in sections(m):
        if not flags & 0x20000000:
            continue
        raw = _bytes(m, a, size)
        for x in re.finditer(rb"[\xe8\xe9]", raw):
            i = x.start()
            if i + 5 <= len(raw) and a + i + 5 + struct.unpack_from("<i", raw, i + 1)[0] == target:
                out.append({"at": a + i, "in": m.start(a + i), "how": "calls" if raw[i] == 0xE8 else "jumps to"})
        if m.bits == 64:
            for x in RELATIVE.finditer(raw):
                e = x.end(1)
                if e + 4 <= len(raw) and a + e + 4 + struct.unpack_from("<i", raw, e)[0] in (target, target - 1, target - 4):
                    out.append({"at": a + x.start(), "in": m.start(a + x.start()), "how": "uses"})
        else:  # 32-bit code holds plain addresses
            ptr, i = ((linked(m) + target) & 0xFFFFFFFF).to_bytes(4, "little"), -1
            while (i := raw.find(ptr, i + 1)) >= 0:
                out.append({"at": a + i, "in": m.start(a + i), "how": "uses"})
    return out


# --- code ------------------------------------------------------------------------------------------------------------

def decode(raw: bytes, at: int, bits: int) -> list[tuple[int, bytes, str]]:
    """(address, bytes, text). capstone when it is there, else the disassembler that comes with Microsoft's compiler."""
    try:
        import capstone
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64 if bits == 64 else capstone.CS_MODE_32)
        return [(i.address, bytes(i.bytes), f"{i.mnemonic} {i.op_str}".strip()) for i in md.disasm(raw, at)]
    except ImportError:
        return _dumpbin(raw, at, bits)


def _dumpbin(raw: bytes, at: int, bits: int) -> list[tuple[int, bytes, str]]:
    import shutil

    from .patch import compiler
    env = compiler(bits)
    # an object file with nothing but these bytes in it
    coff = struct.pack("<HHIIIHH", 0x8664 if bits == 64 else 0x14C, 1, 0, 60 + len(raw), 0, 0, 0)
    sect = struct.pack("<8sIIIIIIHHI", b".text", 0, 0, len(raw), 60, 0, 0, 0, 0, 0x60000020)
    with tempfile.TemporaryDirectory() as d:
        o = Path(d) / "x.obj"
        o.write_bytes(coff + sect + raw + struct.pack("<I", 4))
        r = subprocess.run([shutil.which("dumpbin.exe", path=env["PATH"]) or "dumpbin", "/nologo", "/disasm:wide", str(o)], capture_output=True, text=True, errors="replace", env=env, stdin=subprocess.DEVNULL)
    out = []
    for line in r.stdout.splitlines():
        m = re.match(r"\s+([0-9A-F]{8,16}): ((?:[0-9A-F]{2} )+) *(\S.*)?$", line + " ")
        if m:
            words = re.sub(r"\s+", " ", m[3] or "").strip()
            here = int(m[1], 16)
            b = bytes.fromhex(m[2])
            jump = re.match(r"(j\w+|call|loop\w*) ([0-9A-F]{8,16})$", words)  # shown as if the code began at 0
            out.append((at + here, b, f"{jump[1]} {at + int(jump[2], 16) & 0xFFFFFFFF:#x}" if jump else words))
    if not out:
        raise Fail("The code could not be read. `python -m pip install capstone` gives a better disassembler (ask the user first).\n" + r.stdout[-300:])
    return out


def movable(code: list[tuple[int, bytes, str]]) -> int:
    """How many bytes at the start of a function a detour can move elsewhere; 0 when one of them only works where it is."""
    n = 0
    for _, b, words in code:
        if n >= 5:
            return n
        if re.match(r"(j|call|loop|ret|int3)", words) or "rip" in words or (len(b) >= 6 and re.search(r"\[[0-9A-Fa-f]{16}h?\]", words)):
            return 0
        n += len(b)
    return n if n >= 5 else 0


def code(m: Module, rva: int, most: int = 400) -> dict:
    alone = not m.entry(rva) and (rva % 16 == 0 or any(a == rva for a, _ in m.exports()))  # no table entry, and it looks like a start itself
    start = rva if alone else m.start(rva)
    e = m.entry(start)
    size = (e[1] - e[0]) if e else 0
    try:
        raw = m.read(m.base + start, min(size or 256, 6000))
    except OSError as x:
        raise Fail(f"{rva:#x} cannot be read.") from x
    rows = decode(raw, start, m.bits)
    if not size:  # no table entry: up to the first return followed by padding
        end = next((i for i, (_, b, t) in enumerate(rows[:-1]) if t.startswith("ret") and rows[i + 1][1][:1] in (b"\xcc", b"\x90", b"\0")), len(rows) - 1)
        rows = rows[:end + 1]
        size = sum(len(b) for _, b, _ in rows)
    n = movable(rows)
    first = "".join("\\x%02x" % x for x in b"".join(b for _, b, _ in rows)[:n])
    return {"start": start, "size": size, "name": next((f"{m.name}!{n}" for a, n in m.exports() if a == start), f"{m.name}+{start:#x}") if alone else m.label(start), "code": [{"at": a, "bytes": b.hex(), "text": t} for a, b, t in rows[:most]], "more": max(0, len(rows) - most),
            "detour": (f'detour("my_key", (BYTE *)game + {start:#x}, "{first}", {n}, my_function, &real_function);' if n else
                       "its first instructions cannot be moved: detour its caller instead, or hook an import")}


def open_game(exe: str, path: str) -> tuple[Module, list[Module], Process | None]:
    """The running game when it runs, else its file."""
    from . import win
    if win.is_running(exe):
        p = Process(exe)
        return main_module(p, exe), p.modules, p
    m = from_file(Path(path))
    m.symbols = Symbols() if Path(path).with_suffix(".pdb").is_file() else None
    return m, [m], None
