/* A stopwatch for every graphics step of @GAME@ (Direct3D 11, 32- and 64-bit), made with 10xfps. Part of the lab, loaded as @PROXY@.dll.
 *
 * It writes a GPU timestamp each time the work changes: new targets, another pixel shader (except where many targets are filled at once), a compute
 * shader, a copy, a clear. The results have the same form as those of gpu-timer.c. It also leaves steps out, swaps shaders, and can draw one and
 * the same step with the game's shader and with yours, to compare what comes out byte by byte.
 *
 * Unlike Direct3D 12's, these times have holes in them: when the card waits for the processor in the middle of a frame, the step that comes next
 * looks longer. So a step is dear when leaving it out says so, not because of its milliseconds alone. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include "tenx.h"
#include <initguid.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <math.h>
#include "hooks.h"
#include "doors11.h"

static char out[MAX_PATH], swap_in[MAX_PATH];
static int timing, dumping, fine, behind_on;
static void lab_frame(int source);
static void note(const char *fmt, ...);

static double now_s(void) { static double t0; if (!t0) t0 = now_ms(); return (now_ms() - t0) / 1000; }

/* ---- shaders ---- */

typedef struct { void *obj; const char *kind; uint64_t hash; int asked, skip; } Shade;
static Shade shades[65536];
TABLE_AT(shade_at, Shade, shades, 65536, obj, void *)
typedef struct { uint64_t hash; void *made, *theirs; int stage; unsigned bits; } Own; /* your version of one shader; bits = the ideas it belongs to */
static Own owns[32]; static volatile LONG nowns, swapping, took_effect;
enum { PS, VS, CS, STAGES };
static struct { void *obj; Shade *s; } bound[STAGES]; /* what the game asked for, whatever really is in place */

static uint64_t hash(const void *p, SIZE_T n) {
    uint64_t h = 14695981039346656037ull;
    for (SIZE_T i = 0; i < n; i++) h = (h ^ ((const BYTE *)p)[i]) * 1099511628211ull;
    return n ? h : 0;
}
static void new_shader(const char *kind, const void *code, SIZE_T n, void *obj) {
    char p[MAX_PATH]; FILE *f; uint64_t h = hash(code, n); Shade *s;
    EnterCriticalSection(&lock);
    if ((s = shade_at(obj, 1))) { s->hash = h; s->kind = kind; s->asked = 0; } /* an address that comes back belongs to the new shader */
    LeaveCriticalSection(&lock);
    if (dumping <= (kind[0] != 'c')) return;
    snprintf(p, sizeof p, "%s\\shaders\\%s-%016llx.dxbc", out, kind, h);
    if (GetFileAttributesA(p) == INVALID_FILE_ATTRIBUTES && (f = fopen(p, "wb"))) { fwrite(code, 1, n, f); fclose(f); }
}

/* ---- the context's functions ----
 * Every context has a table of its own, and the runtime changes entries while it works: with the first Present, and on some drivers after every
 * draw. So ours are looked after, and put back when one was replaced. */
typedef ID3D11DeviceContext Ctx;
#define ENTRIES ((int)(sizeof(ID3D11DeviceContextVtbl) / sizeof(void *)))
static ID3D11Device *g_dev; static Ctx *g_ctx; static void *ctx_real[sizeof(ID3D11DeviceContextVtbl) / sizeof(void *)];
static const Hook *ctx_hooks; static int nctx_hooks;
#define DO(F) ((ID3D11DeviceContextVtbl *)ctx_real)->F
static void rehook(void) {
    void **vt = *(void ***)g_ctx;
    for (int i = 0; i < nctx_hooks; i++) {
        int at = ctx_hooks[i].at;
        if (vt[at] == ctx_hooks[i].mine) continue;
        if (vt[at] != ctx_real[at] && !same_module(vt[at], ctx_real[at])) continue; /* somebody on top of us: they call us */
        ctx_real[at] = vt[at]; vt[at] = ctx_hooks[i].mine;
    }
}

/* ---- where the time goes ---- */

enum { K_NONE, K_DRAW, K_COMPUTE, K_COPY, K_CLEAR, K_LIST };
static const char *KIND[] = {"", "draw", "compute", "copy", "clear", "list"};
#define SIDES 6
#define SEGS 3000
#define SHOTS 8
typedef struct { int kind, n, npso, x, y, z; Shade *pso[4]; int uses[4]; int w, h, fmt, dfmt, nrt, vx, vy, vw, vh; double tris; } Seg;
typedef struct { ID3D11Query *whole, *t[SEGS + 1]; Seg seg[SEGS]; int n, waits, side, mark, frame; double began, wall; } Shot;
static Shot *shots, *shot, *last_shot; static int now_shot, open_kind, coarse;
static struct { int w, h, fmt, dfmt, nrt, vx, vy, vw, vh, rt_new; } now;
static volatile LONG frame, dropped, cut, mark, side_now, chains;

static int stamp(void) {
    D3D11_QUERY_DESC d = {D3D11_QUERY_TIMESTAMP, 0};
    if (!shot->t[shot->n] && FAILED(ID3D11Device_CreateQuery(g_dev, &d, &shot->t[shot->n]))) return 0;
    ID3D11DeviceContext_End(g_ctx, (ID3D11Asynchronous *)shot->t[shot->n]);
    return 1;
}

typedef struct { int n, w, h, x, y, rt, kind; } Skip;
static Skip skip_at[8]; static char skips[8][64]; static volatile LONG nskips, skipping, skip_list = 1;
static void skip_add(const char *what) { /* a shader's hash, 4096x4096, "1472x832,4targets", 4096x4096@0,2048, or a kind */
    Skip k = {0}; const char *c = strchr(what, ',');
    if (nskips >= 8) return;
    snprintf(skips[nskips], sizeof skips[0], "%s", what);
    k.n = sscanf(what, "%dx%d@%d,%d", &k.w, &k.h, &k.x, &k.y); k.rt = k.kind = -1;
    if (k.n == 2 && c && !strcmp(c, ",depthonly")) k.rt = 0;
    else if (k.n == 2 && c && sscanf(c, ",%dtarget", &k.rt) != 1) k.rt = -1;
    if (k.n != 2 && k.n != 4) k.n = 0;
    for (int i = 1; i < (int)(sizeof KIND / sizeof KIND[0]); i++) if (!strcmp(what, KIND[i])) k.kind = i;
    skip_at[nskips] = k; nskips++;
}
static int skip_mask(Shade *s) { /* which of the skips name this shader? Worked out once: this is asked for every draw */
    char h[40]; int hit = 0;
    if (!s) return 0;
    if (s->asked != skip_list) {
        snprintf(h, sizeof h, "%s:%016llx", s->kind, s->hash);
        for (int i = 0; i < nskips; i++) hit |= (strstr(skips[i], h) || (strlen(skips[i]) > 7 && strstr(h, skips[i]))) << i;
        s->skip = hit; s->asked = skip_list;
    }
    return s->skip;
}
static int left_out(int kind) {
    if (!skipping || (kind != K_DRAW && kind != K_COMPUTE && kind != K_LIST)) return 0;
    if (kind == K_DRAW && ((skip_mask(bound[PS].s) | skip_mask(bound[VS].s)) & skipping)) return 1;
    if (kind == K_COMPUTE && (skip_mask(bound[CS].s) & skipping)) return 1;
    for (int i = 0; i < nskips; i++) {
        const Skip *k = &skip_at[i];
        if (!(skipping >> i & 1) || (k->rt >= 0 && now.nrt != k->rt)) continue;
        if (k->kind == kind) return 1;
        if (kind == K_DRAW && k->n && now.w == k->w && now.h == k->h && (k->n == 2 || (now.vx == k->x && now.vy == k->y))) return 1;
    }
    return 0;
}

