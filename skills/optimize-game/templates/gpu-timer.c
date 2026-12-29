/* A stopwatch for every graphics step of @GAME@ (Direct3D 12), made with 10xfps. Loaded as @PROXY@.dll from the game's folder.
 *
 * It writes a GPU timestamp each time the work changes (new shader, new render target, copy, ray tracing build, DLSS), so the steps
 * of a queue add up to its real busy time. It also saves the game's shaders, and loads yours in their place. In the lab it can leave steps
 * out and swap shaders while the game runs, on one side of a flip only.
 * Settings: @NAME@.ini   Log: @NAME@.log (next to the exe)   Result: gpu-steps.txt in the ini's `out` folder. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include "tenx.h"
#include <initguid.h>
#include <d3d12.h>
#include <dxgi1_6.h>
#include <intrin.h>
#include <stddef.h>
#ifndef TENX_LAB
#include "exports.h" /* passes every call on to the real @PROXY@.dll */
#endif

static char out[MAX_PATH], swap_in[MAX_PATH];
static int timing, dumping, fine;
#ifdef TENX_LAB
static void lab_frame(int source);
#endif

static double now_s(void) {
    static LARGE_INTEGER f, t0; LARGE_INTEGER t;
    if (!f.QuadPart) { QueryPerformanceFrequency(&f); QueryPerformanceCounter(&t0); }
    QueryPerformanceCounter(&t);
    return (double)(t.QuadPart - t0.QuadPart) / f.QuadPart;
}

/* ---- hooks ---- */

/* COM objects share a table of functions per class. Several classes can exist, so the originals are kept per table. */
typedef struct { void **vt; void *orig[96], *first[96]; } Table; /* first: as it was before anybody hooked on top of us */
static Table tables[32];
static volatile LONG ntables;
static CRITICAL_SECTION lock;

static void **orig(void *obj) {
    void **vt = *(void ***)obj;
    for (int i = 0; i < ntables; i++) if (tables[i].vt == vt) return tables[i].orig;
    return vt;
}
static void **first(void *obj) {
    void **vt = *(void ***)obj;
    for (int i = 0; i < ntables; i++) if (tables[i].vt == vt) return tables[i].first;
    return vt;
}
static int same_module(void *a, void *b) {
    HMODULE x = NULL, y = NULL; DWORD f = GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT;
    return GetModuleHandleExA(f, (LPCSTR)a, &x) && GetModuleHandleExA(f, (LPCSTR)b, &y) && x == y;
}
typedef struct { int at; void *mine; } Hook;
static void hook_object(const char *what, void *obj, const Hook *h, int n, int size) {
    void **vt = *(void ***)obj; DWORD old; int i = 0;
    EnterCriticalSection(&lock);
    while (i < ntables && tables[i].vt != vt) i++;
    /* A known table can still be new: after a trial device, games unload Direct3D and it returns at the same address, with its own functions in it.
     * Somebody else's function there means a hook on top of ours: hooking that again would make the two call each other until the stack is full. */
    if (i < 32 && (i == ntables || (vt[h[0].at] != h[0].mine && same_module(vt[h[0].at], vt)))) {
        if (VirtualProtect(vt, size * sizeof *vt, PAGE_READWRITE, &old)) {
            memcpy(tables[i].orig, vt, size * sizeof *vt);
            for (int k = 0; k < size; k++) if (i == ntables || same_module(vt[k], vt)) tables[i].first[k] = vt[k];
            tables[i].vt = vt;
            if (i == ntables) InterlockedIncrement(&ntables);
            for (int k = 0; k < n; k++) if (h[k].at < size) vt[h[k].at] = h[k].mine;
            VirtualProtect(vt, size * sizeof *vt, old, &old);
            say("%s: listening (%d functions)", what, size);
        } else say("%s: NOT listening", what);
    }
    LeaveCriticalSection(&lock);
}
#define SLOT(T, F) ((int)(offsetof(T##Vtbl, F) / sizeof(void *)))
#define REAL(T, F, obj) ((T##Vtbl *)orig(obj))->F
typedef ID3D12GraphicsCommandList6 GCL;
typedef ID3D12GraphicsCommandList6Vtbl GCLVtbl;

/* ---- what is known about pipelines, render targets and lists ---- */

static unsigned spot(uintptr_t p, unsigned n) { return (unsigned)((p >> 4) * 2654435761u >> 3) % n; }
#define TABLE_AT(NAME, TYPE, ARRAY, N, FIELD, KEYTYPE)                                         \
    static TYPE *NAME(KEYTYPE p, int make) {                                                   \
        unsigned i = spot((uintptr_t)p, N);                                                    \
        for (int k = 0; k < N && p; k++, i = (i + 1) % N) {                                    \
            if (ARRAY[i].FIELD == p) return &ARRAY[i];                                         \
            if (!ARRAY[i].FIELD) { if (!make) return NULL; ARRAY[i].FIELD = p; return &ARRAY[i]; } \
        }                                                                                      \
        return NULL;                                                                           \
    }
typedef struct { void *pso; int compute; uint64_t cs, vs, ps; char from[24]; int asked, skip, stream; void *desc, *swapped; } Pso;
static Pso psos[65536];
TABLE_AT(pso_at, Pso, psos, 65536, pso, void *)
typedef struct { SIZE_T at; int w, h, fmt; } View;
static View views[16384];
TABLE_AT(view_at, View, views, 16384, at, SIZE_T)

enum { K_NONE, K_DRAW, K_COMPUTE, K_COPY, K_CLEAR, K_BUILD, K_RAYS, K_DLSS };
static const char *KIND[] = {"", "draw", "compute", "copy", "clear", "rt-build", "rays", "upscale"};
#define SEGS 1024
#define RECS 384
typedef struct { int kind, n, npso, x, y, z; void *pso[4]; int uses[4]; int w, h, fmt, dfmt, nrt, vx, vy, vw, vh, pad; double tris; } Seg;
typedef struct { volatile LONG used; int base, nq, queue, frame, sent, side, mark; Seg seg[SEGS]; } Rec;
typedef struct { void *list; int type; Rec *rec; void *pso; int open, w, h, fmt, dfmt, nrt, vx, vy, vw, vh, rt_new, inside; } List;
static Rec *recs;
static List lists[8192];
TABLE_AT(list_find, List, lists, 8192, list, void *)
static List *list_at(void *p, int make) {
    List *s;
    if (!make) return list_find(p, 0);
    EnterCriticalSection(&lock); s = list_find(p, 1); LeaveCriticalSection(&lock);
    return s;
}

static ID3D12Device *gpu; static ID3D12QueryHeap *heap; static ID3D12Resource *back; static volatile uint64_t *stamps;
static double freq[2]; static volatile LONG frame, dropped, cut, mark; /* mark = the experiment the numbers belong to */

static void gpu_start(ID3D12Device *d) {
    D3D12_QUERY_HEAP_DESC q = {D3D12_QUERY_HEAP_TYPE_TIMESTAMP, RECS * SEGS, 0};
    D3D12_HEAP_PROPERTIES hp = {D3D12_HEAP_TYPE_READBACK};
    D3D12_RESOURCE_DESC r = {D3D12_RESOURCE_DIMENSION_BUFFER, 0, RECS * SEGS * 8ull, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR};
    EnterCriticalSection(&lock);
    if (gpu != d) {
        gpu = d; heap = NULL;
        if (FAILED(ID3D12Device_CreateQueryHeap(d, &q, &IID_ID3D12QueryHeap, (void **)&heap)) ||
            FAILED(ID3D12Device_CreateCommittedResource(d, &hp, 0, &r, D3D12_RESOURCE_STATE_COPY_DEST, NULL, &IID_ID3D12Resource, (void **)&back)) ||
            FAILED(ID3D12Resource_Map(back, 0, NULL, (void **)&stamps))) { heap = NULL; say("no timestamps on this device"); }
        else {
            ID3D12Device_AddRef(d);
            memset((void *)stamps, 0, RECS * SEGS * 8);
            for (int i = 0; i < RECS; i++) { recs[i].used = 0; recs[i].base = i * SEGS; }
            say("timing on device %p", d);
        }
    }
    LeaveCriticalSection(&lock);
}

static void rec_free(Rec *r) { memset((void *)(stamps + r->base), 0, SEGS * 8); r->nq = 0; r->sent = 0; InterlockedExchange(&r->used, 0); }

