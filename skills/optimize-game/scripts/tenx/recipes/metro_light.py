"""Metro Exodus Enhanced Edition: the bounced light is traced and filtered every second frame. In between, the finished light of the last frame is
carried along with the engine's own motion vectors.

Seven compute shaders of the light chain get "is it my turn?" in front: the frame number is y of constant register 4. In a resting frame the denoiser
runs HOLD below, the blur copies, the visibility filter keeps its history, and the others leave at once. Full frames work with half the frame number:
the checkerboard has to go on alternating, or half of the pixels would never get a ray. Always all seven, or the light flickers:
shaders.h only uses them while the game uses all seven steps. At Extreme quality one step is another shader; with other ray tracing settings than High it is
five of them, and nobody has looked at those."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .. import Fail, shader
from . import WRONG, Assembler, find, one, text_of

KEY = "light_half"
STEPS = {"pre": "8429dc58dd4daae3", "trace": "abbb9b1d0760ea1b", "light": "fe425a89b11d9179", "tac": "f5ceae1a32ab0641", "gap": "c43a53d7d8f501ce", "blur": "379237355f5df7f0", "vis": "3ad3680b482dc91a"}
OTHERS = {"2fc56a6c550198af": "light"}  # the same step at Extreme quality
WHICH = {**{h: step for step, h in STEPS.items()}, **OTHERS}
HASHES = tuple(WHICH)
ROLES = {h: list(STEPS).index(step) for h, step in WHICH.items()}  # in the order of a frame

# Ours, written from scratch against the textures and constants the game binds for its denoiser.
HOLD = r"""
cbuffer CB : register(b0) {
    float4 cHist : packoffset(c0);    // xy = 1 / size of the history, zw = its size
    float4 cOut : packoffset(c1);     // xy = 1 / size of the picture
    float4 cScale : packoffset(c2);   // zw = share of the history that is in use
    float4 cHistOfs : packoffset(c6); // xy = offset for reading the history
    row_major float4x4 mNdcToView : packoffset(c17);
    row_major float4x4 mViewToPrev : packoffset(c21);
};
SamplerState sLin : register(s6); SamplerState sPoint : register(s7);
Texture2D<float2> tMotion : register(t0); Texture2D<float> tDepth : register(t2); Texture2D<float> tHistZ : register(t3); // history: depth, and in its last 5 bits how many frames
Texture2D<half4> tHistSH : register(t5); Texture2D<half4> tHistB : register(t6);                                          // the light the blur finished last frame
RWTexture2D<float> uHistZ : register(u0); RWTexture2D<half4> uSH : register(u1); RWTexture2D<half4> uB : register(u2);