/* Every hook calls this first: "the next command is of this kind". 1 = leave the command out. */
static int step(int kind, int x, int y, int z, double tris) {
    Shade *p = kind == K_DRAW ? (bound[PS].obj ? bound[PS].s : bound[VS].s) : kind == K_COMPUTE ? bound[CS].s : NULL; Seg *g; int same, i = 0;
    if (left_out(kind)) { InterlockedIncrement(&took_effect); return 1; }
    if (!shot) return 0;
    g = shot->n ? &shot->seg[shot->n - 1] : NULL;
    same = g && open_kind == kind && !(kind == K_DRAW && now.rt_new);
    if (same && (kind == K_COMPUTE || (kind == K_DRAW && !coarse && (fine || (now.nrt && now.nrt < 3)))) && g->pso[0] != p) same = 0;
    if (!same) {
        if (shot->n >= SEGS) { InterlockedIncrement(&cut); return 0; } /* the rest counts towards the last step */
        if (!stamp()) return 0;
        g = &shot->seg[shot->n++]; memset(g, 0, sizeof *g);
        g->kind = kind; g->x = x; g->y = y; g->z = z; open_kind = kind;
        if (kind == K_DRAW) { g->w = now.w; g->h = now.h; g->fmt = now.fmt; g->dfmt = now.dfmt; g->nrt = now.nrt; g->vx = now.vx; g->vy = now.vy; g->vw = now.vw; g->vh = now.vh; now.rt_new = 0; }
    }
    g->n++; g->tris += tris;
    if (p) {
        while (i < g->npso && g->pso[i] != p) i++;
        if (i < g->npso) g->uses[i]++;
        else if (i < 4) { g->pso[i] = p; g->uses[i] = 1; g->npso++; }
    }
    return 0;
}

/* ---- the same step twice: is what your shader draws the same as what the game's draws? ----
 * For one draw of the step per frame: what is there before is kept. Then your shader draws, everything is put back, the game's shader draws, again
 * everything back, the game's shader once more, and that result stays. Compared are yours against the game's, and two controls without which "no
 * difference" says nothing: the game's against what was there before (does this draw change anything at all?), and the game's against itself. */

typedef struct { ID3D11Resource *res, *was; BYTE *mem; D3D11_RESOURCE_DIMENSION dim; int kind, fmt, w, h, d, mips, layers, bpp; SIZE_T size; } Out;
typedef struct { double all, differs, worst; } Tally;
static Out outs[17]; static int nouts; static Tally test_yours[17];
static volatile LONG test_left; static uint64_t test_hash; static int test_id, test_stage, test_hits, test_pick, test_no; static void *test_mine;

