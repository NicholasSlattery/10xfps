/* lab: everything one compute step reads and writes in a real frame, saved to grab\<hash>-<use>.bin, so that rewritten shaders can be tried outside the game (templates/replay12.cpp).
 * grab.txt = one line per step: the shader's hash, and which use of it in the frame (0 = the first). The proof that a grab is whole: the untouched shader gives the game's own bits again.
 * Not possible: draws, ray tracing inside a compute step, shaders whose register list was taken out. */
typedef struct { int kind, space, slot, state; UINT64 bytes; UINT xyz[4]; D3D12_RESOURCE_DESC rd; BYTE view[56]; int has_view, plane, raw, pad; } GrabRec;
/* kinds: a groups (space, slot = the card's maker and number), R layout, k constants (slot = parameter), b constant buffer, t input, s sampler, u output before, o output after */
typedef struct { GrabRec r; ID3D12Resource *rb; void *mem; int want; } GrabItem;
typedef struct { UINT64 key; int nth, seen, done; } Wish;
static GrabItem gr_i[1024]; static int gr_n; static Wish gr_w[64]; static int gr_wn; static volatile LONG gr_on; static LONG gr_since; static ID3D12Device *gr_d;
static __declspec(thread) int gr_cur; static SRWLOCK gr_l = SRWLOCK_INIT;

