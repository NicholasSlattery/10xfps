"""Far Cry 6 (Dunia, Direct3D 12): seven faster compute shaders for the door (templates/door). Found by `fps search` on frames saved from all four presets; two needed a thought of their own:
the sky and fog step works out sunlight and moonlight for every point although one is 100,000 times weaker, and the clouds read five textures before they multiply by a cover that is 0."""
from __future__ import annotations

import re
from pathlib import Path

from .. import dxil
from . import WRONG, Assembler, Fail, one, text_of

KEY = "shaders"
SKY, SKY_MEDIUM, CLOUDS, MOTION, LIGHT, FOG, FOG_SMALL = ("fcd36fa59d0a2219", "b9706f17768dc7b3", "73f55d979e33995a", "cce4b33aa8860e41", "d4b5f61d68e2e6b6", "01a276d3055c26dc", "550ecbd830f5b65e")
# which step of the frame: the two sky shaders and the two fog shaders are the same step at other presets
ROLES = {SKY: 0, SKY_MEDIUM: 0, CLOUDS: 1, MOTION: 2, LIGHT: 3, FOG: 4, FOG_SMALL: 4}
HASHES = tuple(ROLES)
SUN, MOON, LIGHTS = 13, 11, 2  # rows of the constant buffer, and its register


def weaker(t: str, row: int, other: int, buffer: int) -> str | None:
    """The light in this row is skipped while its strongest colour is under 1/100,000 of the other light's."""
    done: set = set()
    while True:
        s = dxil.Shader(t)
        found: dict = {}
        for n, L in s.parts:
            for x in L:
                m = re.match(r"\s*%[\w.]+ = fmul (?:\w+ )*?float (\S+), (\S+)$", x.t)
                for f in (m[1], m[2]) if m else ():
                    e = f in s.is_ and re.match(r"\s*%[\w.]+ = extractvalue \S+ (%[\w.]+), [012]$", s.is_[f].t)
                    c = e and re.search(rf"cbufferLoadLegacy.*Handle (%[\w.]+), i32 {row}\)", s.is_[e[1]].t)
                    if c and re.search(rf"i8 2, i32 \d+, i32 {buffer},", s.is_[c[1]].t) and x.name.split(".g")[0] not in done:
                        found.setdefault(n, []).append((x.name, f, c[1]))
        new = None
        for n, v in found.items():
            handle = v[0][2]
            ask = []
            for q, r in (("h", row), ("o", other)):
                ask.append(f"  %${q} = call %dx.types.CBufRet.f32 @dx.op.cbufferLoadLegacy.f32(i32 59, %dx.types.Handle {handle}, i32 {r})")
                ask += [f"  %${q}{i} = extractvalue %dx.types.CBufRet.f32 %${q}, {i}" for i in range(3)]
                ask += [f"  %${q}a = call float @dx.op.binary.f32(i32 35, float %${q}0, float %${q}1)", f"  %${q}m = call float @dx.op.binary.f32(i32 35, float %${q}a, float %${q}2)"]
            ask += ["  %$s = fmul float %$hm, 1.000000e+05", "  %$k = fcmp olt float %$s, %$om"]
            done.update(x for x, _, _ in v)
            new = s.gate({"block": n, "kind": "ask", "factors": [f for _, f, _ in v], "results": [(x, dxil.ZERO) for x, _, _ in v], "ask": ask})
            if new:
                break
        if not new:
            return t if done else None
        t = new


def clouds(t: str) -> str:
    """No cloud cover here? Then the five textures that would shape the cloud are not read: along the view ray, and toward the sun."""
    def cut(a: int, b: int) -> str:
        nonlocal t
        try:
            i = t.index(f"\n  %v{a} = ") + 1
            j = t.index("\n", t.index(f"\n  %v{b} = ") + 1) + 1
        except ValueError:
            raise Fail(WRONG) from None
        out, t = t[i:j], t[:i] + t[j:]
        return out

    def after(a: int, new: str) -> None:
        nonlocal t
        one(t, f"\n  %v{a} = ", "")  # there, and only once
        j = t.index("\n", t.index(f"\n  %v{a} = ") + 1) + 1
        t = t[:j] + new + t[j:]
    cover = cut(305, 311) + cut(313, 314)
    after(266, cover + "  %x.more = fcmp fast ogt float %v243, %v314\n  br i1 %x.more, label %x.noise, label %v356\n\nx.noise:\n")
    after(319, "  %x.any = fcmp fast ogt float %v319, 0.000000e+00\n  br i1 %x.any, label %x.detail, label %v356\n\nx.detail:\n")
    t = one(t, "%v357 = phi float [ %v355, %v245 ], [ 0.000000e+00, %v194 ]", "%v357 = phi float [ %v355, %x.detail ], [ 0.000000e+00, %x.noise ], [ 0.000000e+00, %v245 ], [ 0.000000e+00, %v194 ]")
    cover = cut(432, 438) + cut(440, 441)
    after(420, cover + "  %x.sun = fcmp fast ogt float %v396, %v441\n  br i1 %x.sun, label %x.sunnoise, label %x.sunend\n\nx.sunnoise:\n")
    after(446, "  br label %x.sunend\n\nx.sunend:\n  %x.446 = phi float [ %v446, %x.sunnoise ], [ 0.000000e+00, %v398 ]\n")
    t = one(t, "%v448 = fsub fast float %v446, %v447", "%v448 = fsub fast float %x.446, %v447")
    return one(t, "%v454 = phi float [ %v452, %v398 ]", "%v454 = phi float [ %v452, %x.sunend ]")


OWN = {"weaker": weaker, "clouds": clouds}
DAY = [["weaker", MOON, SUN, LIGHTS], ["weaker", SUN, MOON, LIGHTS]]


def gates(kind: str, **of: str) -> list:
    """factor="results": numbers of the text, as `fps search` wrote them down."""
    return [["gate", kind, ["%" + f.replace("_", ".")], ["%" + r for r in results.split()]] for f, results in of.items()]


EDITS: dict[str, list] = {
    SKY: [["unroll"], *DAY, *gates("z", v740="v743", v741="v744", v742="v745")],
    SKY_MEDIUM: [*DAY, ["unroll"], *gates("z", v744="v747", v745="v748", v743="v746")],
    CLOUDS: [["clouds"]],
    MOTION: gates("t", v345="v443 v444"),
    LIGHT: [["unroll"], *gates("z+", v826_u0="v811.u1 v816.u1 v821.u1", v792="v811.u0 v816.u0 v821.u0"), *gates("z", v1573="v1622 v1623 v1624", v1904="v1908 v1909 v1910")],
    FOG: [["unroll"], *gates("z", v1419_u2="v1403.u3 v1408.u3 v1413.u3"), *gates("z+", v442="v444"), *gates("z", v442="v443")],
    FOG_SMALL: [["unroll"], *gates("z", v1439="v1440 v1441 v1442", v1566_u0="v1550.u1 v1555.u1 v1560.u1"), *gates("z+", v445="v447"), *gates("z", v445="v446", v1367="v1368")],
}


def make(originals: Path, work: Path) -> dict[str, bytes]:
    build, out = Assembler(work), {}
    for h, edits in EDITS.items():
        cso = next((p for p in (originals / f"{h}.dxbc", originals / f"cs-{h}.dxbc") if p.is_file()), None)
        if cso:
            t = text_of(cso)
            out[h] = build.build(h, dxil.edited(t, edits, OWN), t, cso)
    return out
