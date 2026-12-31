"""calls.inc for templates/door: written from Microsoft's own d3d12.h, so that no function is copied by hand. A stand-in for command lists, wrappers for queue, device and
pipeline library, and the helper thread's side: every call that can be written down is, with everything its pointers point at."""
from __future__ import annotations

import re
from pathlib import Path

KIND = {"L": ("ID3D12GraphicsCommandList7", 0), "Q": ("ID3D12CommandQueue", 100), "P": ("ID3D12PipelineLibrary1", 112), "D": ("ID3D12Device8", 128)}  # name, first number
SKIP = {"QueryInterface", "AddRef", "Release", "GetPrivateData", "SetPrivateData", "SetPrivateDataInterface", "SetName", "GetDevice", "GetType", "GetNodeCount", "GetDescriptorHandleIncrementSize", "GetDeviceRemovedReason"}
BY_HAND = ("L_Reset", "L_BuildRaytracingAccelerationStructure", "Q_ExecuteCommandLists")  # hand.h
NOW = {"Close"}  # wakes the helper at once
# instead of the plain call
REPL = {
    "L_Dispatch": "GRAB(c, ThreadGroupCountX, ThreadGroupCountY, ThreadGroupCountZ, NULL, 0); DO(1) LVT(c)->Dispatch(c->real, ThreadGroupCountX, ThreadGroupCountY, ThreadGroupCountZ); GRABBED(c)",
    "L_DrawInstanced": "DO(0) LVT(c)->DrawInstanced(c->real, VertexCountPerInstance, InstanceCount, StartVertexLocation, StartInstanceLocation)",
    "L_DrawIndexedInstanced": "DO(0) LVT(c)->DrawIndexedInstanced(c->real, IndexCountPerInstance, InstanceCount, StartIndexLocation, BaseVertexLocation, StartInstanceLocation)",
    "L_ExecuteIndirect": "GRAB(c, 0, 0, 0, pArgumentBuffer, ArgumentBufferOffset); DO(3) LVT(c)->ExecuteIndirect(c->real, pCommandSignature, MaxCommandCount, pArgumentBuffer, ArgumentBufferOffset, pCountBuffer, CountBufferOffset); GRABBED(c)",
    "L_DispatchRays": "DO(2) LVT(c)->DispatchRays(c->real, pDesc)",
    "L_BuildRaytracingAccelerationStructure": "if (pDesc->Inputs.Type != D3D12_RAYTRACING_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL || !left_out(c, 5)) LVT(c)->BuildRaytracingAccelerationStructure(c->real, pDesc, NumPostbuildInfoDescs, pPostbuildInfoDescs)",
    "L_SetPipelineState": "LVT(c)->SetPipelineState(c->real, twin_of(pPipelineState))",
    "L_Reset": "LVT(c)->Reset(c->real, pAllocator, twin_of(pInitialState))",
    "L_ResourceBarrier": "if (!barriers_left_out(c, NumBarriers, pBarriers)) LVT(c)->ResourceBarrier(c->real, NumBarriers, pBarriers)",
    "L_ExecuteBundle": "LVT(c)->ExecuteBundle(c->real, ours((void *)pCommandList) ? (ID3D12GraphicsCommandList *)CTX(pCommandList)->real : pCommandList)",
    "L_CopyBufferRegion": "copy_buffer(c, c->real, pDstBuffer, DstOffset, pSrcBuffer, SrcOffset, NumBytes)",
    "Q_ExecuteCommandLists": "execute_lists(c, o, NumCommandLists, ppCommandLists)",
}
# What a pointer points at: argument -> how many. Methods with other pointers wait for the helper and call directly.
COUNT = {
    "RSSetViewports": {"pViewports": "NumViewports"}, "RSSetScissorRects": {"pRects": "NumRects"}, "OMSetBlendFactor": {"BlendFactor": "4"}, "ResourceBarrier": {"pBarriers": "NumBarriers"},
    "SetDescriptorHeaps": {"ppDescriptorHeaps": "NumDescriptorHeaps"}, "SetComputeRoot32BitConstants": {"pSrcData": "Num32BitValuesToSet"}, "SetGraphicsRoot32BitConstants": {"pSrcData": "Num32BitValuesToSet"},
    "IASetIndexBuffer": {"pView": "1"}, "IASetVertexBuffers": {"pViews": "NumViews"}, "CopyTextureRegion": {"pDst": "1", "pSrc": "1", "pSrcBox": "1"}, "ClearDepthStencilView": {"pRects": "NumRects"},
    "ClearRenderTargetView": {"ColorRGBA": "4", "pRects": "NumRects"}, "ClearUnorderedAccessViewUint": {"Values": "4", "pRects": "NumRects"}, "ClearUnorderedAccessViewFloat": {"Values": "4", "pRects": "NumRects"},
    "DispatchRays": {"pDesc": "1"}, "OMSetRenderTargets": {"pRenderTargetDescriptors": "NumRenderTargetDescriptors", "pDepthStencilDescriptor": "1"}, "DiscardResource": {"pRegion": "1"}}