static void list_open(void *l, void *pso) {
    static volatile LONG next;
    List *s = list_at(l, 1);
    if (!s) return;
    if (!s->type) s->type = 1 + ID3D12GraphicsCommandList_GetType((ID3D12GraphicsCommandList *)l);
    if (s->rec && !s->rec->sent) rec_free(s->rec);
    s->rec = NULL; s->pso = pso; s->open = 0; s->rt_new = 1; s->w = s->h = s->fmt = s->dfmt = s->nrt = s->vx = s->vy = s->vw = s->vh = s->inside = 0;
    if (!heap || (s->type != 1 + D3D12_COMMAND_LIST_TYPE_DIRECT && s->type != 1 + D3D12_COMMAND_LIST_TYPE_COMPUTE)) return;
    for (int k = 0; k < RECS; k++) {
        Rec *r = &recs[(unsigned)InterlockedIncrement(&next) % RECS];
        if (!InterlockedCompareExchange(&r->used, 1, 0)) { r->nq = 0; r->sent = 0; s->rec = r; return; }
    }
    InterlockedIncrement(&dropped);
}

static void stamp(void *l, Rec *r) { REAL(GCL, EndQuery, l)((GCL *)l, heap, D3D12_QUERY_TYPE_TIMESTAMP, r->base + r->nq); }

/* ---- "what if this step were free?": steps the lab leaves out on one side ----
 * A step is named by its shader's hash, by a part of its name, or by the size of what it draws into (4096x4096, or 4096x4096@0,2048). */
static const char *name_of(void *pso);
static char skips[8][64]; static volatile LONG nskips, skipping, skip_list = 1, took_effect; /* how often a step was left out or a shader swapped */
/* What a skip means, worked out once when it is set: this is asked for every single draw. */
typedef struct { int n, w, h, x, y, rt, kind; } Skip;
static Skip skip_at[8];
static void skip_add(const char *what) {
    Skip k = {0}; const char *c = strchr(what, ',');
    if (nskips >= 8) return;
    snprintf(skips[nskips], sizeof skips[0], "%s", what);
    k.n = sscanf(what, "%dx%d@%d,%d", &k.w, &k.h, &k.x, &k.y); k.rt = k.kind = -1;
    if (k.n == 2 && c && !strcmp(c, ",depthonly")) k.rt = 0;
    else if (k.n == 2 && c && sscanf(c, ",%dtarget", &k.rt) != 1) k.rt = -1;
    if (k.n != 2 && k.n != 4) k.n = 0;
    for (int i = 0; i < (int)(sizeof KIND / sizeof KIND[0]); i++) if (KIND[i] && !strcmp(what, KIND[i])) k.kind = i;
    skip_at[nskips] = k; nskips++;
}
static int left_out(List *s, int kind) {
    Pso *p;
    if (!skipping || !s || s->inside || (kind != K_DRAW && kind != K_COMPUTE && kind != K_RAYS && kind != K_DLSS)) return 0;
    p = kind == K_DLSS ? NULL : pso_at(s->pso, 0);
    if (p && p->asked != skip_list) {
        const char *n = name_of(s->pso); char h[60]; int hit = 0;
        snprintf(h, sizeof h, "%016llx %016llx %016llx", p->cs, p->ps, p->vs);
        for (int i = 0; i < nskips; i++) hit |= strstr(h, skips[i]) || (n && strstr(n, skips[i]));
        p->skip = hit; p->asked = skip_list;
    }
    if (p && p->skip) return 1;
    for (int i = 0; i < nskips; i++) {
        const Skip *k = &skip_at[i];
        if (k->rt >= 0 && s->nrt != k->rt) continue; /* as the price list writes it: "1472x832, 4 targets" */
        if (k->kind == kind) return 1; /* "upscale", "rays" */
        if (kind == K_DRAW && k->n && s->w == k->w && s->h == k->h && (k->n == 2 || (s->vx == k->x && s->vy == k->y))) return 1;
    }
    return 0;
}

/* Every hook below calls this: "the next command is of this kind". A new step starts when the work changes. 1 = leave the command out. */
static int step(void *l, int kind, int x, int y, int z, double tris) {
    List *s = list_at(l, 0); Rec *r = s ? s->rec : NULL; Seg *g; void *p; int same;
    if (left_out(s, kind)) { InterlockedIncrement(&took_effect); return 1; }
    if (!r || s->inside) return 0;
    p = kind == K_DRAW || kind == K_COMPUTE || kind == K_RAYS ? s->pso : NULL;
    g = r->nq ? &r->seg[r->nq - 1] : NULL;
    same = g && s->open == kind && kind != K_DLSS && !(kind == K_DRAW && s->rt_new) && !((kind == K_COMPUTE || fine) && g->pso[0] != p);
    if (!same) {
        if (r->nq >= SEGS - 2) { InterlockedIncrement(&cut); return 0; } /* the rest counts towards the last step */
        stamp(l, r);
        g = &r->seg[r->nq++];
        memset(g, 0, sizeof *g);
        g->kind = kind; g->x = x; g->y = y; g->z = z;
        if (kind == K_DRAW) { g->w = s->w; g->h = s->h; g->fmt = s->fmt; g->dfmt = s->dfmt; g->nrt = s->nrt; g->vx = s->vx; g->vy = s->vy; g->vw = s->vw; g->vh = s->vh; s->rt_new = 0; }
        s->open = kind;
    }
    g->n++; g->tris += tris;
    if (p) {
        int i = 0;
        while (i < g->npso && g->pso[i] != p) i++;
        if (i < g->npso) g->uses[i]++;
        else if (i < 4) { g->pso[i] = p; g->uses[i] = 1; g->npso++; }
    }
    return 0;
}

/* ---- the list's functions ---- */

static volatile LONG swapping; /* 1 = your shaders run, 0 = the game's */
static ID3D12PipelineState *variant(ID3D12PipelineState *p) {
    Pso *q = swapping ? pso_at(p, 0) : NULL;
    if (!q || !q->swapped) return p;
    InterlockedIncrement(&took_effect);
    return (ID3D12PipelineState *)q->swapped;
}