static int bytes_of(int f) {
    static const struct { int from, to, bytes; } t[] = {{1, 4, 16}, {5, 8, 12}, {9, 22, 8}, {23, 47, 4}, {48, 59, 2}, {60, 65, 1}, {67, 67, 4}, {85, 86, 2}, {87, 93, 4}, {115, 115, 2}};
    for (int i = 0; i < (int)(sizeof t / sizeof *t); i++) if (f >= t[i].from && f <= t[i].to) return t[i].bytes;
    return 0;
}
static double small_float(unsigned v, int mantissa, int sign) { /* 16, 11 and 10 bits */
    int e = v >> mantissa & 31, s = sign && v >> 15; double m = (v & ((1u << mantissa) - 1)) / (double)(1 << mantissa), r = e ? ldexp(1 + m, e - 15) : ldexp(m, -14);
    return s ? -r : r;
}
/* The largest difference in one pixel, in the picture's own unit: 1/255 = one step of an 8-bit picture. -1 = this format is only compared as bytes. */
static double apart(const BYTE *a, const BYTE *b, int f, int bpp) {
    double most = 0, d; unsigned x = 0, y = 0;
#define MOST(v) { d = fabs(v); if (d != d) most = 1e9; else if (d > most) most = d; }
    if ((f >= 27 && f <= 29) || f == 48 || f == 49 || f == 60 || f == 61 || f == 65 || (f >= 87 && f <= 93)) { for (int i = 0; i < bpp; i++) MOST((a[i] - b[i]) / 255.0) return most; }
    if (f == 9 || f == 10 || f == 33 || f == 34 || f == 53 || f == 54) { for (int i = 0; i < bpp; i += 2) MOST(small_float(a[i] | a[i + 1] << 8, 10, 1) - small_float(b[i] | b[i + 1] << 8, 10, 1)) return most; }
    if (f == 1 || f == 2 || f == 5 || f == 6 || f == 15 || f == 16 || (f >= 39 && f <= 41)) { float p, q; for (int i = 0; i < bpp; i += 4) { memcpy(&p, a + i, 4); memcpy(&q, b + i, 4); MOST((double)p - q) } return most; }
    memcpy(&x, a, 4 < bpp ? 4 : bpp); memcpy(&y, b, 4 < bpp ? 4 : bpp);
    if (f == 26) { MOST(small_float(x & 2047, 6, 0) - small_float(y & 2047, 6, 0)) MOST(small_float(x >> 11 & 2047, 6, 0) - small_float(y >> 11 & 2047, 6, 0)) MOST(small_float(x >> 22, 5, 0) - small_float(y >> 22, 5, 0)) return most; }
    if (f == 23 || f == 24) { for (int i = 0; i < 30; i += 10) MOST(((int)(x >> i & 1023) - (int)(y >> i & 1023)) / 1023.0) return most; }
    if (f >= 44 && f <= 47) { MOST(((int)(x & 0xffffff) - (int)(y & 0xffffff)) / 16777215.0) if (x >> 24 != y >> 24) most = 1; return most; }
    return -1;
}
static ID3D11Resource *twin(const Out *o, int staging) {
    ID3D11Resource *r = NULL; HRESULT q = E_FAIL;
    if (o->dim == D3D11_RESOURCE_DIMENSION_TEXTURE2D) {
        D3D11_TEXTURE2D_DESC d; ID3D11Texture2D_GetDesc((ID3D11Texture2D *)o->res, &d); d.CPUAccessFlags = 0; d.MiscFlags &= D3D11_RESOURCE_MISC_TEXTURECUBE; d.Usage = D3D11_USAGE_DEFAULT;
        if (staging) { d.Usage = D3D11_USAGE_STAGING; d.BindFlags = d.MiscFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ; }
        q = ID3D11Device_CreateTexture2D(g_dev, &d, NULL, (ID3D11Texture2D **)&r);
    } else if (o->dim == D3D11_RESOURCE_DIMENSION_TEXTURE3D) {
        D3D11_TEXTURE3D_DESC d; ID3D11Texture3D_GetDesc((ID3D11Texture3D *)o->res, &d); d.CPUAccessFlags = d.MiscFlags = 0; d.Usage = D3D11_USAGE_DEFAULT;
        if (staging) { d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ; }
        q = ID3D11Device_CreateTexture3D(g_dev, &d, NULL, (ID3D11Texture3D **)&r);
    } else if (o->dim == D3D11_RESOURCE_DIMENSION_BUFFER) {
        D3D11_BUFFER_DESC d; ID3D11Buffer_GetDesc((ID3D11Buffer *)o->res, &d); d.CPUAccessFlags = 0; d.Usage = D3D11_USAGE_DEFAULT;
        if (staging) { d.Usage = D3D11_USAGE_STAGING; d.BindFlags = d.MiscFlags = d.StructureByteStride = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ; }
        q = ID3D11Device_CreateBuffer(g_dev, &d, NULL, (ID3D11Buffer **)&r);
    }
    return SUCCEEDED(q) ? r : NULL;
}
/* Reads all of `from`, compares it with what is in memory (t) and/or keeps it there. */
static int through(Out *o, ID3D11Resource *from, Tally *t, int keep) {
    ID3D11Resource *s = twin(o, 1); BYTE *m = o->mem;
    if (!s) return 0;
    DO(CopyResource)(g_ctx, s, from);
    for (int layer = 0; layer < o->layers; layer++) for (int mip = 0; mip < o->mips; mip++) {
        D3D11_MAPPED_SUBRESOURCE p; int w = max(1, o->w >> mip), h = max(1, o->h >> mip), d = max(1, o->d >> mip); SIZE_T row = (SIZE_T)w * o->bpp;
        if (FAILED(ID3D11DeviceContext_Map(g_ctx, s, layer * o->mips + mip, D3D11_MAP_READ, 0, &p))) { ID3D11Resource_Release(s); return 0; }
        for (int z = 0; z < d; z++) for (int y = 0; y < h; y++, m += row) {
            const BYTE *b = (const BYTE *)p.pData + (SIZE_T)z * p.DepthPitch + (SIZE_T)y * p.RowPitch;
            if (t) t->all += w;
            if (t && memcmp(b, m, row)) for (int x = 0; x < w; x++) {
                const BYTE *one = b + (SIZE_T)x * o->bpp, *two = m + (SIZE_T)x * o->bpp; double k;
                if (!memcmp(one, two, o->bpp)) continue;
                t->differs++; k = apart(one, two, o->fmt, o->bpp);
                if (k < 0 || t->worst < 0) t->worst = -1; else if (k > t->worst) t->worst = k;
            }
            if (keep) memcpy(m, b, row);
        }
        ID3D11DeviceContext_Unmap(g_ctx, s, layer * o->mips + mip);
    }
    ID3D11Resource_Release(s);
    return 1;
}
static void test_end(const char *why) {
    for (int i = 0; i < nouts; i++) { ID3D11Resource_Release(outs[i].res); if (outs[i].was) ID3D11Resource_Release(outs[i].was); free(outs[i].mem); }
    nouts = 0;
    if (why) { note("V %d %016llx cannot %s", test_id, test_hash, why); test_left = 0; }
}
static const char *output(ID3D11View *v, int kind, int fmt) { /* keeps a copy of one thing the step writes to */
    ID3D11Resource *r = NULL; Out *o = &outs[nouts];
    ID3D11View_GetResource(v, &r);
    if (!r) return "an output without a resource";
    for (int i = 0; i < nouts; i++) if (outs[i].res == r) { ID3D11Resource_Release(r); return NULL; }
    memset(o, 0, sizeof *o); o->res = r; o->kind = kind; o->mips = o->layers = o->h = o->d = 1; nouts++;
    ID3D11Resource_GetType(r, &o->dim);
    if (o->dim == D3D11_RESOURCE_DIMENSION_TEXTURE2D) {
        D3D11_TEXTURE2D_DESC d; ID3D11Texture2D_GetDesc((ID3D11Texture2D *)r, &d); o->w = d.Width; o->h = d.Height; o->mips = d.MipLevels; o->layers = d.ArraySize; o->fmt = fmt ? fmt : d.Format;
        if (d.SampleDesc.Count > 1) return "it draws into a multisampled picture";
    } else if (o->dim == D3D11_RESOURCE_DIMENSION_TEXTURE3D) {
        D3D11_TEXTURE3D_DESC d; ID3D11Texture3D_GetDesc((ID3D11Texture3D *)r, &d); o->w = d.Width; o->h = d.Height; o->d = d.Depth; o->mips = d.MipLevels; o->fmt = fmt ? fmt : d.Format;
    } else if (o->dim == D3D11_RESOURCE_DIMENSION_BUFFER) { D3D11_BUFFER_DESC d; ID3D11Buffer_GetDesc((ID3D11Buffer *)r, &d); o->w = d.ByteWidth / 4; o->fmt = 0; }
    else return "it draws into a one-dimensional picture";
    o->bpp = o->dim == D3D11_RESOURCE_DIMENSION_BUFFER ? 4 : bytes_of(o->fmt);
    if (!o->bpp) return "it draws into a picture of a rare format";
    for (int m = 0; m < o->mips; m++) o->size += (SIZE_T)max(1, o->w >> m) * max(1, o->h >> m) * max(1, o->d >> m) * o->bpp * o->layers;
    if (o->size > 256u << 20) return "one of its outputs is larger than 256 MB";
    if (!(o->mem = malloc(o->size)) || !(o->was = twin(o, 0))) return "there is not enough memory for the copies";
    DO(CopyResource)(g_ctx, o->was, o->res);
    return NULL;
}
static void put(int stage, void *obj) { if (stage == PS) DO(PSSetShader)(g_ctx, obj, NULL, 0); else if (stage == VS) DO(VSSetShader)(g_ctx, obj, NULL, 0); else DO(CSSetShader)(g_ctx, obj, NULL, 0); }
static void put_everything_back(void) { for (int i = 0; i < nouts; i++) DO(CopyResource)(g_ctx, outs[i].res, outs[i].was); }
static int test_start(int kind) {
    int stage = kind == K_COMPUTE ? CS : PS; const char *why = NULL; Shade *s = kind == K_DRAW || kind == K_COMPUTE ? bound[stage].s : NULL;
    if (!s || stage != test_stage || s->hash != test_hash || !bound[stage].obj || test_hits++ != test_pick) return 0;
    if (stage == PS) {
        ID3D11RenderTargetView *v[8] = {0}; ID3D11DepthStencilView *z = NULL;
        ID3D11DeviceContext_OMGetRenderTargets(g_ctx, 8, v, &z);
        for (int i = 0; i < 8; i++) if (v[i]) { D3D11_RENDER_TARGET_VIEW_DESC d; ID3D11RenderTargetView_GetDesc(v[i], &d); if (!why) why = output((ID3D11View *)v[i], 'c', d.Format); ID3D11RenderTargetView_Release(v[i]); }
        if (z) { D3D11_DEPTH_STENCIL_VIEW_DESC d; ID3D11DepthStencilView_GetDesc(z, &d); if (!why) why = output((ID3D11View *)z, 'z', d.Format); ID3D11DepthStencilView_Release(z); }
    } else {
        ID3D11UnorderedAccessView *u[8] = {0}; ID3D11DeviceContext_CSGetUnorderedAccessViews(g_ctx, 0, 8, u);
        for (int i = 0; i < 8; i++) if (u[i]) { D3D11_UNORDERED_ACCESS_VIEW_DESC d; ID3D11UnorderedAccessView_GetDesc(u[i], &d); if (!why) why = output((ID3D11View *)u[i], 'u', d.Format); ID3D11UnorderedAccessView_Release(u[i]); }
    }
    if (!why && !nouts) why = "it has no output that can be read";
    if (why) { test_end(why); return 0; }
    put(stage, test_mine);
    return 1;
}
static int test_next(int turn) { /* what is drawn next: 2 and 3 = once more, 0 = done */
    int ok = 1;
    if (turn == 1) { /* yours is there */
        for (int i = 0; i < nouts; i++) ok &= through(&outs[i], outs[i].res, NULL, 1);
        put_everything_back(); put(test_stage, bound[test_stage].obj);
        if (!ok) test_end("the copies cannot be read");
        return ok ? 2 : 3; /* the game's own draw still has to happen */
    }
    if (turn == 2) {
        memset(test_yours, 0, sizeof test_yours);
        for (int i = 0; i < nouts; i++) ok &= through(&outs[i], outs[i].res, &test_yours[i], 1);
        if (!ok) { test_end("the copies cannot be read"); return 0; }
        put_everything_back();
        return 3;
    }
    for (int i = 0; i < nouts; i++) {
        Out *o = &outs[i]; Tally again = {0}, touched = {0};
        through(o, o->was, &touched, 0); through(o, o->res, &again, 0);
        note("V %d %016llx %d %c %d %d %d %.0f %.0f %.0f %.0f %.8f", test_id, test_hash, test_no, o->kind, o->w, o->h, o->fmt, touched.all, touched.differs, again.differs, test_yours[i].differs, test_yours[i].worst);
    }
    if (nouts) { test_end(NULL); test_no++; if (test_left > 0) test_left--; }
    test_pick = -1; /* one draw a frame */
    return 0;
}

