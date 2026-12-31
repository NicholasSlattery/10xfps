/* lab: which pipelines, views, heaps and layouts there are, what every step costs on the card, and how often each call is made */
#pragma comment(lib, "dxguid.lib")
static volatile LONG frame;
static UINT64 spread(void *p) { return (UINT64)p * 0x9E3779B97F4A7C15ull; }

/* ---- calls, counted per thread: nobody waits for anybody ---- */
typedef struct { DWORD tid; unsigned n[256], same[256]; } Acc;
static Acc accs[128]; static volatile LONG naccs; static __declspec(thread) Acc *mine;
static void count(int id, int same) {
    Acc *a = mine;
    if (!a) { LONG i = InterlockedIncrement(&naccs) - 1; a = mine = &accs[i < 127 ? i : 127]; a->tid = GetCurrentThreadId(); }
    a->n[id]++; a->same[id] += same;
}
static void counts_tick(void);

/* ---- pipelines, named by the hash of their compute, pixel or vertex shader ---- */
typedef struct { char kind; UINT space, lo, hi; } Use; /* a register the shader declares: b t u s */
typedef struct { void *volatile pso; UINT64 key; int cs, odd, nuse; ID3D12RootSignature *rs; Use use[48]; } Pso;
enum { PSOS = 32768 };
static Pso *psos_; static FILE *psof; static SRWLOCK pl = SRWLOCK_INIT;
static Pso *pso_of(void *p, int make) {
    if (!psos_ || !p) return NULL;
    for (unsigned i = (unsigned)(spread(p) >> 49), k = 0; k < 512; k++, i = (i + 1) % PSOS) {
        if (psos_[i].pso == p) return &psos_[i];
        if (psos_[i].pso) continue;
        if (!make) return NULL;
        if (!InterlockedCompareExchangePointer(&psos_[i].pso, p, NULL) || psos_[i].pso == p) return &psos_[i];
    }
    return NULL;
}
static UINT64 key_of(void *p) { Pso *s = pso_of(p, 0); return s ? s->key : 0; }
static int compute_now(Ctx *c) { Pso *s = pso_of(c->pso, 0); return s && s->cs; }
static void use_add(Pso *s, char k, UINT space, UINT lo, UINT hi) { if (s->nuse < 48) s->use[s->nuse++] = (Use){k, space, lo, hi}; else s->odd = 1; }
static void uses_of(Pso *s, D3D12_SHADER_BYTECODE b) { /* PSV0 in new shaders, RDEF in old ones. Neither: odd */
    const BYTE *d = b.pShaderBytecode; UINT n; s->odd = 1; s->nuse = 0;
    if (b.BytecodeLength < 32 || memcmp(d, "DXBC", 4)) return;
    n = *(UINT *)(d + 28);
    for (UINT i = 0; i < n; i++) {
        const BYTE *p = d + *(UINT *)(d + 32 + 4 * i), *q = p + 8;
        if (!memcmp(p, "PSV0", 4)) {
            UINT c, z; q += 4 + *(UINT *)q; c = *(UINT *)q; q += 4; s->odd = 0; if (!c) return;
            z = *(UINT *)q; q += 4;
            for (; c--; q += z) { const UINT *w = (const UINT *)q; use_add(s, w[0] == 1 ? 's' : w[0] == 2 ? 'b' : w[0] <= 5 ? 't' : 'u', w[1], w[2], w[3]); }
            return;
        }
        if (!memcmp(p, "RDEF", 4)) {
            UINT c = ((UINT *)q)[2], at = ((UINT *)q)[3], v = ((UINT *)q)[4] & 0xFFFF, z = v == 0x501 ? 40 : 32; s->odd = 0;
            for (UINT k = 0; k < c; k++) {
                const UINT *w = (const UINT *)(q + at + k * z); UINT t = w[1], m = w[6] ? w[6] : 1;
                use_add(s, t == 0 ? 'b' : t == 3 ? 's' : t == 1 || t == 2 || t == 5 || t == 7 ? 't' : 'u', v == 0x501 ? w[8] : 0, w[5], w[5] + m - 1);
            }
            return;
        }
    }
}
static UINT64 kept(const char *k, D3D12_SHADER_BYTECODE b) {
    UINT64 h = fnv(b.pShaderBytecode, b.BytecodeLength); char dir[MAX_PATH + 20]; if (!h) return 0;
    snprintf(dir, sizeof dir, "%sshaders\\", out_); shader_save(dir, k, h, b); return h;
}
static void pso_note(void *pso, char k, UINT64 a, UINT64 b, int targets) {
    AcquireSRWLockExclusive(&pl); if (!psof) psof = fopen(in_out("psos.txt"), "w");
    if (psof) { fprintf(psof, "%p %c %016llx %016llx %d\n", pso, k, a, b, targets); fflush(psof); }
    ReleaseSRWLockExclusive(&pl);
}
static void twins_for(Pso *s);
static void know_compute(void *pso, const D3D12_COMPUTE_PIPELINE_STATE_DESC *d) {
    Pso *s = pso_of(pso, 1); if (!s) return;
    s->key = kept("cs", d->CS); s->cs = 1; uses_of(s, d->CS);
    if (d->pRootSignature && s->rs != d->pRootSignature) { IUnknown_AddRef((IUnknown *)d->pRootSignature); s->rs = d->pRootSignature; }
    pso_note(pso, 'C', s->key, 0, 0); twins_for(s);
}
static void know_graphics(void *pso, const D3D12_GRAPHICS_PIPELINE_STATE_DESC *d) {
    UINT64 v = kept("vs", d->VS), p = kept("ps", d->PS); Pso *s = pso_of(pso, 1); if (!s) return;
    s->key = p ? p : v; s->cs = 0; pso_note(pso, 'G', v, p, d->NumRenderTargets);
}
static void know_stream(void *pso, const D3D12_PIPELINE_STATE_STREAM_DESC *s) { /* the newer way to describe a pipeline: a row of (what, value) */
    static const unsigned Z[] = {8, 16, 16, 16, 16, 16, 16, sizeof(D3D12_STREAM_OUTPUT_DESC), sizeof(D3D12_BLEND_DESC), 4, sizeof(D3D12_RASTERIZER_DESC), sizeof(D3D12_DEPTH_STENCIL_DESC), sizeof(D3D12_INPUT_LAYOUT_DESC), 4, 4,
        sizeof(struct D3D12_RT_FORMAT_ARRAY), 4, sizeof(DXGI_SAMPLE_DESC), 4, sizeof(D3D12_CACHED_PIPELINE_STATE), 4, sizeof(D3D12_DEPTH_STENCIL_DESC1), sizeof(D3D12_VIEW_INSTANCING_DESC), 0, 16, 16};
    D3D12_GRAPHICS_PIPELINE_STATE_DESC g = {0}; D3D12_COMPUTE_PIPELINE_STATE_DESC c = {0}; const BYTE *p = s->pPipelineStateSubobjectStream, *e = p + s->SizeInBytes;
    while (p + 8 <= e) {
        unsigned k = *(const unsigned *)p, z, wide; const void *v; if (k >= sizeof Z / sizeof *Z || !(z = Z[k])) break;
        wide = z == 8 && k != 17 || k <= 7 && z >= 8 || k == 12 || k == 19 || k == 22 || k >= 24; v = p + (wide ? 8 : 4);
        if (k == 0) c.pRootSignature = *(ID3D12RootSignature **)v; else if (k == 1) g.VS = *(D3D12_SHADER_BYTECODE *)v; else if (k == 2) g.PS = *(D3D12_SHADER_BYTECODE *)v;
        else if (k == 6) c.CS = *(D3D12_SHADER_BYTECODE *)v; else if (k == 15) g.NumRenderTargets = ((const struct D3D12_RT_FORMAT_ARRAY *)v)->NumRenderTargets;
        p += ((wide ? 8 : 4) + z + 7) & ~7u;
    }
    if (c.CS.BytecodeLength) know_compute(pso, &c); else if (g.VS.BytecodeLength) know_graphics(pso, &g);
}
#define GOT (SUCCEEDED(r) && p && *p)
#define UNUSED (void)c; (void)o
static void after_D_CreateGraphicsPipelineState(Ctx *c, void *o, const D3D12_GRAPHICS_PIPELINE_STATE_DESC *d, REFIID i, void **p, HRESULT r) { UNUSED; (void)i; if (GOT) know_graphics(*p, d); }
static void after_D_CreatePipelineState(Ctx *c, void *o, const D3D12_PIPELINE_STATE_STREAM_DESC *d, REFIID i, void **p, HRESULT r) { UNUSED; (void)i; if (GOT) know_stream(*p, d); }
static void after_P_LoadPipeline(Ctx *c, void *o, const wchar_t *n, const D3D12_PIPELINE_STATE_STREAM_DESC *d, REFIID i, void **p, HRESULT r) { UNUSED; (void)n; (void)i; if (GOT) know_stream(*p, d); }
static void after_P_LoadGraphicsPipeline(Ctx *c, void *o, const wchar_t *n, const D3D12_GRAPHICS_PIPELINE_STATE_DESC *d, REFIID i, void **p, HRESULT r) { UNUSED; (void)n; (void)i; if (GOT) know_graphics(*p, d); }