static HRESULT STDMETHODCALLTYPE l_Close(GCL *l) {
    List *s = list_at(l, 0); Rec *r = s ? s->rec : NULL;
    if (r && r->nq) {
        stamp(l, r);
        r->nq++;
        REAL(GCL, ResolveQueryData, l)(l, heap, D3D12_QUERY_TYPE_TIMESTAMP, r->base, r->nq, back, r->base * 8ull);
    }
    return REAL(GCL, Close, l)(l);
}
static HRESULT STDMETHODCALLTYPE l_Reset(GCL *l, ID3D12CommandAllocator *a, ID3D12PipelineState *p) {
    HRESULT r = REAL(GCL, Reset, l)(l, a, variant(p));
    if (SUCCEEDED(r)) list_open(l, p);
    return r;
}
static void STDMETHODCALLTYPE l_SetPipelineState(GCL *l, ID3D12PipelineState *p) {
    List *s = list_at(l, 0);
    if (s) s->pso = p; /* timed under the original's name, whichever of the two runs */
    REAL(GCL, SetPipelineState, l)(l, variant(p));
}
static void STDMETHODCALLTYPE l_SetPipelineState1(GCL *l, ID3D12StateObject *p) {
    List *s = list_at(l, 0);
    if (s) s->pso = p;
    REAL(GCL, SetPipelineState1, l)(l, p);
}
static void STDMETHODCALLTYPE l_DrawInstanced(GCL *l, UINT a, UINT b, UINT c, UINT d) { if (step(l, K_DRAW, 0, 0, 0, a / 3.0 * b)) return; REAL(GCL, DrawInstanced, l)(l, a, b, c, d); }
static void STDMETHODCALLTYPE l_DrawIndexedInstanced(GCL *l, UINT a, UINT b, UINT c, INT d, UINT e) { if (step(l, K_DRAW, 0, 0, 0, a / 3.0 * b)) return; REAL(GCL, DrawIndexedInstanced, l)(l, a, b, c, d, e); }
static void STDMETHODCALLTYPE l_DispatchMesh(GCL *l, UINT x, UINT y, UINT z) { if (step(l, K_DRAW, 0, 0, 0, 0)) return; REAL(GCL, DispatchMesh, l)(l, x, y, z); }
static void STDMETHODCALLTYPE l_Dispatch(GCL *l, UINT x, UINT y, UINT z) { if (step(l, K_COMPUTE, x, y, z, 0)) return; REAL(GCL, Dispatch, l)(l, x, y, z); }
static void STDMETHODCALLTYPE l_DispatchRays(GCL *l, const D3D12_DISPATCH_RAYS_DESC *d) { if (step(l, K_RAYS, d->Width, d->Height, d->Depth, 0)) return; REAL(GCL, DispatchRays, l)(l, d); }
static void STDMETHODCALLTYPE l_ExecuteIndirect(GCL *l, ID3D12CommandSignature *s, UINT n, ID3D12Resource *a, UINT64 o, ID3D12Resource *c, UINT64 co) {
    List *t = list_at(l, 0); Pso *p = t ? pso_at(t->pso, 0) : NULL;
    if (step(l, p && p->compute ? K_COMPUTE : K_DRAW, -1, -1, -1, 0)) return;
    REAL(GCL, ExecuteIndirect, l)(l, s, n, a, o, c, co);
}
static void STDMETHODCALLTYPE l_CopyBufferRegion(GCL *l, ID3D12Resource *d, UINT64 a, ID3D12Resource *s, UINT64 b, UINT64 n) { step(l, K_COPY, 0, 0, 0, 0); REAL(GCL, CopyBufferRegion, l)(l, d, a, s, b, n); }
static void STDMETHODCALLTYPE l_CopyTextureRegion(GCL *l, const D3D12_TEXTURE_COPY_LOCATION *d, UINT x, UINT y, UINT z, const D3D12_TEXTURE_COPY_LOCATION *s, const D3D12_BOX *b) { step(l, K_COPY, 0, 0, 0, 0); REAL(GCL, CopyTextureRegion, l)(l, d, x, y, z, s, b); }
static void STDMETHODCALLTYPE l_CopyResource(GCL *l, ID3D12Resource *d, ID3D12Resource *s) { step(l, K_COPY, 0, 0, 0, 0); REAL(GCL, CopyResource, l)(l, d, s); }
static void STDMETHODCALLTYPE l_ResolveSubresource(GCL *l, ID3D12Resource *d, UINT a, ID3D12Resource *s, UINT b, DXGI_FORMAT f) { step(l, K_COPY, 0, 0, 0, 0); REAL(GCL, ResolveSubresource, l)(l, d, a, s, b, f); }
static void STDMETHODCALLTYPE l_ClearDepthStencilView(GCL *l, D3D12_CPU_DESCRIPTOR_HANDLE h, D3D12_CLEAR_FLAGS f, FLOAT d, UINT8 s, UINT n, const D3D12_RECT *r) { step(l, K_CLEAR, 0, 0, 0, 0); REAL(GCL, ClearDepthStencilView, l)(l, h, f, d, s, n, r); }
static void STDMETHODCALLTYPE l_ClearRenderTargetView(GCL *l, D3D12_CPU_DESCRIPTOR_HANDLE h, const FLOAT c[4], UINT n, const D3D12_RECT *r) { step(l, K_CLEAR, 0, 0, 0, 0); REAL(GCL, ClearRenderTargetView, l)(l, h, c, n, r); }
static void STDMETHODCALLTYPE l_ClearUint(GCL *l, D3D12_GPU_DESCRIPTOR_HANDLE g, D3D12_CPU_DESCRIPTOR_HANDLE c, ID3D12Resource *r, const UINT v[4], UINT n, const D3D12_RECT *q) { step(l, K_CLEAR, 0, 0, 0, 0); REAL(GCL, ClearUnorderedAccessViewUint, l)(l, g, c, r, v, n, q); }
static void STDMETHODCALLTYPE l_ClearFloat(GCL *l, D3D12_GPU_DESCRIPTOR_HANDLE g, D3D12_CPU_DESCRIPTOR_HANDLE c, ID3D12Resource *r, const FLOAT v[4], UINT n, const D3D12_RECT *q) { step(l, K_CLEAR, 0, 0, 0, 0); REAL(GCL, ClearUnorderedAccessViewFloat, l)(l, g, c, r, v, n, q); }
static void STDMETHODCALLTYPE l_Build(GCL *l, const D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC *d, UINT n, const D3D12_RAYTRACING_ACCELERATION_STRUCTURE_POSTBUILD_INFO_DESC *p) {
    step(l, K_BUILD, 0, 0, 0, 0); REAL(GCL, BuildRaytracingAccelerationStructure, l)(l, d, n, p);
}
static void STDMETHODCALLTYPE l_RSSetViewports(GCL *l, UINT n, const D3D12_VIEWPORT *v) {
    List *s = list_at(l, 0); /* parts of an atlas, such as the zones of a sun shadow, are steps of their own */
    if (s && n && (s->vx != (int)v->TopLeftX || s->vy != (int)v->TopLeftY || s->vw != (int)v->Width || s->vh != (int)v->Height)) {
        s->vx = (int)v->TopLeftX; s->vy = (int)v->TopLeftY; s->vw = (int)v->Width; s->vh = (int)v->Height; s->rt_new = 1;
    }
    REAL(GCL, RSSetViewports, l)(l, n, v);
}
static void targets(void *l, int n, const D3D12_CPU_DESCRIPTOR_HANDLE *first, const D3D12_CPU_DESCRIPTOR_HANDLE *depth) {
    List *s = list_at(l, 0); View *c = n && first ? view_at(first->ptr, 0) : NULL, *d = depth ? view_at(depth->ptr, 0) : NULL, *a = c ? c : d;
    if (!s) return;
    s->w = a ? a->w : 0; s->h = a ? a->h : 0; s->fmt = c ? c->fmt : 0; s->dfmt = d ? d->fmt : 0; s->nrt = n; s->rt_new = 1;
}
static void STDMETHODCALLTYPE l_OMSetRenderTargets(GCL *l, UINT n, const D3D12_CPU_DESCRIPTOR_HANDLE *h, BOOL one, const D3D12_CPU_DESCRIPTOR_HANDLE *d) {
    targets(l, n, h, d); REAL(GCL, OMSetRenderTargets, l)(l, n, h, one, d);
}
static void STDMETHODCALLTYPE l_BeginRenderPass(GCL *l, UINT n, const D3D12_RENDER_PASS_RENDER_TARGET_DESC *t, const D3D12_RENDER_PASS_DEPTH_STENCIL_DESC *d, D3D12_RENDER_PASS_FLAGS f) {
    targets(l, n, n ? &t[0].cpuDescriptor : NULL, d ? &d->cpuDescriptor : NULL);
    step(l, K_DRAW, 0, 0, 0, 0); /* no timestamps inside a render pass, so the step starts here */
    REAL(GCL, BeginRenderPass, l)(l, n, t, d, f);
}

static void hook_list(void *l) {
#define H(F) {SLOT(GCL, F), l_##F}
    static const Hook h[] = {H(Close), H(Reset), H(SetPipelineState), H(SetPipelineState1), H(DrawInstanced), H(DrawIndexedInstanced), H(DispatchMesh),
        H(Dispatch), H(DispatchRays), H(ExecuteIndirect), H(CopyBufferRegion), H(CopyTextureRegion), H(CopyResource), H(ResolveSubresource),
        H(ClearDepthStencilView), H(ClearRenderTargetView), H(OMSetRenderTargets), H(RSSetViewports), H(BeginRenderPass),
        {SLOT(GCL, ClearUnorderedAccessViewUint), l_ClearUint}, {SLOT(GCL, ClearUnorderedAccessViewFloat), l_ClearFloat},
        {SLOT(GCL, BuildRaytracingAccelerationStructure), l_Build}};
    void *six = NULL; int size = sizeof(ID3D12GraphicsCommandListVtbl) / sizeof(void *);
    if (SUCCEEDED(ID3D12GraphicsCommandList_QueryInterface((ID3D12GraphicsCommandList *)l, &IID_ID3D12GraphicsCommandList6, &six)) && six) {
        if (*(void ***)six == *(void ***)l) size = sizeof(GCLVtbl) / sizeof(void *);
        ID3D12GraphicsCommandList_Release((ID3D12GraphicsCommandList *)six);
    }
    hook_object("command list", l, h, sizeof h / sizeof *h, size);
}

