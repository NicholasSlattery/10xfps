/* the calls that need more than copying, by hand */
static Ctx *stand_in(void **p, int type) { /* a new command list: the game gets our object, which knows the real one */
    ID3D12GraphicsCommandList7 *r = *p; Ctx *c = (Ctx *)VirtualAlloc(NULL, sizeof *c, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE); void **vt = *(void ***)r; int n = SLOT(ID3D12GraphicsCommandList7, Barrier) + 1;
    HMODULE h = NULL; char m[MAX_PATH] = ""; GetModuleHandleExA(6, (char *)caller, &h); GetModuleFileNameA(h, m, sizeof m);
    if (!c) return NULL;
    if (strstr(m, "\\dxgi.dll") || strstr(m, "D3D12Core.dll") || strstr(m, "\\d3d12.dll")) { VirtualFree(c, 0, MEM_RELEASE); return NULL; } /* Windows' own lists stay as they are */
    c->kind = 'L'; c->type = type; c->real = r; forget(c);
    c->tab[0].magic = MAGIC; c->tab[0].of = c; c->tab[0].rtti = vt[-1]; c->tab[0].from = vt; hook_L(c->tab[0].vt, n); c->n = n; c->face = c->tab[0].vt; *p = &c->face; /* slots beyond what we know stay empty */
    return c;
}
static HRESULT STDMETHODCALLTYPE L_QueryInterface(ID3D12GraphicsCommandList7 *o, REFIID i, void **p) {
    Ctx *c = CTX(o); static volatile LONG said; HRESULT r; const IID *known[] = {&IID_IUnknown, &IID_ID3D12Object, &IID_ID3D12DeviceChild, &IID_ID3D12CommandList, &IID_ID3D12GraphicsCommandList, &IID_ID3D12GraphicsCommandList1, &IID_ID3D12GraphicsCommandList2, &IID_ID3D12GraphicsCommandList3, &IID_ID3D12GraphicsCommandList4, &IID_ID3D12GraphicsCommandList5, &IID_ID3D12GraphicsCommandList6, &IID_ID3D12GraphicsCommandList7};
    r = LVT(c)->QueryInterface(c->real, i, p); if (FAILED(r) || !p) return r;
    for (int k = 0; k < (int)(sizeof known / sizeof *known); k++) if (IsEqualIID(i, known[k])) { *p = o; return r; } /* the real one has counted the reference */
    if (InterlockedIncrement(&said) < 10) { HMODULE h = NULL; char m[MAX_PATH] = "?"; GetModuleHandleExA(6, (char *)_ReturnAddress(), &h); GetModuleFileNameA(h, m, sizeof m); say("a list was asked for {%08lx} by %s, which we do not stand in for", i->Data1, m); }
    return r;
}
static ULONG STDMETHODCALLTYPE L_Release(ID3D12GraphicsCommandList7 *o) { Ctx *c = CTX(o); ULONG n; wait_done(c->seq); n = LVT(c)->Release(c->real); if (!n) { up_drop(c); if (c->up) VirtualFree(c->up, 0, MEM_RELEASE); c->tab[0].magic = 0; VirtualFree(c, 0, MEM_RELEASE); } return n; }
typedef struct { ID3D12CommandAllocator *a; ID3D12PipelineState *s; } A_Reset;
static HRESULT STDMETHODCALLTYPE L_Reset(ID3D12GraphicsCommandList7 *o, ID3D12CommandAllocator *a, ID3D12PipelineState *s) {
    Ctx *c = CTX(o); HRESULT r;
    if (threaded && !gave_up && helper && on_main()) { A_Reset *A = note(c, OP_RESET, sizeof *A); A->a = a; A->s = s; c->by_note = 1; c->al = al_of(a, 1); sent(A, 0); return S_OK; }
    if (on_main()) drain(); else { UINT64 q = *al_of(a, 0); if (done < q) { h_al++; wait_done(q); } wait_done(c->seq); }
    c->by_note = 0; c->al = NULL; r = real_L_Reset(c, a, s); up_drop(c); c->up_sent = 0; return r;
}
typedef struct { D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC d; UINT n; D3D12_RAYTRACING_ACCELERATION_STRUCTURE_POSTBUILD_INFO_DESC p[4]; D3D12_RAYTRACING_GEOMETRY_DESC g[1]; } A_Build;
static void STDMETHODCALLTYPE L_BuildRaytracingAccelerationStructure(ID3D12GraphicsCommandList7 *o, const D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC *d, UINT n, const D3D12_RAYTRACING_ACCELERATION_STRUCTURE_POSTBUILD_INFO_DESC *p) {
    Ctx *c = CTX(o); int bottom = d->Inputs.Type == D3D12_RAYTRACING_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL; UINT k = bottom ? d->Inputs.NumDescs : 0;
    if (noted(c)) {
        if (n <= 4 && k <= 4096) {
            A_Build *A = note(c, OP_BUILD, sizeof *A + k * sizeof A->g[0]); A->d = *d; A->n = n; for (UINT i = 0; i < n; i++) A->p[i] = p[i];
            for (UINT i = 0; i < k; i++) A->g[i] = d->Inputs.DescsLayout == D3D12_ELEMENTS_LAYOUT_ARRAY ? d->Inputs.pGeometryDescs[i] : *d->Inputs.ppGeometryDescs[i];
            if (bottom) { A->d.Inputs.DescsLayout = D3D12_ELEMENTS_LAYOUT_ARRAY; A->d.Inputs.pGeometryDescs = A->g; }
            sent(A, 0); return;
        }
        drain();
    }
    real_L_BuildRaytracingAccelerationStructure(c, d, n, p);
}
typedef struct { ID3D12CommandQueue *o; UINT n; ID3D12CommandList *l[1]; } A_Exec;
static void STDMETHODCALLTYPE Q_ExecuteCommandLists(ID3D12CommandQueue *o, UINT n, ID3D12CommandList *const *l) {
    Ctx *c = CTX(o); static int calls; static DWORD who;
    if (threaded && !gave_up && helper && on_main() && n) {
        A_Exec *A = note(c, OP_EXEC, sizeof *A + n * sizeof *l); A->o = o; A->n = n; memcpy(A->l, l, n * sizeof *l); sent(A, 1);
        for (UINT i = 0; i < n; i++) if (ours((void *)l[i])) CTX(l[i])->seq = c->seq; /* nobody resets these before they are handed in */
        return;
    }
    if (threaded && !helper && (!sw_hooked || GetCurrentThreadId() == present_tid)) { DWORD me = GetCurrentThreadId(); if (me != who) { who = me; calls = 0; } else if (++calls > 200) helper_start(); } /* the thread that keeps handing in lists is the main one */
    if (helper) { if (on_main()) drain(); else { wait_done(c->seq); for (UINT i = 0; i < n; i++) if (ours((void *)l[i])) wait_done(CTX(l[i])->seq); } }
    real_Q_ExecuteCommandLists(c, o, n, l);
}
static void run_note(Note *n) {
    Ctx *c = n->c;
    if (n->op == OP_RESET) { A_Reset *A = (void *)(n + 1); HRESULT r = real_L_Reset(c, A->a, A->s); up_drop(c); c->up_sent = 0; if (FAILED(r)) say("Reset failed on the helper: %08lx", r); }
    else if (n->op == OP_BUILD) { A_Build *A = (void *)(n + 1); real_L_BuildRaytracingAccelerationStructure(c, &A->d, A->n, A->n ? A->p : NULL); }
    else if (n->op == OP_EXEC) { A_Exec *A = (void *)(n + 1); real_Q_ExecuteCommandLists(c, A->o, A->n, A->l); }
    else if (n->op == 0xFFFE) present_note(c, (A_Present *)(n + 1));
    else run_op(n);
}
