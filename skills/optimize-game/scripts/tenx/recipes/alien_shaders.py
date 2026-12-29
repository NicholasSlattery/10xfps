'''Alien: Isolation: the same lights, shadows and effects with less work per pixel. Made on the user's own PC from the user's own copy of the game.

The game's shaders lie as they are in its LEVEL_SHADERS_DX11_BIN.PAK files, so nobody has to play first. Each one is taken apart by Windows' own
d3dcompiler_47.dll, turned back into HLSL register by register, gets a few lines of ours in the right places, and is compiled again.
What a shader is gets decided by what is in it, not by a list, so shaders of levels nobody looked at are found as well; one that does not have the known shape is left alone.

shadow lights  the game reads 12 x 12 texels of the shadow map twice; the second time asks what the first has answered. Here the answers are kept as bits, a light that
               adds nothing stops at once, and a small picture of the shadow map (smallest and largest depth per 8 x 8 texels, made by the patch) answers for pixels that are all lit or all dark.
other lights   stop as soon as distance, cone or facing say that nothing can come.
overlays, last composite   what is multiplied by zero is not worked out.
corner shadows (HDAO)  a pair of samples is only opened when both distances are in range; its two blurs run on the half-size picture it is worked out in and enlarge the result along depth edges.
corner shadows (Standard)  read a depth picture of half the size (key `corners`, the patch makes that picture).
motion blur    colour and depth are read only where the speed says the sample can count.
'''

from __future__ import annotations

import ctypes
import re
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import Fail

KEY = "lights"
KEYS = ("lights", "corners", "final")
HASHES: tuple = ()
ROLES: dict = {}


class Odd(Fail):
    """Not the shape this was written for: that shader stays as it is."""