/* ---- A against B (up to F) inside one run ----
 * The ini's [flip] section lists places in the game's memory and a value per side: every `every` frames the timer changes sides. All sides
 * see the same scenes at the same temperature, which separate runs never do.   1 = 0x164f280 f 12.5 25 50   (address in the exe, f or i, A, B, C) */
#define SIDES 6
typedef struct { BYTE *at; char type; double v[SIDES]; } Flip;
static Flip flips[32]; static int nflips, flip_every, sides = 1; static volatile LONG side_now; /* SIDES = settling, not counted */

#ifndef TENX_LAB
static void flip_load(HMODULE game) {
    char k[8], s[120]; unsigned long long at;
    flip_every = GetPrivateProfileIntA("flip", "every", 0, ini);
    for (int i = 1; i <= 32 && flip_every; i++) {
        Flip *f = &flips[nflips];
        snprintf(k, sizeof k, "%d", i); GetPrivateProfileStringA("flip", k, "", s, sizeof s, ini);
        int n = sscanf(s, "%llx %c %lf %lf %lf %lf %lf %lf", &at, &f->type, f->v, f->v + 1, f->v + 2, f->v + 3, f->v + 4, f->v + 5) - 2;
        if (n < 2) continue;
        for (int k2 = n; k2 < SIDES; k2++) f->v[k2] = f->v[0]; /* left out = as on side A */
        f->at = (BYTE *)game + at; nflips++;
        if (n > sides) sides = n;
    }
    if (flip_every) say("flip: %d values, %d sides, every %d frames", nflips, sides, flip_every);
}
#endif
#ifndef TENX_LAB
static void flip_step(int n) {
    int in = n % flip_every, side = n / flip_every % sides;
    if (!in) for (int i = 0; i < nflips; i++) {
        DWORD old; float v = (float)flips[i].v[side]; int w = (int)flips[i].v[side];
        if (!VirtualProtect(flips[i].at, 4, PAGE_READWRITE, &old)) continue;
        memcpy(flips[i].at, flips[i].type == 'f' ? (void *)&v : (void *)&w, 4);
        VirtualProtect(flips[i].at, 4, old, &old);
    }
    side_now = in < 8 && sides > 1 ? SIDES : side;
}
#endif

/* ---- names from the engine (optional, one game only) ----
 * Without this, steps are called by the hash of their shader. When the engine has the names in memory, fill in name_of(). */

@NAMES@

/* ---- results, once a second, from the thread that presents ---- */

typedef struct { int id, queue; Seg g; double us[SIDES], tris[SIDES]; int n[SIDES], commands[SIDES]; char said[420]; void *ps[24]; int pu[24]; } Key;
static Key keys[6000]; static int nkeys;
static Rec *sent[4096]; static int nsent;

static void label(char *to, size_t n, Key *k) {
    char what[340] = ""; Seg *g = &k->g; int shown[3] = {-1, -1, -1};
    for (int turn = 0; turn < 3; turn++) { /* the three most used shaders */
        int best = -1; char one[160]; Pso *p; const char *nm; size_t at = strlen(what);
        for (int i = 0; i < 24; i++) if (k->ps[i] && i != shown[0] && i != shown[1] && (best < 0 || k->pu[i] > k->pu[best])) best = i;
        if (best < 0) break;
        shown[turn] = best; p = pso_at(k->ps[best], 0); nm = name_of(k->ps[best]);
        if (nm) snprintf(one, sizeof one, "%s", nm);
        else if (p) snprintf(one, sizeof one, "%s:%016llx", p->from, p->compute ? p->cs : p->ps ? p->ps : p->vs);
        else snprintf(one, sizeof one, "?");
        snprintf(what + at, sizeof what - at, "%s%.105s", at ? " + " : "", one);
    }
    if (g->kind == K_COMPUTE || g->kind == K_RAYS) {
        Pso *p = pso_at(g->pso[0], 0);
        snprintf(to, n, "%s|%s|%dx%dx%d|%016llx", KIND[g->kind], what, g->x, g->y, g->z, p ? p->cs : 0);
    } else if (g->kind == K_DRAW) {
        Pso *p = pso_at(k->ps[0], 0);
        snprintf(to, n, "%s|%s|%dx%d targets%d fmt%d depth%d at %d,%d %dx%d|%016llx", KIND[g->kind], what, g->w, g->h, g->nrt, g->fmt, g->dfmt, g->vx, g->vy, g->vw, g->vh, p && !k->ps[1] ? p->ps : 0);
    } else snprintf(to, n, "%s|||", KIND[g->kind]);
}

static Key *key_for(Seg *g, int queue) {
    static short at[16384]; unsigned h = 2166136261u; Seg q;
    memset(&q, 0, sizeof q); q.kind = g->kind;
    if (g->kind == K_COMPUTE || g->kind == K_RAYS) {
        q.pso[0] = g->pso[0];
        if (nkeys < 1500 && g->n == 1) { q.x = g->x; q.y = g->y; q.z = g->z; }
    }
    if (g->kind == K_DRAW) {
        q.w = g->w; q.h = g->h; q.fmt = g->fmt; q.dfmt = g->dfmt; q.nrt = g->nrt;
        if (nkeys < 3000 && g->vw >= 1024 && g->w > g->vw) { q.vx = g->vx; q.vy = g->vy; q.vw = g->vw; q.vh = g->vh; } /* the zones of a shadow sheet */
        if (g->npso == 1 && (g->n < 4 || fine) && nkeys < 5000) q.pso[0] = g->pso[0]; /* a full-screen pass: one shader */
    }
    for (size_t i = 0; i < sizeof q; i++) h = (h ^ ((BYTE *)&q)[i]) * 16777619u;
    for (h = (h ^ queue) % 16384;; h = (h + 1) % 16384) {
        Key *k;
        if (!at[h]) {
            if (nkeys >= 5999) return NULL;
            k = &keys[nkeys]; k->id = nkeys; k->queue = queue; k->g = q; at[h] = (short)++nkeys;
            return k;
        }
        k = &keys[at[h] - 1];
        if (k->queue == queue && !memcmp(&k->g, &q, sizeof q)) return k;
    }
}

static void results(void) {
    static double last, t0, shown, busy[SIDES][2], wall[SIDES], before; static int frames[SIDES], watch = -1; static LONG marked; static FILE *f;
    int now = frame, keep = 0; double s;
    if (!f) {
        char p[MAX_PATH]; snprintf(p, sizeof p, "%s\\gpu-steps.txt", out);
        f = fopen(p, "w"); t0 = last = before = now_s();
        if (!f) { heap = NULL; say("cannot write %s", p); return; }
    }
    s = now_s();
    if (marked != mark) { /* another experiment: nothing measured before counts for it */
        marked = mark; last = before = s;
        memset(busy, 0, sizeof busy); memset(wall, 0, sizeof wall); memset(frames, 0, sizeof frames);
        for (int i = 0; i < nkeys; i++) { Key *k = &keys[i]; memset(k->us, 0, sizeof k->us); memset(k->tris, 0, sizeof k->tris); memset(k->n, 0, sizeof k->n); memset(k->commands, 0, sizeof k->commands); }
        fprintf(f, "X %ld\n", marked);
    }
    if (side_now < SIDES) { wall[side_now] += s - before; frames[side_now]++; }
    before = s;
    EnterCriticalSection(&lock);
    for (int i = 0; i < nsent; i++) {
        Rec *r = sent[i]; volatile uint64_t *t = stamps + r->base;
        if (now - r->frame < 5 || (!t[r->nq - 1] && now - r->frame < 200)) { sent[keep++] = r; continue; }
        if (t[r->nq - 1] && freq[r->queue] && r->side < SIDES && r->mark == marked) {
            double us = 1e6 / freq[r->queue]; int v = r->side;
            for (int k = 0; k + 1 < r->nq; k++) {
                double d = (double)(t[k + 1] - t[k]) * us; Seg *g = &r->seg[k]; Key *e;
                if (t[k + 1] < t[k] || d > 1e6) continue;
                busy[v][r->queue] += d;
                if (!(e = key_for(g, r->queue))) continue;
                e->us[v] += d; e->n[v]++; e->commands[v] += g->n; e->tris[v] += g->tris;
                for (int p = 0; p < 4 && g->pso[p]; p++) {
                    int j = 0;
                    while (j < 23 && e->ps[j] && e->ps[j] != g->pso[p]) j++;
                    e->ps[j] = g->pso[p]; e->pu[j] += g->uses[p];
                }
                if (r->frame == watch) fprintf(f, "Q %d %d %.1f %.1f %d %d %.0f\n", watch, r->queue, (double)t[k] * us, d, e->id, g->n, g->tris);
            }
        }
        rec_free(r);
    }
    nsent = keep;
    LeaveCriticalSection(&lock);
    if (s - last < 1) return;
    for (int v = 0; v < SIDES; v++) if (frames[v]) fprintf(f, "S %.2f %d %.1f %.1f %ld %ld %d %.1f\n", s - t0, frames[v], busy[v][0], busy[v][1], dropped, cut, v, wall[v] * 1e6);
    for (int i = 0; i < nkeys; i++) {
        Key *k = &keys[i]; char l[420]; int seen = 0;
        for (int v = 0; v < SIDES; v++) seen += k->n[v];
        if (!seen) continue;
        label(l, sizeof l, k);
        if (strcmp(l, k->said)) { strcpy(k->said, l); fprintf(f, "K %d %d %s\n", i, k->queue, l); }
        for (int v = 0; v < SIDES; v++) if (k->n[v]) fprintf(f, "T %d %.1f %d %d %.0f %d\n", i, k->us[v], k->n[v], k->commands[v], k->tris[v], v);
        memset(k->us, 0, sizeof k->us); memset(k->tris, 0, sizeof k->tris); memset(k->n, 0, sizeof k->n); memset(k->commands, 0, sizeof k->commands);
    }
    if (s - shown > 5) { shown = s; watch = now + 2; } /* one whole frame, in order, every five seconds */
    memset(busy, 0, sizeof busy); memset(wall, 0, sizeof wall); memset(frames, 0, sizeof frames); last = s;
    fflush(f);
}