static ID3D12Resource *gr_back(UINT64 n) {
    D3D12_HEAP_PROPERTIES hp = {D3D12_HEAP_TYPE_READBACK}; D3D12_RESOURCE_DESC d = {D3D12_RESOURCE_DIMENSION_BUFFER, 0, n, 1, 1, 1, 0, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, 0}; ID3D12Resource *o = NULL;
    if (FAILED(device_vt(gr_d)->CreateCommittedResource(gr_d, &hp, 0, &d, D3D12_RESOURCE_STATE_COPY_DEST, NULL, &IID_ID3D12Resource, (void **)&o))) say("grab: no room for %llu bytes", n);
    return o;
}
static GrabItem *gr_new(int kind, UINT space, UINT slot, int want) { GrabItem *g; static GrabItem none; if (gr_n >= 1024) return &none; g = &gr_i[gr_n++]; memset(g, 0, sizeof *g); g->r.kind = kind; g->r.space = space; g->r.slot = slot; g->want = want; return g; }
static void gr_bytes(GrabItem *g, const void *p, SIZE_T n) { if ((g->mem = malloc(n))) { memcpy(g->mem, p, n); g->r.bytes = n; } }
static void gr_buffer(Ctx *c, GrabItem *g, ID3D12Resource *r, UINT64 at, UINT64 n) { if (!n || n > 400u << 20) return; if ((g->rb = gr_back(n))) { g->r.bytes = n; LVT(c)->CopyBufferRegion(c->real, g->rb, 0, r, at, n); } }
static UINT gr_texel(int f) { return f <= 4 ? 16 : f <= 8 ? 12 : f <= 22 ? 8 : f <= 47 ? 4 : f <= 59 ? 2 : f <= 65 ? 1 : 4; }
static int gr_desc(ID3D12Resource *r, D3D12_RESOURCE_DESC *d) { /* a slot nobody reads may hold something that is long gone */
    __try { ((void (STDMETHODCALLTYPE *)(void *, D3D12_RESOURCE_DESC *))((void **)*(void **)r)[10])(r, d); return d->Dimension >= 1 && d->Dimension <= 4; } __except (1) { return 0; }
}
static void gr_thing(Ctx *c, GrabItem *g, View *v) {
    ID3D12Resource *r = v->res; D3D12_RESOURCE_DESC *d = &g->r.rd; if (!r || !gr_desc(r, d)) return;
    if (v->size) { memcpy(g->r.view, v->d, v->size); g->r.has_view = 1; }
    if (d->Dimension == 1) {
        UINT64 at = 0, n = d->Width;
        if (g->r.has_view) {
            const D3D12_SHADER_RESOURCE_VIEW_DESC *s = (void *)v->d; const D3D12_UNORDERED_ACCESS_VIEW_DESC *u = (void *)v->d; int in = g->r.kind == 't';
            UINT st = in ? s->Buffer.StructureByteStride : u->Buffer.StructureByteStride, num = in ? s->Buffer.NumElements : u->Buffer.NumElements; UINT64 first = in ? s->Buffer.FirstElement : u->Buffer.FirstElement;
            if (!st) st = v->d[0] == DXGI_FORMAT_R32_TYPELESS ? 4 : gr_texel(*(int *)v->d);
            at = first * st; n = (UINT64)num * st; if (at >= d->Width) return; if (at + n > d->Width) n = d->Width - at;
        }
        gr_buffer(c, g, r, at, n); return;
    }
    {
        UINT subs = d->MipLevels * (d->Dimension == 4 ? 1 : d->DepthOrArraySize), from = 0; D3D12_PLACED_SUBRESOURCE_FOOTPRINT *fp; UINT64 n = 0;
        if (g->r.has_view && (*(UINT *)v->d == DXGI_FORMAT_X32_TYPELESS_G8X24_UINT || *(UINT *)v->d == DXGI_FORMAT_X24_TYPELESS_G8_UINT)) from = subs, g->r.plane = 1; /* the stencil half */
        if (d->SampleDesc.Count != 1 || !(fp = calloc(subs, sizeof *fp))) return;
        device_vt(gr_d)->GetCopyableFootprints(gr_d, d, from, subs, 0, fp, NULL, NULL, &n);
        if (n && n < 400u << 20 && (g->rb = gr_back(n))) {
            g->r.bytes = n;
            for (UINT i = 0; i < subs; i++) { D3D12_TEXTURE_COPY_LOCATION a = {r, D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX}, b = {g->rb, D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT}; a.SubresourceIndex = from + i; b.PlacedFootprint = fp[i]; LVT(c)->CopyTextureRegion(c->real, &b, 0, 0, 0, &a, NULL); }
        }
        free(fp);
    }
}
static Mem *gr_mem(UINT64 at) { for (LONG q = min(nmem, 65536) - 1; q >= 0; q--) if (mem_[q].va && at - mem_[q].va < mem_[q].n) return &mem_[q]; return NULL; }
static void gr_state(Ctx *c, ID3D12Resource *r, int from, int to) { D3D12_RESOURCE_BARRIER b = {0}; b.Transition.pResource = r; b.Transition.Subresource = ~0u; b.Transition.StateBefore = from; b.Transition.StateAfter = to; LVT(c)->ResourceBarrier(c->real, 1, &b); }
static void gr_walk(Ctx *c, Pso *s, Layout *l, int kind, int w) { /* kind: 'i' inputs, 'u' outputs before, 'o' outputs after */
    for (int j = 0; j < s->nuse; j++) {
        Use *u = &s->use[j]; if ((u->kind == 'u') == (kind == 'i')) continue;
        for (UINT reg = u->lo; reg <= u->hi && reg < u->lo + 128; reg++) for (int k = 0; k < l->n; k++) {
            Range *g = &l->r[k]; UINT64 at = c->root[1][g->param]; if (g->kind != u->kind || g->space != u->space || reg < g->reg || reg - g->reg >= g->n) continue;
            if (g->type) { /* an address right in the layout */
                Mem *m = gr_mem(at); GrabItem *i; UINT64 n; if (!m) break;
                n = m->va + m->n - at; if (u->kind == 'b' && n > 65536) n = 65536;
                i = gr_new(u->kind == 'u' ? kind : u->kind, u->space, reg, w); i->r.raw = 1; if (u->kind == 'u') gr_state(c, m->r, 8, 0x800); gr_buffer(c, i, m->r, at - m->va, n); if (u->kind == 'u') gr_state(c, m->r, 0x800, 8);
            } else {
                View *v = view_in(at, g->at + reg - g->reg); if (!v) break;
                if (v->kind == 'A') { say("grab: %016llx traces rays, that cannot be saved", s->key); break; }
                if ((char)v->kind != u->kind) break;
                if (u->kind == 's') { GrabItem *i = gr_new('s', u->space, reg, w); memcpy(i->r.view, v->d, v->size); i->r.has_view = 1; }
                else if (u->kind == 'b') { Mem *m = v->at ? gr_mem(v->at) : NULL; if (m) gr_buffer(c, gr_new('b', u->space, reg, w), m->r, v->at - m->va, v->more); }
                else if (v->res) { GrabItem *i = gr_new(u->kind == 'u' ? kind : 't', u->space, reg, w); if (u->kind == 'u') gr_state(c, v->res, 8, 0x800); gr_thing(c, i, v); if (u->kind == 'u') gr_state(c, v->res, 0x800, 8); }
            }
            break;
        }
    }
}
static void gr_card(GrabItem *g) { /* which card this ran on: a laptop has two, and their last bits differ */
    typedef HRESULT (WINAPI *Make)(REFIID, void **); static const GUID IF4 = {0x1bc6ea02, 0xef36, 0x464f, {0xbf, 0x0c, 0x21, 0xca, 0x39, 0xe5, 0x16, 0x8a}}, IA = {0x2411e7e1, 0x12ac, 0x4ccf, {0xbd, 0x14, 0x97, 0x98, 0xe8, 0x53, 0x4d, 0xc0}};
    char p[MAX_PATH]; Make make; IUnknown *f = NULL, *a = NULL; LUID id; struct { WCHAR name[128]; UINT vendor, device, more[2]; SIZE_T mem[3]; LUID id; } d; /* DXGI_ADAPTER_DESC */
    GetSystemDirectoryA(p, MAX_PATH - 20); strcat(p, "\\dxgi.dll"); if (!(make = (Make)GetProcAddress(LoadLibraryA(p), "CreateDXGIFactory1")) || FAILED(make(&IF4, (void **)&f))) return;
    ((void (STDMETHODCALLTYPE *)(void *, LUID *))gr_d->lpVtbl->GetAdapterLuid)(gr_d, &id);
    if (SUCCEEDED(((HRESULT (STDMETHODCALLTYPE *)(void *, LUID, REFIID, void **))((void **)*(void **)f)[26])(f, id, &IA, (void **)&a))) { /* EnumAdapterByLuid, then GetDesc */
        if (SUCCEEDED(((HRESULT (STDMETHODCALLTYPE *)(void *, void *))((void **)*(void **)a)[8])(a, &d))) g->r.space = d.vendor, g->r.slot = d.device;
        IUnknown_Release(a);
    }
    IUnknown_Release(f);
}
static void grab_before(Ctx *c, UINT X, UINT Y, UINT Z, ID3D12Resource *args, UINT64 at) {
    UINT64 key = key_of(c->pso); int w; Pso *s; Layout *l; GrabItem *i; gr_cur = 0; if (!key) return;
    AcquireSRWLockExclusive(&gr_l);
    for (w = 0; w < gr_wn; w++) if (gr_w[w].key == key && !gr_w[w].done && gr_w[w].seen++ == gr_w[w].nth) break;
    s = pso_of(c->pso, 0); l = layout_of(c->rs[1]);
    if (w == gr_wn || !s || !s->cs) { ReleaseSRWLockExclusive(&gr_l); return; }
    if (!l || s->odd) { gr_w[w].done = -1; say("grab: %016llx: %s", key, l ? "its register list was taken out" : "its layout is not known"); ReleaseSRWLockExclusive(&gr_l); return; }
    gr_w[w].done = 1; if (!gr_d) LVT(c)->GetDevice(c->real, &IID_ID3D12Device, (void **)&gr_d);
    gr_cur = w + 1; i = gr_new('a', 0, 0, w); i->r.xyz[0] = X; i->r.xyz[1] = Y; i->r.xyz[2] = Z; gr_card(i); if (args) gr_buffer(c, i, args, at, 12);
    gr_bytes(gr_new('R', 0, 0, w), l->blob, l->size);
    for (int k = 0; k < l->n; k++) if (l->r[k].type == 1 && l->r[k].param < 16) gr_bytes(gr_new('k', 0, l->r[k].param, w), c->consts[1][l->r[k].param], 4ull * min(l->r[k].n, 64u));
    gr_walk(c, s, l, 'i', w); gr_walk(c, s, l, 'u', w);
}
static void grab_after(Ctx *c) { if (!gr_cur) return; gr_walk(c, pso_of(c->pso, 0), layout_of(c->rs[1]), 'o', gr_cur - 1); ReleaseSRWLockExclusive(&gr_l); gr_cur = 0; }
static void grab_tick(void) {
    char p[400]; int open = 0;
    if (!gr_on) {
        FILE *f; if (frame % 16 || !(f = fopen(in_out("grab.txt"), "r"))) return;
        gr_wn = 0; while (gr_wn < 64 && fgets(p, sizeof p, f)) { memset(&gr_w[gr_wn], 0, sizeof *gr_w); if (sscanf(p, "%llx %d", &gr_w[gr_wn].key, &gr_w[gr_wn].nth) >= 1) gr_wn++; }
        fclose(f); DeleteFileA(in_out("grab.txt")); gr_n = 0; gr_since = frame; MemoryBarrier(); gr_on = 1; return;
    }
    if (gr_on == 1) { for (int w = 0; w < gr_wn; w++) if (!gr_w[w].done) { gr_w[w].seen = 0; open = 1; } if (!open || frame - gr_since > 30) { gr_on = 2; gr_since = frame; } return; }
    if (frame - gr_since < 8) return; /* the card is through with it by now */
    AcquireSRWLockExclusive(&gr_l);
    for (int w = 0; w < gr_wn; w++) {
        FILE *f; int n = 0; UINT64 z = 0; char q[80]; if (gr_w[w].done != 1) { if (!gr_w[w].done) say("grab: %016llx was not used", gr_w[w].key); continue; }
        snprintf(q, sizeof q, "grab\\%016llx-%d.bin", gr_w[w].key, gr_w[w].nth); if (!(f = fopen(in_out(q), "wb"))) continue;
        for (int i = 0; i < gr_n; i++) {
            GrabItem *g = &gr_i[i]; void *m = g->mem; if (g->want != w) continue;
            if (g->rb && FAILED(ID3D12Resource_Map(g->rb, 0, NULL, &m))) m = NULL;
            if (!m) g->r.bytes = 0;
            fwrite(&g->r, sizeof g->r, 1, f); if (g->r.bytes) fwrite(m, 1, g->r.bytes, f);
            if (g->rb) ID3D12Resource_Release(g->rb); free(g->mem); g->rb = NULL; g->mem = NULL; n++; z += g->r.bytes;
        }
        fclose(f); say("grab: %016llx, %d things, %llu KB", gr_w[w].key, n, z >> 10);
    }
    gr_n = 0; gr_on = 0; say("grab done"); ReleaseSRWLockExclusive(&gr_l);
}
#define GRAB(c, x, y, z, a, o) if (gr_on == 1) grab_before(c, x, y, z, a, o)
#define GRABBED(c) if (gr_on == 1) grab_after(c)
