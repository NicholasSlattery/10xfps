"""Make templates/ready/<name>.places.json, so that a finished patch finds its places in other versions of the game too.

    python tools/make_places.py <name> <the exe it was written for> [0x… numbers in the source that are no addresses]

Needs `pip install capstone numpy`, on your PC only: whoever installs the patch needs neither.
Every 0x… number with six or seven digits in the patch counts, those in comments as well: name there the functions whose layout the patch relies on."""
import json
import struct
import sys
from pathlib import Path

import capstone
import numpy

ROOT = Path(__file__).resolve().parents[1] / "skills" / "optimize-game"
sys.path.insert(0, str(ROOT / "scripts"))
from tenx import places  # noqa: E402

name, exe, *no = sys.argv[1:]
source = ROOT / "templates" / "ready" / f"{name}.c"
image = places.Image(Path(exe))
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
md.detail = True
wanted = sorted({x for x in places.ADDRESS.findall(source.read_text("utf-8")) if x not in no and int(x, 16) < image.size})
sizes, known, functions = {}, {}, {}
for a, e in image.functions:
    sizes.setdefault(e - a, []).append(a)


def in_code(a):
    return any(b <= a < e for b, e in image.code)


def look(begin, end):
    """({hole: the four bytes' instruction ends this many bytes behind them}, unique?) or None if it cannot be read to the end."""
    if begin in known:
        return known[begin]
    holes, at, stop = {}, begin, end
    tables = set()
    while at < stop:
        i = next(md.disasm(bytes(image.b[at:at + 16]), at, 1), None)
        if not i:
            known[begin] = None
            return None
        o = at - begin
        if i.disp_offset and i.disp_size == 4 and i.modrm & 0xC7 == 5:
            holes[o + i.disp_offset] = i.size - i.disp_offset
        elif i.disp_offset and i.disp_size == 4 and in_code(i.disp & 0xFFFFFFFF):  # a jump table, counted from the start of the exe
            holes[o + i.disp_offset] = None
            if begin <= i.disp < end:
                tables.add(i.disp)
                stop = min(stop, i.disp)
        elif i.imm_offset and i.imm_size == 4 and i.group(capstone.CS_GRP_BRANCH_RELATIVE) and not begin <= i.operands[0].imm < end:
            holes[o + i.imm_offset] = i.size - i.imm_offset
        at += i.size
    if tables:  # the tables at the end: addresses in here
        for k in range((min(tables) + 3 & ~3), end - 3, 4):
            if begin <= struct.unpack_from("<I", image.b, k)[0] < end:
                holes[k - begin] = None
    hs = sorted(holes)
    mine = places.shape(image.b, begin, end, hs)
    alone = sum(places.shape(image.b, a, a + end - begin, hs) == mine for a in sizes[end - begin]) == 1
    known[begin] = (holes, mine) if alone else None
    return known[begin]


def keep(begin, end):
    holes, h = look(begin, end)
    key = f"{begin:x}"
    functions[key] = {"size": end - begin, "holes": sorted(holes), "hash": h}
    return key


out, bad = {}, []
b = numpy.frombuffer(bytes(image.b), numpy.uint8)
lo, hi = image.code[0]
four = numpy.lib.stride_tricks.sliding_window_view(b[lo:hi + 3], 4).copy().view("<i4").ravel().astype(numpy.int64) + numpy.arange(lo, hi)
for x in wanted:
    a = int(x, 16)
    if in_code(a):
        f = image.around(a)
        if f and look(*f):
            out[x] = [[keep(*f), a - f[0], None, 0]]
        else:
            bad.append(x)
        continue
    for near in range(0, 0x200, 4):  # the thing itself, else something that lies shortly before it in the same block
        ways = []
        spots = sorted({int(p) + lo for after in (4, 5, 6, 8) for p in numpy.flatnonzero(four == a - near - after)}, key=lambda p: (f"{(image.around(p) or (0,))[0]:#x}" not in wanted, p))
        for p in spots[:60]:
            f = image.around(p)
            if f and f[1] - f[0] >= 48 and look(*f) and a - near == p + (look(*f)[0].get(p - f[0]) or -9**9) + struct.unpack_from("<i", image.b, p)[0]:
                if all(w[0] != f"{f[0]:x}" for w in ways):
                    ways.append([keep(*f), p - f[0], look(*f)[0][p - f[0]], near])
            if len(ways) == 3:
                break
        if ways:
            out[x] = ways
            break
    else:
        bad.append(x)
if bad:
    sys.exit(f"No way to find these again: {', '.join(bad)}")
used = {w[0] for ways in out.values() for w in ways}
t = {"build": f"{image.stamp:x}", "places": out, "functions": {k: v for k, v in functions.items() if k in used}}
new, lost = places.find(Path(exe), t)
assert not lost and all(k == v for k, v in new.items()), (lost, {k: v for k, v in new.items() if k != v})
to = source.with_suffix(".places.json")
to.write_text(json.dumps(t, separators=(",", ":")).replace('],"', '],\n"').replace('},"', '},\n"') + "\n", "utf-8", newline="\n")
print(f"{to}: {len(out)} places by {len(t['functions'])} functions; found with an offset: {[(k, w[0][3]) for k, w in out.items() if w[0][3]]}; one way only: {[k for k, w in out.items() if len(w) == 1 and w[0][2] is not None]}")
