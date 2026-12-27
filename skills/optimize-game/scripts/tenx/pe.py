"""Just enough PE parsing to learn how a game talks to the GPU, without running it."""
from __future__ import annotations

import mmap
import struct
from pathlib import Path

LARGE_ADDRESS_AWARE = 0x20


def _cstr(b, off: int, limit: int = 256) -> str:
    if off < 0 or off >= len(b):
        return ""
    end = b.find(b"\0", off, off + limit)
    return bytes(b[off:end if end != -1 else off + limit]).decode("ascii", "replace")


def parse(path: Path) -> dict | None:
    """bits, large_address_aware, imports (including delay-loaded) and file version; None if not a PE file."""
    try:
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as b:
            return _parse(b)
    except (OSError, ValueError, struct.error):
        return None


def _parse(b) -> dict | None:
    if b[:2] != b"MZ":
        return None
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    if b[pe:pe + 4] != b"PE\0\0":
        return None
    machine, nsec = struct.unpack_from("<HH", b, pe + 4)
    optsize, chars = struct.unpack_from("<HH", b, pe + 20)
    opt = pe + 24
    plus = struct.unpack_from("<H", b, opt)[0] == 0x20B
    image_base = struct.unpack_from("<Q" if plus else "<I", b, opt + (24 if plus else 28))[0]
    dirs = opt + (112 if plus else 96)
    ndirs = struct.unpack_from("<I", b, dirs - 4)[0]
    sections = []
    for i in range(nsec):
        s = opt + optsize + i * 40
        vsize, va, rawsize, raw = struct.unpack_from("<IIII", b, s + 8)
        sections.append((va, max(vsize, rawsize), raw))

    def off(rva: int) -> int:
        for va, size, raw in sections:
            if va <= rva < va + size:
                return rva - va + raw
        return -1

    imports: set[str] = set()
    for index, stride, name_at in ((1, 20, 12), (13, 32, 4)):
        if index >= ndirs:
            continue
        rva, size = struct.unpack_from("<II", b, dirs + index * 8)
        o = off(rva) if rva else -1
        for _ in range(1024):
            if o < 0 or o + stride > len(b) or not any(b[o:o + stride]):
                break
            name_rva = struct.unpack_from("<I", b, o + name_at)[0]
            if index == 13 and not struct.unpack_from("<I", b, o)[0] & 1:
                name_rva -= image_base  # old-style delay imports hold addresses, not RVAs
            name = _cstr(b, off(name_rva)) if name_rva > 0 else ""
            if name:
                imports.add(name.lower())
            o += stride
    return {
        "bits": 64 if machine in (0x8664, 0xAA64) else 32,
        "large_address_aware": bool(chars & LARGE_ADDRESS_AWARE),
        "imports": sorted(imports),
        "version": _version(b),
    }


def _version(b) -> str | None:
    i = b.find(b"\xbd\x04\xef\xfe\x00\x00\x01\x00")  # VS_FIXEDFILEINFO signature + structure version 1.0
    if i < 0 or i + 16 > len(b):
        return None
    ms, ls = struct.unpack_from("<II", b, i + 8)
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


def mentions(path: Path, needles: dict[str, bytes]) -> set[str]:
    """Which needles appear in the file (ASCII or UTF-16). Finds graphics DLLs that are loaded at run time."""
    found = set()
    try:
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as b:
            for key, n in needles.items():
                wide = n.decode("ascii").encode("utf-16-le")
                if any(b.find(v) >= 0 for v in (n, n.upper(), wide)):
                    found.add(key)
    except (OSError, ValueError):
        pass
    return found


def find_text(path: Path, prefix: bytes, length: int = 40) -> str | None:
    try:
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as b:
            for p, step in ((prefix, 1), (prefix.decode().encode("utf-16-le"), 2)):
                i = b.find(p)
                if i >= 0:
                    raw = bytes(b[i:i + length * step])
                    text = raw.decode("ascii" if step == 1 else "utf-16-le", "ignore")
                    return text.split("\0")[0].strip()
    except (OSError, ValueError):
        pass
    return None