/* ---- the hooks ---- */

#define WORK(KIND_, X, Y, Z, T, CALL)                                             \
    if (c == g_ctx) {                                                             \
        int turn = 0;                                                             \
        if (step(KIND_, X, Y, Z, T)) return;                                      \
        if (test_left > 0) turn = test_start(KIND_);                              \
        do { CALL; } while (turn && (turn = test_next(turn)));                    \
        rehook(); return;                                                         \
    }                                                                             \
    CALL

static void STDMETHODCALLTYPE c_Draw(Ctx *c, UINT n, UINT a) { WORK(K_DRAW, 0, 0, 0, n / 3.0, DO(Draw)(c, n, a)); }
static void STDMETHODCALLTYPE c_DrawIndexed(Ctx *c, UINT n, UINT a, INT b) { WORK(K_DRAW, 0, 0, 0, n / 3.0, DO(DrawIndexed)(c, n, a, b)); }
static void STDMETHODCALLTYPE c_DrawInstanced(Ctx *c, UINT n, UINT m, UINT a, UINT b) { WORK(K_DRAW, 0, 0, 0, n / 3.0 * m, DO(DrawInstanced)(c, n, m, a, b)); }
static void STDMETHODCALLTYPE c_DrawIndexedInstanced(Ctx *c, UINT n, UINT m, UINT a, INT b, UINT d) { WORK(K_DRAW, 0, 0, 0, n / 3.0 * m, DO(DrawIndexedInstanced)(c, n, m, a, b, d)); }
static void STDMETHODCALLTYPE c_DrawAuto(Ctx *c) { WORK(K_DRAW, 0, 0, 0, 0, DO(DrawAuto)(c)); }
static void STDMETHODCALLTYPE c_DrawInstancedIndirect(Ctx *c, ID3D11Buffer *b, UINT o) { WORK(K_DRAW, 0, 0, 0, 0, DO(DrawInstancedIndirect)(c, b, o)); }
static void STDMETHODCALLTYPE c_DrawIndexedInstancedIndirect(Ctx *c, ID3D11Buffer *b, UINT o) { WORK(K_DRAW, 0, 0, 0, 0, DO(DrawIndexedInstancedIndirect)(c, b, o)); }
static void STDMETHODCALLTYPE c_Dispatch(Ctx *c, UINT x, UINT y, UINT z) { WORK(K_COMPUTE, x, y, z, 0, DO(Dispatch)(c, x, y, z)); }
static void STDMETHODCALLTYPE c_DispatchIndirect(Ctx *c, ID3D11Buffer *b, UINT o) { WORK(K_COMPUTE, -1, -1, -1, 0, DO(DispatchIndirect)(c, b, o)); }
#define BESIDE(KIND_, CALL) if (c == g_ctx) { step(KIND_, 0, 0, 0, 0); CALL; rehook(); return; } CALL
static void STDMETHODCALLTYPE c_CopyResource(Ctx *c, ID3D11Resource *d, ID3D11Resource *s) { BESIDE(K_COPY, DO(CopyResource)(c, d, s)); }
static void STDMETHODCALLTYPE c_CopySubresourceRegion(Ctx *c, ID3D11Resource *d, UINT a, UINT x, UINT y, UINT z, ID3D11Resource *s, UINT b, const D3D11_BOX *o) { BESIDE(K_COPY, DO(CopySubresourceRegion)(c, d, a, x, y, z, s, b, o)); }
static void STDMETHODCALLTYPE c_ResolveSubresource(Ctx *c, ID3D11Resource *d, UINT a, ID3D11Resource *s, UINT b, DXGI_FORMAT f) { BESIDE(K_COPY, DO(ResolveSubresource)(c, d, a, s, b, f)); }
static void STDMETHODCALLTYPE c_GenerateMips(Ctx *c, ID3D11ShaderResourceView *v) { BESIDE(K_COPY, DO(GenerateMips)(c, v)); }
static void STDMETHODCALLTYPE c_ClearRenderTargetView(Ctx *c, ID3D11RenderTargetView *v, const FLOAT k[4]) { BESIDE(K_CLEAR, DO(ClearRenderTargetView)(c, v, k)); }
static void STDMETHODCALLTYPE c_ClearDepthStencilView(Ctx *c, ID3D11DepthStencilView *v, UINT f, FLOAT z, UINT8 s) { BESIDE(K_CLEAR, DO(ClearDepthStencilView)(c, v, f, z, s)); }
static void STDMETHODCALLTYPE c_ClearUnorderedAccessViewUint(Ctx *c, ID3D11UnorderedAccessView *v, const UINT k[4]) { BESIDE(K_CLEAR, DO(ClearUnorderedAccessViewUint)(c, v, k)); }
static void STDMETHODCALLTYPE c_ClearUnorderedAccessViewFloat(Ctx *c, ID3D11UnorderedAccessView *v, const FLOAT k[4]) { BESIDE(K_CLEAR, DO(ClearUnorderedAccessViewFloat)(c, v, k)); }