VIEW = {("ClearDepthStencilView", "DepthStencilView"): 3, ("ClearRenderTargetView", "RenderTargetView"): 2, ("ClearUnorderedAccessViewUint", "ViewCPUHandle"): 0, ("ClearUnorderedAccessViewFloat", "ViewCPUHandle"): 0}
GUARD = {"DiscardResource": "!pRegion || !pRegion->NumRects", "OMSetRenderTargets": "NumRenderTargetDescriptors <= 8 && (!RTsSingleHandleToDescriptorRange || NumRenderTargetDescriptors <= 1)"}


def _methods(header: str, cls: str):
    m = re.search(r"typedef struct " + cls + r"Vtbl\s*\{(.*?)\} " + cls + "Vtbl;", header, re.S)[1]
    m = re.sub(r"#if !defined\(_WIN32\) \|\| defined\(_MSC_VER\).*?#else(.*?)#endif", "", m, flags=re.S)
    for x in re.finditer(r"\n\s*([\w ]+?)\s*\( STDMETHODCALLTYPE \*(\w+) \)\((.*?)\);", m, re.S):
        args = re.sub(r"/\*.*?\*/|_(?:In|Out|Inout|COM_Outptr|Field|Always)\w*(?:\([^()]*(?:\([^()]*\)[^()]*)*\))?|__\w+(?:\([^()]*\))?", "", x[3])
        a = [re.sub(r"\s+", " ", q).strip() for q in args.split(",")][1:]
        yield x[1].replace("DECLSPEC_XFGVIRT", "").strip(), x[2], [re.match(r"(.*?)(\w+)\s*((?:\[\s*\d*\s*\])?)$", q).groups() for q in a if q]


def _pointer(ty: str, arr: str) -> bool:
    ty = ty.strip()
    return bool(arr) or (ty.endswith("*") and not re.match(r"ID3D12\w+ ?\*$", ty))


def _always(k: str, name: str) -> bool:
    """Needed without the lab as well."""
    return k in "DP" and (name.startswith("CreateCommand") or name in ("CreateComputePipelineState", "LoadComputePipeline", "CreatePipelineLibrary"))


def _body(k: str, cls: str, ret: str, name: str, p: list, tag: str, base: int, own: set, after: set) -> list[str]:
    c, me = "".join(f", {n}" for _, n, _ in p), "c->real" if k == "L" else "o"
    call = REPL.get(tag) or (f"LVT(c)->{name}(c->real{c})" if k == "L" else f"(({cls}Vtbl *)c->was)->{name}(o{c})")
    r = [f"    {'HRESULT r;' if ret == 'HRESULT' else ''} SEE(count({base} + offsetof({cls}Vtbl, {name}) / 8, {f'before_{tag}(c, {me}{c})' if tag in own else '0'});)",
         f"    {'r = ' if ret == 'HRESULT' else ''}{call};"]
    if tag in after:
        x = f"after_{tag}(c, {me}{c}{', r' if ret == 'HRESULT' else ''});"
        r.append(f"    {x if _always(k, name) else f'SEE({x})'}")
    return r + (["    return r;"] if ret == "HRESULT" else []) + ["}"]