/* ---- queue, device, swap chain ---- */

/* C++ returns a struct through a second argument; C would put it first. */
#define DESC(T, D, obj, to) ((D *(STDMETHODCALLTYPE *)(void *, D *))((T##Vtbl *)*(void **)(obj))->GetDesc)(obj, to)

static void STDMETHODCALLTYPE q_Execute(ID3D12CommandQueue *q, UINT n, ID3D12CommandList *const *l) {
    D3D12_COMMAND_QUEUE_DESC d; int which;
    DESC(ID3D12CommandQueue, D3D12_COMMAND_QUEUE_DESC, q, &d);
    which = d.Type == D3D12_COMMAND_LIST_TYPE_COMPUTE;
    if (!freq[which] && d.Type != D3D12_COMMAND_LIST_TYPE_COPY) { UINT64 f = 0; ID3D12CommandQueue_GetTimestampFrequency(q, &f); freq[which] = (double)f; }
    EnterCriticalSection(&lock);
    for (UINT i = 0; i < n; i++) {
        List *s = list_find((void *)l[i], 0); Rec *r = s ? s->rec : NULL;
        if (!r || r->sent || !r->nq || nsent >= 4096) continue;
        r->sent = 1; r->queue = which; r->frame = frame; r->side = side_now; r->mark = mark; sent[nsent++] = r; s->rec = NULL;
    }
    LeaveCriticalSection(&lock);
    REAL(ID3D12CommandQueue, ExecuteCommandLists, q)(q, n, l);
}

static uint64_t hash(D3D12_SHADER_BYTECODE b) {
    uint64_t h = 14695981039346656037ull;
    for (SIZE_T i = 0; i < b.BytecodeLength; i++) h = (h ^ ((const BYTE *)b.pShaderBytecode)[i]) * 1099511628211ull;
    return b.BytecodeLength ? h : 0;
}
/* Saves the shader and, when your own version of it is in the `replace` folder (<hash>.cso), uses that one. */
static BYTE *own(uint64_t h, SIZE_T *size) { /* your version of a shader, if there is one */
    char p[MAX_PATH]; FILE *f; long n; BYTE *m;
    snprintf(p, sizeof p, "%s\\%016llx.cso", swap_in, h);
    if (!swap_in[0] || !h || !(f = fopen(p, "rb"))) return NULL;
    fseek(f, 0, SEEK_END); n = ftell(f); rewind(f);
    m = malloc(n); /* kept: the driver may compile it later */
    if (m && fread(m, 1, n, f) != (size_t)n) m = NULL;
    fclose(f); *size = n;
    return m;
}
static uint64_t shader(D3D12_SHADER_BYTECODE *b, const char *kind, int *swapped) {
    uint64_t h = hash(*b); char p[MAX_PATH]; FILE *f;
    if (!h) return 0;
    if (dumping > (kind[0] != 'c')) {
        snprintf(p, sizeof p, "%s\\shaders\\%s-%016llx.dxbc", out, kind, h);
        if (GetFileAttributesA(p) == INVALID_FILE_ATTRIBUTES && (f = fopen(p, "wb"))) { fwrite(b->pShaderBytecode, 1, b->BytecodeLength, f); fclose(f); }
    }
#ifndef TENX_LAB
    { SIZE_T n; BYTE *m = own(h, &n); if (m) { b->pShaderBytecode = m; b->BytecodeLength = n; *swapped = 1; say("%s %016llx: replaced", kind, h); } }
#else
    (void)swapped; /* the lab builds a second pipeline and changes between the two */
#endif
    return h;
}
static void remember(void *pso, int compute, uint64_t cs, uint64_t vs, uint64_t ps, void *desc, int stream, void *caller) {
    HMODULE m = NULL; char path[MAX_PATH] = "", *c; Pso *p;
    EnterCriticalSection(&lock);
    if ((p = pso_at(pso, 1))) {
        p->compute = compute; p->cs = cs; p->vs = vs; p->ps = ps; p->desc = desc; p->stream = stream; p->swapped = NULL; p->asked = 0;
        GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (char *)caller, &m);
        GetModuleFileNameA(m, path, sizeof path);
        c = strrchr(path, '\\');
        snprintf(p->from, sizeof p->from, "%s", c ? c + 1 : path);
    }
    LeaveCriticalSection(&lock);
}
/* Newer engines (Unreal 5) describe a pipeline as a chain of parts. Finds the next part; 0 = the end, or a part this does not know. */
static BYTE *part(const D3D12_PIPELINE_STATE_STREAM_DESC *d, SIZE_T *at, int *type) {
#define P(T) {sizeof(T), __alignof(T)}
    static const struct { SIZE_T size, align; } parts[] = {P(void *), P(D3D12_SHADER_BYTECODE), P(D3D12_SHADER_BYTECODE), P(D3D12_SHADER_BYTECODE), P(D3D12_SHADER_BYTECODE),
        P(D3D12_SHADER_BYTECODE), P(D3D12_SHADER_BYTECODE), P(D3D12_STREAM_OUTPUT_DESC), P(D3D12_BLEND_DESC), P(UINT), P(D3D12_RASTERIZER_DESC), P(D3D12_DEPTH_STENCIL_DESC),
        P(D3D12_INPUT_LAYOUT_DESC), P(UINT), P(UINT), P(struct D3D12_RT_FORMAT_ARRAY), P(DXGI_FORMAT), P(DXGI_SAMPLE_DESC), P(UINT), P(D3D12_CACHED_PIPELINE_STATE), P(UINT),
        P(D3D12_DEPTH_STENCIL_DESC1), P(D3D12_VIEW_INSTANCING_DESC), {0, 0}, P(D3D12_SHADER_BYTECODE), P(D3D12_SHADER_BYTECODE)};
    BYTE *p = (BYTE *)d->pPipelineStateSubobjectStream + *at; SIZE_T inner;
    if (*at + 8 > d->SizeInBytes) return NULL;
    *type = *(int *)p;
    if (*type < 0 || *type >= (int)(sizeof parts / sizeof *parts) || !parts[*type].size) return NULL;
    inner = parts[*type].align > 4 ? 8 : 4;
    *at += (inner + parts[*type].size + 7) & ~(SIZE_T)7;
    return p + inner;
}