[numthreads(16, 16, 1)]
void main(uint2 pix : SV_DispatchThreadID)
{
    float2 uv = (float2(pix) + 0.5) * cOut.xy;
    float d = tDepth.Load(int3(pix, 0));
    float4 h = mul(mNdcToView, float4(uv.x * 2 - 1, -(uv.y * 2 - 1), d, 1));
    float vz = h.z / h.w;
    if (!(vz < 240)) { uHistZ[pix] = asfloat(asuint(vz) & ~31u); uB[pix] = half4(0, 0, 0, (half)vz); return; } // sky
    float pz = mul(mViewToPrev, float4(h.xyz / h.w, 1)).z;
    float2 p = uv + tMotion.Load(int3(pix, 0)), ps = saturate(p);
    bool off = any(ps != p);
    float2 f = saturate(p + cHistOfs.xy) * cHist.zw * cScale.zw - 0.5;
    int2 ip = int2(floor(f) + 0.5); float2 fr = frac(f);
    float4 g = tHistZ.GatherRed(sPoint, (float2(ip) + 1) * cHist.xy), ok, n = float4(asuint(g) & 31), sh, b; float cnt;
    [unroll] for (int k = 0; k < 4; k++) ok[k] = (!off && min(abs(g[k] - pz), abs(g[k] - vz)) / g[k] < 0.04) ? 1.0 : 0.0;
    [branch] if (all(ok == 1.0)) {
        sh = tHistSH.SampleLevel(sLin, cScale.zw * ps, 0); b = tHistB.SampleLevel(sLin, cScale.zw * ps, 0);
        cnt = lerp(lerp(n.w, n.z, fr.x), lerp(n.x, n.y, fr.x), fr.y);
    } else {
        int2 hi = int2(cHist.zw * cScale.zw + 0.5) - 1;
        float4 bw = float4((1 - fr.x) * (1 - fr.y), fr.x * (1 - fr.y), (1 - fr.x) * fr.y, fr.x * fr.y) * ok.wzxy; float s = dot(bw, 1.0);
        sh = 0; b = 0; cnt = 0;
        [branch] if (s > 1e-3) {
            [unroll] for (int i = 0; i < 4; i++) { int2 q = clamp(ip + int2(i & 1, i >> 1), 0, hi); sh += (float4)tHistSH.Load(int3(q, 0)) * bw[i]; b += (float4)tHistB.Load(int3(q, 0)) * bw[i]; }
            sh /= s; b /= s; cnt = dot(bw, n.wzxy) / s;
        } else { // freshly uncovered: 8 neighbours, the nearest in depth counts most. The count stays 0, so the next full frame replaces the guess at once
            static const int2 ring[8] = { int2(3, 1), int2(-1, 3), int2(-3, -1), int2(1, -3), int2(9, -4), int2(4, 9), int2(-9, 4), int2(-4, -9) };
            float sw = 0;
            [unroll] for (int j = 0; j < 8; j++) {
                int2 q = clamp(ip + ring[j], 0, hi); float gz = tHistZ.Load(int3(q, 0)), e = min(abs(gz - pz), abs(gz - vz)) / max(vz, 0.05), w = gz < 240 ? 1.0 / (e * e * 400.0 + 0.0025) : 0.0;
                sh += (float4)tHistSH.Load(int3(q, 0)) * w; b += (float4)tHistB.Load(int3(q, 0)) * w; sw += w;
            }
            float r = sw > 0 ? 1.0 / sw : 0.0; sh *= r; b *= r;
        }
    }
    uHistZ[pix] = asfloat((asuint(vz) & ~31u) | (uint)(min(cnt, 31.0) + 0.5)); uSH[pix] = (half4)sh; uB[pix] = (half4)b;
}
"""


def gate(s: str, rotate: bool = True, skip: bool = True) -> str:
    """The frame number in front of the game's own code."""
    if s.count("ret void") != 1 or "@dx.op.cbufferLoadLegacy.f32" not in s:
        raise Fail(WRONG)
    if rotate:
        m = find(r"(%\d+) = call %dx.types.CBufRet.f32 @dx.op.cbufferLoadLegacy.f32\(i32 59, %dx.types.Handle %\d+, i32 4\).*?\n  (%\d+) = extractvalue %dx.types.CBufRet.f32 \1, 1\n  (%\d+) = bitcast float \2 to i32", s)
        s = s[:m.start(3)] + m[3] + " = lshr i32 %lcFrame, 1" + s[m.end():]
    head = ("lcEntry:\n  %lcB = call %dx.types.Handle @dx.op.createHandle(i32 57, i8 2, i32 0, i32 0, i1 false)\n"
            "  %lcC = call %dx.types.CBufRet.f32 @dx.op.cbufferLoadLegacy.f32(i32 59, %dx.types.Handle %lcB, i32 4)\n"
            "  %lcF = extractvalue %dx.types.CBufRet.f32 %lcC, 1\n  %lcFrame = bitcast float %lcF to i32\n  %lcOdd = and i32 %lcFrame, 1\n  %lcSkip = icmp ne i32 %lcOdd, 0\n")
    if skip:
        head += "  br i1 %lcSkip, label %lcExit, label %0\n\n"
        s = s.replace("  ret void", "  br label %lcExit\nlcExit:\n  ret void")
    else:
        head += "  br label %0\n\n"
    m = find(r"define void @\w+\(\) \{\n", s)
    return s[:m.end()] + head + s[m.end():]


def instead(s: str, code: str) -> str:
    """In a resting frame `code` runs instead of nothing. It starts with a label and ends with a jump to lcExit."""
    label = code.split(":", 1)[0]
    return one(one(s, "label %lcExit, label %0", f"label %{label}, label %0"), "\nlcExit:\n", "\n" + code + "lcExit:\n")