/* The game's shader is held while it is bound: with yours in its place, nobody else might hold it. */
static void hold(int stage, void *obj) {
    void *old = bound[stage].obj;
    if (old != obj) { if (obj) ID3D11DeviceChild_AddRef((ID3D11DeviceChild *)obj); bound[stage].obj = obj; if (old) ID3D11DeviceChild_Release((ID3D11DeviceChild *)old); }
    bound[stage].s = obj ? shade_at(obj, 0) : NULL;
}
static void *variant(int stage) {
    Shade *s = bound[stage].s;
    if (swapping && s) for (int i = 0; i < nowns; i++) if (owns[i].hash == s->hash && (owns[i].bits & (unsigned)swapping)) { InterlockedIncrement(&took_effect); return owns[i].made; }
    return bound[stage].obj;
}
static void *asked_for(int stage, void *obj, UINT classes) {
    for (int i = 0; i < nowns && obj; i++) if (owns[i].made == obj) obj = owns[i].theirs; /* read back by the game while yours was in place */
    hold(stage, classes ? NULL : obj);
    return classes ? obj : variant(stage);
}
static void STDMETHODCALLTYPE c_PSSetShader(Ctx *c, ID3D11PixelShader *s, ID3D11ClassInstance *const *i, UINT n) { if (c == g_ctx) s = asked_for(PS, s, n); DO(PSSetShader)(c, s, i, n); if (c == g_ctx) rehook(); }
static void STDMETHODCALLTYPE c_VSSetShader(Ctx *c, ID3D11VertexShader *s, ID3D11ClassInstance *const *i, UINT n) { if (c == g_ctx) s = asked_for(VS, s, n); DO(VSSetShader)(c, s, i, n); if (c == g_ctx) rehook(); }
static void STDMETHODCALLTYPE c_CSSetShader(Ctx *c, ID3D11ComputeShader *s, ID3D11ClassInstance *const *i, UINT n) { if (c == g_ctx) s = asked_for(CS, s, n); DO(CSSetShader)(c, s, i, n); if (c == g_ctx) rehook(); }

static void measure(ID3D11View *v, int mip) {
    ID3D11Resource *r = NULL; D3D11_RESOURCE_DIMENSION dim; ID3D11View_GetResource(v, &r);
    if (!r) return;
    ID3D11Resource_GetType(r, &dim);
    if (dim == D3D11_RESOURCE_DIMENSION_TEXTURE2D) { D3D11_TEXTURE2D_DESC d; ID3D11Texture2D_GetDesc((ID3D11Texture2D *)r, &d); now.w = max(1u, d.Width >> mip); now.h = max(1u, d.Height >> mip); }
    if (dim == D3D11_RESOURCE_DIMENSION_TEXTURE3D) { D3D11_TEXTURE3D_DESC d; ID3D11Texture3D_GetDesc((ID3D11Texture3D *)r, &d); now.w = max(1u, d.Width >> mip); now.h = max(1u, d.Height >> mip); }
    ID3D11Resource_Release(r);
}
static void targets(UINT n, ID3D11RenderTargetView *const *v, ID3D11DepthStencilView *z) {
    D3D11_RENDER_TARGET_VIEW_DESC c; D3D11_DEPTH_STENCIL_VIEW_DESC d;
    now.w = now.h = now.fmt = now.dfmt = now.nrt = 0; now.rt_new = 1;
    for (UINT i = 0; v && i < n; i++) if (v[i] && !now.nrt++) { /* the mip sits at the same place for all kinds of view that have one */
        ID3D11RenderTargetView_GetDesc(v[i], &c); now.fmt = c.Format;
        measure((ID3D11View *)v[i], c.ViewDimension == D3D11_RTV_DIMENSION_TEXTURE2D || c.ViewDimension == D3D11_RTV_DIMENSION_TEXTURE2DARRAY || c.ViewDimension == D3D11_RTV_DIMENSION_TEXTURE3D ? c.Texture2D.MipSlice : 0);
    }
    if (z) { ID3D11DepthStencilView_GetDesc(z, &d); now.dfmt = d.Format; if (!now.nrt) measure((ID3D11View *)z, d.ViewDimension == D3D11_DSV_DIMENSION_TEXTURE2D || d.ViewDimension == D3D11_DSV_DIMENSION_TEXTURE2DARRAY ? d.Texture2D.MipSlice : 0); }
}
static void STDMETHODCALLTYPE c_OMSetRenderTargets(Ctx *c, UINT n, ID3D11RenderTargetView *const *v, ID3D11DepthStencilView *z) {
    if (c == g_ctx) targets(n, v, z);
    DO(OMSetRenderTargets)(c, n, v, z); if (c == g_ctx) rehook();
}
static void STDMETHODCALLTYPE c_OMSetRenderTargetsAndUnorderedAccessViews(Ctx *c, UINT n, ID3D11RenderTargetView *const *v, ID3D11DepthStencilView *z, UINT a, UINT m, ID3D11UnorderedAccessView *const *u, const UINT *k) {
    if (c == g_ctx && n != D3D11_KEEP_RENDER_TARGETS_AND_DEPTH_STENCIL) targets(n, v, z);
    DO(OMSetRenderTargetsAndUnorderedAccessViews)(c, n, v, z, a, m, u, k); if (c == g_ctx) rehook();
}
static void STDMETHODCALLTYPE c_RSSetViewports(Ctx *c, UINT n, const D3D11_VIEWPORT *v) {
    if (c == g_ctx && n && v && (now.vx != (int)v->TopLeftX || now.vy != (int)v->TopLeftY || now.vw != (int)v->Width || now.vh != (int)v->Height)) { /* parts of a shadow sheet are steps of their own */
        now.vx = (int)v->TopLeftX; now.vy = (int)v->TopLeftY; now.vw = (int)v->Width; now.vh = (int)v->Height; now.rt_new = 1;
    }
    DO(RSSetViewports)(c, n, v); if (c == g_ctx) rehook();
}
static void forget_state(void) { for (int i = 0; i < STAGES; i++) hold(i, NULL); memset(&now, 0, sizeof now); now.rt_new = 1; }
static void STDMETHODCALLTYPE c_ClearState(Ctx *c) { if (c == g_ctx) forget_state(); DO(ClearState)(c); if (c == g_ctx) rehook(); }
static void STDMETHODCALLTYPE c_ExecuteCommandList(Ctx *c, ID3D11CommandList *l, BOOL restore) { /* what other threads recorded: one step, its shaders are not told apart */
    if (c == g_ctx && step(K_LIST, 0, 0, 0, 0)) return;
    DO(ExecuteCommandList)(c, l, restore);
    if (c == g_ctx) { if (!restore) forget_state(); rehook(); }
}
#define C(F) {SLOT(ID3D11DeviceContext, F), (void *)c_##F}
static const Hook every_hook[] = {C(Draw), C(DrawIndexed), C(DrawInstanced), C(DrawIndexedInstanced), C(DrawAuto), C(DrawInstancedIndirect), C(DrawIndexedInstancedIndirect), C(Dispatch), C(DispatchIndirect),
    C(CopyResource), C(CopySubresourceRegion), C(ResolveSubresource), C(GenerateMips), C(ClearRenderTargetView), C(ClearDepthStencilView), C(ClearUnorderedAccessViewUint), C(ClearUnorderedAccessViewFloat),
    C(PSSetShader), C(VSSetShader), C(CSSetShader), C(OMSetRenderTargets), C(OMSetRenderTargetsAndUnorderedAccessViews), C(RSSetViewports), C(ClearState), C(ExecuteCommandList)};
