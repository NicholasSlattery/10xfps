"""Where a finished patch has to go in this very copy of the game.

A patch is written against one version, with fixed addresses. templates/ready/<name>.places.json says how to find each of them again in another
version: by the functions around it. Of a function it holds the length, the holes (four bytes that point somewhere else, so they differ in every
version) and a hash of the rest: none of the game's code. A function that was changed has another hash, is not found, and the patch is refused.
Made by tools/make_places.py, which needs the version the patch was written for."""
from __future__ import annotations

import hashlib
import json
import re
import struct
from pathlib import Path

ADDRESS = re.compile(r"\b0x[0-9a-f]{6,7}\b")


class Image:
    """An exe as it lies in memory, and where its functions begin and end."""

    def __init__(self, exe: Path):
        raw = exe.read_bytes()
        nt = struct.unpack_from("<I", raw, 60)[0]
        count, size = struct.unpack_from("<H", raw, nt + 6)[0], struct.unpack_from("<H", raw, nt + 20)[0]
        self.stamp, self.linked = struct.unpack_from("<I", raw, nt + 8)[0], struct.unpack_from("<Q", raw, nt + 48)[0]
        self.size = struct.unpack_from("<I", raw, nt + 80)[0]
        self.b, self.code = bytearray(self.size), []
        for i in range(count):
            _, vsize, at, rsize, where, *_, flags = struct.unpack_from("<8sIIIIIIHHI", raw, nt + 24 + size + 40 * i)
            part = raw[where:where + min(rsize, vsize or rsize)][:max(0, self.size - at)]
            self.b[at:at + len(part)] = part
            if flags & 0x20000000:
                self.code.append((at, at + vsize))
        table, length = struct.unpack_from("<II", raw, nt + 24 + 112 + 3 * 8)
        self.functions: list[tuple[int, int]] = []
        for i in range(table, table + length - 11, 12):
            begin, end, info = struct.unpack_from("<III", self.b, i)
            if not begin < end <= self.size or info + 4 > self.size:
                continue
            if self.functions and self.functions[-1][1] == begin and self.b[info & ~3] >> 3 & 4:  # goes on where the one before stopped
                self.functions[-1] = (self.functions[-1][0], end)
            else:
                self.functions.append((begin, end))

    def around(self, at: int) -> tuple[int, int] | None:
        return next(((a, e) for a, e in self.functions if a <= at < e), None)


def shape(b, begin: int, end: int, holes: list[int]) -> str:
    code = bytearray(b[begin:end])
    for h in holes:
        code[h:h + 4] = b"\0\0\0\0"
    return hashlib.sha256(code).hexdigest()[:24]


def table(source: Path) -> dict | None:
    p = source.with_suffix(".places.json")
    return json.loads(p.read_text("utf-8")) if p.is_file() else None


def find(exe: Path, t: dict) -> tuple[dict[str, str], list[str]]:
    """({old address: new address}, [what was not found])."""
    image, sizes, found = Image(exe), {}, {}
    for a, e in image.functions:
        sizes.setdefault(e - a, []).append(a)
    for name, f in t["functions"].items():
        hits = [a for a in sizes.get(f["size"], ()) if shape(image.b, a, a + f["size"], f["holes"]) == f["hash"]]
        if len(hits) == 1:  # two alike would be a guess
            found[name] = hits[0]
    out, lost = {}, []
    for old, ways in t["places"].items():
        there = set()
        for name, at, after, plus in ways:
            if name in found:
                here = found[name] + at
                there.add(here if after is None else here + after + struct.unpack_from("<i", image.b, here)[0] + plus)
        if len(there) == 1 and 0 < min(there) < image.size:
            out[old] = f"0x{min(there):x}"
        else:
            lost.append(old)
    return out, lost


def move(text: str, exe: Path, t: dict) -> tuple[str, list[str]]:
    """The patch with the addresses of this copy of the game."""
    image_stamp = stamp(exe)
    if image_stamp == t["build"]:
        return text, []
    new, lost = find(exe, t)
    if lost:
        return text, lost
    text = ADDRESS.sub(lambda m: new.get(m[0], m[0]), text)
    return re.sub(r"(?m)^(#define BUILD )0x[0-9a-f]+", rf"\g<1>0x{image_stamp}", text), []


def stamp(exe: Path) -> str:
    """The exe's time stamp: every build of a game has its own."""
    with exe.open("rb") as f:
        b = f.read(4096)
    at = int.from_bytes(b[60:64], "little")
    return f"{int.from_bytes(b[at + 8:at + 12], 'little'):x}"