/* faster shaders from use\<hash>.cso, also while the game runs. Bit k of `twins` = the k-th file by name */
static struct { UINT64 h; char name[64]; FILETIME at; } tf[31]; static int ntf; static SRWLOCK tfl = SRWLOCK_INIT;
static void twin_file(int k, Pso *s) {
    FILE *f; void *b; long n; char p[MAX_PATH + 80]; ID3D12Device *d = NULL;
    snprintf(p, sizeof p, "%suse\\%s", out_, tf[k].name); if (!s->rs || !(f = fopen(p, "rb"))) return;
    fseek(f, 0, SEEK_END); n = ftell(f); rewind(f); b = malloc(n);
    if (b && fread(b, 1, n, f) == (size_t)n && SUCCEEDED(ID3D12PipelineState_GetDevice((ID3D12PipelineState *)s->pso, &IID_ID3D12Device, (void **)&d))) { twin_put(d, s->rs, s->pso, s->key, b, n, 1 << k); IUnknown_Release((IUnknown *)d); }
    free(b); fclose(f);
}
static void twins_for(Pso *s) { AcquireSRWLockShared(&tfl); for (int k = 0; k < ntf; k++) if (tf[k].h == s->key) twin_file(k, s); ReleaseSRWLockShared(&tfl); }
static void twins_load(void) {
    WIN32_FIND_DATAA x; HANDLE s = FindFirstFileA(in_out("use\\*.cso"), &x); int n = 0, fresh[31] = {0};
    if (s == INVALID_HANDLE_VALUE) { ntf = 0; return; }
    AcquireSRWLockExclusive(&tfl);
    do if (n < 31) {
        fresh[n] = n >= ntf || strcmp(tf[n].name, x.cFileName) || CompareFileTime(&tf[n].at, &x.ftLastWriteTime);
        snprintf(tf[n].name, sizeof tf[n].name, "%s", x.cFileName); tf[n].h = _strtoui64(x.cFileName, NULL, 16); tf[n++].at = x.ftLastWriteTime;
    } while (FindNextFileA(s, &x));
    FindClose(s); ntf = n;
    for (int k = 0; k < n; k++) if (fresh[k]) for (int i = 0; psos_ && i < PSOS; i++) if (psos_[i].pso && psos_[i].cs && psos_[i].key == tf[k].h) twin_file(k, &psos_[i]);
    ReleaseSRWLockExclusive(&tfl);
}