#undef C

/* ---- your versions of shaders ---- */

/* Returns how many of the game's shaders this is for; -1 = no file, -2 = Direct3D refused it. */
static int swap_shader(uint64_t h, int bit) {
    char p[MAX_PATH]; FILE *f; long n; BYTE *m; int count = 0; Shade *s = NULL; HRESULT r; Own o = {h};
    for (int i = 0; i < nowns; i++) if (owns[i].hash == h) { owns[i].bits |= 1u << bit; return 1; } /* two ideas with the same shader */
    for (int i = 0; i < 65536; i++) if (shades[i].obj && shades[i].hash == h) { s = &shades[i]; count++; }
    snprintf(p, sizeof p, "%s\\%016llx.cso", swap_in, h);
    if (!swap_in[0] || !(f = fopen(p, "rb"))) return -1;
    fseek(f, 0, SEEK_END); n = ftell(f); rewind(f); m = malloc(n);
    if (!m || fread(m, 1, n, f) != (size_t)n) n = 0;
    fclose(f);
    if (!s || !g_dev || nowns >= 32) { free(m); return 0; }
    o.stage = s->kind[0] == 'p' ? PS : s->kind[0] == 'v' ? VS : CS; o.theirs = s->obj; o.bits = 1u << bit;
    r = o.stage == PS ? REAL(ID3D11Device, CreatePixelShader, g_dev)(g_dev, m, n, NULL, (ID3D11PixelShader **)&o.made)
        : o.stage == VS ? REAL(ID3D11Device, CreateVertexShader, g_dev)(g_dev, m, n, NULL, (ID3D11VertexShader **)&o.made) : REAL(ID3D11Device, CreateComputeShader, g_dev)(g_dev, m, n, NULL, (ID3D11ComputeShader **)&o.made);
    free(m);
    if (FAILED(r) || !o.made) { say("shader %016llx: refused by Direct3D (%08lx)", h, r); return -2; }
    owns[nowns] = o; InterlockedIncrement(&nowns);
    return count;
}
static void unswap_all(void) { test_left = 0; nowns = 0; } /* not released: the card may still be using them */
/* Starts the comparison of one step; the drawing thread does it. -3 = only pixel and compute shaders have an output that can be compared. */
static int test_shader(int id, uint64_t h, int times) {
    int r = swap_shader(h, 31);
    if (r <= 0) return r;
    test_id = id; test_hash = h; test_no = 0; test_hits = 0; test_pick = -1;
    for (int i = 0; i < nowns; i++) if (owns[i].hash == h) { test_mine = owns[i].made; test_stage = owns[i].stage; }
    if (test_stage == VS) return -3;
    InterlockedExchange(&test_left, times);
    return r;
}

static HRESULT STDMETHODCALLTYPE d_PS(ID3D11Device *d, const void *b, SIZE_T n, ID3D11ClassLinkage *l, ID3D11PixelShader **o) { HRESULT r = REAL(ID3D11Device, CreatePixelShader, d)(d, b, n, l, o); if (SUCCEEDED(r) && o && *o) new_shader("ps", b, n, *o); return r; }
static HRESULT STDMETHODCALLTYPE d_VS(ID3D11Device *d, const void *b, SIZE_T n, ID3D11ClassLinkage *l, ID3D11VertexShader **o) { HRESULT r = REAL(ID3D11Device, CreateVertexShader, d)(d, b, n, l, o); if (SUCCEEDED(r) && o && *o) new_shader("vs", b, n, *o); return r; }
static HRESULT STDMETHODCALLTYPE d_CS(ID3D11Device *d, const void *b, SIZE_T n, ID3D11ClassLinkage *l, ID3D11ComputeShader **o) { HRESULT r = REAL(ID3D11Device, CreateComputeShader, d)(d, b, n, l, o); if (SUCCEEDED(r) && o && *o) new_shader("cs", b, n, *o); return r; }

/* ---- results, once a second ---- */

typedef struct { int id; Seg g; double us[SIDES], tris[SIDES]; int n[SIDES], commands[SIDES]; char said[420]; Shade *ps[24]; int pu[24]; } Key;
static Key keys[6000]; static int nkeys;

static void label(char *to, size_t n, Key *k) {
    char what[340] = ""; Seg *g = &k->g; int seen[3] = {-1, -1, -1};
    for (int turn = 0; turn < 3; turn++) { /* the three most used shaders */
        int best = -1; size_t at = strlen(what);
        for (int i = 0; i < 24; i++) if (k->ps[i] && i != seen[0] && i != seen[1] && (best < 0 || k->pu[i] > k->pu[best])) best = i;
        if (best < 0) break;
        seen[turn] = best;
        snprintf(what + at, sizeof what - at, "%s%s:%016llx", at ? " + " : "", k->ps[best]->kind, k->ps[best]->hash);
    }
    if (g->kind == K_COMPUTE) snprintf(to, n, "%s|%s|%dx%dx%d|", KIND[g->kind], what[0] ? what : "?", g->x, g->y, g->z);
    else if (g->kind == K_DRAW) snprintf(to, n, "%s|%s|%dx%d targets%d fmt%d depth%d at %d,%d %dx%d|", KIND[g->kind], what[0] ? what : "?", g->w, g->h, g->nrt, g->fmt, g->dfmt, g->vx, g->vy, g->vw, g->vh);
    else snprintf(to, n, "%s|||", KIND[g->kind]);
}
static Key *key_for(const Seg *g) {
    static short at[16384]; unsigned h = 2166136261u; Seg q;
    memset(&q, 0, sizeof q); q.kind = g->kind;
    if (g->kind == K_COMPUTE) { q.pso[0] = g->pso[0]; if (nkeys < 1500 && g->n == 1) { q.x = g->x; q.y = g->y; q.z = g->z; } }
    if (g->kind == K_DRAW) {
        q.w = g->w; q.h = g->h; q.fmt = g->fmt; q.dfmt = g->dfmt; q.nrt = g->nrt;
        if (nkeys < 3000 && g->vw >= 1024 && g->w > g->vw) { q.vx = g->vx; q.vy = g->vy; q.vw = g->vw; q.vh = g->vh; }
        if (g->npso == 1 && nkeys < 5000 && ((g->nrt && g->nrt < 3) || g->n < 4 || fine)) q.pso[0] = g->pso[0];
    }
    for (size_t i = 0; i < sizeof q; i++) h = (h ^ ((BYTE *)&q)[i]) * 16777619u;
    for (h %= 16384;; h = (h + 1) % 16384) {
        Key *k;
        if (!at[h]) {
            if (nkeys >= 5999) return NULL;
            k = &keys[nkeys]; k->id = nkeys; k->g = q; at[h] = (short)++nkeys;
            return k;
        }
        k = &keys[at[h] - 1];
        if (!memcmp(&k->g, &q, sizeof q)) return k;
    }
}
static void start_over(void) { for (int i = 0; i < nkeys; i++) { Key *k = &keys[i]; memset(k->us, 0, sizeof k->us); memset(k->tris, 0, sizeof k->tris); memset(k->n, 0, sizeof k->n); memset(k->commands, 0, sizeof k->commands); } }