def blur(s: str) -> str:
    def res(n, kind, reg):
        return f"  {n} = call %dx.types.Handle @dx.op.createHandle(i32 57, i8 {kind}, i32 {reg}, i32 {reg}, i1 false)\n"

    def load(n, h):
        return (f"  {n} = call %dx.types.ResRet.f16 @dx.op.textureLoad.f16(i32 66, %dx.types.Handle {h}, i32 0, i32 %lcX, i32 %lcY, i32 undef, i32 undef, i32 undef, i32 undef)\n"
                + "".join(f"  {n}{i} = extractvalue %dx.types.ResRet.f16 {n}, {i}\n" for i in range(4)))

    def store(n, h):
        return f"  call void @dx.op.textureStore.f16(i32 67, %dx.types.Handle {h}, i32 %lcX, i32 %lcY, i32 undef, half {n}0, half {n}1, half {n}2, half {n}3, i8 15)\n"
    return instead(gate(s), "lcCopy:\n" + res("%lcT3", 0, 3) + res("%lcT4", 0, 4) + res("%lcU0", 1, 0) + res("%lcU1", 1, 1)
                   + "  %lcX = call i32 @dx.op.threadId.i32(i32 93, i32 0)\n  %lcY = call i32 @dx.op.threadId.i32(i32 93, i32 1)\n"
                   + load("%lcA", "%lcT3") + load("%lcD", "%lcT4") + store("%lcA", "%lcU0") + store("%lcD", "%lcU1") + "  br label %lcExit\n")


def vis(s: str) -> str:
    """Rests by keeping its history where there is one: no count, no old sample mixed in."""
    s = gate(s, skip=False)
    m = find(r"\n  %324 = fptrunc float %323 to half[^\n]*", s)
    s = s[:m.end()] + "\n  %lcKeep = and i1 %lcSkip, %313\n  %lcW = select i1 %lcKeep, half 0xH0000, half %324" + s[m.end():]
    s, n = re.subn(r"(%36[345] = fmul (?:fast )?half %36[012], )%324", r"\1%lcW", s)
    m = find(r"\n  %420 = fmul (fast )?half %310, ", s)
    if n != 3 or "%313 = fcmp" not in s:
        raise Fail(WRONG)
    return s[:m.start()] + "\n  %lcN = select i1 %lcSkip, half 0xH0000, half %310" + m[0].replace("%310", "%lcN") + s[m.end():]


def hold(s: str, work: Path) -> str:
    """HOLD, compiled, then moved into the game's denoiser as a second way through it."""
    (work / "hold.hlsl").write_text(HOLD, "utf-8")
    shader._run([shader._tool("dxc"), "-nologo", "-T", "cs_6_5", "-E", "main", "-HV", "2018", "-enable-16bit-types", "-O3", "-Wno-conversion", "-Fo", str(work / "hold.cso"), str(work / "hold.hlsl")])
    mine = text_of(work / "hold.cso")
    s = gate(s)
    body = mine[find(r"define void @main\(\) \{\n", mine).end():]
    body = body[:body.index("\n}\n") + 1]
    body = re.sub(r"(?m)^; <label>:(\d+).*$", r"%\1:", body)
    body = re.sub(r"(?m)(, ![\w.]+ !\d+)+\s*(;.*)?$|\s+;.*$", "", body)
    body = re.sub(r"%(\d+)\b", lambda m: "%hEntry" if m[1] == "0" else f"%h{m[1]}", body)
    body = "hEntry:\n" + re.sub(r"(?m)^%(h\d+):", r"\1:", body).replace("  ret void", "  br label %lcExit")
    # Which entry of the game's lists a register is: textures by number, its two samplers begin at 6.
    body = re.sub(r"(createHandle\(i32 57, i8 )(\d), i32 \d+, i32 (\d+)", lambda m: f"{m[1]}{m[2]}, i32 {int(m[3]) - (6 if m[2] == '3' else 0)}, i32 {m[3]}", body)
    groups = {m[2]: m[1] for m in re.finditer(r"(?m)^attributes (#\d+) = (\{.*\})$", s)}
    theirs = {m[1]: m[2] for m in re.finditer(r"(?m)^attributes (#\d+) = (\{.*\})$", mine)}
    more = ""
    for m in re.finditer(r"(?m)^declare .*?(@[\w.]+)\(.*\) (#\d+)$", mine):
        if m[1] + "(" not in s:
            if theirs[m[2]] not in groups:
                raise Fail(WRONG)
            more += m[0].rsplit(" ", 1)[0] + " " + groups[theirs[m[2]]] + "\n\n"
    first = find(r"(?m)^; Function Attrs", s).start()
    return instead(s[:first] + more + s[first:], body)


def make(originals: Path, work: Path) -> dict[str, bytes]:
    asm, out = Assembler(work), {}
    for h, step in WHICH.items():
        if not (originals / f"{h}.dxbc").is_file():
            continue
        s = text_of(originals / f"{h}.dxbc")
        new = blur(s) if step == "blur" else vis(s) if step == "vis" else hold(s, work) if step == "tac" else gate(s, rotate=step != "gap")
        out[h] = asm.build(f"{step}-{h[:4]}", new, s)
    return out