def write(header: str, sources: str) -> str:
    """header: the text of d3d12.h. sources: door.c with its headers, to see which calls it wants to know about."""
    own = set(re.findall(r"\bbefore_(\w+)\(", sources)) | {"L_" + n for n in re.findall(r"\bROOT\((Set\w+),", sources)}
    after = set(re.findall(r"\bafter_(\w+)\(", sources))
    o, names, ops, tail = ["/* made by scripts/tenx/door_calls.py */"], [], [], []
    for k, (cls, base) in KIND.items():
        hooks = []
        for ret, name, p in _methods(header, cls):
            p = [(ty.strip(), n, arr) for ty, n, arr in p]
            tag, ps, c = f"{k}_{name}", "".join(f", {ty} {n}{arr}" for ty, n, arr in p), "".join(f", {n}" for _, n, _ in p)
            if k == "L" and name in SKIP and name not in ("QueryInterface", "Release"):
                o.append(f"static {ret} STDMETHODCALLTYPE L_{name}({cls} *o{ps}) {{ Ctx *c = CTX(o); return LVT(c)->{name}(c->real{c}); }}")
                hooks.append((name, tag))
                continue
            if name in SKIP or ret not in ("void", "HRESULT"):
                continue
            names.append((base, cls, name, k))
            hooks.append((name, tag))
            if k in "DP":
                first = ""
                if name.startswith("CreateCommandList"):  # its allocator may still be in use by a list whose Close is only written down
                    first = " caller = _ReturnAddress(); if (on_main()) drain();" + (" else wait_done(*al_of(pCommandAllocator, 0));" if name == "CreateCommandList" else "")
                if not _always(k, name):
                    o.append("#ifdef DOOR_LAB")
                o += [f"static {ret} STDMETHODCALLTYPE {tag}({cls} *o{ps}) {{\n    Ctx *c = CTX(o);{first}", *_body(k, cls, ret, name, p, tag, base, own, after)]
                if not _always(k, name):
                    o.append("#endif")
                continue
            o += [f"static {ret} real_{tag}(Ctx *c{', ' + cls + ' *o' if k == 'Q' else ''}{ps}) {{", *_body(k, cls, ret, name, p, tag, base, own, after)]
            if tag not in BY_HAND:
                _noted(o, ops, tail, k, cls, ret, name, p, ps, c)
        if k == "L":
            o.append(f"static ULONG STDMETHODCALLTYPE L_Release({cls} *o); static HRESULT STDMETHODCALLTYPE L_QueryInterface({cls} *o, REFIID i, void **p); static HRESULT STDMETHODCALLTYPE L_Reset({cls} *o, ID3D12CommandAllocator *a, ID3D12PipelineState *s);\n"
                     f"static void STDMETHODCALLTYPE L_BuildRaytracingAccelerationStructure({cls} *o, const D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC *d, UINT n, const D3D12_RAYTRACING_ACCELERATION_STRUCTURE_POSTBUILD_INFO_DESC *p);")
            hooks += [("QueryInterface", "L_QueryInterface"), ("Release", "L_Release")]
        if k == "Q":
            o.append("static void STDMETHODCALLTYPE Q_ExecuteCommandLists(ID3D12CommandQueue *o, UINT NumCommandLists, ID3D12CommandList *const *ppCommandLists);")
        o.append(f"static void hook_{k}(void **vt, int have) {{ (void)have;")
        for name, tag in hooks:
            x = f"if (offsetof({cls}Vtbl, {name}) / 8 < have) vt[offsetof({cls}Vtbl, {name}) / 8] = (void *){tag};"
            o.append(f"    {x if k in 'LQ' or _always(k, name) else f'SEE({x})'}")
        o.append("}")
    o.append(f"enum {{ OP_RESET = {len(ops) + 1}, OP_BUILD, OP_EXEC }};\nstatic void run_op(Note *n) {{ Ctx *c = n->c; switch (n->op) {{")
    o += [*tail, "    } }", "#ifdef DOOR_LAB", "static const struct { int id; const char *name; } NAMES[] = {"]
    o += [f'    {{{b} + offsetof({c}Vtbl, {n}) / 8, "{k}.{n}"}},' for b, c, n, k in names] + ["};", "#endif"]
    return "\n".join(o) + "\n"