static void results(void) {
    static double last, whole, busy[SIDES], wall[SIDES]; static int frames[SIDES], watch = -1; static LONG marked; static FILE *f; static UINT64 ticks[SEGS + 1]; double s = now_s();
    if (!f) {
        char p[MAX_PATH]; snprintf(p, sizeof p, "%s\\gpu-steps.txt", out);
        if (!(f = fopen(p, "w"))) { timing = 0; say("cannot write %s", p); return; }
        last = s;
    }
    if (marked != mark) { /* another experiment: nothing measured before counts for it */
        marked = mark; last = s; memset(busy, 0, sizeof busy); memset(wall, 0, sizeof wall); memset(frames, 0, sizeof frames); start_over();
        fprintf(f, "X %ld\n", marked);
    }
    for (int k = 1; k <= SHOTS; k++) {
        Shot *x = &shots[(now_shot + k) % SHOTS]; D3D11_QUERY_DATA_TIMESTAMP_DISJOINT d; int v = x->side, ok = 1; double us;
        if (!x->waits || ID3D11DeviceContext_GetData(g_ctx, (ID3D11Asynchronous *)x->whole, &d, sizeof d, D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK) continue;
        for (int i = 0; i <= x->n && ok; i++) ok = ID3D11DeviceContext_GetData(g_ctx, (ID3D11Asynchronous *)x->t[i], &ticks[i], sizeof ticks[i], 0) == S_OK;
        if (!ok) continue;
        x->waits = 0;
        if (d.Disjoint || !d.Frequency || v >= SIDES || x->mark != marked) continue;
        us = 1e6 / (double)d.Frequency; frames[v]++; wall[v] += x->wall;
        for (int i = 0; i < x->n; i++) {
            Seg *g = &x->seg[i]; double t = (double)(ticks[i + 1] - ticks[i]) * us; Key *e;
            if (ticks[i + 1] < ticks[i] || t > 1e6) continue;
            busy[v] += t;
            if (!(e = key_for(g))) continue;
            e->us[v] += t; e->n[v]++; e->commands[v] += g->n; e->tris[v] += g->tris;
            for (int p = 0; p < 4 && g->pso[p]; p++) { int j = 0; while (j < 23 && e->ps[j] && e->ps[j] != g->pso[p]) j++; e->ps[j] = g->pso[p]; e->pu[j] += g->uses[p]; }
            if (x->frame == watch) fprintf(f, "Q %d 0 %.1f %.1f %d %d %.0f\n", watch, (double)ticks[i] * us, t, e->id, g->n, g->tris);
        }
    }
    if (s - last < 1) return;
    for (int v = 0; v < SIDES; v++) if (frames[v]) fprintf(f, "S %.2f %d %.1f 0.0 %ld %ld %d %.1f\n", s, frames[v], busy[v], dropped, cut, v, wall[v] * 1e6);
    for (int i = 0; i < nkeys; i++) {
        Key *k = &keys[i]; char l[420]; int seen = 0;
        for (int v = 0; v < SIDES; v++) seen += k->n[v];
        if (!seen) continue;
        label(l, sizeof l, k);
        if (strcmp(l, k->said)) { strcpy(k->said, l); fprintf(f, "K %d 0 %s\n", i, l); }
        for (int v = 0; v < SIDES; v++) if (k->n[v]) fprintf(f, "T %d %.1f %d %d %.0f %d\n", i, k->us[v], k->n[v], k->commands[v], k->tris[v], v);
    }
    start_over();
    if (s - whole > 5) { whole = s; watch = frame + 2; } /* one whole frame, in order, every five seconds */
    memset(busy, 0, sizeof busy); memset(wall, 0, sizeof wall); memset(frames, 0, sizeof frames); last = s;
    fflush(f);
}

/* ---- a frame ---- */

static void frame_end(void) {
    int ok;
    if (!shot) return;
    ok = stamp(); ID3D11DeviceContext_End(g_ctx, (ID3D11Asynchronous *)shot->whole);
    if (ok) { shot->waits = 1; last_shot = shot; }
    if (shot->n > 1500 && !coarse) { coarse = 1; say("more than 1500 steps a frame: they are told apart by their targets only"); }
    shot = NULL;
}
static void frame_begin(void) {
    D3D11_QUERY_DESC d = {D3D11_QUERY_TIMESTAMP_DISJOINT, 0}; Shot *s; double t = now_s(); static LONG in_place;
    frame++;
    if (last_shot) { last_shot->wall = t - last_shot->began; last_shot = NULL; }
    if (in_place | swapping) { in_place = swapping; for (int i = 0; i < STAGES; i++) if (bound[i].obj) put(i, variant(i)); } /* a shader that stays bound over many frames changes too */
    if (test_left > 0) { test_pick = test_hits ? (test_no * 7919) % test_hits : 0; test_hits = 0; } /* another one of its draws each time */
    if (!timing) return;
    results();
    now_shot = (now_shot + 1) % SHOTS; s = &shots[now_shot];
    if (s->waits) { InterlockedIncrement(&dropped); return; } /* the card is far behind */
    if (!s->whole && FAILED(ID3D11Device_CreateQuery(g_dev, &d, &s->whole))) return;
    ID3D11DeviceContext_Begin(g_ctx, (ID3D11Asynchronous *)s->whole);
    s->n = 0; s->side = side_now; s->mark = mark; s->frame = frame; s->began = t; shot = s; open_kind = K_NONE; now.rt_new = 1;
}
/* Which device draws this window? Games make several while they start, and a new one when the user changes the graphics card. */
static void new_device(ID3D11Device *d, IDXGISwapChain *s);
static int adopt(IDXGISwapChain1 *s) {
    ID3D11Device *d = NULL; void **vt; DWORD old;
    if (FAILED(IDXGISwapChain1_GetDevice(s, &IID_ID3D11Device, (void **)&d)) || !d) return 0;
    if (d == g_dev) { ID3D11Device_Release(d); return 1; }
    for (int k = 0; k < SHOTS; k++) { /* these belong to the old one */
        for (int i = 0; i <= SEGS; i++) if (shots[k].t[i]) { ID3D11Query_Release(shots[k].t[i]); shots[k].t[i] = NULL; }
        if (shots[k].whole) ID3D11Query_Release(shots[k].whole);
        shots[k].whole = NULL; shots[k].waits = 0;
    }
    shot = last_shot = NULL; forget_state(); unswap_all(); new_device(d, NULL); /* the shaders it makes from now on, if nobody saw it coming */
    g_dev = d; ID3D11Device_GetImmediateContext(d, &g_ctx); vt = *(void ***)g_ctx; /* both are held from here on */
    if (!VirtualProtect(vt, sizeof ctx_real, PAGE_READWRITE, &old)) { say("context: NOT listening"); g_dev = NULL; g_ctx = NULL; return 0; }
    ctx_hooks = every_hook; nctx_hooks = sizeof every_hook / sizeof *every_hook;
    for (int i = 0; i < ENTRIES; i++) { int ours = 0; for (int k = 0; k < nctx_hooks; k++) ours |= vt[i] == ctx_hooks[k].mine; if (!ours) ctx_real[i] = vt[i]; }
    rehook();
    say("context: listening, device %p", d);
    return 1;
}

#define OCCLUDED_IS_FINE(r) (behind_on && (r) == DXGI_STATUS_OCCLUDED ? S_OK : (r))
static __declspec(thread) void *showing; /* an overlay that hooked on top of us calls back: then to the very first function */
static void after_present(IDXGISwapChain1 *s) { int ours = adopt(s); if (ours) rehook(); lab_frame(1); if (ours) frame_begin(); }
static HRESULT STDMETHODCALLTYPE s_Present(IDXGISwapChain1 *s, UINT a, UINT b) {
    void *before = showing; HRESULT r;
    if (before == s) return ((IDXGISwapChain1Vtbl *)first(s))->Present(s, a, b);
    if (!(b & DXGI_PRESENT_TEST)) frame_end();
    showing = s; r = REAL(IDXGISwapChain1, Present, s)(s, a, b); showing = before;
    if (!(b & DXGI_PRESENT_TEST)) after_present(s);
    return OCCLUDED_IS_FINE(r);
}
static HRESULT STDMETHODCALLTYPE s_Present1(IDXGISwapChain1 *s, UINT a, UINT b, const DXGI_PRESENT_PARAMETERS *p) {
    void *before = showing; HRESULT r;
    if (before == s) return ((IDXGISwapChain1Vtbl *)first(s))->Present1(s, a, b, p);
    if (!(b & DXGI_PRESENT_TEST)) frame_end();
    showing = s; r = REAL(IDXGISwapChain1, Present1, s)(s, a, b, p); showing = before;
    if (!(b & DXGI_PRESENT_TEST)) after_present(s);
    return OCCLUDED_IS_FINE(r);
}
static void hook_swapchain(IDXGISwapChain *s) {
    static const Hook h[] = {{SLOT(IDXGISwapChain1, Present), (void *)s_Present}, {SLOT(IDXGISwapChain1, Present1), (void *)s_Present1}}; void *one = NULL; int size = sizeof(IDXGISwapChainVtbl) / sizeof(void *);
    if (SUCCEEDED(IDXGISwapChain_QueryInterface(s, &IID_IDXGISwapChain1, &one)) && one) { if (*(void ***)one == *(void ***)s) size = sizeof(IDXGISwapChain1Vtbl) / sizeof(void *); IDXGISwapChain_Release((IDXGISwapChain *)one); }
    hook_object("swap chain", s, h, 2, size); InterlockedIncrement(&chains);
}
static HRESULT STDMETHODCALLTYPE f_Swap(IDXGIFactory2 *f, IUnknown *q, DXGI_SWAP_CHAIN_DESC *d, IDXGISwapChain **o) {
    HRESULT r = REAL(IDXGIFactory2, CreateSwapChain, f)(f, q, d, o);
    if (SUCCEEDED(r) && o && *o) hook_swapchain(*o);
    return r;
}
static HRESULT STDMETHODCALLTYPE f_SwapHwnd(IDXGIFactory2 *f, IUnknown *q, HWND w, const DXGI_SWAP_CHAIN_DESC1 *d, const DXGI_SWAP_CHAIN_FULLSCREEN_DESC *e, IDXGIOutput *u, IDXGISwapChain1 **o) {
    HRESULT r = REAL(IDXGIFactory2, CreateSwapChainForHwnd, f)(f, q, w, d, e, u, o);
    if (SUCCEEDED(r) && o && *o) hook_swapchain((IDXGISwapChain *)*o);
    return r;
}
static void new_device(ID3D11Device *d, IDXGISwapChain *s) {
    static const Hook h[] = {{SLOT(ID3D11Device, CreatePixelShader), (void *)d_PS}, {SLOT(ID3D11Device, CreateVertexShader), (void *)d_VS}, {SLOT(ID3D11Device, CreateComputeShader), (void *)d_CS}};
    static const Hook g[] = {{SLOT(IDXGIFactory2, CreateSwapChain), (void *)f_Swap}, {SLOT(IDXGIFactory2, CreateSwapChainForHwnd), (void *)f_SwapHwnd}};
    IDXGIDevice *x = NULL; IDXGIAdapter *a = NULL; IDXGIFactory2 *f = NULL;
    hook_object("device", d, h, 3, sizeof(ID3D11DeviceVtbl) / sizeof(void *));
    if (s) hook_swapchain(s);
    if (SUCCEEDED(ID3D11Device_QueryInterface(d, &IID_IDXGIDevice, (void **)&x)) && x) { /* the factory its windows will come from */
        if (SUCCEEDED(IDXGIDevice_GetAdapter(x, &a)) && a) {
            if (SUCCEEDED(IDXGIAdapter_GetParent(a, &IID_IDXGIFactory2, (void **)&f)) && f) { hook_object("factory", f, g, 2, sizeof(IDXGIFactory2Vtbl) / sizeof(void *)); IDXGIFactory2_Release(f); }
            IDXGIAdapter_Release(a);
        }
        IDXGIDevice_Release(x);
    }
}

static void timer_install(void) {
    char p[MAX_PATH];
    timing = GetPrivateProfileIntA("gpu", "time", 1, ini);
    fine = GetPrivateProfileIntA("gpu", "fine", 0, ini); /* 1 = every material of the visible world is a step of its own */
    dumping = GetPrivateProfileIntA("gpu", "dump", 0, ini); /* 1 = compute shaders, 2 = all */
    GetPrivateProfileStringA("gpu", "out", ".", out, sizeof out, ini); GetPrivateProfileStringA("gpu", "replace", "", swap_in, sizeof swap_in, ini);
    CreateDirectoryA(out, NULL); snprintf(p, sizeof p, "%s\\shaders", out);
    if (dumping) CreateDirectoryA(p, NULL);
    InitializeCriticalSection(&lock);
    if (!(shots = (Shot *)VirtualAlloc(NULL, sizeof(Shot) * SHOTS, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE))) return;
    drop_flags11 = D3D11_CREATE_DEVICE_SINGLETHREADED; /* your shaders are made by the lab's own thread */
    say("Direct3D 11 timer: time %d, dump %d, doors %s", timing, dumping, doors11_install(new_device) ? "yes" : "no");
}