/* What a pipeline was made of, kept so that a variant with another shader can be built later. Equal shaders are kept once. */
#ifdef TENX_LAB
static D3D12_SHADER_BYTECODE keep_code(D3D12_SHADER_BYTECODE b) {
    typedef struct { uint64_t h; void *p; } Kept; static Kept kept[65536]; uint64_t h = hash(b); D3D12_SHADER_BYTECODE r = {NULL, 0};
    if (!h) return r;
    EnterCriticalSection(&lock);
    for (unsigned i = (unsigned)h % 65536, k = 0; k < 65536; k++, i = (i + 1) % 65536) {
        if (!kept[i].h && (kept[i].p = malloc(b.BytecodeLength))) { memcpy(kept[i].p, b.pShaderBytecode, b.BytecodeLength); kept[i].h = h; }
        if (kept[i].h == h || !kept[i].p) { r.pShaderBytecode = kept[i].p; r.BytecodeLength = kept[i].p ? b.BytecodeLength : 0; break; }
    }
    LeaveCriticalSection(&lock);
    return r;
}
static void *copy_compute(const D3D12_COMPUTE_PIPELINE_STATE_DESC *a) {
    D3D12_COMPUTE_PIPELINE_STATE_DESC *d = malloc(sizeof *d);
    if (!d) return NULL;
    *d = *a; d->CS = keep_code(a->CS); memset(&d->CachedPSO, 0, sizeof d->CachedPSO);
    if (d->pRootSignature) ID3D12RootSignature_AddRef(d->pRootSignature);
    return d;
}
static void *copy_graphics(const D3D12_GRAPHICS_PIPELINE_STATE_DESC *a) {
    D3D12_GRAPHICS_PIPELINE_STATE_DESC *d; D3D12_INPUT_ELEMENT_DESC *e = NULL;
    if (a->StreamOutput.NumEntries || a->InputLayout.NumElements > 64 || !(d = malloc(sizeof *d))) return NULL;
    *d = *a; memset(&d->CachedPSO, 0, sizeof d->CachedPSO);
    d->VS = keep_code(a->VS); d->PS = keep_code(a->PS); d->DS = keep_code(a->DS); d->HS = keep_code(a->HS); d->GS = keep_code(a->GS);
    if (a->InputLayout.NumElements) {
        if (!(e = malloc(a->InputLayout.NumElements * sizeof *e))) { free(d); return NULL; }
        for (UINT i = 0; i < a->InputLayout.NumElements; i++) { e[i] = a->InputLayout.pInputElementDescs[i]; e[i].SemanticName = _strdup(e[i].SemanticName); }
    }
    d->InputLayout.pInputElementDescs = e;
    if (d->pRootSignature) ID3D12RootSignature_AddRef(d->pRootSignature);
    return d;
}
static void *copy_stream(const D3D12_PIPELINE_STATE_STREAM_DESC *a) {
    D3D12_PIPELINE_STATE_STREAM_DESC *d = malloc(sizeof *d + a->SizeInBytes); SIZE_T at = 0; int type; BYTE *p;
    if (!d) return NULL;
    d->SizeInBytes = a->SizeInBytes; d->pPipelineStateSubobjectStream = d + 1; memcpy(d + 1, a->pPipelineStateSubobjectStream, a->SizeInBytes);
    while ((p = part(d, &at, &type))) {
        if ((type >= 1 && type <= 6) || type == 24 || type == 25) *(D3D12_SHADER_BYTECODE *)p = keep_code(*(D3D12_SHADER_BYTECODE *)p);
        if (type == 0 && *(void **)p) ID3D12RootSignature_AddRef(*(ID3D12RootSignature **)p);
        if (type == 19) memset(p, 0, sizeof(D3D12_CACHED_PIPELINE_STATE));
        if ((type == 7 && ((D3D12_STREAM_OUTPUT_DESC *)p)->NumEntries) || (type == 22 && ((D3D12_VIEW_INSTANCING_DESC *)p)->ViewInstanceCount)) { free(d); return NULL; }
        if (type == 12) {
            D3D12_INPUT_LAYOUT_DESC *i = (D3D12_INPUT_LAYOUT_DESC *)p; D3D12_INPUT_ELEMENT_DESC *e = i->NumElements ? malloc(i->NumElements * sizeof *e) : NULL;
            for (UINT k = 0; e && k < i->NumElements; k++) { e[k] = i->pInputElementDescs[k]; e[k].SemanticName = _strdup(e[k].SemanticName); }
            i->pInputElementDescs = e;
        }
    }
    if (at + 8 <= d->SizeInBytes) { free(d); return NULL; } /* a part this does not know */
    return d;
}
/* Builds the variants of every pipeline that uses this shader. Returns how many now have one; -1 = no file, -2 = Direct3D refused it. */
static int swap_shader(uint64_t h) {
    SIZE_T n = 0; BYTE *code = own(h, &n); int done = 0, bad = 0; D3D12_SHADER_BYTECODE mine;
    if (!code) return -1;
    mine.pShaderBytecode = code; mine.BytecodeLength = n;
    for (int i = 0; i < 65536 && gpu; i++) {
        Pso *p = &psos[i]; void *made = NULL; HRESULT r;
        if (!p->pso || !p->desc || (p->cs != h && p->vs != h && p->ps != h)) continue;
        if (p->stream) {
            D3D12_PIPELINE_STATE_STREAM_DESC *d = copy_stream((D3D12_PIPELINE_STATE_STREAM_DESC *)p->desc); SIZE_T at = 0; int type; BYTE *q;
            while (d && (q = part(d, &at, &type))) if (type == (p->cs == h ? 6 : p->ps == h ? 2 : 1)) *(D3D12_SHADER_BYTECODE *)q = mine;
            r = d ? REAL(ID3D12Device4, CreatePipelineState, gpu)((ID3D12Device4 *)gpu, d, &IID_ID3D12PipelineState, &made) : E_OUTOFMEMORY;
        } else if (p->compute) {
            D3D12_COMPUTE_PIPELINE_STATE_DESC d = *(D3D12_COMPUTE_PIPELINE_STATE_DESC *)p->desc;
            d.CS = mine; r = REAL(ID3D12Device, CreateComputePipelineState, gpu)(gpu, &d, &IID_ID3D12PipelineState, &made);
        } else {
            D3D12_GRAPHICS_PIPELINE_STATE_DESC d = *(D3D12_GRAPHICS_PIPELINE_STATE_DESC *)p->desc;
            if (p->ps == h) d.PS = mine; else d.VS = mine;
            r = REAL(ID3D12Device, CreateGraphicsPipelineState, gpu)(gpu, &d, &IID_ID3D12PipelineState, &made);
        }
        if (SUCCEEDED(r)) { p->swapped = made; done++; } else { bad++; say("shader %016llx: refused by Direct3D (%08lx)", h, r); }
    }
    return done ? done : bad ? -2 : 0;
}
static void unswap_all(void) { for (int i = 0; i < 65536; i++) psos[i].swapped = NULL; } /* not released: the card may still be using it */
#else
#define copy_compute(a) NULL
#define copy_graphics(a) NULL
#define copy_stream(a) NULL
#endif
static HRESULT STDMETHODCALLTYPE d_Compute(ID3D12Device *d, const D3D12_COMPUTE_PIPELINE_STATE_DESC *a, REFIID i, void **o) {
    D3D12_COMPUTE_PIPELINE_STATE_DESC b = *a; int s = 0; uint64_t h = shader(&b.CS, "cs", &s); HRESULT r;
    if (s) memset(&b.CachedPSO, 0, sizeof b.CachedPSO);
    r = REAL(ID3D12Device, CreateComputePipelineState, d)(d, &b, i, o);
    if (FAILED(r) && s) { say("cs %016llx: the replacement was refused (%08lx), the original is used", h, r); r = REAL(ID3D12Device, CreateComputePipelineState, d)(d, a, i, o); }
    if (SUCCEEDED(r) && o && *o) remember(*o, 1, h, 0, 0, copy_compute(a), 0, _ReturnAddress());
    return r;
}
static HRESULT STDMETHODCALLTYPE d_Graphics(ID3D12Device *d, const D3D12_GRAPHICS_PIPELINE_STATE_DESC *a, REFIID i, void **o) {
    D3D12_GRAPHICS_PIPELINE_STATE_DESC b = *a; int s = 0; uint64_t v = shader(&b.VS, "vs", &s), p = shader(&b.PS, "ps", &s); HRESULT r;
    if (s) memset(&b.CachedPSO, 0, sizeof b.CachedPSO);
    r = REAL(ID3D12Device, CreateGraphicsPipelineState, d)(d, &b, i, o);
    if (FAILED(r) && s) { say("ps %016llx: the replacement was refused (%08lx), the original is used", p, r); r = REAL(ID3D12Device, CreateGraphicsPipelineState, d)(d, a, i, o); }
    if (SUCCEEDED(r) && o && *o) remember(*o, 0, 0, v, p, copy_graphics(a), 0, _ReturnAddress());
    return r;
}
static HRESULT STDMETHODCALLTYPE d_Stream(ID3D12Device4 *d, const D3D12_PIPELINE_STATE_STREAM_DESC *a, REFIID i, void **o) {
    D3D12_PIPELINE_STATE_STREAM_DESC b = *a; SIZE_T at = 0; int type, s = 0; uint64_t h[4] = {0}; BYTE *q; HRESULT r;
    if ((b.pPipelineStateSubobjectStream = malloc(a->SizeInBytes))) memcpy(b.pPipelineStateSubobjectStream, a->pPipelineStateSubobjectStream, a->SizeInBytes);
    while (b.pPipelineStateSubobjectStream && (q = part(&b, &at, &type))) {
        D3D12_SHADER_BYTECODE *c = (D3D12_SHADER_BYTECODE *)q;
        if (type == 6) h[0] = shader(c, "cs", &s);
        if (type == 2) h[1] = shader(c, "ps", &s);
        if (type == 1) h[2] = shader(c, "vs", &s);
        if (type == 25) h[2] = shader(c, "ms", &s);
    }
    r = REAL(ID3D12Device4, CreatePipelineState, d)(d, s ? &b : a, i, o);
    if (FAILED(r) && s) { say("a replacement was refused (%08lx), the original is used", r); r = REAL(ID3D12Device4, CreatePipelineState, d)(d, a, i, o); }
    if (SUCCEEDED(r) && o && *o) remember(*o, h[0] != 0, h[0], h[2], h[1], copy_stream(a), 1, _ReturnAddress());
    free(b.pPipelineStateSubobjectStream);
    return r;
}
#define TIMED(t) (timing && ((t) == D3D12_COMMAND_LIST_TYPE_DIRECT || (t) == D3D12_COMMAND_LIST_TYPE_COMPUTE))
static HRESULT STDMETHODCALLTYPE d_List(ID3D12Device *d, UINT m, D3D12_COMMAND_LIST_TYPE t, ID3D12CommandAllocator *a, ID3D12PipelineState *p, REFIID i, void **o) {
    HRESULT r = REAL(ID3D12Device, CreateCommandList, d)(d, m, t, a, p, i, o);
    if (SUCCEEDED(r) && o && *o && TIMED(t)) { if (gpu != d) gpu_start(d); hook_list(*o); list_open(*o, p); }
    return r;
}
static HRESULT STDMETHODCALLTYPE d_List1(ID3D12Device4 *d, UINT m, D3D12_COMMAND_LIST_TYPE t, D3D12_COMMAND_LIST_FLAGS f, REFIID i, void **o) {
    HRESULT r = REAL(ID3D12Device4, CreateCommandList1, d)(d, m, t, f, i, o);
    if (SUCCEEDED(r) && o && *o && TIMED(t)) { if (gpu != (ID3D12Device *)d) gpu_start((ID3D12Device *)d); hook_list(*o); }
    return r;
}
static HRESULT STDMETHODCALLTYPE d_Queue(ID3D12Device *d, const D3D12_COMMAND_QUEUE_DESC *q, REFIID i, void **o) {
    static const Hook h[] = {{SLOT(ID3D12CommandQueue, ExecuteCommandLists), q_Execute}};
    HRESULT r = REAL(ID3D12Device, CreateCommandQueue, d)(d, q, i, o);
    if (SUCCEEDED(r) && o && *o && timing) hook_object("queue", *o, h, 1, sizeof(ID3D12CommandQueueVtbl) / sizeof(void *));
    return r;
}
static void view(ID3D12Resource *r, SIZE_T at, int fmt) {
    D3D12_RESOURCE_DESC d; View *v;
    if (!r) return;
    DESC(ID3D12Resource, D3D12_RESOURCE_DESC, r, &d);
    EnterCriticalSection(&lock);
    if ((v = view_at(at, 1))) { v->w = (int)d.Width; v->h = (int)d.Height; v->fmt = fmt ? fmt : d.Format; }
    LeaveCriticalSection(&lock);
}
static void STDMETHODCALLTYPE d_RTV(ID3D12Device *d, ID3D12Resource *r, const D3D12_RENDER_TARGET_VIEW_DESC *v, D3D12_CPU_DESCRIPTOR_HANDLE h) {
    view(r, h.ptr, v ? v->Format : 0); REAL(ID3D12Device, CreateRenderTargetView, d)(d, r, v, h);
}
static void STDMETHODCALLTYPE d_DSV(ID3D12Device *d, ID3D12Resource *r, const D3D12_DEPTH_STENCIL_VIEW_DESC *v, D3D12_CPU_DESCRIPTOR_HANDLE h) {
    view(r, h.ptr, v ? v->Format : 0); REAL(ID3D12Device, CreateDepthStencilView, d)(d, r, v, h);
}
static void hook_device(ID3D12Device *d) {
    static const Hook h[] = {{SLOT(ID3D12Device4, CreateComputePipelineState), d_Compute}, {SLOT(ID3D12Device4, CreateGraphicsPipelineState), d_Graphics}, {SLOT(ID3D12Device4, CreatePipelineState), d_Stream},
        {SLOT(ID3D12Device4, CreateCommandList), d_List}, {SLOT(ID3D12Device4, CreateCommandList1), d_List1}, {SLOT(ID3D12Device4, CreateCommandQueue), d_Queue},
        {SLOT(ID3D12Device4, CreateRenderTargetView), d_RTV}, {SLOT(ID3D12Device4, CreateDepthStencilView), d_DSV}};
    void *four = NULL; int size = sizeof(ID3D12DeviceVtbl) / sizeof(void *);
    if (SUCCEEDED(ID3D12Device_QueryInterface(d, &IID_ID3D12Device4, &four)) && four) {
        if (*(void ***)four == *(void ***)d) size = sizeof(ID3D12Device4Vtbl) / sizeof(void *);
        ID3D12Device_Release((ID3D12Device *)four);
    }
    hook_object("device", d, h, sizeof h / sizeof *h, size);
}