# ---- Windows' own shader compiler ----
def _dll():
    try:
        d = ctypes.WinDLL("d3dcompiler_47.dll")
    except (OSError, AttributeError) as e:
        raise Fail("Windows' shader compiler (d3dcompiler_47.dll) is missing on this PC.") from e
    d.D3DDisassemble.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint, ctypes.c_char_p, ctypes.c_void_p]
    d.D3DCompile.argtypes = [
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    return d


def _take(p) -> bytes:
    """What is in a blob, and the blob is given back."""
    if not p:
        return b""
    table = ctypes.cast(ctypes.cast(p, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    at, size = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)(table[3])(p), ctypes.WINFUNCTYPE(ctypes.c_size_t, ctypes.c_void_p)(table[4])(p)
    b = ctypes.string_at(at, size)
    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(p)
    return b


def listing(code: bytes) -> str:
    out = ctypes.c_void_p()
    return "" if _dll().D3DDisassemble(code, len(code), 0, None, ctypes.byref(out)) else _take(out).decode("latin-1").replace("\0", "")


def compiled(text: str, target: str = "ps_5_0", **defines) -> bytes:
    src, out, err = "".join(f"#define {k} {v}\n" for k, v in defines.items()).encode() + text.encode(), ctypes.c_void_p(), ctypes.c_void_p()
    r = _dll().D3DCompile(src, len(src), b"own", None, None, b"main", target.encode(), 1 << 15, 0, ctypes.byref(out), ctypes.byref(err))
    said, code = _take(err), _take(out)
    if r:
        raise Odd("does not compile: " + said.decode("latin-1")[:300])
    return code


# ---- the game's shaders ----
def number(code: bytes) -> int:
    """The same number the patch gives a shader."""
    h = 2166136261
    for b in code:
        h = (h ^ b) * 16777619 & 0xFFFFFFFF
    return max(h, 2)


def shaders(folder: Path) -> list[bytes]:
    """Every pixel and compute shader in the game's files, each once."""
    seen: dict[bytes, bytes] = {}
    for p in sorted(folder.rglob("*SHADERS_DX11_BIN.PAK")):
        raw, at = p.read_bytes(), 0
        while (at := raw.find(b"DXBC", at)) >= 0:
            if at + 32 <= len(raw):
                one, size, parts = struct.unpack_from("<III", raw, at + 20)
                if one == 1 and 32 < size <= len(raw) - at and 0 < parts < 16 and raw[at + 4 : at + 20] not in seen:
                    code = raw[at : at + size]
                    for o in struct.unpack_from(f"<{parts}I", code, 32):
                        if o + 12 <= size and code[o : o + 4] in (b"SHEX", b"SHDR") and struct.unpack_from("<H", code, o + 10)[0] in (0, 5):
                            seen[raw[at + 4 : at + 20]] = code
            at += 4
    return list(seen.values())


# ---- compiled code -> HLSL that does the same, register by register ----
def split(a):
    out = []
    d = 0
    c = ""
    for ch in a:
        if ch in "([":
            d += 1
        if ch in ")]":
            d -= 1
        if ch == "," and d == 0:
            out.append(c.strip())
            c = ""
        else:
            c += ch
    if c.strip():
        out.append(c.strip())
    return out


IDX = "xyzw"


class A:
    def __init__(s, text):
        s.text = text.replace("\0", "")
        s.lines = [x.strip() for x in s.text.splitlines()]
        s.ins = []
        s.outs = []
        s.decl = []
        s.code = []
        s.kind = None
        s.info = {}
        s.ntemps = 0
        s.sig()
        s.parse()

    def sig(s):
        mode = None
        for x in s.lines:
            if x.startswith("// Input signature"):
                mode = "i"
            elif x.startswith("// Output signature"):
                mode = "o"
            elif x.startswith("//") and mode:
                m = re.match(r"//\s+(\w+)\s+(\d+)\s+([xyzw ]{4})\s+(\d+|N/A)\s+(\w+)\s+(\w+)", x)
                if m:
                    (s.ins if mode == "i" else s.outs).append((m[1], int(m[2]), m[3].strip(), m[4], m[5], m[6]))
            elif not x.startswith("//"):
                mode = None if x.startswith(("ps_", "cs_")) else mode

    def parse(s):
        for x in s.lines:
            if not x or x.startswith("//"):
                continue
            if re.match(r"[pcv]s_\d_\d", x):
                s.kind = x[:2]
                continue
            if x.startswith("dcl_"):
                s.decl.append(x)
            else:
                s.code.append(x)


# operands
def lit(v):
    v = v.strip()
    if v.startswith("0x"):
        return f"asfloat({v}u)"
    if re.fullmatch(r"-?\d+", v):
        return f"asfloat({v})" if v not in ("0",) else "0.0"
    if "nan" in v.lower() or "inf" in v.lower():
        return "asfloat(0x7f800000u)" if "-" not in v else "asfloat(0xff800000u)"
    return f"({v})" if v[0] == "-" else v


def src(o, mask, typ="f", n=None):
    """components of operand o that go with mask (string of positions), as an expression of type typ"""
    neg = ab = False
    o = o.strip()
    if o[0] == "-":
        neg = True
        o = o[1:]
    if o[0] == "|":
        ab = True
        o = o.strip("|")
    pos = [IDX.index(c) for c in mask]
    if o.startswith("l("):
        v = [z.strip() for z in o[2:-1].split(",")]
        if len(v) == 1:
            v = v * 4
        v = [v[p] for p in pos]
        if typ == "f":
            e = [lit(z) for z in v]
        else:
            import struct

            def b(z):
                if z.startswith("0x"):
                    return int(z, 16)
                if re.fullmatch(r"-?\d+", z):
                    return int(z) & 0xFFFFFFFF
                return struct.unpack("I", struct.pack("f", float(z)))[0]

            e = [(str(b(z)) + "u") if typ == "u" else str(b(z) - (1 << 32) if b(z) >> 31 else b(z)) for z in v]
        t = {"f": "float", "u": "uint", "i": "int"}[typ]
        r = e[0] if len(e) == 1 else f"{t}{len(e)}({', '.join(e)})"
    else:
        m = re.fullmatch(r"(.*?)(?:\.([xyzw]+))?", o)
        reg, sw = m[1], m[2]
        reg = REG(reg)
        if sw is None:
            r = reg
        elif len(sw) == 1:
            r = f"{reg}.{sw}"
        else:
            r = f"{reg}.{''.join(sw[p] for p in pos)}"
        if typ != "f" and not reg.startswith("vT"):
            r = f"as{'uint' if typ=='u' else 'int'}({r})"
        elif typ == "f" and reg.startswith("vT"):
            r = f"asfloat({r})"
    if ab:
        r = f"abs({r})"
    if neg:
        r = f"-{r}"
    return r


def REG(r):
    m = re.fullmatch(r"cb(\d+)\[(.*)\]", r)
    if m:
        i = m[2]
        mm = re.fullmatch(r"(r\d+)\.([xyzw])(?: \+ (\d+))?", i)
        if mm:
            return f"cb{m[1]}[asint({mm[1]}.{mm[2]}) + {mm[3] or 0}]"
        return f"cb{m[1]}[{i}]"
    return r


def dst(o):
    m = re.fullmatch(r"(.*?)(?:\.([xyzw]+))?", o)
    return m[1], (m[2] or "x")


CMP = {"lt": "<", "ge": ">=", "eq": "==", "ne": "!="}


def ins(x, a):
    """one instruction -> HLSL lines"""
    m = re.match(r"(\w+)((?:\([^)]*\))*)\s*(.*)", x)
    op, mods, rest = m[1], m[2], m[3]
    ar = split(rest)
    sat = False
    if op.endswith("_sat"):
        op = op[:-4]
        sat = True
    if op.endswith("_uint"):
        op = op[:-5]

    def put(d, e, typ="f"):
        reg, mk = dst(d)
        if typ != "f":
            e = f"asfloat({e})"
        if sat:
            e = f"saturate({e})"
        return f"{reg}.{mk} = {e};" if reg != "oDepth" else f"oDepth = {e};"

    if op in ("else", "endif", "endloop", "loop", "ret"):
        return {"else": "} else {", "endif": "}", "endloop": "}", "loop": "[loop] while (true) {", "ret": "return FIN;"}[op]
    if op in ("if_nz", "if_z"):
        return f"if ({src(ar[0],'x','u')} {'!=' if op=='if_nz' else '=='} 0) {{"
    if op in ("breakc_nz", "breakc_z"):
        return f"if ({src(ar[0],'x','u')} {'!=' if op=='breakc_nz' else '=='} 0) break;"
    if op == "break":
        return "break;"
    if op in ("discard_nz", "discard_z"):
        return f"if ({src(ar[0],'x','u')} {'!=' if op=='discard_nz' else '=='} 0) discard;"
    if op in ("retc_nz", "retc_z"):
        return f"if ({src(ar[0],'x','u')} {'!=' if op=='retc_nz' else '=='} 0) return FIN;"
    if op in ("imul", "umul"):  # hi, lo, a, b
        d = ar[1]
        mk = dst(d)[1]
        return put(d, f"{src(ar[2],mk,'i')} * {src(ar[3],mk,'i')}", "i")
    if op == "udiv":
        o = []
        if ar[0] != "null" and ar[1] != "null":
            mk = dst(ar[0])[1]
            q = dst(ar[1])[1]
            return (
                "{ uint4 u_=0; uint4 v_=0; "
                + f"u_.{mk} = {src(ar[2],mk,'u')} / {src(ar[3],mk,'u')}; v_.{q} = {src(ar[2],q,'u')} % {src(ar[3],q,'u')}; "
                + put(ar[0], "u_." + mk, "u")
                + " "
                + put(ar[1], "v_." + q, "u")
                + " }"
            )
        if ar[0] != "null":
            mk = dst(ar[0])[1]
            return put(ar[0], f"{src(ar[2],mk,'u')} / {src(ar[3],mk,'u')}", "u")
        mk = dst(ar[1])[1]
        return put(ar[1], f"{src(ar[2],mk,'u')} % {src(ar[3],mk,'u')}", "u")
    if op == "sincos":
        o = []
        for k, f in ((0, "sin"), (1, "cos")):
            if ar[k] != "null":
                mk = dst(ar[k])[1]
                o.append((ar[k], f"{f}({src(ar[2],mk)})", mk))
        if len(o) == 2:
            return "{ " + f"float{len(o[0][2])} s_ = {o[0][1]}; float{len(o[1][2])} c_ = {o[1][1]}; " + put(o[0][0], "s_") + " " + put(o[1][0], "c_") + " }"
        return put(o[0][0], o[0][1])
    d = ar[0]
    mk = dst(d)[1]
    n = len(mk)
    f = lambda i, t="f": src(ar[i], mk, t)
    T = "float" if n == 1 else f"float{n}"
    if op == "mov":
        return put(d, f(1)) if sat or ar[1][0] in "-|" else put(d, f(1))
    if op in ("mul", "add", "div"):
        return put(d, f"{f(1)} {dict(mul='*',add='+',div='/')[op]} {f(2)}")
    if op == "mad":
        return put(d, f"{f(1)} * {f(2)} + {f(3)}") if not a.info.get("mad") else put(d, f"mad({f(1)}, {f(2)}, {f(3)})")
    if op in ("max", "min"):
        return put(d, f"{op}({f(1)}, {f(2)})")
    if op in ("dp2", "dp3", "dp4"):
        z = "xyzw"[: int(op[2])]
        e = f"dot({src(ar[1],z)}, {src(ar[2],z)})"
        return put(d, e if n == 1 else f"({e}).{'x'*n}")
    if op in CMP:
        return put(d, f"{f(1)} {CMP[op]} {f(2)} ? 0xffffffffu : 0u" if n == 1 else f"({f(1)} {CMP[op]} {f(2)}) ? 0xffffffffu : 0u", "u")
    if op in ("ilt", "ige", "ieq", "ine"):
        return put(d, f"({f(1,'i')} {CMP[op[1:]]} {f(2,'i')}) ? 0xffffffffu : 0u", "u")
    if op in ("ult", "uge"):
        return put(d, f"({f(1,'u')} {CMP[op[1:]]} {f(2,'u')}) ? 0xffffffffu : 0u", "u")
    if op == "movc":
        return put(d, f"({f(1,'u')} != 0) ? {f(2)} : {f(3)}")
    if op in ("and", "or", "xor"):
        return put(d, f"{f(1,'u')} {dict(zip(('and','or','xor'),'&|^'))[op]} {f(2,'u')}", "u")
    if op == "not":
        return put(d, f"~{f(1,'u')}", "u")
    if op == "iadd":
        return put(d, f"{f(1,'i')} + {f(2,'i')}", "i")
    if op == "imad":
        return put(d, f"{f(1,'i')} * {f(2,'i')} + {f(3,'i')}", "i")
    if op in ("imax", "imin"):
        return put(d, f"{op[1:]}({f(1,'i')}, {f(2,'i')})", "i")
    if op in ("umax", "umin"):
        return put(d, f"{op[1:]}({f(1,'u')}, {f(2,'u')})", "u")
    if op == "ineg":
        return put(d, f"-{f(1,'i')}", "i")
    if op == "ishl":
        return put(d, f"{f(1,'u')} << {f(2,'u')}", "u")
    if op == "ushr":
        return put(d, f"{f(1,'u')} >> {f(2,'u')}", "u")
    if op == "ishr":
        return put(d, f"{f(1,'i')} >> {f(2,'i')}", "i")
    if op == "ftoi":
        return put(d, f"int{n if n>1 else ''}({f(1)})", "i")
    if op == "ftou":
        return put(d, f"uint{n if n>1 else ''}({f(1)})", "u")
    if op == "itof":
        return put(d, f"{T}({f(1,'i')})")
    if op == "utof":
        return put(d, f"{T}({f(1,'u')})")
    if op == "f16tof32":
        return put(d, f"f16tof32({f(1,'u')})")
    if op == "f32tof16":
        return put(d, f"f32tof16({f(1)})", "u")
    FN = dict(
        sqrt="sqrt",
        rsq="rsqrt",
        exp="exp2",
        log="log2",
        frc="frac",
        round_ni="floor",
        round_pi="ceil",
        round_ne="round",
        round_z="trunc",
        deriv_rtx="ddx",
        deriv_rty="ddy",
        deriv_rtx_coarse="ddx_coarse",
        deriv_rty_coarse="ddy_coarse",
        deriv_rtx_fine="ddx_fine",
        deriv_rty_fine="ddy_fine",
        rcp="rcp",
    )
    if op in FN:
        return put(d, f"{FN[op]}({f(1)})")
    if op.startswith(("sample", "gather4", "ld")):
        off = re.search(r"\((-?\d+),(-?\d+),(-?\d+)\)", mods) if "aoffimmi" in op else None
        base = op.replace("_aoffimmi", "").replace("_indexable", "")
        t = next(k for k, z in enumerate(ar) if re.match(r"t\d+", z))
        tm = re.fullmatch(r"(t\d+)(?:\.([xyzw]+))?", ar[t])
        tex = tm[1]
        sw = tm[2] or "xyzw"
        dim = a.info["tex"][tex]
        cn = {"2d": 2, "3d": 3, "cube": 3, "2darray": 3, "1d": 1, "cubearray": 4}[dim]
        z = "xyzw"[:cn]
        on = {"2d": 2, "3d": 3, "2darray": 2, "1d": 1}.get(dim, 0)
        o = f", int{on if on>1 else ''}({', '.join(off.groups()[:on])})" if off else ""
        pick = "".join(sw[IDX.index(c)] for c in mk)
        smp = lambda i: re.match(r"s\d+", ar[i])[0]
        if base == "sample":
            e = f"{tex}.Sample({smp(t+1)}, {src(ar[1],z)}{o})"
        elif base == "sample_l":
            e = f"{tex}.SampleLevel({smp(t+1)}, {src(ar[1],z)}, {src(ar[t+2],'x')}{o})"
        elif base == "sample_b":
            e = f"{tex}.SampleBias({smp(t+1)}, {src(ar[1],z)}, {src(ar[t+2],'x')}{o})"
        elif base == "sample_d":
            e = f"{tex}.SampleGrad({smp(t+1)}, {src(ar[1],z)}, {src(ar[t+2],z[:on or 3])}, {src(ar[t+3],z[:on or 3])}{o})"
        elif base == "sample_c_lz":
            return put(d, f"{tex}.SampleCmpLevelZero({smp(t+1)}, {src(ar[1],z)}, {src(ar[t+2],'x')}{o})" + ("" if n == 1 else "." + "x" * n))
        elif base == "sample_c":
            return put(d, f"{tex}.SampleCmp({smp(t+1)}, {src(ar[1],z)}, {src(ar[t+2],'x')}{o})" + ("" if n == 1 else "." + "x" * n))
        elif base in ("gather4", "gather4_c"):
            ch = {"x": "Red", "y": "Green", "z": "Blue", "w": "Alpha"}[ar[t + 1].split(".")[1]]
            e = f"{tex}.Gather{'Cmp' if base.endswith('_c') else ''}{ch}({smp(t+1)}, {src(ar[1],z)}{', '+src(ar[t+2],'x') if base.endswith('_c') else ''}{o})"
        elif base == "ld":
            e = f"{tex}.Load({src(ar[1],{1:'xw',2:'xyw',3:'xyzw'}[cn],'i')}{o})"
        else:
            raise Odd("texture op " + op)
        return put(d, f"{e}.{pick}")
    if op == "resinfo":
        raise Odd("resinfo")
    raise Odd("unknown: " + x)


def convert(text, edit=None):
    a = A(text)
    o = ["// from compiled code, register by register"]
    tex = {}
    H = []
    for x in a.decl:
        m = re.match(r"dcl_constantbuffer CB(\d+)\[(\d+)\]", x)
        if m:
            o.append(f"cbuffer C{m[1]} : register(b{m[1]}) {{ float4 cb{m[1]}[{m[2]}]; }}")
            continue
        m = re.match(r"dcl_sampler s(\d+), mode_(\w+)", x)
        if m:
            o.append(f"Sampler{'Comparison' if m[2]=='comparison' else ''}State s{m[1]} : register(s{m[1]});")
            continue
        m = re.match(r"dcl_resource_texture(\w+)\s*\((\w+),.*\) t(\d+)", x)
        if m:
            tex["t" + m[3]] = m[1]
            o.append(f"Texture{ {'2d':'2D','3d':'3D','cube':'Cube','2darray':'2DArray','1d':'1D','cubearray':'CubeArray'}[m[1]] }<float4> t{m[3]} : register(t{m[3]});")
            continue
        m = re.match(r"dcl_temps (\d+)", x)
        if m:
            a.ntemps = int(m[1])
            continue
        if x.startswith(("dcl_globalFlags", "dcl_input", "dcl_output")):
            if x.startswith("dcl_input"):
                H.append(x)
            continue
        raise Odd("declaration " + x)
    a.info["tex"] = tex
    I = []
    pre = []
    interp = {}
    for x in H:
        m = re.match(r"dcl_input_ps(?:_\w+)? (.*?)v(\d+)", x)
        if m:
            interp[m[2]] = " ".join(w for w in m[1].split() if w in ("nointerpolation", "noperspective", "centroid", "sample")).replace("constant", "nointerpolation") + (
                " nointerpolation" if "constant" in m[1] else ""
            )
    regs = set()
    for k, (nm, i, mk, r, sv, ty) in enumerate(a.ins):
        n = len(mk)
        t = {"float": "float", "uint": "uint", "int": "int"}[ty]
        I.append(f"{interp.get(r,'').strip()} {t}{n if n>1 else ''} i{k} : {nm}{i if not nm.startswith('SV_') or i else ''}")
        if sv != "NONE" and sv not in ("POS", "FACE"):
            raise Odd("input " + sv)
        regs.add(r)
        pre.append(f"v{r}.{mk} = " + (f"i{k}" if ty == "float" else f"asfloat(i{k})") + ";")
    outs = []
    depth = False
    for nm, i, mk, r, sv, ty in a.outs:
        if nm.startswith("SV_Depth"):
            depth = True
            outs.append("float od : SV_Depth;")
        else:
            outs.append(f"float4 o{i} : SV_Target{i};")
    o.append("struct OUT { " + " ".join(outs) + " };")
    body = [ins(x, a) for x in a.code]
    if edit:
        head, body = edit(a, body)
        o += head
    o.append(f"OUT main({', '.join(z.strip() for z in I)})\n{{\n    float4 " + ", ".join(f"r{i} = 0" for i in range(max(a.ntemps, 1))) + ";")
    if regs:
        o.append("    float4 " + ", ".join(f"v{r} = 0" for r in sorted(regs, key=int)) + ";\n    " + " ".join(pre))
    o.append("    OUT O = (OUT)0;" + "".join(f" float4 o{i} = 0;" for nm, i, *_ in a.outs if not nm.startswith("SV_Depth")) + (" float oDepth = 0;" if depth else ""))
    setb = " ".join(f"O.o{i} = o{i};" for nm, i, *_ in a.outs if not nm.startswith("SV_Depth")) + (" O.od = oDepth;" if depth else "")
    ind = 1
    for b in body:
        if b.startswith("}"):
            ind -= 1
        b = b.replace("return FIN;", "{ " + setb + " return O; }")
        o.append("    " * ind + b)
        if b.endswith("{"):
            ind += 1
    o.append("}")
    return "\n".join(o)


# ---- what is put in ----
OUT = "{ o0 = float4(0, 0, 0, 1); return FIN; }"
SHADE = """Texture2D<float4> t20 : register(t20);
/* lit texels in the square of 11 - 2k texels a side, for one of the four neighbouring positions; word i holds the texel rows 2i and 2i + 1 (shifted: 2i + 1 and 2i + 2) */
uint box(uint W[6], int k, int dx) {
    uint m = ((1u << (11 - 2 * k)) - 1) << (k + dx), n = 0; m |= m << 12;
    [unroll] for (int i = 0; i < 6; i++) { uint lo = 2 * i >= k && 2 * i <= 10 - k ? 0xfffu : 0u, hi = 2 * i + 1 >= k && 2 * i + 1 <= 10 - k ? 0xfff000u : 0u; if (lo | hi) n += countbits(W[i] & m & (lo | hi)); }
    return n;
}
float shade(float2 uv, float2 f, float ref, float2 dim, float soft_) {
    { uint2 n_; t20.GetDimensions(n_.x, n_.y); float2 size = n_ * 8.0; int2 q = int2(floor(uv * size)); float2 z = t20.Load(int3(q >> 3, 0)).xy; [branch] if (all(q >= 8) && all(q < int2(size) - 8)) { [branch] if (z.x >= ref) return 1.0; [branch] if (1.0 - z.y < ref) return 0.0; } }
    float n = 0, sum = 0; uint A[6];
    [loop] for (int j = 0; j < 6; j++) {
        float w = 0, p = 1.0;
        [loop] for (int i = 0; i < 6; i++) { float4 g = t14.GatherRed(s14, uv, int2(i, j) * 2 - 5), l = g >= ref ? 1.0 : 0.0; n += 4.0 - dot(l, 1.0); sum += dot(g, 1.0 - l); w += dot(l, float4(4096.0, 8192.0, 2.0, 1.0)) * p; p *= 4.0; }
        A[j] = (uint)w;
    }
    [branch] if (n == 0.0) return 1.0;
    [branch] if (n == 144.0) return 0.0;
    float avg = sum / n, s = saturate((ref - avg) * soft_ * 0.1 / avg); s *= s;
    uint B[6]; [unroll] for (int i = 0; i < 6; i++) B[i] = (A[i] >> 12) | (i < 5 ? (A[min(i + 1, 5)] & 0xfff) << 12 : 0);
    float t = 1.0 - s, b3 = s * s * s, b2 = 3.0 * s * s * t, b1 = 3.0 * s * t * t, b0 = t * t * t, total = 0;
    float w[6] = {b3, 0.2 * b2, 0.8 * b2 + 0.2 * b1, 0.8 * b1, 0.8 * b0, 0.2 * b0}; /* step from each square to the next */
    [unroll] for (int k = 0; k < 6; k++) total += w[k] * lerp(lerp(float(box(A, k, 0)), float(box(A, k, 1)), f.x), lerp(float(box(B, k, 0)), float(box(B, k, 1)), f.x), f.y);
    return total / (121.0 * b3 + 0.2 * 81.0 * b2 + 49.0 * w[2] + 25.0 * w[3] + 9.0 * w[4] + w[5]);
}
"""
TUBE = """float tube_(float s, float lo, float hi, float z, float nz, float na) { float a = s + lo, b = s + hi; float2 x = float2(a, b); float2 g = (1 - (z - abs(x)) / (abs(x) + z)) * 0.785398; g = x > 0 ? g : -g; return nz * (g.y - g.x) + na * log2((b * b + z * z) / max(a * a + z * z, 0.001)); }
"""
FAR = "{ float3 ax_ = normalize(v5.xyz); float3 w_ = r1.xyz - v0.xyz; float al_ = dot(w_, ax_); float3 q_ = w_ - clamp(al_, -v4.z, v4.z) * ax_; [branch] if (length(q_) - max(v0.w, 0) >= v1.w * 1.001) { o0 = float4(0, 0, 0, 1); return FIN; } }"
READ = "sample_indexable(texture2d)(float,float,float,float) "


def _level0(lines: list[str]) -> list[str]:
    """Reads behind an early way out need a fixed mip level. These pictures have only one."""
    return [re.sub(r"\b(t7|t12|t13|t8)\.Sample\((s\d+), ([^;]*?)\)(\.[xyzw]+;|;|\))", r"\1.SampleLevel(\2, \3, 0)\4", x) for x in lines]


def _touched(x: str) -> tuple[set, set]:
    """Registers one instruction writes and reads, as r5.x."""
    m = re.match(r"(\w+)((?:\([^)]*\))*)\s*(.*)", x)
    op, args, writes, reads = m[1], split(m[3]), set(), set()
    if op in ("else", "endif", "endloop", "loop", "ret", "break"):
        return writes, reads
    first = 0 if op.startswith(("if_", "breakc", "discard", "retc")) else 2 if op in ("imul", "umul", "udiv", "sincos") else 1
    for k, o in enumerate(args):
        for m in re.finditer(r"\b(r\d+)(?:\.([xyzw]+))?", o):
            for c in m[2] or "xyzw":
                (writes if k < first and "[" not in o else reads).add(m[1] + "." + c)
    return writes, reads


def _needs(code: list[str]) -> set:
    """Registers read before they are written."""
    writes, reads, depth = set(), set(), 0
    for x in code:
        w, r = _touched(x)
        reads |= r - writes
        if x.startswith(("if_", "loop")):
            depth += 1
        elif x.startswith(("endif", "endloop")):
            depth -= 1
        elif not depth:
            writes |= w
    return reads


def _must(ok, why: str) -> None:
    if not ok:
        raise Odd(why)


def shadow_light(a, body: list[str]) -> tuple[list[str], list[str]]:
    c = a.code
    first = next(i for i, x in enumerate(c) if x.startswith("gather4_aoffimmi_indexable(-5,-5"))
    last = max(i for i, x in enumerate(c) if x.startswith("gather4_c_aoffimmi"))
    end = next(i for i in range(last, len(c)) if c[i].startswith("div"))
    lit_ = split(c[end][4:])[0]
    m = re.match(r"mad (\S+), (.*)$", c[first - 1])
    _must(m, "position")
    args, mask = split(m[2]), m[1].split(".")[1]
    _must(len(mask) == 2 and args[0][0] == "-" and "cb2[67]" in args[1], "position")
    f = src(args[0][1:], mask)
    g, ge = split(c[first].split(" ", 1)[1]), split(c[first + 1].split(" ", 1)[1])
    _must(c[first + 1].startswith("ge") and ge[1].split(".")[0] == g[0].split(".")[0], "comparison")
    uv, ref = src(g[1], "xy"), src(ge[2], "x")
    _must(all(split(x.split(" ", 1)[1])[-1].split(".")[0] == ge[2].split(".")[0] for x in c if x.startswith("gather4_c")), "reference")
    _must(any("cb2[67].x" in x for x in c[first:last]), "softness")
    # the choice of filters: first with "no light at all", then with "full light". Both the same: nothing to look up
    start = max(i for i in range(first) if re.match(r"ftoi r\d+\.\w, cb2\[68\]\.x", c[i]))
    _must(c[start + 1].startswith("ieq") and c[start + 2].startswith("if_nz"), "filters")
    depth, stop = 0, start + 1
    while True:
        depth += c[stop].startswith("if_") - c[stop].startswith("endif")
        if c[stop].startswith("endif") and not depth:
            break
        stop += 1
    inside = set().union(*(_touched(x)[0] for x in c[start : stop + 1]))
    _must(not (_needs(c[stop + 1 :]) & inside) - {lit_}, "leaks")
    n, outs, tail = range(a.ntemps), [o[1] for o in a.outs], body[stop + 1 :]
    _must(tail[-1] == "return FIN;", "end")
    keep, back = " ".join(f"float4 k{q} = r{q};" for q in n), " ".join(f"r{q} = k{q};" for q in n)
    test = ["{", keep, f"{lit_} = 1.0;"] + tail[:-1] + [" ".join(f"float4 one{q} = o{q};" for q in outs), back, f"{lit_} = 0.0;"] + tail[:-1]
    test += ["if (" + " && ".join(f"all(one{q} == o{q})" for q in outs) + ") {", "return FIN;", "}", back + " " + " ".join(f"o{q} = 0;" for q in outs), "}"]
    return [SHADE], body[:start] + test + body[start:first] + [f"{lit_} = shade({uv}, {f}, {ref}, cb2[67].xy, cb2[67].x);"] + body[end + 1 :]


def _is_plain_light(t: str) -> bool:
    return bool(
        "gather4" not in t
        and re.search(r"t12\.\w+, s12", t)
        and re.search(r"t13\.\w+, s13", t)
        and re.search(r"t7\.\w+, s7", t)
        and re.search(r"t8\.\w+, s8", t)
        and re.search(r"dcl_input_ps linear v[56]", t)
        and "cb0[22].xyzx" in t
        and "cb2[40].zzzz" in t
    )


def plain_light(a, body: list[str]) -> tuple[list[str], list[str]]:
    c = a.code
    i12, i13 = (next(i for i, x in enumerate(c) if x.startswith(READ) and t in x) for t in ("t12.", "t13."))
    _must(i12 < i13, "order")
    before, after = [], []
    if any("0.785398" in x for x in c[i13:]):  # a tube
        k = next(i for i, x in enumerate(c) if re.match(r"mad r\d+\.\w+, r\d+\.\wwww?\w*, v5\.\w+, v0\.\w+", x) or re.match(r"mad r\d+\.\w+, r\d+\.(\w)\1\1\1, v5\.\w+, v0\.\w+", x))
        _must(i12 < k < i13, "tube")
        m = [x for x in (re.match(r"mad (r\d+\.\w), (r\d+\.\w), (r\d+\.\w), \1$", x) for x in c[i12:k]) if x]
        _must(len(m) == 1, "tube axis")
        z = next(x for x in (re.match(r"mul " + re.escape(m[0][1]) + r", (r\d+\.\w), (r\d+\.\w)$", x) for x in c[i12:k]) if x)
        q = [x for x in (re.match(r"movc (r\d+\.\w), r\d+\.\w, (-?)v4\.z, \1$", x) for x in c[i12:k]) if x]
        lo, hi = next(x[1] for x in q if x[2]), next(x[1] for x in q if not x[2])
        put = [(i12, FAR), (k, f"[branch] if (tube_({m[0][3]}, {lo}, {hi}, {z[2]}, {z[1]}, {m[0][2]}) <= 0 || !({lo} < {hi})) {OUT}")]
    else:
        d = next(x for x in (re.match(r"sqrt (r\d+\.\w), \1$", x) for x in c[:i12]) if x)[1]
        _must(any(x.startswith(f"dp3 {d}, ") for x in c[:i12]), "distance")
        less = any(x.startswith(f"add {d}, {d}, -v0.w") for x in c[:i12])
        _must(any("-v0.w" in x for x in c) and any(re.search(r"div r\d+\.\w, l\(1\.000000, 1\.000000, 1\.000000, 1\.000000\), v1\.w", x) for x in c), "range")
        before.append(f"saturate(max({d}{'' if less else ' - v0.w'}, 0) / v1.w) >= 1")
        way = [x for x in (re.match(r"mul (r\d+)\.xyz, (r\d+)\.wwww, (r\d+)\.xyzx", x) for x in c[:i12]) if x]
        _must(way, "direction")
        lr = way[-1][1]
        at = next(i for i, x in enumerate(c) if x == way[-1][0])
        _must(not any(re.match(rf"\w+ {lr}\.", x) for x in c[at + 1 : i12] if not x.startswith("dp")), "direction overwritten")
        if (
            any(re.match(rf"dp3 r\d+\.\w, {lr}\.xyzx, v5\.xyzx", x) for x in c)
            and any(re.match(r"add r\d+\.\w, r\d+\.\w, -v4\.z", x) for x in c)
            and any(re.match(r"add r\d+\.\w, -v4\.z, v4\.w", x) for x in c)
        ):
            before.append(f"saturate((saturate(-dot({lr}.xyz, v5.xyz)) - v4.z) / (v4.w - v4.z)) <= 0")
        n = [x for x in (re.match(r"dp3_sat (r\d+\.\w), r\d+\.xyzx, r\d+\.xyzx", x) for x in c[i12:i13]) if x and lr + "." in x[0]]
        if n:
            after.append(f"{n[0][1]} <= 0")
        else:
            w = [x for x in (re.match(r"dp3 (r\d+\.\w), " + lr + r"\.xyzx, r\d+\.xyzx", x) for x in c[i12:i13]) if x]
            r = [x for x in (re.match(r"div_sat (r\d+\.\w), v7\.z, \1", x) for x in c[:i12]) if x]
            _must(len(w) == 1 and len(r) == 1 and any("v7.y, l(0.250000)" in x for x in c), "facing")
            after.append(f"(v7.y > 0 && (1 - {w[0][1]}) / ({r[0][1]} + 1) * {r[0][1]} + {w[0][1]} + v7.y * 0.25 <= 0)")
        put = [(i12, f"[branch] if ({' || '.join(before)}) {OUT}"), (i13, f"[branch] if ({' || '.join(after)}) {OUT}")]
    b = list(body)
    for i, line in sorted(put, reverse=True):
        b.insert(i, line)
    return [TUBE], _level0(b)


def _at(a, begins: str) -> int:
    i = next((i for i, x in enumerate(a.code) if x.startswith(begins)), None)
    _must(i is not None, begins)
    return i


def _only_if(a, b: list[str], begin: str, end: str, cond: str, otherwise: str = "") -> None:
    i, j = _at(a, begin), _at(a, end)
    _must(i < j, begin)
    b[i], b[j] = f"[branch] if ({cond}) {{ " + b[i], b[j] + " }" + (f" else {{ {otherwise} }}" if otherwise else "")


def overlay(a, b):  # added to the picture: black adds nothing
    b.insert(0, "{ float4 c_ = t0.SampleLevel(s0, v1.xy, 0); if (all(c_.xyz == 0)) discard; }")
    return [], b


def fog(a, b):  # laid over the picture: empty changes nothing
    i, t = _at(a, "mul r2.xy, r0.yzyy, v1.xyxx"), b.pop(0)
    b.insert(i, "{ float4 c_ = t0.SampleLevel(s0, r2.xy, 0); if (all(c_ == 0)) discard; } " + t.replace("Sample(s8, v1.xy)", "SampleLevel(s8, v1.xy, 0)"))
    return [], b


def composite(a, b):  # three effects, each only when it is on
    _only_if(a, b, "sqrt r2.w, r1.x", "mad r1.xyz, r2.wwww, r1.xyzx, r2.xyzx", "cb0[26].z != 0", "r1.xyz = r2.xyz;")
    _only_if(a, b, "log r0.xyz, r0.xyzx", "mad r0.xyz, cb0[26].wwww, r0.xyzx, r1.xyzx", "cb0[26].w != 0", "r0.xyz = r1.xyz;")
    _only_if(a, b, "ftou r1.xy, v2.xyxx", "movc r0.xyz, r1.xxxx, r1.yzwy, r0.xyzx", "cb2[38].w != 0")
    return [], b


SMALL = {0xEF9DA219: overlay, 0x4D0E7D3C: fog, 0x3DBC0946: composite}

# ---- written from scratch against the textures and constants the game binds ----
DEPTHS = """/* Smallest and largest depth around each 8x8 block of a shadow map, so a light can tell "all lit" and "all dark" with one read. y holds 1 - largest, so an unbound picture (0, 0) decides nothing. */
#if STEP == 1
Texture2D<float> s : register(t0); RWTexture2D<float2> o : register(u0); SamplerState q : register(s0);
[numthreads(8, 8, 1)] void main(uint3 d : SV_DispatchThreadID) {
    float lo = 1e9, hi = -1e9;
    [unroll] for (int y = 0; y < 8; y++) [unroll] for (int x = 0; x < 8; x++) { float v = s.Load(int3(d.xy * 8 + int2(x, y), 0)); lo = min(lo, v); hi = max(hi, v); }
    o[d.xy] = float2(lo, hi);
}
#else
Texture2D<float2> s : register(t0); RWTexture2D<float2> o : register(u0);
[numthreads(8, 8, 1)] void main(uint3 d : SV_DispatchThreadID) {
    uint w, h; s.GetDimensions(w, h); float lo = 1e9, hi = -1e9;
    [unroll] for (int y = -1; y <= 1; y++) [unroll] for (int x = -1; x <= 1; x++) { float2 v = s.Load(int3(clamp(int2(d.xy) + int2(x, y), 0, int2(w, h) - 1), 0)); lo = min(lo, v.x); hi = max(hi, v.y); }
    o[d.xy] = float2(lo, max(0.0, 1.0 - hi - 1e-6)); /* a hair too careful, never too bold */
}
#endif
"""
BLUR = """// Occlusion is computed at half size. This blurs it at half size too (same reach, same weights, same depth rule) and brings it to full size along depth edges.
// Pass 0 leaves its result in the upper left quarter of the game's full-size texture, pass 1 reads it there.
cbuffer X : register(b0) { float4 pad0[23]; float4 InvProj; };
cbuffer B : register(b5) { float4 RT; float4 a1, a2; float FallOff; };
SamplerState P : register(s0);
Texture2D<float> D : register(t0);
Texture2D<float> A : register(t2);
RWTexture2D<float> O : register(u0);
float lin(float d) { return InvProj.x / (d * InvProj.y + InvProj.z); }
float4 lin4(float4 d) { return InvProj.x / (d * InvProj.y + InvProj.z); }
static const float K[9] = { 0.049868, 0.0485, 0.0440, 0.0377, 0.0303, 0.0229, 0.0162, 0.0108, 0.0068 };
#if DIR == 0
// 64 x 4 half-size pixels per group
#define N 80
groupshared float2 g[4][N]; // depth, occlusion
[numthreads(64, 1, 1)]
void main(uint3 gid : SV_GroupID, uint i : SV_GroupIndex)
{
    int2 g0 = gid.xy * uint2(64, 4), hi = int2(RT.xy) / 2 - 1; uint k, j;
    [unroll] for (k = 0; k < 5; k++) {
        uint m = i + k * 64, n = m % N, r = m / N; int2 h = clamp(g0 + int2((int)n - 8, r), 0, hi);
        g[r][n] = float2(lin(D[h * 2 + 1]), A[h]);
    }
    GroupMemoryBarrierWithGroupSync();
    uint r = i >> 4, p0 = (i & 15) * 4; float2 v[20];
    [unroll] for (k = 0; k < 20; k++) v[k] = g[r][p0 + k];
    [unroll] for (j = 0; j < 4; j++) {
        float c = v[j + 8].x, s = v[j + 8].y * K[0], w = K[0];
        [unroll] for (k = 1; k < 9; k++) {
            float2 a = v[j + 8 - k], b = v[j + 8 + k]; float T = FallOff * (2.0 * k / (2.0 * k - 0.5));
            float x = abs(a.x - c) < T ? K[k] : 0, y = abs(b.x - c) < T ? K[k] : 0; s += a.y * x + b.y * y; w += x + y;
        }
        O[g0 + int2(p0 + j, r)] = s / w;
    }
}
#else
// 32 x 64 full-size pixels per group = 16 x 32 half-size ones, one more all round for the enlarging, 8 more up and down for the blur
#define W 18
#define H 50
#define Q 34
groupshared float2 g[W][H];
groupshared float2 b[W][Q];
[numthreads(128, 1, 1)]
void main(uint3 gid : SV_GroupID, uint i : SV_GroupIndex)
{
    int2 g0 = gid.xy * uint2(16, 32), hi = int2(RT.xy) / 2 - 1; uint k, j;
    [unroll] for (k = 0; k < 8; k++) {
        uint m = i + k * 128;
        if (m < W * H) { uint x = m % W, y = m / W; int2 h = clamp(g0 + int2((int)x - 1, (int)y - 9), 0, hi); g[x][y] = float2(lin(D[h * 2 + 1]), A[h]); }
    }
    GroupMemoryBarrierWithGroupSync();
    [unroll] for (j = 0; j < 3; j++) {
        uint m = i + j * 128;
        if (m < W * Q / 2) {
            uint x = m % W, y = m / W * 2; float2 v[18];
            [unroll] for (k = 0; k < 18; k++) v[k] = g[x][y + k];
            [unroll] for (uint e = 0; e < 2; e++) {
                float c = v[e + 8].x, s = v[e + 8].y * K[0], w = K[0];
                [unroll] for (k = 1; k < 9; k++) {
                    float2 a = v[e + 8 - k], q = v[e + 8 + k]; float T = FallOff * (2.0 * k / (2.0 * k - 0.5));
                    float t = abs(a.x - c) < T ? K[k] : 0, u = abs(q.x - c) < T ? K[k] : 0; s += a.y * t + q.y * u; w += t + u;
                }
                b[x][y + e] = float2(c, s / w);
            }
        }
    }
    GroupMemoryBarrierWithGroupSync();
    // each thread: 2 x 2 half-size cells = 4 x 4 pixels
    uint2 c0 = uint2(i & 7, i >> 3) * 2; float2 f[4][4];
    [unroll] for (k = 0; k < 16; k++) f[k & 3][k >> 2] = b[c0.x + (k & 3)][c0.y + (k >> 2)];
    [unroll] for (j = 0; j < 4; j++) {
        uint2 q = uint2(j & 1, j >> 1); int2 px = (g0 + int2(c0 + q)) * 2;
        float4 d = lin4(D.GatherRed(P, float2(px + 1) * RT.zw)); // (0,1) (1,1) (1,0) (0,0)
        [unroll] for (k = 0; k < 4; k++) {
            uint2 o = uint2(k == 1 || k == 2, k < 2); uint2 n = q + o; // the four cells around this pixel: n, n+1
            float2 z0 = f[n.x][n.y], z1 = f[n.x + 1][n.y], z2 = f[n.x][n.y + 1], z3 = f[n.x + 1][n.y + 1];
            float2 w1 = o ? float2(0.25, 0.25) : float2(0.75, 0.75); // share of the farther cell
            float4 bw = float4((1 - w1.x) * (1 - w1.y), w1.x * (1 - w1.y), (1 - w1.x) * w1.y, w1.x * w1.y);
            float4 dz = float4(z0.x, z1.x, z2.x, z3.x) - d[k];
            float4 w = bw / (dz * dz + 1e-4);
            O[px + int2(o)] = dot(w, float4(z0.y, z1.y, z2.y, z3.y)) / dot(w, 1);
        }
    }
}
#endif
"""
HDAO = """// the game's ambient occlusion pass (16 opposite pairs on a 9-texel radius), but a pair is only opened when both distances are in range
cbuffer b0_ : register(b0) { float4 a[24]; }
cbuffer b5_ : register(b5) { float4 g[3]; }
SamplerState s0 : register(s0); Texture2D t0 : register(t0); Texture2D t1 : register(t1); RWTexture2D<float4> u0 : register(u0);
#define N 50
groupshared uint sxy[N * N]; groupshared float sz[N * N], sl[N * N];
void put(uint i, float3 p) { uint2 h = f32tof16(p.xy); p.xy = f16tof32(h); sxy[i] = h.y * 65536 + h.x; sz[i] = p.z; sl[i] = sqrt(dot(p, p)); }
float3 get(uint i) { uint h = sxy[i]; return float3(f16tof32(h), f16tof32(h >> 16), sz[i]); }
#define O(x, y) ((y) * N + (x))
static const int off[16] = { O(0,9), O(-4,9), O(-2,6), O(-6,6), O(0,3), O(-4,3), O(-8,3), O(2,0), O(6,0), O(9,0), O(4,3), O(8,3), O(2,6), O(6,6), O(9,6), O(4,9) };
[numthreads(32, 32, 1)]
void main(uint f : SV_GroupIndex, uint3 G : SV_GroupID, uint3 I : SV_GroupThreadID) {
    if (f < 625) {
        uint2 c = uint2(f % 25, f / 25) * 2; int2 b = int2(G.xy * 32 + c); float4 p0 = float4(b - 9, b - 8); // xy = low corner, zw = high corner
        float2 q = p0.zw * g[0].zw; float4 z = a[23].x / (t0.GatherRed(s0, q) * a[23].y + a[23].z);
        float4 nx = t1.GatherRed(s0, q) * g[2].z, ny = t1.GatherGreen(s0, q) * g[2].z, nz = t1.GatherBlue(s0, q) * g[2].z;
        float4 lo = p0 * g[0].zwzw * 2 - 1; float2 m = float2(g[1].z, -g[1].w); uint i = c.y * N + c.x;
        put(i + N, float3(lo.xw * z.x * m + float2(nx.x, ny.x), z.x + nz.x));
        put(i + N + 1, float3(lo.zw * z.y * m + float2(nx.y, ny.y), z.y + nz.y));
        put(i + 1, float3(lo.zy * z.z * m + float2(nx.z, ny.z), z.z + nz.z));
        put(i, float3(lo.xy * z.w * m + float2(nx.w, ny.w), z.w + nz.w));
    }
    GroupMemoryBarrierWithGroupSync();
    uint2 P = G.xy * 32 + I.xy;
    if (all(float2(P) < g[0].xy)) {
        uint c = (I.y + 9) * N + I.x + 9; float3 p = get(c); float L = sl[c], s = 0;
        [unroll] for (uint k = 0; k < 16; k++) {
            uint A = c + off[k], B = c - off[k]; float2 d = L - float2(sl[A], sl[B]);
            float2 w = saturate((g[2].x - d) * g[2].w); 
            [branch] if (min(d.x, d.y) > 0.003 && w.x * w.y > 0) {
                float x = saturate(dot(normalize(p - get(A)), normalize(p - get(B))) + 0.9) * 1.2; s += w.x * w.y * (x * x) * x;
            }
        }
        u0[P] = 1 - saturate(s * g[2].y * 0.0625);
    }
}
"""
MOTION = """// the game's motion blur: same 14 samples and weights, but colour and depth are read only where the speed says the sample can count
cbuffer b2_ : register(b2) { float4 g[65]; }
SamplerState s0 : register(s0); SamplerState s1 : register(s1); SamplerState s8 : register(s8); Texture2D t0 : register(t0); Texture2D t1 : register(t1); Texture2D t8 : register(t8);
float sm(float x) { return 1 - x * x * (3 - 2 * x); }
float4 main(float2 uv : TEXCOORD0) : SV_Target {
    float2 v = t1.SampleLevel(s1, uv, 0).xy; float4 c = t0.SampleLevel(s0, uv, 0); c.rgb *= c.a; float3 o = c.rgb * 8; float a = 0;
    [branch] if (any(abs(v) > g[33].xy)) {
        float z = t8.SampleLevel(s8, uv, 0).x, l = length(v), inv = 1 / l, R = length(g[33].xy * g[64].x); float2 dir = v * rsqrt(dot(v, v));
        float x = dot(c.rg * 8 + uv, float2(23.140692, 2.665144)) * 256; float fl = floor(123456792.0 / x); x = -x * fl + 123456792.0; x = frac(cos(x)) - 0.5;
        { float2 k_ = g[33].xy * g[64].x; dir = dir * k_; } float W = 0; float3 S = 0; float2 sc = 1 / g[33].xy;
        [unroll] for (int i = 0; i < 14; i++) {
            float u = x * 0.5 + (float)i; u = u + 1; u = u * 0.133333 - 1; float2 p = dir * u + uv; float2 e = dir * ((i + 1) * 0.133333 - 1); float d = length(e), n = d / R, k = length(t1.SampleLevel(s1, p, 0).xy);
            [branch] if (n < 1.0501 * max(k, l)) {
                float q = t8.SampleLevel(s8, p, 0).x; float4 b = t0.SampleLevel(s0, p, 0);
                float w = saturate(1 - (z - q) / g[64].y) * max(1 - d / (R * k), 0) + saturate(1 - (q - z) / g[64].y) * max(1 - d / (l * R), 0);
                w += 2 * sm(saturate((n - 0.95 * k) / (0.1 * k))) * sm(saturate((n - 0.95 * l) / (0.1 * l)));
                w *= min(length(sc * e), 1); W += w; S += w * b.rgb * b.a * 8;
            }
        }
        a = W / (inv + W); if (a != 0) o = S / max(W, 0);
    }
    return float4(sqrt(sqrt(o * 0.25)), a);
}
"""
FINAL = """// the game's edge smoothing (SMAA, last step) and its final pass (blend with the last frame, sRGB) in one: the second only read back what the first had just written
cbuffer b0_ : register(b0) { float4 a[36]; } cbuffer b2_ : register(b2) { float4 g[38]; }
SamplerState s0 : register(s0); SamplerState s1 : register(s1);
Texture2D t0 : register(t0); Texture2D t2 : register(t2); Texture2D t4 : register(t4); Texture2D t6 : register(t6); Texture2D t9 : register(t9); Texture2D t11 : register(t11);
struct O { float4 c : SV_Target0; float4 v : SV_Target1; float4 last : SV_Target2; };
O main(float4 pos : SV_Position, float2 uv : TEXCOORD0) {
    O o; float4 w; w.x = t6.SampleLevel(s0, uv + a[35].xy * float2(1, 0), 0).w; w.y = t6.SampleLevel(s0, uv + a[35].xy * float2(0, 1), 0).y; w.wz = t6.SampleLevel(s0, uv, 0).xz;
    float2 mv = t4.SampleLevel(s1, uv, 0).xy; float len = length(mv), l2 = len; float3 c;
    [branch] if (dot(w, 1) < 0.00001) c = t0.SampleLevel(s1, uv, 0).xyz;
    else {
        bool h = max(w.x, w.z) > max(w.y, w.w); float4 off = h ? float4(w.x, 0, w.z, 0) : float4(0, w.y, 0, w.w); float2 k = h ? w.xz : w.yw; k /= dot(k, 1);
        off = off * a[35].xyxy * float4(1, 1, -1, -1) + uv.xyxy; c = k.x * t0.SampleLevel(s0, off.xy, 0).xyz + k.y * t0.SampleLevel(s0, off.zw, 0).xyz;
        l2 = length(k.x * t4.SampleLevel(s0, off.xy, 0).xy + k.y * t4.SampleLevel(s0, off.zw, 0).xy);
    }
    o.c = float4(c, t9.SampleLevel(s0, uv, 0).w * g[37].x); o.v = l2;
    float4 p = t2.SampleLevel(s1, uv - mv, 0); float d = 0.004 - sqrt(abs(len - t11.SampleLevel(s1, uv, 0).x)), m = saturate(max(p.w, saturate(o.c.w)) * 4);
    m = saturate((d * 30 + 1) - (3 - 2 * m) * m * m) * 0.5; c = m * (p.xyz - c) + c;
    o.last = float4(c <= 0.0031308 ? c * 12.92 : pow(abs(c), 0.416667) * 1.055 - 0.055, 0); return o;
}
"""
CORNERS = """cbuffer c0:register(b0){float4 C0[36];} cbuffer c5:register(b5){float4 C5[64];}
SamplerState s0:register(s0),s1:register(s1),s2:register(s2);
Texture2D<float> D:register(t0); Texture2D N:register(t1); Texture2D Z:register(t2); Texture2D<float> H:register(t9);
static const float2 K[24] = {@KERNEL@}; // the game's own 24 directions, read from its shader
float lin(float d){ float4 c=d<0?float4(C0[24].xyz,-1):float4(C0[23].xyz,1); return max(c.x/(d*c.w*c.y+c.z),0); }
float4 main(float4 p:SV_Position,float2 u:TEXCOORD0,float3 ray:TEXCOORD1,float3 a:TEXCOORD2,float3 b:TEXCOORD3,float3 c:TEXCOORD4):SV_Target{
 float z=lin(D.SampleLevel(s0,u,0)); float2 n2=Z.SampleLevel(s2,u*C5[32].xy*0.015625,0).xy*2-1; n2=normalize(n2);
 float3 P=z*ray, n=normalize(N.SampleLevel(s1,u,0).xyz*2-1); float R=min(0.06/z,25/C5[32].x), s=0;
 [loop] for(int i=0;i<24;i++){ float2 o=K[i]-2*dot(K[i],n2)*n2;
  float2 t=o*R+u; float d=lin(H.SampleLevel(s0,t,0)); float3 v=d*(b*t.x+a+c*t.y)-P; float l2=dot(v,v), l=sqrt(l2); float m=min(2*l,1);
  s+= dot(n,v)>0.5*l ? 1-m*m : 0; }
 float r=1-s*(0.0416666667); return float4(r.xxx*r,1); }
"""
HALF = """Texture2D<float> D : register(t0); float main(float4 p : SV_Position) : SV_Target { return D.Load(int3(int2(p.xy) * 2, 0)); }
"""


def _kernel(text: str) -> str:
    """The 24 directions of the game's Standard corner shadows, from its own shader."""
    m = re.search(r"dcl_immediateConstantBuffer \{(.*?)\}\s*\n\s*dcl_const", text, re.S)
    rows = re.findall(r"\{\s*(-?[\d.]+), (-?[\d.]+), [-\d.]+, [-\d.]+\}", m[1] + "}") if m else []
    _must(len(rows) == 24, "directions")
    return ",".join(f"{{{x},{y}}}" for x, y in rows)


# hash of the game's shader: (role, target, source, defines, groups across and down as a share of the game's)
WHOLE = {
    0xEEB43FBF: ("light", "cs_5_0", BLUR, {"DIR": 0}, (1, 0.25)),
    0xAB8E1E13: ("light", "cs_5_0", BLUR, {"DIR": 1}, (0.0625, 2)),
    0xD5CC82D5: ("light", "cs_5_0", HDAO, {}, (1, 1)),
    0xFB59E613: ("light", "ps_5_0", MOTION, {}, (1, 1)),
    0x99E553E1: ("final", "ps_5_0", FINAL, {}, (1, 1)),
    0xDB736ED0: ("corners", "ps_5_0", CORNERS, {}, (1, 1)),
}


def _one(code: bytes) -> list[dict]:
    text = listing(code)
    soft, plain = "gather4_c_aoffimmi" in text and "ps_5_0" in text, "ps_5_0" in text and _is_plain_light(text)
    n = 0
    if soft or plain:
        n = number(code)
    elif len(code) < 40000:
        n = number(code)
        if n not in SMALL and n not in WHOLE:
            return []
    try:
        if n in WHOLE:
            role, target, source, defines, (x, y) = WHOLE[n]
            return [
                {
                    "of": n,
                    "role": role,
                    "code": compiled(source.replace("@KERNEL@", _kernel(text)) if "@KERNEL@" in source else source, target, **defines),
                    "x": x,
                    "y": y,
                    "cs": target[0] == "c",
                    "tiles": False,
                }
            ]
        edit = SMALL.get(n) or (shadow_light if soft else plain_light if plain else None)
        return [{"of": n, "role": "light", "code": compiled(convert(text, edit)), "x": 1, "y": 1, "cs": False, "tiles": soft}] if edit else []
    except (Odd, StopIteration, ValueError, KeyError, IndexError):
        return []


def from_game(exe: Path) -> list[dict]:
    """Our versions of all shaders that have the known shape."""
    with ThreadPoolExecutor() as pool:
        made = [x for xs in pool.map(_one, shaders(exe.parent)) for x in xs]
    if len(pair := [x for x in made if x["of"] in (0xEEB43FBF, 0xAB8E1E13)]) == 1:  # the two blurs hand a picture to each other: both or none
        made.remove(pair[0])
    if not any(x["tiles"] for x in made):
        return []  # another build of the game, or its files are packed: the rest of the patch works without
    for role, target, source, defines in (("depths1", "cs_5_0", DEPTHS, {"STEP": 1}), ("depths2", "cs_5_0", DEPTHS, {"STEP": 2}), ("half", "ps_5_0", HALF, {})):
        made.append({"of": 0, "role": role, "code": compiled(source, target, **defines), "x": 1, "y": 1, "cs": target[0] == "c", "tiles": False})
    return sorted(made, key=lambda x: (x["role"], x["of"]))


def write(folder: Path, made: list[dict]) -> None:
    """parts/own11.h of the patch. It holds changed copies of the game's shaders, so it never leaves this PC."""
    lines = [f"static const BYTE own_{i}[] = {{{','.join(map(str, x['code']))}}};" for i, x in enumerate(made)]
    lines += ["#define OWN11", "static Own own[] = {"]
    lines += [f'{{0x{x["of"]:08x}, "{x["role"]}", {int(x["cs"])}, {float(x["x"])}f, {float(x["y"])}f, {int(x["tiles"])}, own_{i}, sizeof own_{i}}},' for i, x in enumerate(made)] + ["};"]
    (folder / "parts").mkdir(exist_ok=True)
    (folder / "parts" / "own11.h").write_text("\n".join(lines) + "\n", "utf-8")