/* ---- views: one table for the whole process, by the address of the slot ---- */
typedef struct { UINT64 h; void *res; UINT64 at; unsigned kind, more, size, pad; BYTE d[56]; } View;
enum { VIEWS = 1 << 20 };
static View *views;
static View *find_view(UINT64 h, int make) {
    if (!views || !h) return NULL;
    for (unsigned i = (unsigned)(h * 0x9E3779B97F4A7C15ull >> 44), k = 0; k < 256; k++, i = (i + 1) & (VIEWS - 1)) {
        UINT64 v = views[i].h; if (v == h) return &views[i];
        if (v) continue;
        if (!make) return NULL;
        v = InterlockedCompareExchange64((volatile LONG64 *)&views[i].h, h, 0); if (!v || v == h) return &views[i];
    }
    return NULL;
}
/* what lies in the slots of the heaps the card reads: for every slot, the slot it was copied from */
typedef struct { UINT64 cpu, gpu, n; UINT step; UINT64 *src; } Heap;
static Heap heaps_[256]; static volatile LONG nheaps; static UINT steps_[2]; static __declspec(thread) Heap *last_heap;
static Heap *heap_at(UINT64 cpu) {
    Heap *m = last_heap; if (m && cpu - m->cpu < m->n * m->step) return m;
    for (int i = min(nheaps, 256) - 1; i >= 0; i--) if (heaps_[i].src && cpu - heaps_[i].cpu < heaps_[i].n * heaps_[i].step) return last_heap = &heaps_[i];
    return NULL;
}
static void view_is(UINT64 h, int kind, void *res, UINT64 at, unsigned more, const void *d, unsigned n) {
    View *v = find_view(h, 1); Heap *m; if (!v) return;
    v->kind = kind; v->res = res; v->at = at; v->more = more; v->size = d ? n : 0; if (d) memcpy(v->d, d, n);
    if ((m = heap_at(h))) m->src[(h - m->cpu) / m->step] = 0;
}
static void slots_copied(UINT64 to, UINT64 from, UINT n, int type) { Heap *m = type < 2 ? heap_at(to) : NULL; if (m) for (UINT i = 0; i < n; i++) m->src[(to - m->cpu) / m->step + i] = from + (UINT64)steps_[type] * i; }
static View *view_in(UINT64 gpu, UINT i) {
    for (int j = min(nheaps, 256) - 1; j >= 0; j--) {
        Heap *m = &heaps_[j]; UINT64 k; if (!m->src || gpu - m->gpu >= m->n * m->step) continue;
        k = (gpu - m->gpu) / m->step + i; return k >= m->n ? NULL : find_view(m->src[k] ? m->src[k] : m->cpu + m->step * k, 0);
    }
    return NULL;
}
static void after_D_CreateDescriptorHeap(Ctx *c, void *o, const D3D12_DESCRIPTOR_HEAP_DESC *d, REFIID i, void **p, HRESULT r) {
    Heap h = {0}; LONG k; UNUSED; (void)i; if (!GOT || d->Type > 1) return;
    for (int t = 0; t < 2; t++) if (!steps_[t]) steps_[t] = device_vt(o)->GetDescriptorHandleIncrementSize(o, t);
    if (!(d->Flags & 1)) return;
    ((void (STDMETHODCALLTYPE *)(void *, UINT64 *))((void **)*(void **)*p)[9])(*p, &h.cpu); ((void (STDMETHODCALLTYPE *)(void *, UINT64 *))((void **)*(void **)*p)[10])(*p, &h.gpu);
    h.n = d->NumDescriptors; h.step = steps_[d->Type]; h.src = VirtualAlloc(NULL, h.n * 8, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    k = InterlockedIncrement(&nheaps) - 1; if (k < 256) heaps_[k] = h; else say("too many heaps for the lab");
}
static int before_D_CreateRenderTargetView(Ctx *c, void *o, void *r, const D3D12_RENDER_TARGET_VIEW_DESC *v, D3D12_CPU_DESCRIPTOR_HANDLE h) { UNUSED; view_is(h.ptr, 'R', r, 0, 0, v, sizeof *v); return 0; }
static int before_D_CreateDepthStencilView(Ctx *c, void *o, void *r, const D3D12_DEPTH_STENCIL_VIEW_DESC *v, D3D12_CPU_DESCRIPTOR_HANDLE h) { UNUSED; view_is(h.ptr, 'D', r, 0, 0, v, sizeof *v); return 0; }
static int before_D_CreateShaderResourceView(Ctx *c, void *o, void *r, const D3D12_SHADER_RESOURCE_VIEW_DESC *v, D3D12_CPU_DESCRIPTOR_HANDLE h) {
    UNUSED; view_is(h.ptr, v && v->ViewDimension == D3D12_SRV_DIMENSION_RAYTRACING_ACCELERATION_STRUCTURE ? 'A' : 't', r, 0, 0, v, sizeof *v); return 0;
}
static int before_D_CreateUnorderedAccessView(Ctx *c, void *o, void *r, void *n, const D3D12_UNORDERED_ACCESS_VIEW_DESC *v, D3D12_CPU_DESCRIPTOR_HANDLE h) { UNUSED; view_is(h.ptr, 'u', r, (UINT64)n, 0, v, sizeof *v); return 0; }
static int before_D_CreateConstantBufferView(Ctx *c, void *o, const D3D12_CONSTANT_BUFFER_VIEW_DESC *v, D3D12_CPU_DESCRIPTOR_HANDLE h) { UNUSED; view_is(h.ptr, 'b', NULL, v ? v->BufferLocation : 0, v ? v->SizeInBytes : 0, NULL, 0); return 0; }
static int before_D_CreateSampler(Ctx *c, void *o, const D3D12_SAMPLER_DESC *v, D3D12_CPU_DESCRIPTOR_HANDLE h) { UNUSED; view_is(h.ptr, 's', NULL, 0, 0, v, sizeof *v); return 0; }
static int before_D_CopyDescriptorsSimple(Ctx *c, void *o, UINT n, D3D12_CPU_DESCRIPTOR_HANDLE d, D3D12_CPU_DESCRIPTOR_HANDLE s, D3D12_DESCRIPTOR_HEAP_TYPE k) { UNUSED; slots_copied(d.ptr, s.ptr, n, k); return 0; }
static int before_D_CopyDescriptors(Ctx *c, void *o, UINT nd, const D3D12_CPU_DESCRIPTOR_HANDLE *d, const UINT *dn, UINT ns, const D3D12_CPU_DESCRIPTOR_HANDLE *s, const UINT *sn, D3D12_DESCRIPTOR_HEAP_TYPE k) {
    UINT i = 0, a = 0, j = 0, b = 0; UNUSED; if (k > 1) return 0;
    while (i < nd && j < ns) {
        slots_copied(d[i].ptr + (UINT64)steps_[k] * a, s[j].ptr + (UINT64)steps_[k] * b, 1, k);
        if (++a >= (dn ? dn[i] : 1)) { a = 0; i++; }
        if (++b >= (sn ? sn[j] : 1)) { b = 0; j++; }
    }
    return 0;
}

/* ---- layouts (root signatures) and buffers ---- */
typedef struct { int param, type; char kind; UINT space, reg, n, at; } Range; /* type: 0 table, 1 constants, 2 b, 3 t, 4 u */
typedef struct { void *rs, *blob; SIZE_T size; int n; Range r[96]; } Layout;
static Layout *lay_[512]; static volatile LONG nlay;
static Layout *layout_of(void *rs) { for (int i = min(nlay, 512) - 1; i >= 0; i--) if (lay_[i] && lay_[i]->rs == rs) return lay_[i]; return NULL; }
static void after_D_CreateRootSignature(Ctx *c, void *o, UINT m, const void *b, SIZE_T n, REFIID i, void **p, HRESULT r) {
    static HRESULT (WINAPI *des)(LPCVOID, SIZE_T, REFIID, void **); ID3D12VersionedRootSignatureDeserializer *x; const D3D12_VERSIONED_ROOT_SIGNATURE_DESC *v; const D3D12_ROOT_SIGNATURE_DESC *d; Layout *l; LONG k; UNUSED; (void)m; (void)i;
    if (!GOT) return;
    if (!des) { char q[MAX_PATH]; GetSystemDirectoryA(q, MAX_PATH - 20); strcat(q, "\\d3d12.dll"); *(void **)&des = (void *)GetProcAddress(GetModuleHandleA(q), "D3D12CreateVersionedRootSignatureDeserializer"); }
    if (!des || FAILED(des(b, n, &IID_ID3D12VersionedRootSignatureDeserializer, (void **)&x))) return;
    if (SUCCEEDED(x->lpVtbl->GetRootSignatureDescAtVersion(x, D3D_ROOT_SIGNATURE_VERSION_1_0, &v)) && (l = calloc(1, sizeof *l)) && (l->blob = malloc(n))) {
        memcpy(l->blob, b, n); l->size = n; d = &v->Desc_1_0;
        for (UINT q = 0; q < d->NumParameters; q++) {
            const D3D12_ROOT_PARAMETER *a = &d->pParameters[q]; UINT at = 0;
            if (a->ParameterType == D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS) { if (l->n < 96) l->r[l->n++] = (Range){q, 1, 'k', a->Constants.RegisterSpace, a->Constants.ShaderRegister, a->Constants.Num32BitValues, 0}; }
            else if (a->ParameterType) { if (l->n < 96) l->r[l->n++] = (Range){q, a->ParameterType, "  btu"[a->ParameterType], a->Descriptor.RegisterSpace, a->Descriptor.ShaderRegister, 1, 0}; }
            else for (UINT j = 0; j < a->DescriptorTable.NumDescriptorRanges && l->n < 96; j++) {
                const D3D12_DESCRIPTOR_RANGE *g = &a->DescriptorTable.pDescriptorRanges[j]; if (g->OffsetInDescriptorsFromTableStart != ~0u) at = g->OffsetInDescriptorsFromTableStart;
                l->r[l->n++] = (Range){q, 0, "tubs"[g->RangeType], g->RegisterSpace, g->BaseShaderRegister, g->NumDescriptors, at}; at += g->NumDescriptors;
            }
        }
        l->rs = *p; k = InterlockedIncrement(&nlay) - 1; if (k < 512) lay_[k] = l;
    }
    x->lpVtbl->Release(x);
}
typedef struct { UINT64 va, n; ID3D12Resource *r; } Mem;
static Mem mem_[65536]; static volatile LONG nmem;
static void res_is(void *r, const D3D12_RESOURCE_DESC *d) { LONG k; if (d->Dimension != 1 || (k = InterlockedIncrement(&nmem) - 1) >= 65536) return; mem_[k].n = d->Width; mem_[k].r = r; mem_[k].va = ID3D12Resource_GetGPUVirtualAddress((ID3D12Resource *)r); }
static void after_D_CreateCommittedResource(Ctx *c, void *o, const D3D12_HEAP_PROPERTIES *h, int f, const D3D12_RESOURCE_DESC *d, int s, const void *v, REFIID i, void **p, HRESULT r) { UNUSED; (void)h; (void)f; (void)s; (void)v; (void)i; if (GOT) res_is(*p, d); }
static void after_D_CreatePlacedResource(Ctx *c, void *o, void *h, UINT64 at, const D3D12_RESOURCE_DESC *d, int s, const void *v, REFIID i, void **p, HRESULT r) { UNUSED; (void)h; (void)at; (void)s; (void)v; (void)i; if (GOT) res_is(*p, d); }

/* ---- how long the card works on every step: a stamp each time the work changes, read back some frames later. gpu.txt in the lab's folder asks for 60 frames, the answer is gpu.bin ---- */
enum { SEGS = 384, RECS = 1536, CAP = 60 };
typedef struct { int kind, n, w, h, x, y, z, targets; UINT64 key; } Seg; /* 1 draw, 2 compute, 3 copy, 4 clear, 5 ray tracing build, 6 rays */
typedef struct { volatile LONG used; int base, nq, sent; LONG frame; UINT64 queue; int order; Seg seg[SEGS]; } Rec;
static Rec *recs; static ID3D12QueryHeap *qheap; static volatile UINT64 *stamps; static ID3D12Resource *stamp_back; static volatile LONG next_rec, exec_no; static FILE *gpuf; static LONG cap_from, cap_to; static UINT64 gpu_hz;
static void gpu_start(ID3D12Device *d) {
    D3D12_QUERY_HEAP_DESC q = {D3D12_QUERY_HEAP_TYPE_TIMESTAMP, RECS * SEGS, 0}; D3D12_HEAP_PROPERTIES hp = {D3D12_HEAP_TYPE_READBACK};
    D3D12_RESOURCE_DESC r = {D3D12_RESOURCE_DIMENSION_BUFFER, 0, RECS * SEGS * 8ull, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR}; Rec *m; static volatile LONG once; ID3D12DeviceVtbl *v = device_vt(d);
    if (InterlockedExchange(&once, 1)) return;
    m = (Rec *)VirtualAlloc(NULL, sizeof(Rec) * RECS, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!m || FAILED(v->CreateQueryHeap(d, &q, &IID_ID3D12QueryHeap, (void **)&qheap)) || FAILED(v->CreateCommittedResource(d, &hp, 0, &r, D3D12_RESOURCE_STATE_COPY_DEST, NULL, &IID_ID3D12Resource, (void **)&stamp_back))
        || FAILED(ID3D12Resource_Map(stamp_back, 0, NULL, (void **)&stamps))) { say("no timestamps on this card"); return; }
    for (int i = 0; i < RECS; i++) m[i].base = i * SEGS;
    recs = m;
}
static void stamp(Ctx *c, Rec *r) { LVT(c)->EndQuery(c->real, qheap, D3D12_QUERY_TYPE_TIMESTAMP, r->base + r->nq); }
static void rec_open(Ctx *c) {
    if (c->rec && !((Rec *)c->rec)->sent) InterlockedExchange(&((Rec *)c->rec)->used, 0); /* recorded, never sent */
    c->rec = NULL; if (!recs || !cap_to || (c->type != D3D12_COMMAND_LIST_TYPE_DIRECT && c->type != D3D12_COMMAND_LIST_TYPE_COMPUTE)) return;
    for (int k = 0; k < RECS; k++) { Rec *r = &recs[(unsigned)InterlockedIncrement(&next_rec) % RECS]; if (!InterlockedCompareExchange(&r->used, 1, 0)) { r->nq = r->sent = 0; c->rec = r; c->new_rt = 1; return; } }
}
static void step(Ctx *c, int kind, int x, int y, int z) {
    Rec *r = c->rec; Seg *g; if (!r) return;
    g = r->nq ? &r->seg[r->nq - 1] : NULL;
    if (!g || g->kind != kind || (kind == 1 && c->new_rt) || (kind == 2 && g->key != key_of(c->pso)) || kind > 4) {
        if (r->nq >= SEGS - 1) return;
        stamp(c, r); g = &r->seg[r->nq++]; memset(g, 0, sizeof *g); g->kind = kind; g->x = x; g->y = y; g->z = z; g->key = key_of(c->pso); g->w = c->vw; g->h = c->vh;
        if (kind == 1) { g->targets = c->rt[9] > 8 ? 0 : (int)c->rt[9]; c->new_rt = 0; }
    }
    g->n++;
}
static int before_L_Close(Ctx *c, void *o) {
    Rec *r = c->rec; (void)o; if (r && r->nq) { stamp(c, r); r->nq++; LVT(c)->ResolveQueryData(c->real, qheap, D3D12_QUERY_TYPE_TIMESTAMP, r->base, r->nq, stamp_back, r->base * 8ull); } return 0;
}
static int before_Q_ExecuteCommandLists(Ctx *c, void *o, UINT n, ID3D12CommandList *const *l) {
    if (recs && !gpu_hz) ((ID3D12CommandQueueVtbl *)c->was)->GetTimestampFrequency(o, &gpu_hz);
    for (UINT i = 0; i < n; i++) if (ours((void *)l[i])) { Ctx *k = CTX(l[i]); Rec *r = k->rec; if (r) { r->frame = frame; r->queue = (UINT64)o; r->order = InterlockedIncrement(&exec_no); r->sent = 1; k->rec = NULL; } }
    return 0;
}
static void gpu_read(void) {
    if (!recs) return;
    if (!cap_to) {
        if (frame % 16 || GetFileAttributesA(in_out("gpu.txt")) == INVALID_FILE_ATTRIBUTES) return;
        DeleteFileA(in_out("gpu.txt")); if (!(gpuf = fopen(in_out("gpu.tmp"), "wb"))) return;
        fwrite(&gpu_hz, 8, 1, gpuf); cap_from = frame + 4; cap_to = cap_from + CAP; return;
    }
    for (int i = 0; i < RECS; i++) {
        Rec *r = &recs[i]; if (!r->used || !r->sent || frame - r->frame < 6) continue;
        if (r->frame >= cap_from && r->frame < cap_to && r->nq > 1) {
            fwrite((void *)&r->frame, 4, 1, gpuf); fwrite(&r->nq, 4, 1, gpuf); fwrite(&r->queue, 8, 1, gpuf); fwrite(&r->order, 4, 1, gpuf); fwrite((void *)(stamps + r->base), 8, r->nq, gpuf); fwrite(r->seg, sizeof(Seg), r->nq, gpuf);
        }
        InterlockedExchange(&r->used, 0);
    }
    if (frame > cap_to + 12) { cap_to = 0; fclose(gpuf); gpuf = NULL; MoveFileExA(in_out("gpu.tmp"), in_out("gpu.bin"), MOVEFILE_REPLACE_EXISTING); say("gpu times written"); }
}

/* ---- what the game sets ---- */
#define SAME(f, v) (c->f == (v) ? 1 : (c->f = (v), 0))
static int before_L_Reset(Ctx *c, void *o, void *a, void *p) { (void)o; (void)a; forget(c); memset(c->nconsts, 0, sizeof c->nconsts); c->pso = p; return 0; }
static void after_L_Reset(Ctx *c, void *o, void *a, void *p, HRESULT r) { (void)o; (void)a; (void)p; if (SUCCEEDED(r)) rec_open(c); }
static int before_L_SetPipelineState(Ctx *c, void *o, void *p) { (void)o; return SAME(pso, p); }
static int before_L_SetPipelineState1(Ctx *c, void *o, void *p) { (void)o; return SAME(pso, p); }
static int sig(Ctx *c, int i, void *p) { if (c->rs[i] == p) return 1; c->rs[i] = p; memset(c->root[i], 0xFE, sizeof c->root[i]); memset(c->nconsts[i], 0, sizeof c->nconsts[i]); return 0; }
static int before_L_SetComputeRootSignature(Ctx *c, void *o, void *p) { (void)o; return sig(c, 1, p); }
static int before_L_SetGraphicsRootSignature(Ctx *c, void *o, void *p) { (void)o; return sig(c, 0, p); }
static int root(Ctx *c, int s, UINT i, UINT64 v) { return i > 63 ? 0 : SAME(root[s][i], v); }
#define ROOT(N, S, T, V) static int before_L_##N(Ctx *c, void *o, UINT i, T v) { (void)o; return root(c, S, i, V); }
ROOT(SetComputeRootDescriptorTable, 1, D3D12_GPU_DESCRIPTOR_HANDLE, v.ptr) ROOT(SetGraphicsRootDescriptorTable, 0, D3D12_GPU_DESCRIPTOR_HANDLE, v.ptr)
ROOT(SetComputeRootConstantBufferView, 1, UINT64, v) ROOT(SetGraphicsRootConstantBufferView, 0, UINT64, v) ROOT(SetComputeRootShaderResourceView, 1, UINT64, v)
ROOT(SetGraphicsRootShaderResourceView, 0, UINT64, v) ROOT(SetComputeRootUnorderedAccessView, 1, UINT64, v) ROOT(SetGraphicsRootUnorderedAccessView, 0, UINT64, v)
static int consts(Ctx *c, int s, UINT i, UINT n, const void *p, UINT at) {
    int same; if (i > 15 || at + n > 64) return 0;
    same = c->nconsts[s][i] >= (int)(at + n) && !memcmp(c->consts[s][i] + at, p, n * 4); memcpy(c->consts[s][i] + at, p, n * 4); if (c->nconsts[s][i] < (int)(at + n)) c->nconsts[s][i] = (int)(at + n);
    return same;
}
static int before_L_SetComputeRoot32BitConstants(Ctx *c, void *o, UINT i, UINT n, const void *p, UINT at) { (void)o; return consts(c, 1, i, n, p, at); }
static int before_L_SetGraphicsRoot32BitConstants(Ctx *c, void *o, UINT i, UINT n, const void *p, UINT at) { (void)o; return consts(c, 0, i, n, p, at); }
static int before_L_SetComputeRoot32BitConstant(Ctx *c, void *o, UINT i, UINT v, UINT at) { (void)o; return consts(c, 1, i, 1, &v, at); }
static int before_L_SetGraphicsRoot32BitConstant(Ctx *c, void *o, UINT i, UINT v, UINT at) { (void)o; return consts(c, 0, i, 1, &v, at); }
static int before_L_RSSetViewports(Ctx *c, void *o, UINT n, const D3D12_VIEWPORT *v) { int w = n ? (int)v->Width : 0, h = n ? (int)v->Height : 0, s = c->vw == w && c->vh == h; (void)o; c->vw = w; c->vh = h; return s; }
static int before_L_OMSetRenderTargets(Ctx *c, void *o, UINT n, const D3D12_CPU_DESCRIPTOR_HANDLE *h, BOOL one, const D3D12_CPU_DESCRIPTOR_HANDLE *d) {
    UINT64 r[10] = {0}; (void)o; r[8] = d ? d->ptr : 0; r[9] = n; for (UINT i = 0; h && i < n && i < 8; i++) r[i] = h[one ? 0 : i].ptr;
    if (!memcmp(r, c->rt, sizeof r)) return 1;
    c->new_rt = 1; memcpy(c->rt, r, sizeof r); return 0;
}
static int before_L_DrawInstanced(Ctx *c, void *o, UINT a, UINT b, UINT s, UINT i) { (void)o; (void)s; (void)i; step(c, 1, a, b, 0); return 0; }
static int before_L_DrawIndexedInstanced(Ctx *c, void *o, UINT a, UINT b, UINT s, INT v, UINT i) { (void)o; (void)s; (void)v; (void)i; step(c, 1, a, b, 0); return 0; }
static int before_L_Dispatch(Ctx *c, void *o, UINT x, UINT y, UINT z) { (void)o; step(c, 2, x, y, z); return 0; }
static int before_L_DispatchRays(Ctx *c, void *o, const D3D12_DISPATCH_RAYS_DESC *d) { (void)o; step(c, 6, d->Width, d->Height, d->Depth); return 0; }
static int before_L_ExecuteIndirect(Ctx *c, void *o, void *s, UINT n, void *a, UINT64 b, void *d, UINT64 e) { (void)o; (void)s; (void)a; (void)b; (void)d; (void)e; step(c, compute_now(c) ? 2 : 1, -1, n, 0); return 0; }
static int before_L_BuildRaytracingAccelerationStructure(Ctx *c, void *o, const D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC *d, UINT n, const void *p) { (void)o; (void)n; (void)p; step(c, 5, d->Inputs.Type, d->Inputs.NumDescs, 0); return 0; }
static int before_L_CopyBufferRegion(Ctx *c, void *o, void *d, UINT64 a, void *s, UINT64 b, UINT64 n) { (void)o; (void)d; (void)a; (void)s; (void)b; step(c, 3, (int)(n >> 10), 0, 0); return 0; }
static int before_L_CopyTextureRegion(Ctx *c, void *o, const void *d, UINT x, UINT y, UINT z, const void *s, const void *b) { (void)o; (void)d; (void)x; (void)y; (void)z; (void)s; (void)b; step(c, 3, 0, 0, 0); return 0; }
static int before_L_CopyResource(Ctx *c, void *o, void *d, void *s) { (void)o; (void)d; (void)s; step(c, 3, 0, 0, 0); return 0; }
static int before_L_ClearDepthStencilView(Ctx *c, void *o, D3D12_CPU_DESCRIPTOR_HANDLE h, D3D12_CLEAR_FLAGS f, FLOAT d, UINT8 s, UINT n, const D3D12_RECT *r) { (void)o; (void)h; (void)f; (void)d; (void)s; (void)n; (void)r; step(c, 4, 0, 0, 0); return 0; }
static int before_L_ClearRenderTargetView(Ctx *c, void *o, D3D12_CPU_DESCRIPTOR_HANDLE h, const FLOAT *f, UINT n, const D3D12_RECT *r) { (void)o; (void)h; (void)f; (void)n; (void)r; step(c, 4, 0, 0, 0); return 0; }
static void track_start(void) {
    views = (View *)VirtualAlloc(NULL, sizeof(View) * VIEWS, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE); psos_ = (Pso *)VirtualAlloc(NULL, sizeof(Pso) * PSOS, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE); twins_load();
}