static void presented(void) {
    int n = InterlockedIncrement(&frame);
    if (heap) results();
#ifdef TENX_LAB
    (void)n; lab_frame(1);
#else
    if (flip_every) flip_step(n);
#endif
}
/* An overlay (or the lab's own second way of counting) can hook on top of us, and be hooked again when the game makes its next swap chain.
 * Then the two call each other until the stack is full. So whoever comes back while still inside goes to the very first function. */
static __declspec(thread) void *showing;
#ifdef TENX_LAB
static int behind_on; /* see behind.h: the lab measures also while nobody can see the game */
#define OCCLUDED_IS_FINE(r) (behind_on && (r) == DXGI_STATUS_OCCLUDED ? S_OK : (r))
#else
#define OCCLUDED_IS_FINE(r) (r)
#endif
static volatile LONG chains; /* swap chains the timer listens to */
static HRESULT STDMETHODCALLTYPE s_Present(IDXGISwapChain1 *s, UINT a, UINT b) {
    void *before = showing; HRESULT r;
    if (before == s) return ((IDXGISwapChain1Vtbl *)first(s))->Present(s, a, b);
    showing = s; r = REAL(IDXGISwapChain1, Present, s)(s, a, b); showing = before;
    if (!(b & DXGI_PRESENT_TEST)) { presented(); }
    return OCCLUDED_IS_FINE(r);
}
static HRESULT STDMETHODCALLTYPE s_Present1(IDXGISwapChain1 *s, UINT a, UINT b, const DXGI_PRESENT_PARAMETERS *p) {
    void *before = showing; HRESULT r;
    if (before == s) return ((IDXGISwapChain1Vtbl *)first(s))->Present1(s, a, b, p);
    showing = s; r = REAL(IDXGISwapChain1, Present1, s)(s, a, b, p); showing = before;
    if (!(b & DXGI_PRESENT_TEST)) { presented(); }
    return OCCLUDED_IS_FINE(r);
}
static void hook_swapchain(void *s) {
    static const Hook h[] = {{SLOT(IDXGISwapChain1, Present), s_Present}, {SLOT(IDXGISwapChain1, Present1), s_Present1}};
    if (timing) { hook_object("swap chain", s, h, 2, sizeof(IDXGISwapChain1Vtbl) / sizeof(void *)); InterlockedIncrement(&chains); }
}
static HRESULT STDMETHODCALLTYPE f_Swap(IDXGIFactory2 *f, IUnknown *q, DXGI_SWAP_CHAIN_DESC *d, IDXGISwapChain **o) {
    HRESULT r = REAL(IDXGIFactory2, CreateSwapChain, f)(f, q, d, o);
    if (SUCCEEDED(r) && o && *o) hook_swapchain(*o);
    return r;
}
static HRESULT STDMETHODCALLTYPE f_SwapHwnd(IDXGIFactory2 *f, IUnknown *q, HWND w, const DXGI_SWAP_CHAIN_DESC1 *d, const DXGI_SWAP_CHAIN_FULLSCREEN_DESC *e, IDXGIOutput *u, IDXGISwapChain1 **o) {
    HRESULT r = REAL(IDXGIFactory2, CreateSwapChainForHwnd, f)(f, q, w, d, e, u, o);
    if (SUCCEEDED(r) && o && *o) hook_swapchain(*o);
    return r;
}
static void hook_factory(void *f) {
    static const Hook h[] = {{SLOT(IDXGIFactory2, CreateSwapChain), f_Swap}, {SLOT(IDXGIFactory2, CreateSwapChainForHwnd), f_SwapHwnd}};
    hook_object("factory", f, h, 2, sizeof(IDXGIFactory2Vtbl) / sizeof(void *));
}