def _noted(o: list, ops: list, tail: list, k: str, cls: str, ret: str, name: str, p: list, ps: str, c: str) -> None:
    """The game's side of one call: on the main thread it is only written down, anywhere else it is made."""
    tag, back, obj = f"{k}_{name}", "return " if ret == "HRESULT" else "", ", o" if k == "Q" else ""
    ptr, cnt = [(ty, n, arr) for ty, n, arr in p if _pointer(ty, arr)], COUNT.get(name, {}) if k == "L" else {}
    o.append(f"static {ret} STDMETHODCALLTYPE {tag}({cls} *o{ps}) {{\n    Ctx *c = CTX(o);")
    if not all(n in cnt for _, n, _ in ptr) or (k == "Q" and name not in ("Signal", "Wait")):
        o.append(f"    {'if (on_main()) drain(); else wait_done(c->seq);' if name not in ('GetTimestampFrequency', 'GetClockCalibration') else ''}\n    {back}real_{tag}(c{obj}{c});\n}}")
        return
    ops.append(tag)
    op, guard, fields, el = len(ops), GUARD.get(name), [], {}
    for ty, n, arr in p:
        if _pointer(ty, arr):
            el[n] = ("UINT" if name.endswith("32BitConstants") else re.sub(r"^const ", "", ty) if arr else re.sub(r"^const ", "", ty[:-1].strip())).replace("*const", "*")
            fields.append(f"{el[n]} *{n};")
        else:
            fields.append(f"{ty} {n};")
    struct = f"struct A_{tag} {{ {'ID3D12CommandQueue *o; ' if k == 'Q' else ''}{' '.join(fields)} {'int none;' if not fields else ''} }} *A"
    o.append(f"    if ({'noted(c)' if k == 'L' else 'threaded && !gave_up && on_main()'}) {{ {f'if ({guard}) {{' if guard else ''}")
    o.append(f"        {struct}; size_t z = (sizeof *A + 7) & ~7ull;")
    o += [f"        size_t z_{n} = z; if ({n}) z += ((size_t){cnt[n]} * sizeof({el[n]}) + 7) & ~7ull;" for _, n, _ in ptr]
    if any((name, n) in VIEW for _, n, _ in p) or name == "OMSetRenderTargets":
        o.append(f"        if (!snaps_ready(c)) {{ drain(); real_{tag}(c{c}); return; }}")
    o.append(f"        A = note(c, {op}, z); {'A->o = o; ' if k == 'Q' else ''}" + " ".join(f"A->{n} = snap({VIEW[name, n]}, {n});" if (name, n) in VIEW else f"A->{n} = {n};" for ty, n, arr in p if not _pointer(ty, arr)))
    for _, n, _ in ptr:
        o.append(f"        A->{n} = {n} ? ({el[n]} *)((BYTE *)A + z_{n}) : NULL; if ({n}) "
                 + (f"for (UINT i = 0; i < {cnt[n]}; i++) A->{n}[i] = snap({2 if 'Render' in n else 3}, {n}[i]);" if name == "OMSetRenderTargets" else f"memcpy(A->{n}, {n}, (size_t){cnt[n]} * sizeof({el[n]}));"))
    o.append(f"        sent(A, {int(name in NOW or k == 'Q')}); return{' S_OK' if ret == 'HRESULT' else ''};\n    {'} drain(); ' if guard else ''}}}")
    if k == "Q":
        o.append("    if (on_main()) drain(); else wait_done(c->seq);")
    o.append(f"    {back}real_{tag}(c{obj}{c});\n}}")
    call = f"real_{tag}(c{', A->o' if k == 'Q' else ''}{''.join(f', A->{n}' for _, n, _ in p)})"
    tail.append(f"    case {op}: {{ {struct} = (void *)(n + 1); (void)A; " + (f'HRESULT r = {call}; if (FAILED(r)) say("{tag} failed on the helper: %08lx", r);' if ret == "HRESULT" else call + ";") + " return; }")


def find_header(include: str) -> Path:
    from . import Fail
    for x in include.split(";"):
        if (p := Path(x) / "d3d12.h").is_file():
            return p
    raise Fail("d3d12.h is not here. It comes with the Windows SDK, part of the C++ build tools (ask the user first).")