/* ---- the doors in: functions the game looks up ---- */

typedef HRESULT(WINAPI *MakeDevice)(IUnknown *, D3D_FEATURE_LEVEL, REFIID, void **);
typedef HRESULT(WINAPI *MakeFactory)(REFIID, void **);
typedef HRESULT(WINAPI *MakeFactory2)(UINT, REFIID, void **);
typedef int(__cdecl *Evaluate)(void *, const void *, const void *, void *);
static MakeDevice real_device; static MakeFactory real_f0, real_f1; static MakeFactory2 real_f2; static Evaluate real_eval, real_eval_c;

static HRESULT WINAPI my_device(IUnknown *a, D3D_FEATURE_LEVEL l, REFIID i, void **o) {
    HRESULT r = real_device(a, l, i, o);
    if (SUCCEEDED(r) && o && *o) hook_device((ID3D12Device *)*o);
    return r;
}
static HRESULT WINAPI my_f0(REFIID i, void **o) { HRESULT r = real_f0(i, o); if (SUCCEEDED(r)) hook_factory(*o); return r; }
static HRESULT WINAPI my_f1(REFIID i, void **o) { HRESULT r = real_f1(i, o); if (SUCCEEDED(r)) hook_factory(*o); return r; }
static HRESULT WINAPI my_f2(UINT f, REFIID i, void **o) { HRESULT r = real_f2(f, i, o); if (SUCCEEDED(r)) hook_factory(*o); return r; }
/* DLSS runs through the driver and not as a normal dispatch, so it is timed around the call. */
static int evaluate(Evaluate real, void *l, const void *a, const void *b, void *c) {
    List *s = list_at(l, 0); int r;
    if (step(l, K_DLSS, 0, 0, 0, 0)) return 1; /* "done" */
    if (s) s->inside = 1; /* its own clears and copies belong to it */
    r = real(l, a, b, c);
    if (s) s->inside = 0;
    return r;
}
static int __cdecl my_eval(void *l, const void *a, const void *b, void *c) { return evaluate(real_eval, l, a, b, c); }
static int __cdecl my_eval_c(void *l, const void *a, const void *b, void *c) { return evaluate(real_eval_c, l, a, b, c); }

static FARPROC(WINAPI *real_gpa)(HMODULE, LPCSTR);
#define DOOR(NAME, REALP, MINE) if (!strcmp(n, NAME)) { say("found %s", n); *(FARPROC *)&REALP = p; return (FARPROC)MINE; }
static FARPROC WINAPI my_gpa(HMODULE m, LPCSTR n) {
    FARPROC p = real_gpa(m, n);
    if (!p || (ULONG_PTR)n < 0x10000) return p;
    DOOR("D3D12CreateDevice", real_device, my_device)
    DOOR("CreateDXGIFactory", real_f0, my_f0)
    DOOR("CreateDXGIFactory1", real_f1, my_f1)
    DOOR("CreateDXGIFactory2", real_f2, my_f2)
    DOOR("NVSDK_NGX_D3D12_EvaluateFeature", real_eval, my_eval)
    DOOR("NVSDK_NGX_D3D12_EvaluateFeature_C", real_eval_c, my_eval_c)
    return p;
}

/* Some games fill their import table a second time while starting (copy protection), which wipes the hook. So it is set again each
 * time a DLL is loaded: Direct3D is loaded right before it is looked up. */
static void look_up_again(void) {
    void *was = hook_import(GetModuleHandleA(NULL), "KERNEL32.dll", "GetProcAddress", my_gpa);
    if (was && was != (void *)my_gpa) { if (real_gpa) say("lookup hooked again"); real_gpa = (FARPROC(WINAPI *)(HMODULE, LPCSTR))was; }
}
static void CALLBACK dll_loaded(ULONG why, const void *data, void *context) { (void)data; (void)context; if (why == 1) look_up_again(); }

static void timer_install(void) {
    HMODULE game = GetModuleHandleA(NULL); char p[MAX_PATH];
    LONG(NTAPI *notify)(ULONG, void *, void *, void **) = (void *)GetProcAddress(GetModuleHandleA("ntdll.dll"), "LdrRegisterDllNotification");
    static void *cookie;
    timing = GetPrivateProfileIntA("gpu", "time", 1, ini);
    fine = GetPrivateProfileIntA("gpu", "fine", 0, ini); /* 1 = every material of the visible world is a step of its own: less exact, more detail */
    dumping = GetPrivateProfileIntA("gpu", "dump", 0, ini); /* 1 = compute shaders, 2 = all */
    GetPrivateProfileStringA("gpu", "out", ".", out, sizeof out, ini);
    GetPrivateProfileStringA("gpu", "replace", "", swap_in, sizeof swap_in, ini);
    CreateDirectoryA(out, NULL);
    snprintf(p, sizeof p, "%s\\shaders", out);
    if (dumping) CreateDirectoryA(p, NULL);
    InitializeCriticalSection(&lock);
    recs = (Rec *)VirtualAlloc(NULL, sizeof(Rec) * RECS, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!recs) return;
    say("@NAME@ loaded: time %d, dump %d, replace %s", timing, dumping, swap_in[0] ? swap_in : "off");
    look_up_again();
    if (notify) notify(0, (void *)dll_loaded, NULL, &cookie);
    real_device = (MakeDevice)hook_import(game, "d3d12.dll", "D3D12CreateDevice", my_device);
    real_f0 = (MakeFactory)hook_import(game, "dxgi.dll", "CreateDXGIFactory", my_f0);
    real_f1 = (MakeFactory)hook_import(game, "dxgi.dll", "CreateDXGIFactory1", my_f1);
    real_f2 = (MakeFactory2)hook_import(game, "dxgi.dll", "CreateDXGIFactory2", my_f2);
    say("doors: lookup %s, d3d12 %s, dxgi %s", real_gpa ? "yes" : "no", real_device ? "yes" : "no", real_f0 || real_f1 || real_f2 ? "yes" : "no");
    names_install(game);
#ifndef TENX_LAB
    flip_load(game);
#endif
}

#ifndef TENX_LAB
BOOL WINAPI DllMain(HINSTANCE dll, DWORD why, LPVOID reserved) {
    (void)reserved;
    if (why == DLL_PROCESS_ATTACH) {
        char folder[MAX_PATH], *slash;
        DisableThreadLibraryCalls(dll);
        GetModuleFileNameA(NULL, folder, sizeof folder - 40);
        if ((slash = strrchr(folder, '\\'))) *slash = 0;
        snprintf(ini, sizeof ini, "%s\\@NAME@.ini", folder);
        snprintf(logfile, sizeof logfile, "%s\\@NAME@.log", folder);
        DeleteFileA(logfile);
        timer_install();
    }
    return TRUE;
}
#endif
