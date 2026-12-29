/* game: ai.exe
 * recipe: alien_shaders
 * best: lights=1 corners=1 copies=1 glass=1 marks=1 final=1 wake=1 flip=1
 * part: lights | gpu | +14% at one spot in real play, turned on and off in one start | lights, shadows and effects work out only what can be seen
 * part: corners | gpu | +1.5%, same spot | the soft shadows in corners (SSAO Standard) read a depth picture of half the size
 * part: copies | gpu | +2%, same spot | whole-picture copies that nobody reads are left out
 * part: glass | gpu | +3%, same spot | the effect behind marked glass and its two copies run only when such glass is in view
 * part: marks | gpu | +1%, same spot | lights are first marked in the stencil, that needs no pixel shader
 * part: final | gpu | nothing with SMAA T1x, it is for T2x; not measured alone | edge smoothing (SMAA T2x) and the final pass are one step
 * part: wake | cpu | nothing at that spot; saved 0.1 ms elsewhere in one lab session | a new job wakes one worker thread, not all of them
 * part: flip | gpu | nothing in exclusive fullscreen; not measured alone | in a window or borderless, Windows shows the game's own picture, not a copy of it
 * proof: real play, turned on and off in one start: +10% at the start of a map, +12 to +29% at six other views, +14% on a short walk (1% low 212 to 247). RTX 4060 laptop, 2560x1440, Ultra
 * proof: against the game without the DLL, separate starts, only two a side: 275 to 293 and 301 fps at the start, 250 to 267 and 319 at a second view. Why one start gained so much less there is not known
 * proof: the game's own benchmark at 2560x1600, everything at the highest: 148.5 to 213.3 fps (+44%), 3 runs a side, with the lab version of these parts. The finished build has not run the benchmark
 * proof: the picture looked the same side by side in still views. Nobody has played a whole evening with it yet
 * ini: ; Alien: Isolation: the same picture with less work. A changed key counts within a second, unless it says otherwise
 * ini: ; lights, shadows and effects: our versions of the game's shaders, made by `fps install` from your own copy of the game
 * ini: lights=0
 * ini: ; soft shadows in corners (SSAO "Standard") from a depth picture of half the size (needs the same shaders)
 * ini: corners=0
 * ini: ; whole-picture copies wait until somebody reads them
 * ini: copies=0
 * ini: ; the effect behind marked glass runs only when such glass is in view
 * ini: glass=0
 * ini: ; lights are marked without a pixel shader
 * ini: marks=0
 * ini: ; edge smoothing (SMAA T2x) and the final pass in one step (needs the same shaders)
 * ini: final=0
 * ini: ; processor: a new job wakes one worker thread, not all of them
 * ini: wake=0
 * ini: ; in a window or borderless: Windows shows the game's own picture, not a copy (counts from the start of the game)
 * ini: flip=0
 * ini: ; frames per second at most, 0 = no limit. The game is old: players report missing sounds above about 105 fps (PCGamingWiki). On battery 60 saves the most
 * ini: pace=0
 *
 * ---- Alien: Isolation: the same picture with less work (Direct3D 11, 32 bit) ----
 * Everything here is recognised by what it is, not by where it is: a shader by its hash, a picture by its format. What is not recognised runs as
 * the game made it. Only `wake` depends on fixed places in the exe, and it looks at the bytes there first. */
#define COBJMACROS
#include <initguid.h>
#include <d3d11.h>
#include <dxgi1_5.h>
#include <math.h>
#include <stddef.h>

#define COPY_PS 0xd2defbad   /* "copy this picture" */
#define NEG_PS 0x981d075d    /* the same, negated: the depth where a hand is held */
#define GLASS_PS 0x67694636  /* the effect behind marked glass (stencil bit 0x40) */
#define EDGE_PS 0x99e553e1   /* SMAA T2x: joins this frame with the last one */
#define LAST_PS 0x2d9d4ebd   /* the final pass, straight after it */
#define CORNER_PS 0xdb736ed0 /* SSAO Standard */
#define GLASS_BIT 0x40

/* Our shaders. of: hash of the game's own. x, y: groups as a share of the game's. tiles: wants the small picture of its shadow map */
typedef struct { UINT of; const char *role; int cs; float x, y; int tiles; const BYTE *code; UINT n; void *made; int tried; } Own;
#ifdef __has_include
#if __has_include("parts/own11.h")
#include "parts/own11.h"
#endif
#endif
#ifndef OWN11
static Own own[1];
#endif
#define OWNS ((int)(sizeof own / sizeof *own))
static Own *o_corners, *o_half, *o_final, *o_depths[2]; /* those that are no light */

#define FREE(x) do { if (x) { IUnknown_Release((IUnknown *)(x)); (x) = NULL; } } while (0)
static ID3D11Device *g_dev; static ID3D11DeviceContext *g_ctx; static IDXGISwapChain *g_chain; static double g_born;
static int w_lights, w_corners, w_copies, w_glass, w_marks, w_final; /* the keys, read between two frames */
static struct { int waited, late, glass, asked, joined, apart, marks, depth, corners, tiles, made; } n_;

/* ---- hooks in the tables of COM objects ---- */
static void **reals[64];
static void vhook(void *object, size_t offset, void *to, void *real) {
    void **at = (void **)((BYTE *)*(void **)object + offset); DWORD old;
    if (*at == to || nslots >= 64) return;
    *(void **)real = *at;
    if (!VirtualProtect(at, sizeof *at, PAGE_READWRITE, &old)) return;
    slots[nslots].slot = at; slots[nslots].was = *at; slots[nslots].mine = to; reals[nslots++] = (void **)real;
    *at = to; VirtualProtect(at, sizeof *at, old, &old);
}
/* Direct3D 11 keeps a table of its own in every context and changes entries as it goes (the first Present does, and now and then a draw): then ours go in again. */
static int first_ctx, last_ctx; static void **peek, *peek_mine;
static void rehook(void) { for (int i = first_ctx; i < last_ctx; i++) if (*slots[i].slot != slots[i].mine) { slots[i].was = *slots[i].slot; *reals[i] = slots[i].was; *slots[i].slot = slots[i].mine; } }
static void again(ID3D11DeviceContext *c) { if (c == g_ctx && *peek != peek_mine) rehook(); }

static HRESULT (STDMETHODCALLTYPE *r_mps)(ID3D11Device *, const void *, SIZE_T, ID3D11ClassLinkage *, ID3D11PixelShader **);
static HRESULT (STDMETHODCALLTYPE *r_mcs)(ID3D11Device *, const void *, SIZE_T, ID3D11ClassLinkage *, ID3D11ComputeShader **);
static HRESULT (STDMETHODCALLTYPE *r_msrv)(ID3D11Device *, ID3D11Resource *, const D3D11_SHADER_RESOURCE_VIEW_DESC *, ID3D11ShaderResourceView **);
static void (STDMETHODCALLTYPE *r_om)(ID3D11DeviceContext *, UINT, ID3D11RenderTargetView *const *, ID3D11DepthStencilView *);
static void (STDMETHODCALLTYPE *r_omu)(ID3D11DeviceContext *, UINT, ID3D11RenderTargetView *const *, ID3D11DepthStencilView *, UINT, UINT, ID3D11UnorderedAccessView *const *, const UINT *);
static void (STDMETHODCALLTYPE *r_ps)(ID3D11DeviceContext *, ID3D11PixelShader *, ID3D11ClassInstance *const *, UINT);
static void (STDMETHODCALLTYPE *r_cs)(ID3D11DeviceContext *, ID3D11ComputeShader *, ID3D11ClassInstance *const *, UINT);
static void (STDMETHODCALLTYPE *r_srv)(ID3D11DeviceContext *, UINT, UINT, ID3D11ShaderResourceView *const *);
static void (STDMETHODCALLTYPE *r_csrv)(ID3D11DeviceContext *, UINT, UINT, ID3D11ShaderResourceView *const *);
static void (STDMETHODCALLTYPE *r_vsrv)(ID3D11DeviceContext *, UINT, UINT, ID3D11ShaderResourceView *const *);
static void (STDMETHODCALLTYPE *r_dss)(ID3D11DeviceContext *, ID3D11DepthStencilState *, UINT);
static void (STDMETHODCALLTYPE *r_bs)(ID3D11DeviceContext *, ID3D11BlendState *, const FLOAT[4], UINT);
static void (STDMETHODCALLTYPE *r_draw)(ID3D11DeviceContext *, UINT, UINT);
static void (STDMETHODCALLTYPE *r_drawi)(ID3D11DeviceContext *, UINT, UINT, INT);
static void (STDMETHODCALLTYPE *r_drawii)(ID3D11DeviceContext *, UINT, UINT, UINT, INT, UINT);
static void (STDMETHODCALLTYPE *r_drawn)(ID3D11DeviceContext *, UINT, UINT, UINT, UINT);
static void (STDMETHODCALLTYPE *r_ind1)(ID3D11DeviceContext *, ID3D11Buffer *, UINT);
static void (STDMETHODCALLTYPE *r_ind2)(ID3D11DeviceContext *, ID3D11Buffer *, UINT);
static void (STDMETHODCALLTYPE *r_disp)(ID3D11DeviceContext *, UINT, UINT, UINT);
static void (STDMETHODCALLTYPE *r_dispi)(ID3D11DeviceContext *, ID3D11Buffer *, UINT);
static void (STDMETHODCALLTYPE *r_copy)(ID3D11DeviceContext *, ID3D11Resource *, ID3D11Resource *);
static void (STDMETHODCALLTYPE *r_copys)(ID3D11DeviceContext *, ID3D11Resource *, UINT, UINT, UINT, UINT, ID3D11Resource *, UINT, const D3D11_BOX *);
static void (STDMETHODCALLTYPE *r_clear)(ID3D11DeviceContext *, ID3D11RenderTargetView *, const FLOAT[4]);
static void (STDMETHODCALLTYPE *r_clearz)(ID3D11DeviceContext *, ID3D11DepthStencilView *, UINT, FLOAT, UINT8);
static HRESULT (STDMETHODCALLTYPE *r_present)(IDXGISwapChain *, UINT, UINT);
static HRESULT (STDMETHODCALLTYPE *r_resize)(IDXGISwapChain *, UINT, UINT, UINT, DXGI_FORMAT, UINT);

/* ---- everything a full-screen draw needs: kept, put in place, let go ---- */
typedef struct {
    ID3D11RenderTargetView *r[8]; ID3D11DepthStencilView *z; ID3D11ShaderResourceView *t[16]; ID3D11PixelShader *ps; ID3D11VertexShader *vs; ID3D11Buffer *b[3], *vb; ID3D11InputLayout *il;
    ID3D11RasterizerState *rs; ID3D11BlendState *bs; ID3D11DepthStencilState *ds; UINT ref, mask, nv, stride, offset; FLOAT bf[4]; D3D11_VIEWPORT vp[16]; D3D11_PRIMITIVE_TOPOLOGY top; UINT at;
} Kept;
static UINT plain_at; /* a plain Draw's first corner; ~0 = another kind of draw */
static void drop(Kept *k) {
    for (int i = 0; i < 8; i++) FREE(k->r[i]);
    for (int i = 0; i < 16; i++) FREE(k->t[i]);
    for (int i = 0; i < 3; i++) FREE(k->b[i]);
    FREE(k->z); FREE(k->ps); FREE(k->vs); FREE(k->vb); FREE(k->il); FREE(k->rs); FREE(k->bs); FREE(k->ds);
}
static void keep(Kept *k) {
    drop(k); k->nv = 16; k->at = plain_at;
    ID3D11DeviceContext_OMGetRenderTargets(g_ctx, 8, k->r, &k->z); ID3D11DeviceContext_PSGetShaderResources(g_ctx, 0, 16, k->t); ID3D11DeviceContext_PSGetConstantBuffers(g_ctx, 0, 3, k->b);
    ID3D11DeviceContext_PSGetShader(g_ctx, &k->ps, NULL, NULL); ID3D11DeviceContext_VSGetShader(g_ctx, &k->vs, NULL, NULL); ID3D11DeviceContext_RSGetState(g_ctx, &k->rs); ID3D11DeviceContext_RSGetViewports(g_ctx, &k->nv, k->vp);
    ID3D11DeviceContext_OMGetBlendState(g_ctx, &k->bs, k->bf, &k->mask); ID3D11DeviceContext_OMGetDepthStencilState(g_ctx, &k->ds, &k->ref);
    ID3D11DeviceContext_IAGetInputLayout(g_ctx, &k->il); ID3D11DeviceContext_IAGetPrimitiveTopology(g_ctx, &k->top); ID3D11DeviceContext_IAGetVertexBuffers(g_ctx, 0, 1, &k->vb, &k->stride, &k->offset);
}
static void use(const Kept *k) { /* targets before textures: the same picture may be one now and the other then */
    r_om(g_ctx, 8, k->r, k->z); r_srv(g_ctx, 0, 16, k->t); ID3D11DeviceContext_PSSetConstantBuffers(g_ctx, 0, 3, k->b);
    r_ps(g_ctx, k->ps, NULL, 0); ID3D11DeviceContext_VSSetShader(g_ctx, k->vs, NULL, 0); ID3D11DeviceContext_RSSetState(g_ctx, k->rs); ID3D11DeviceContext_RSSetViewports(g_ctx, k->nv, k->vp);
    r_bs(g_ctx, k->bs, k->bf, k->mask); r_dss(g_ctx, k->ds, k->ref);
    ID3D11DeviceContext_IASetInputLayout(g_ctx, k->il); ID3D11DeviceContext_IASetPrimitiveTopology(g_ctx, k->top); ID3D11DeviceContext_IASetVertexBuffers(g_ctx, 0, 1, &k->vb, &k->stride, &k->offset);
}
static void draw_late(Kept *what) { static Kept now; keep(&now); use(what); r_draw(g_ctx, 3, what->at); use(&now); drop(&now); drop(what); }

/* ---- what must be looked up thousands of times a frame ----
 * Shaders: by address, written when the game makes one, so an address used again is written over. Views: forgotten when a view is made at the same address.
 * State objects: a reference is held, so their addresses cannot be used again. */
typedef struct { void *p; UINT h, reads; Own *mine; } Known;
#define KNOWN 16384
static Known known[KNOWN]; static int nknown; static CRITICAL_SECTION k_lock;
#define AT(p, bits) (((UINT)((size_t)(p) >> 4) * 2654435761u) >> (32 - (bits)))
static Known *know(const void *p) { for (UINT i = AT(p, 14);; i = (i + 1) & (KNOWN - 1)) { if (known[i].p == p) return &known[i]; if (!known[i].p) return NULL; } }
static void *made(Own *o) { /* made once. NULL = there is none */
    if (!o || o->tried) return o ? o->made : NULL;
    EnterCriticalSection(&k_lock);
    if (!o->tried) {
        void *m = NULL; HRESULT r = o->cs ? r_mcs(g_dev, o->code, o->n, NULL, (ID3D11ComputeShader **)&m) : r_mps(g_dev, o->code, o->n, NULL, (ID3D11PixelShader **)&m);
        if (FAILED(r)) say("own shader %08x %s refused: %08lx", o->of, o->role, r); else { o->made = m; n_.made++; }
        MemoryBarrier(); o->tried = 1;
    }
    LeaveCriticalSection(&k_lock); return o->made;
}
static void known_put(void *p, UINT h, UINT reads, int cs) {
    Known *k; Own *mine = NULL;
    for (int i = 0; i < OWNS; i++) if (own[i].of == h && own[i].cs == cs && own[i].role && !strcmp(own[i].role, "light") && made(&own[i])) mine = &own[i];
    EnterCriticalSection(&k_lock);
    if ((k = know(p))) { k->h = h; k->reads = reads; k->mine = mine; }
    else if (nknown < KNOWN * 3 / 4) { UINT i = AT(p, 14); while (known[i].p) i = (i + 1) & (KNOWN - 1); known[i].h = h; known[i].reads = reads; known[i].mine = mine; MemoryBarrier(); known[i].p = p; nknown++; }
    LeaveCriticalSection(&k_lock); /* full: that shader stays unknown and runs as the game made it */
}
static struct { ID3D11ShaderResourceView *v; ID3D11Resource *r; } seen_v[4096];
static struct { ID3D11DepthStencilState *s; UINT ref; int marks; } seen_ds[256];
static struct { ID3D11BlendState *s; int masked; } seen_bs[256];
static ID3D11Resource *view_res(void *v) { ID3D11Resource *r = NULL; if (v) { ID3D11View_GetResource((ID3D11View *)v, &r); if (r) ID3D11Resource_Release(r); } return r; } /* the address only, no reference */
static ID3D11Resource *res_of(ID3D11ShaderResourceView *v) {
    UINT i = AT(v, 12); ID3D11Resource *r;
    if (!v) return NULL;
    if (seen_v[i].v == v) return seen_v[i].r;
    r = view_res(v); seen_v[i].v = NULL; seen_v[i].r = r; MemoryBarrier(); seen_v[i].v = v; return r;
}
static HRESULT STDMETHODCALLTYPE h_msrv(ID3D11Device *d, ID3D11Resource *r, const D3D11_SHADER_RESOURCE_VIEW_DESC *k, ID3D11ShaderResourceView **v) { HRESULT h = r_msrv(d, r, k, v); if (SUCCEEDED(h) && v && *v && seen_v[AT(*v, 12)].v == *v) seen_v[AT(*v, 12)].v = NULL; return h; }

/* The game's number of a shader, and the texture slots it declares: all of them when it cannot be read */
static UINT fnv(const BYTE *b, size_t n) { UINT h = 2166136261u; while (n--) h = (h ^ *b++) * 16777619u; return h < 2 ? 2 : h; }
static UINT slots_of(const BYTE *b, SIZE_T n) {
    const UINT *h = (const UINT *)b; UINT m = 0;
    if (n < 36 || memcmp(b, "DXBC", 4)) return ~0u;
    for (UINT i = 0; i < h[7] && 32 + 4 * i + 4 <= n; i++) {
        const UINT *t, *e;
        if (h[8 + i] + 16 > n || (memcmp(b + h[8 + i], "SHEX", 4) && memcmp(b + h[8 + i], "SHDR", 4))) continue;
        t = (const UINT *)(b + h[8 + i]); e = t + 2 + t[1] / 4; t += 4;
        if ((const BYTE *)e > b + n) return ~0u;
        while (t < e) { UINT op = *t & 0x7ff, len = op == 53 ? t[1] : *t >> 24 & 0x7f; if (!len) return ~0u; if ((op == 88 || op == 161 || op == 162) && t[2] < 32) m |= 1u << t[2]; t += len; } /* dcl_resource, _raw, _structured */
        return m;
    }
    return ~0u;
}
static HRESULT STDMETHODCALLTYPE h_mps(ID3D11Device *d, const void *b, SIZE_T n, ID3D11ClassLinkage *l, ID3D11PixelShader **s) { HRESULT r = r_mps(d, b, n, l, s); if (SUCCEEDED(r) && d == g_dev && s && *s) known_put(*s, fnv(b, n), slots_of(b, n), 0); return r; }
static HRESULT STDMETHODCALLTYPE h_mcs(ID3D11Device *d, const void *b, SIZE_T n, ID3D11ClassLinkage *l, ID3D11ComputeShader **s) { HRESULT r = r_mcs(d, b, n, l, s); if (SUCCEEDED(r) && d == g_dev && s && *s) known_put(*s, fnv(b, n), 0, 1); return r; }

/* ---- what is bound now ---- */
static UINT s_ps, s_reads, s_nrt; static Own *s_own, *s_cown; /* s_reads: texture slots the pixel shader declares */
static int s_marks, s_masked, s_zk; static ID3D11DepthStencilView *s_zv; static ID3D11Resource *s_zr;
static ID3D11Resource *cur_z(void) { if (!s_zk) { s_zr = view_res(s_zv); s_zk = 1; } return s_zr; }
static void tiles_dirty(void *z);
static void targets(UINT n, ID3D11RenderTargetView *const *v, ID3D11DepthStencilView *z) { s_nrt = 0; for (UINT i = 0; v && i < n; i++) s_nrt += v[i] != NULL; s_zv = z; s_zk = 0; tiles_dirty(z); }
static HRESULT STDMETHODCALLTYPE h_present(IDXGISwapChain *c, UINT i, UINT f);
static void STDMETHODCALLTYPE h_om(ID3D11DeviceContext *c, UINT n, ID3D11RenderTargetView *const *v, ID3D11DepthStencilView *z) {
    if (c == g_ctx) { if (!r_present && now_ms() - g_born > 9000) vhook(g_chain, offsetof(IDXGISwapChainVtbl, Present), h_present, &r_present); targets(n, v, z); } /* late, after the overlays of the shops */
    r_om(c, n, v, z); if (c == g_ctx) rehook();
}
static void STDMETHODCALLTYPE h_omu(ID3D11DeviceContext *c, UINT n, ID3D11RenderTargetView *const *v, ID3D11DepthStencilView *z, UINT u, UINT m, ID3D11UnorderedAccessView *const *w, const UINT *k) {
    if (c == g_ctx && n != D3D11_KEEP_RENDER_TARGETS_AND_DEPTH_STENCIL) targets(n, v, z);
    r_omu(c, n, v, z, u, m, w, k);
}
static void STDMETHODCALLTYPE h_ps(ID3D11DeviceContext *c, ID3D11PixelShader *s, ID3D11ClassInstance *const *i, UINT n) {
    if (c == g_ctx) { Known *k = s ? know(s) : NULL; s_ps = k ? k->h : 0; s_reads = k ? k->reads : s ? ~0u : 0; s_own = k && w_lights ? k->mine : NULL; if (s_own) s = s_own->made; }
    r_ps(c, s, i, n);
}
static void STDMETHODCALLTYPE h_cs(ID3D11DeviceContext *c, ID3D11ComputeShader *s, ID3D11ClassInstance *const *i, UINT n) {
    if (c == g_ctx) { Known *k = s ? know(s) : NULL; s_cown = k && w_lights ? k->mine : NULL; if (s_cown) s = s_cown->made; }
    r_cs(c, s, i, n);
}

/* ---- copies: the game copies whole pictures that hardly anything reads ----
 * A copy waits until somebody is about to read it. One that was needed is made at once in the next frame. */
static struct { ID3D11Resource *to, *from; int waits, used, was, glass, drawn, idle; } lazy[8]; static int nlazy, nwaits;
static UINT slot_waits; /* texture slots that hold a picture whose copy still waits */
static void depth_refused(ID3D11Resource *to);
static int lazy_of(ID3D11Resource *to) { /* its place in the list, a new one if need be. -1 = the list is full */
    int k; for (k = 0; k < nlazy; k++) if (lazy[k].to == to) { lazy[k].idle = 0; return k; }
    if (nlazy == 8) return -1;
    memset(&lazy[k], 0, sizeof lazy[k]); lazy[k].to = to; nlazy++; return k;
}
static void lazy_wait(int k) { if (!lazy[k].waits) nwaits++; lazy[k].waits = 1; n_.waited++; }
static void lazy_make(ID3D11Resource *r) {
    for (int k = 0; k < nlazy; k++) if (lazy[k].to == r) {
        lazy[k].used = 1; if (!lazy[k].waits) continue;
        lazy[k].waits = 0; nwaits--; n_.late++;
        if (lazy[k].drawn) depth_refused(r); else r_copy(g_ctx, r, lazy[k].from);
    }
}
static int lazy_is(ID3D11Resource *r) { if (r) for (int k = 0; k < nlazy; k++) if (lazy[k].to == r && (lazy[k].waits || !lazy[k].used)) return 1; return 0; }
static void lazy_scan(void) { ID3D11ShaderResourceView *v[32] = {0}; slot_waits = 0; ID3D11DeviceContext_PSGetShaderResources(g_ctx, 0, 32, v); for (int i = 0; i < 32; i++) if (v[i]) { if (lazy_is(res_of(v[i]))) slot_waits |= 1u << i; ID3D11ShaderResourceView_Release(v[i]); } }
static void lazy_need(void) { /* the pixel shader about to draw reads one of them */
    ID3D11ShaderResourceView *v[32] = {0}; UINT m = slot_waits & s_reads; ID3D11DeviceContext_PSGetShaderResources(g_ctx, 0, 32, v);
    for (int i = 0; i < 32; i++) if (v[i]) { if (m >> i & 1) lazy_make(res_of(v[i])); ID3D11ShaderResourceView_Release(v[i]); }
    if (s_ps == GLASS_PS) for (int k = 0; k < nlazy; k++) if (lazy[k].glass) lazy[k].used = 0; /* the glass itself is not "something else" */
    lazy_scan();
}
static void STDMETHODCALLTYPE h_srv(ID3D11DeviceContext *c, UINT a, UINT n, ID3D11ShaderResourceView *const *v) {
    if (c == g_ctx && nlazy) for (UINT i = 0; i < n && a + i < 32; i++) { UINT bit = 1u << (a + i); if (v && v[i] && lazy_is(res_of(v[i]))) slot_waits |= bit; else slot_waits &= ~bit; }
    r_srv(c, a, n, v);
}
/* other stages: binding is enough */
static void STDMETHODCALLTYPE h_csrv(ID3D11DeviceContext *c, UINT a, UINT n, ID3D11ShaderResourceView *const *v) { if (c == g_ctx && nwaits) for (UINT i = 0; i < n; i++) if (v && v[i]) lazy_make(res_of(v[i])); r_csrv(c, a, n, v); }
static void STDMETHODCALLTYPE h_vsrv(ID3D11DeviceContext *c, UINT a, UINT n, ID3D11ShaderResourceView *const *v) { if (c == g_ctx && nwaits) for (UINT i = 0; i < n; i++) if (v && v[i]) lazy_make(res_of(v[i])); r_vsrv(c, a, n, v); }
static int flat(ID3D11Resource *r, D3D11_TEXTURE2D_DESC *d) { D3D11_RESOURCE_DIMENSION k; if (!r) return 0; ID3D11Resource_GetType(r, &k); if (k != D3D11_RESOURCE_DIMENSION_TEXTURE2D) return 0; ID3D11Texture2D_GetDesc((ID3D11Texture2D *)r, d); return 1; }
static int glass_put(ID3D11Resource *to, ID3D11Resource *from, int scene);
static int lazy_copy(void) { /* 1 = this draw only copies a picture and may wait */
    ID3D11RenderTargetView *o = NULL; ID3D11ShaderResourceView *t = NULL; ID3D11Resource *a, *b; D3D11_TEXTURE2D_DESC x, y; int k, wait = 0;
    if (s_ps != COPY_PS || s_nrt != 1 || s_zv) return 0;
    ID3D11DeviceContext_OMGetRenderTargets(g_ctx, 1, &o, NULL); ID3D11DeviceContext_PSGetShaderResources(g_ctx, 0, 1, &t); a = view_res(o); b = view_res(t);
    if (flat(a, &x) && flat(b, &y) && x.Width == y.Width && x.Height == y.Height && x.Format == y.Format && x.MipLevels == y.MipLevels && x.ArraySize == y.ArraySize) {
        if (x.Format == DXGI_FORMAT_R11G11B10_FLOAT && w_glass) wait = glass_put(a, b, 1); /* the scene */
        else if (x.Format == DXGI_FORMAT_B8G8R8A8_TYPELESS && w_copies && (k = lazy_of(a)) >= 0) { lazy[k].from = b; if (lazy[k].was) lazy[k].used = 0; else { lazy_wait(k); wait = 1; } } /* a G-buffer picture */
    }
    FREE(o); FREE(t); lazy_scan(); return wait;
}

/* ---- glass: the depth picture and the scene are copied every frame for an effect behind marked glass ----
 * Without a mark (stencil bit 0x40) in this frame, both copies and the effect are left out. Light volumes count the stencil up and down again, so nobody can say
 * from outside whether the bit is set: then the card itself looks for it and skips all three when it is nowhere (an occlusion predicate). */
static ID3D11Resource *glass_z, *gz_of; static ID3D11DepthStencilView *gz_ro; static ID3D11DepthStencilState *gz_look; static ID3D11Predicate *preds[4]; static int now_pred;
static int marked = 1, maybe, asked; /* marked: somebody may have written the bit since the last clear. maybe: only by counting. asked: the card was asked in this frame */
static int op_marks(D3D11_STENCIL_OP o, UINT ref, UINT mask, int equal) { /* 1 = sets the bit, 2 = may set it, 0 = never */
    if (!(mask & GLASS_BIT) || o == D3D11_STENCIL_OP_KEEP || o == D3D11_STENCIL_OP_ZERO) return 0;
    if (o == D3D11_STENCIL_OP_REPLACE) return (ref & GLASS_BIT) != 0;
    if ((o == D3D11_STENCIL_OP_INCR || o == D3D11_STENCIL_OP_INCR_SAT) && equal) return ((ref + 1) & GLASS_BIT) != 0;
    return 2;
}
static int face_marks(const D3D11_DEPTH_STENCILOP_DESC *f, UINT ref, UINT mask, int whole) { int e = whole && f->StencilFunc == D3D11_COMPARISON_EQUAL; return op_marks(f->StencilFailOp, ref, mask, 0) | op_marks(f->StencilDepthFailOp, ref, mask, e) | op_marks(f->StencilPassOp, ref, mask, e); }
static void STDMETHODCALLTYPE h_dss(ID3D11DeviceContext *c, ID3D11DepthStencilState *s, UINT ref) {
    if (c == g_ctx) {
        UINT at = (AT(s, 32) ^ ref * 40503u) >> 8 & 255; s_marks = 0;
        if (s && seen_ds[at].s == s && seen_ds[at].ref == ref) s_marks = seen_ds[at].marks;
        else if (s) {
            D3D11_DEPTH_STENCIL_DESC d; int whole; ID3D11DepthStencilState_GetDesc(s, &d); whole = d.StencilReadMask == 0xff;
            if (d.StencilEnable) s_marks = face_marks(&d.FrontFace, ref, d.StencilWriteMask, whole) | face_marks(&d.BackFace, ref, d.StencilWriteMask, whole);
            ID3D11DepthStencilState_AddRef(s); FREE(seen_ds[at].s); seen_ds[at].s = s; seen_ds[at].ref = ref; seen_ds[at].marks = s_marks;
        }
    }
    r_dss(c, s, ref);
}
static void STDMETHODCALLTYPE h_bs(ID3D11DeviceContext *c, ID3D11BlendState *s, const FLOAT f[4], UINT m) { /* s_masked: writes no colour at all */
    if (c == g_ctx) {
        UINT at = AT(s, 8); s_masked = 0;
        if (s && seen_bs[at].s == s) s_masked = seen_bs[at].masked;
        else if (s) {
            D3D11_BLEND_DESC d; ID3D11BlendState_GetDesc(s, &d); s_masked = !d.AlphaToCoverageEnable && !d.RenderTarget[0].RenderTargetWriteMask;
            for (int i = 1; i < 8 && d.IndependentBlendEnable; i++) if (d.RenderTarget[i].RenderTargetWriteMask) s_masked = 0;
            ID3D11BlendState_AddRef(s); FREE(seen_bs[at].s); seen_bs[at].s = s; seen_bs[at].masked = s_masked;
        }
    }
    r_bs(c, s, f, m);
}
static int glass_ask(void) { /* called at a whole-picture draw: the same corners once more, seen only where the bit is set. 0 = cannot ask */
    static Kept now; ID3D11Predicate *p;
    if (plain_at == ~0u) return 0;
    if (gz_of != glass_z) { D3D11_DEPTH_STENCIL_VIEW_DESC v = {DXGI_FORMAT_D24_UNORM_S8_UINT, D3D11_DSV_DIMENSION_TEXTURE2D, D3D11_DSV_READ_ONLY_DEPTH | D3D11_DSV_READ_ONLY_STENCIL}; FREE(gz_ro); gz_of = glass_z; if (FAILED(ID3D11Device_CreateDepthStencilView(g_dev, glass_z, &v, &gz_ro))) gz_ro = NULL; }
    if (!gz_look) {
        D3D11_DEPTH_STENCIL_DESC q = {0}; q.DepthFunc = D3D11_COMPARISON_ALWAYS; q.StencilEnable = 1; q.StencilReadMask = GLASS_BIT;
        q.FrontFace.StencilFailOp = q.FrontFace.StencilDepthFailOp = q.FrontFace.StencilPassOp = D3D11_STENCIL_OP_KEEP; q.FrontFace.StencilFunc = D3D11_COMPARISON_EQUAL; q.BackFace = q.FrontFace;
        if (FAILED(ID3D11Device_CreateDepthStencilState(g_dev, &q, &gz_look))) gz_look = NULL;
    }
    now_pred = (now_pred + 1) & 3;
    if (!preds[now_pred]) { D3D11_QUERY_DESC q = {D3D11_QUERY_OCCLUSION_PREDICATE, 0}; if (FAILED(ID3D11Device_CreatePredicate(g_dev, &q, &preds[now_pred]))) preds[now_pred] = NULL; }
    if (!(p = preds[now_pred]) || !gz_ro || !gz_look) return 0;
    keep(&now); r_om(g_ctx, 0, NULL, gz_ro); r_dss(g_ctx, gz_look, GLASS_BIT); r_ps(g_ctx, NULL, NULL, 0);
    ID3D11DeviceContext_Begin(g_ctx, (ID3D11Asynchronous *)p); r_draw(g_ctx, 3, plain_at); ID3D11DeviceContext_End(g_ctx, (ID3D11Asynchronous *)p);
    use(&now); drop(&now); return 1;
}
static void glass_mark(void) { marked = 1; for (int k = 0; k < nlazy; k++) if (lazy[k].glass && lazy[k].waits) { lazy_make(lazy[k].to); lazy[k].used = 0; } lazy_scan(); }
static int glass_put(ID3D11Resource *to, ID3D11Resource *from, int scene) { /* 1 = this copy waits */
    int k;
    if (marked) return 0;
    if (maybe && !scene) { marked = 1; return 0; } /* the depth picture is copied after such a draw: not the order known */
    if ((k = lazy_of(to)) < 0) return 0;
    if (lazy[k].was) { lazy[k].used = 0; if (maybe) glass_mark(); return 0; } /* something else read it a frame ago */
    if (maybe) { /* the card copies only if it finds the bit; for any other reader the copies still count as not made */
        if (!glass_ask()) { glass_mark(); return 0; }
        ID3D11DeviceContext_SetPredication(g_ctx, preds[now_pred], FALSE); r_copy(g_ctx, to, from);
        for (int i = 0; i < nlazy; i++) if (lazy[i].glass && lazy[i].waits && lazy[i].from == glass_z) r_copy(g_ctx, lazy[i].to, lazy[i].from);
        ID3D11DeviceContext_SetPredication(g_ctx, NULL, FALSE); asked = 1; n_.asked++;
    }
    lazy[k].from = from; lazy[k].glass = 1; lazy_wait(k); n_.glass++; lazy_scan(); return 1;
}
static int glass_copy(ID3D11Resource *a, ID3D11Resource *b) { /* CopyResource of the depth picture */
    D3D11_TEXTURE2D_DESC x;
    if (!w_glass || !a || !flat(b, &x) || !(x.BindFlags & D3D11_BIND_DEPTH_STENCIL) || x.Format != DXGI_FORMAT_R24G8_TYPELESS || x.Width < 640) return 0;
    if (glass_z != b) { glass_z = b; marked = 1; return 0; } /* learned now, trusted after the next clear */
    return glass_put(a, b, 0);
}

/* ---- depth: the picture is copied into another format, and the copy is copied again, negated where a hand is held ----
 * The second copy is made from the depth picture itself, the first is left out. Seen once in full (copy, then a second draw that reads it with the same depth picture bound), then trusted. */
static struct { ID3D11Resource *cand, *from; ID3D11ShaderResourceView *src; ID3D11DepthStencilView *of, *ro; int on, nth, put, ok[8], rest[8]; Kept k; } zc;
/* zc.ok[n]: the n-th such copy of a frame. 0 = not known yet, 1 = only the second copy reads it, below 0 = something else does: left alone for that many frames */
static struct { int how; Kept k; ID3D11PixelShader *ps; } back; /* what after() does: 1 = gives back everything in k, 2 = the card asks no more, 3 = gives back the pixel shader */
static ID3D11Resource *slot0(void) { ID3D11ShaderResourceView *v = NULL; ID3D11Resource *r; ID3D11DeviceContext_PSGetShaderResources(g_ctx, 0, 1, &v); r = view_res(v); FREE(v); return r; }
static void depth_refused(ID3D11Resource *to) { /* something else reads it after all: draw the copy now, and leave this one alone for a while */
    int n = zc.put;
    if (view_res(zc.k.r[0]) != to) return;
    zc.rest[n] = zc.rest[n] ? min(zc.rest[n] * 2, 80000) : 600; zc.ok[n] = -zc.rest[n]; draw_late(&zc.k);
}
static int depth_before(UINT n) { /* 1 = leave out, 2 = drawn from the depth picture, 0 = not ours */
    if (n != 3 || plain_at == ~0u || (s_ps != COPY_PS && s_ps != NEG_PS)) { zc.on = 0; zc.cand = NULL; return 0; }
    if (s_ps == COPY_PS && s_nrt == 1 && !s_zv) {
        ID3D11ShaderResourceView *v = NULL; ID3D11RenderTargetView *t = NULL; ID3D11Resource *a, *b; D3D11_TEXTURE2D_DESC x, y; int k;
        zc.on = 0; zc.cand = NULL; ID3D11DeviceContext_PSGetShaderResources(g_ctx, 0, 1, &v); ID3D11DeviceContext_OMGetRenderTargets(g_ctx, 1, &t, NULL); a = view_res(v); b = view_res(t);
        if (flat(a, &x) && flat(b, &y) && x.Format == DXGI_FORMAT_R24G8_TYPELESS && y.Format == DXGI_FORMAT_R32_FLOAT && x.Width == y.Width && x.Height == y.Height && x.SampleDesc.Count == 1) {
            FREE(zc.src); zc.src = v; v = NULL; zc.from = a; zc.cand = b; if (zc.nth < 7) zc.nth++;
            if (zc.ok[zc.nth] == 1 && (k = lazy_of(b)) >= 0) { lazy[k].drawn = 1; lazy_wait(k); keep(&zc.k); zc.put = zc.nth; lazy_scan(); zc.on = 1; }
        }
        FREE(v); FREE(t); return zc.on;
    }
    if (!zc.cand || cur_z() != zc.from || slot0() != zc.cand) return 0;
    if (!zc.on) { if (!zc.ok[zc.nth]) zc.ok[zc.nth] = 1; return 0; }
    keep(&back.k);
    if (back.k.z != zc.of || view_res(zc.ro) != zc.from) { D3D11_DEPTH_STENCIL_VIEW_DESC d; FREE(zc.ro); zc.of = back.k.z; ID3D11DepthStencilView_GetDesc(back.k.z, &d); d.Flags = D3D11_DSV_READ_ONLY_DEPTH | D3D11_DSV_READ_ONLY_STENCIL; if (FAILED(ID3D11Device_CreateDepthStencilView(g_dev, zc.from, &d, &zc.ro))) zc.ro = NULL; }
    if (!zc.ro) { drop(&back.k); return 0; }
    r_om(g_ctx, 8, back.k.r, zc.ro); r_srv(g_ctx, 0, 1, &zc.src); back.how = 1; n_.depth++; return 2;
}

/* ---- corners: 24 far-apart reads of the full-size depth picture per dot. Here from one of half the size, made just before: one dot of every four, the same values ---- */
static struct { ID3D11Texture2D *t; ID3D11RenderTargetView *r; ID3D11ShaderResourceView *s; UINT w, h; } half;
static int corners_before(void) { /* 2 = drawn with our shader, 0 = as the game does */
    D3D11_TEXTURE2D_DESC d; D3D11_VIEWPORT *v = back.k.vp; ID3D11PixelShader *mine = made(o_corners), *down = made(o_half);
    if (!mine || !down) return 0;
    if (slot_waits & s_reads) lazy_need();
    if (!flat(slot0(), &d) || d.Format != DXGI_FORMAT_R32_FLOAT || d.SampleDesc.Count != 1 || (d.Width | d.Height) & 1) return 0;
    keep(&back.k); if (back.k.nv != 1 || v->Width != d.Width / 2 || v->Height != d.Height / 2 || v->TopLeftX || v->TopLeftY) { drop(&back.k); return 0; }
    if (half.w != d.Width / 2 || half.h != d.Height / 2) {
        D3D11_TEXTURE2D_DESC n = {d.Width / 2, d.Height / 2, 1, 1, DXGI_FORMAT_R32_FLOAT, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET};
        FREE(half.s); FREE(half.r); FREE(half.t); half.w = n.Width; half.h = n.Height;
        if (FAILED(ID3D11Device_CreateTexture2D(g_dev, &n, NULL, &half.t)) || FAILED(ID3D11Device_CreateRenderTargetView(g_dev, (ID3D11Resource *)half.t, NULL, &half.r)) || FAILED(ID3D11Device_CreateShaderResourceView(g_dev, (ID3D11Resource *)half.t, NULL, &half.s))) say("corners: no picture of half the size");
    }
    if (!half.s) { drop(&back.k); return 0; }
    r_om(g_ctx, 1, &half.r, NULL); r_ps(g_ctx, down, NULL, 0); r_draw(g_ctx, 3, plain_at);
    r_om(g_ctx, 8, back.k.r, back.k.z); r_ps(g_ctx, mine, NULL, 0); r_srv(g_ctx, 9, 1, &half.s); back.how = 1; n_.corners++; return 2;
}

/* ---- final: the smoothing draw waits for the final pass, then one draw does both. If something else comes first, it is drawn as the game wanted it ---- */
static struct { int on; Kept k; } edge;
static const int EDGE_SLOT[3] = {0, 6, 9};
static void edge_alone(void) { edge.on = 0; n_.apart++; draw_late(&edge.k); }
static int final_before(UINT n) {
    if (edge.on) {
        if (s_ps == LAST_PS && n == 3 && s_nrt == 1 && plain_at != ~0u && slot0() == view_res(edge.k.r[0])) {
            ID3D11RenderTargetView *r[3]; keep(&back.k); r[0] = edge.k.r[0]; r[1] = edge.k.r[1]; r[2] = back.k.r[0];
            for (int i = 0; i < 3; i++) r_srv(g_ctx, EDGE_SLOT[i], 1, &edge.k.t[EDGE_SLOT[i]]);
            for (int i = 0; i < 3; i += 2) ID3D11DeviceContext_PSSetConstantBuffers(g_ctx, i, 1, &edge.k.b[i]);
            r_om(g_ctx, 3, r, back.k.z); r_ps(g_ctx, made(o_final), NULL, 0); drop(&edge.k); edge.on = 0; back.how = 1; n_.joined++; return 2;
        }
        edge_alone();
    }
    if (w_final && s_ps == EDGE_PS && n == 3 && s_nrt == 2 && plain_at != ~0u && made(o_final)) {
        keep(&edge.k); if (edge.k.r[0] && edge.k.r[1] && edge.k.t[0] && edge.k.t[6] && edge.k.t[9]) { edge.on = 1; return 1; }
        drop(&edge.k);
    }
    return 0;
}

/* ---- lights: smallest and largest depth of a shadow map, 8 x 8 texels per dot, made again when the map was drawn into ---- */
typedef struct { ID3D11Resource *map; ID3D11Texture2D *t[2]; ID3D11ShaderResourceView *s[2]; ID3D11UnorderedAccessView *u[2]; UINT w, h; int dirty; } Tiles;
static Tiles tiles[48]; static int ntiles, next_tile;
static void tiles_dirty(void *z) { ID3D11Resource *r; if (!ntiles || !z) return; r = view_res(z); for (int i = 0; i < ntiles; i++) if (tiles[i].map == r) tiles[i].dirty = 1; }
static void tiles_drop(Tiles *t) { for (int i = 0; i < 2; i++) { FREE(t->s[i]); FREE(t->u[i]); FREE(t->t[i]); } memset(t, 0, sizeof *t); }
static void tiles_make(Tiles *t, ID3D11ShaderResourceView *map) {
    ID3D11ComputeShader *cs = NULL; ID3D11ShaderResourceView *s = NULL, *none = NULL; ID3D11UnorderedAccessView *u = NULL, *nou = NULL;
    ID3D11DeviceContext_CSGetShader(g_ctx, &cs, NULL, NULL); ID3D11DeviceContext_CSGetShaderResources(g_ctx, 0, 1, &s); ID3D11DeviceContext_CSGetUnorderedAccessViews(g_ctx, 0, 1, &u);
    r_srv(g_ctx, 20, 1, &none);
    for (int i = 0; i < 2; i++) {
        ID3D11DeviceContext_CSSetUnorderedAccessViews(g_ctx, 0, 1, &t->u[i], NULL); r_csrv(g_ctx, 0, 1, i ? &t->s[0] : &map);
        r_cs(g_ctx, made(o_depths[i]), NULL, 0); r_disp(g_ctx, (t->w / 8 + 7) / 8, (t->h / 8 + 7) / 8, 1); ID3D11DeviceContext_CSSetUnorderedAccessViews(g_ctx, 0, 1, &nou, NULL);
    }
    r_cs(g_ctx, cs, NULL, 0); r_csrv(g_ctx, 0, 1, &s); if (u) ID3D11DeviceContext_CSSetUnorderedAccessViews(g_ctx, 0, 1, &u, NULL);
    FREE(cs); FREE(s); FREE(u); t->dirty = 0; n_.tiles++;
}
static void tiles_bind(void) { /* the light about to be drawn reads the shadow map in t14: put its tiles in t20. Without them the shader reads the map itself */
    ID3D11ShaderResourceView *v = NULL, *none = NULL; ID3D11Resource *r; D3D11_TEXTURE2D_DESC d; Tiles *t = NULL;
    ID3D11DeviceContext_PSGetShaderResources(g_ctx, 14, 1, &v); r = view_res(v);
    if (made(o_depths[0]) && made(o_depths[1]) && flat(r, &d)) {
        for (int i = 0; i < ntiles; i++) if (tiles[i].map == r) t = &tiles[i];
        if (!t) { if (ntiles < 48) t = &tiles[ntiles++]; else { t = &tiles[next_tile]; next_tile = (next_tile + 1) % 48; } tiles_drop(t); }
        if (t->w != d.Width || t->h != d.Height) {
            D3D11_TEXTURE2D_DESC n = {(d.Width + 7) / 8, (d.Height + 7) / 8, 1, 1, DXGI_FORMAT_R32G32_FLOAT, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_UNORDERED_ACCESS}; int bad = 0;
            tiles_drop(t);
            for (int i = 0; i < 2; i++) bad |= FAILED(ID3D11Device_CreateTexture2D(g_dev, &n, NULL, &t->t[i])) || FAILED(ID3D11Device_CreateShaderResourceView(g_dev, (ID3D11Resource *)t->t[i], NULL, &t->s[i])) || FAILED(ID3D11Device_CreateUnorderedAccessView(g_dev, (ID3D11Resource *)t->t[i], NULL, &t->u[i]));
            if (bad) tiles_drop(t);
            t->map = r; t->w = d.Width; t->h = d.Height; t->dirty = 1;
        }
        if (t->t[0] && t->dirty) tiles_make(t, v);
    }
    r_srv(g_ctx, 20, 1, t && t->s[1] ? &t->s[1] : &none); FREE(v);
}

/* ---- around every piece of work ---- */
static int before(UINT n) { /* 1 = leave this draw out, 2 = draw it and call after(), 0 = draw it */
    int e;
    if (s_marks && !marked && w_glass && (cur_z() == glass_z || !glass_z)) { if (s_marks & 1 || !glass_z || asked) glass_mark(); else maybe = 1; }
    if (w_glass && s_ps == GLASS_PS && !marked && cur_z() == glass_z) {
        if (!maybe) return 1;
        if (asked) { ID3D11DeviceContext_SetPredication(g_ctx, preds[now_pred], FALSE); back.how = 2; return 2; }
        glass_mark();
    }
    if ((w_final || edge.on) && (e = final_before(n))) return e;
    if (w_corners && s_ps == CORNER_PS && n == 3 && plain_at != ~0u && (e = corners_before())) return e;
    if (w_copies && (e = depth_before(n))) return e;
    if (w_marks && s_masked && (s_reads & 0x3180) == 0x3180) { ID3D11DeviceContext_PSGetShader(g_ctx, &back.ps, NULL, NULL); r_ps(g_ctx, NULL, NULL, 0); back.how = 3; n_.marks++; return 2; } /* a light (it reads t7, t8, t12, t13) that writes no colour */
    if (nlazy && slot_waits & s_reads) lazy_need();
    if ((w_copies || w_glass) && lazy_copy()) return 1;
    if (s_own && s_own->tiles) tiles_bind();
    return 0;
}
static void after(void) {
    if (back.how == 1) { use(&back.k); drop(&back.k); }
    if (back.how == 2) ID3D11DeviceContext_SetPredication(g_ctx, NULL, FALSE);
    if (back.how == 3) { r_ps(g_ctx, back.ps, NULL, 0); FREE(back.ps); }
    back.how = 0;
}
static void other(ID3D11DeviceContext *c) { if (c == g_ctx) { if (edge.on) edge_alone(); zc.on = 0; zc.cand = NULL; } } /* before any work that is not a draw */
#define DRAW(n, at, call) { int e_ = 0; if (c == g_ctx) { plain_at = at; e_ = before(n); } if (e_ == 1) return; call; if (e_ == 2) after(); again(c); }
static void STDMETHODCALLTYPE h_draw(ID3D11DeviceContext *c, UINT n, UINT a) DRAW(n, a, r_draw(c, n, a))
static void STDMETHODCALLTYPE h_drawi(ID3D11DeviceContext *c, UINT n, UINT a, INT b) DRAW(n, ~0u, r_drawi(c, n, a, b))
static void STDMETHODCALLTYPE h_drawii(ID3D11DeviceContext *c, UINT n, UINT m, UINT a, INT b, UINT d) DRAW(n * m, ~0u, r_drawii(c, n, m, a, b, d))
static void STDMETHODCALLTYPE h_drawn(ID3D11DeviceContext *c, UINT n, UINT m, UINT a, UINT b) DRAW(n * m, ~0u, r_drawn(c, n, m, a, b))
static void STDMETHODCALLTYPE h_ind1(ID3D11DeviceContext *c, ID3D11Buffer *b, UINT o) DRAW(0, ~0u, r_ind1(c, b, o))
static void STDMETHODCALLTYPE h_ind2(ID3D11DeviceContext *c, ID3D11Buffer *b, UINT o) DRAW(0, ~0u, r_ind2(c, b, o))
static void STDMETHODCALLTYPE h_disp(ID3D11DeviceContext *c, UINT x, UINT y, UINT z) { other(c); if (c == g_ctx && s_cown) { x = (UINT)ceilf(x * s_cown->x); y = (UINT)ceilf(y * s_cown->y); } r_disp(c, x, y, z); again(c); }
static void STDMETHODCALLTYPE h_dispi(ID3D11DeviceContext *c, ID3D11Buffer *b, UINT o) { other(c); r_dispi(c, b, o); again(c); }
static void STDMETHODCALLTYPE h_copy(ID3D11DeviceContext *c, ID3D11Resource *a, ID3D11Resource *b) { other(c); if (c == g_ctx) { if (nwaits) lazy_make(b); if (glass_copy(a, b)) return; } r_copy(c, a, b); again(c); }
static void STDMETHODCALLTYPE h_copys(ID3D11DeviceContext *c, ID3D11Resource *a, UINT s, UINT x, UINT y, UINT z, ID3D11Resource *b, UINT t, const D3D11_BOX *o) { other(c); if (c == g_ctx && nwaits) lazy_make(b); r_copys(c, a, s, x, y, z, b, t, o); again(c); }
static void STDMETHODCALLTYPE h_clear(ID3D11DeviceContext *c, ID3D11RenderTargetView *v, const FLOAT k[4]) { other(c); r_clear(c, v, k); again(c); }
static void STDMETHODCALLTYPE h_clearz(ID3D11DeviceContext *c, ID3D11DepthStencilView *v, UINT f, FLOAT z, UINT8 s) {
    other(c); if (c == g_ctx) { if (v && f & D3D11_CLEAR_STENCIL && view_res(v) == glass_z) { marked = (s & GLASS_BIT) != 0; maybe = asked = 0; } tiles_dirty(v); }
    r_clearz(c, v, f, z, s); again(c);
}

/* ---- flip: Windows shows the game's own picture instead of a copy of it ---- */
static int s_flip, s_tear;
static int can_tear(void) {
    HMODULE m = GetModuleHandleA("dxgi.dll"); HRESULT (WINAPI *mk)(REFIID, void **) = m ? (void *)GetProcAddress(m, "CreateDXGIFactory1") : NULL; IDXGIFactory5 *f = NULL; BOOL ok = FALSE;
    if (!mk || FAILED(mk(&IID_IDXGIFactory5, (void **)&f))) return 0;
    if (FAILED(IDXGIFactory5_CheckFeatureSupport(f, DXGI_FEATURE_PRESENT_ALLOW_TEARING, &ok, sizeof ok))) ok = FALSE;
    IDXGIFactory5_Release(f); return ok;
}
static int flip_desc(DXGI_SWAP_CHAIN_DESC *d) { /* 1 = changed */
    DXGI_FORMAT f = d->BufferDesc.Format;
    if (!on("flip") || !d->Windowed || d->SampleDesc.Count != 1 || d->SwapEffect > DXGI_SWAP_EFFECT_SEQUENTIAL) return 0;
    if (f != DXGI_FORMAT_R10G10B10A2_UNORM && f != DXGI_FORMAT_R8G8B8A8_UNORM && f != DXGI_FORMAT_B8G8R8A8_UNORM && f != DXGI_FORMAT_R16G16B16A16_FLOAT) return 0;
    d->SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD; if (d->BufferCount < 3) d->BufferCount = 3;
    if (can_tear()) d->Flags |= DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING;
    return 1;
}
static HRESULT STDMETHODCALLTYPE h_resize(IDXGISwapChain *c, UINT n, UINT w, UINT h, DXGI_FORMAT f, UINT flags) {
    if (c == g_chain && s_flip) { if (n && n < 3) n = 3; if (s_tear) flags |= DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING; }
    return r_resize(c, n, w, h, f, flags);
}
static HRESULT show(IDXGISwapChain *c, UINT i, UINT f) {
    ID3D11RenderTargetView *r[8] = {0}; ID3D11DepthStencilView *z = NULL; HRESULT h; BOOL full = FALSE; int any = 0;
    if (!s_flip || c != g_chain || f & DXGI_PRESENT_TEST) return r_present(c, i, f);
    ID3D11DeviceContext_OMGetRenderTargets(g_ctx, 8, r, &z); /* this way of showing lets go of the targets, the old one did not */
    if (s_tear && !i) IDXGISwapChain_GetFullscreenState(c, &full, NULL);
    h = r_present(c, i, s_tear && !i && !full ? f | DXGI_PRESENT_ALLOW_TEARING : f);
    if (h == DXGI_ERROR_INVALID_CALL) h = r_present(c, i, f);
    for (int k = 0; k < 8; k++) if (r[k]) any = 1;
    if (any || z) r_om(g_ctx, 8, r, z);
    for (int k = 0; k < 8; k++) FREE(r[k]);
    FREE(z); return h;
}

/* ---- pace: frames per second at most, held by NVIDIA's public pacing calls (NvAPI_D3D_SetSleepMode, NvAPI_D3D_Sleep) ----
 * They let the card lower its clock until the work just fits, which saves watts. Asked for this program only. On another card a timer holds the game back. */
typedef struct { UINT version; BYTE low, boost; UINT least_us; BYTE markers, rest[31]; } SleepMode;
static int (__cdecl *nv_mode)(IUnknown *, SleepMode *), (__cdecl *nv_sleep)(IUnknown *); static int nv_state; /* 0 not tried, 1 works, -1 not here */
static int nv_ask(double fps) {
    SleepMode m = {0}; int r;
    if (!nv_state) {
        HMODULE dll = LoadLibraryA(sizeof(void *) == 8 ? "nvapi64.dll" : "nvapi.dll"); void *(__cdecl *q)(UINT) = dll ? (void *)GetProcAddress(dll, "nvapi_QueryInterface") : NULL; int (__cdecl *init)(void) = q ? (void *)q(0x0150E828) : NULL;
        nv_state = -1; if (init && !init()) { *(void **)&nv_mode = q(0xac1ca9e0); *(void **)&nv_sleep = q(0x852cd1d2); if (nv_mode && nv_sleep) nv_state = 1; }
    }
    if (nv_state < 0) return 0;
    m.version = sizeof m | 0x10000; m.low = fps > 0; m.least_us = fps > 0 ? (UINT)(1e6 / fps + 0.5) : 0; r = nv_mode((IUnknown *)g_dev, &m);
    if (r) nv_state = -1;
    return !r;
}
static void pace(void) { /* right after a frame was handed over */
    static HANDLE timer; static double next, paced; double want = amount("pace"), t; LARGE_INTEGER d;
    want = want <= 0 ? 0 : max(want, 20);
    if (want != paced) { int card = nv_ask(want); paced = want; next = 0; say("pace: %g fps, held by %s", want, card ? "the card's own call" : "a timer"); }
    if (!want) return;
    if (nv_state > 0) { nv_sleep((IUnknown *)g_dev); return; }
    if (!timer) timer = CreateWaitableTimerExW(NULL, NULL, 2, TIMER_ALL_ACCESS);
    t = now_ms(); if (next < t - 1000 / want) next = t;
    d.QuadPart = (LONGLONG)((t - next) * 10000); if (timer && d.QuadPart < -1000) { SetWaitableTimer(timer, &d, 0, NULL, NULL, FALSE); WaitForSingleObject(timer, 100); }
    next += 1000 / want;
}

/* ---- wake: one lock and one condition variable serve all workers and all waiters of the game's job system, and every new and every finished job wakes all of them ----
 * Here each sleeper has a signal of its own: a new job wakes one worker that may do it (all of them if the job is shared out), a finished job wakes those who wait
 * for results. Everything happens under the game's own lock, as before. The bytes at these places are checked first. */
#ifdef _M_IX86
enum { SLEEP_WORK = 1, SLEEP_HELP, SLEEP_JOB, SLEEP_OTHER };
typedef struct Sleeper { CONDITION_VARIABLE cv; int kind, woken; const BYTE *entry, *job; struct Sleeper *next; } Sleeper;
static BYTE *gmem; static Sleeper *sleepers; static int old_sleepers; static volatile int w_wake; /* the lists: under the game's lock */
static BOOL (WINAPI *r_csleep)(CONDITION_VARIABLE *, CRITICAL_SECTION *, DWORD); static void (WINAPI *r_wakeall)(CONDITION_VARIABLE *); static void (WINAPI *r_wakeone)(CONDITION_VARIABLE *);
#define JS_WORK 0x53ba2e /* where the game's calls return to */
#define JS_HELP 0x53b6f4
#define JS_JOB 0x53b8de
#define JS_NEW 0x53b26f
#define JS_DONE 0x53b57b
#define J_JOBS 0x15b3140    /* 36 bytes each: +14 who may do it, +18 shared, +20 in the list, +21 done */
#define J_THREADS 0x15ca140 /* 12 bytes each: +0 what it may do, +4 takes jobs */
#define J_LOCK 0x15ca190
static int is_job_cv(void *cv) { BYTE *l = *(BYTE **)(gmem + J_LOCK); return l && cv == l + 0x18; }
static BOOL __cdecl job_sleep(ULONG_PTR *f) { /* ebx, esi, edi, return address, then the three arguments */
    Sleeper s; Sleeper **p; UINT at = (UINT)((BYTE *)f[3] - gmem); BOOL ok;
    if (!is_job_cv((void *)f[4]) || f[6] != INFINITE) return r_csleep((void *)f[4], (void *)f[5], (DWORD)f[6]);
    if (!w_wake) { old_sleepers++; ok = r_csleep((void *)f[4], (void *)f[5], INFINITE); old_sleepers--; return ok; }
    memset(&s, 0, sizeof s); s.kind = SLEEP_OTHER;
    if (at == JS_WORK) { s.kind = SLEEP_WORK; s.entry = gmem + J_THREADS + f[2] * 4; }
    else if (at == JS_HELP) { s.kind = SLEEP_HELP; s.entry = (BYTE *)f[2]; }
    else if (at == JS_JOB) { s.kind = SLEEP_JOB; s.job = (BYTE *)f[0]; }
    s.next = sleepers; sleepers = &s;
    do ok = r_csleep(&s.cv, (void *)f[5], INFINITE); while (ok && !s.woken); /* nothing changed for it: sleep on, without a look at the list */
    for (p = &sleepers; *p != &s; p = &(*p)->next);
    *p = s.next; return ok;
}
static void job_call(Sleeper *s) { if (!s->woken) { s->woken = 1; r_wakeone(&s->cv); } }
static void __cdecl job_wake(ULONG_PTR *f) {
    Sleeper *s; UINT at = (UINT)((BYTE *)f[3] - gmem);
    if (!is_job_cv((void *)f[4])) { r_wakeall((void *)f[4]); return; }
    if (old_sleepers || !w_wake) r_wakeall((void *)f[4]); /* those who went to sleep while the key was off */
    if (at == JS_NEW && w_wake) {
        BYTE *j = gmem + J_JOBS + f[1] * 36; UINT who = *(UINT *)(j + 0x14), shared = *(UINT *)(j + 0x18); int found = 0;
        for (s = sleepers; s; s = s->next) if (s->kind == SLEEP_OTHER || (s->kind == SLEEP_JOB && s->job == j)) job_call(s);
        for (s = sleepers; s && (shared || !found); s = s->next) if (s->kind == SLEEP_WORK && !s->woken && s->entry[4] && *(UINT *)s->entry & who) { job_call(s); found = 1; }
        for (s = sleepers; s && (shared || !found); s = s->next) if (s->kind == SLEEP_HELP && !s->woken && (s->entry == gmem + J_THREADS || *(UINT *)s->entry & who)) { job_call(s); found = 1; }
        return;
    }
    if (at == JS_DONE && w_wake) {
        for (s = sleepers; s; s = s->next) if (s->kind == SLEEP_HELP || s->kind == SLEEP_OTHER || (s->kind == SLEEP_JOB && s->job[0x21])) job_call(s);
        return;
    }
    for (s = sleepers; s; s = s->next) job_call(s); /* pauses, the end, anything unknown: everybody, as the game does */
}
static __declspec(naked) void stub_csleep(void) { __asm { push edi } __asm { push esi } __asm { push ebx } __asm { mov eax, esp } __asm { push eax } __asm { call job_sleep } __asm { add esp, 4 } __asm { pop ebx } __asm { pop esi } __asm { pop edi } __asm { ret 12 } }
static __declspec(naked) void stub_wakeall(void) { __asm { push edi } __asm { push esi } __asm { push ebx } __asm { mov eax, esp } __asm { push eax } __asm { call job_wake } __asm { add esp, 4 } __asm { pop ebx } __asm { pop esi } __asm { pop edi } __asm { ret 4 } }
static void wake_key(void) { w_wake = on("wake") && gmem; }
static void wake_install(HMODULE g) {
    static const struct { UINT at; const char *b; int n; } look[] = {{0x53b265, "\x83\xC0\x18\x50\xFF\x15", 6}, {0x53b571, "\x83\xC0\x18\x50\xFF\x15", 6}, {0x53ba24, "\x83\xC0\x18\x50\xFF\x15", 6}, {0x53b6ea, "\x83\xC0\x18\x50\xFF\x15", 6}, {0x53b8d8, "\x83\xC0\x18\x50\xFF\xD5", 6}, {0x53b216, "\x8D\x04\xF6", 3}, {0x53b95a, "\x8D\x7C\x6D\x00", 4}};
    BYTE *b = (BYTE *)g; HMODULE k = GetModuleHandleA("kernel32.dll"); int i = 0;
    if (((IMAGE_NT_HEADERS *)(b + ((IMAGE_DOS_HEADER *)b)->e_lfanew))->OptionalHeader.SizeOfImage > J_LOCK + 32) while (i < (int)(sizeof look / sizeof *look) && !memcmp(b + look[i].at, look[i].b, look[i].n)) i++;
    if (i < (int)(sizeof look / sizeof *look)) { say("wake: NOT active, another version of the game. The rest works without it"); return; }
    r_wakeone = (void *)GetProcAddress(k, "WakeConditionVariable"); r_csleep = (void *)GetProcAddress(k, "SleepConditionVariableCS"); r_wakeall = (void *)GetProcAddress(k, "WakeAllConditionVariable");
    if (!r_wakeone || !r_csleep || !r_wakeall) return;
    gmem = b; i = hook_import(g, "KERNEL32.dll", "SleepConditionVariableCS", (void *)stub_csleep) != NULL; i += hook_import(g, "KERNEL32.dll", "WakeAllConditionVariable", (void *)stub_wakeall) != NULL;
    if (i < 2) { w_wake = 0; gmem = i ? gmem : NULL; }
    say("wake: %s", i == 2 ? "ready" : "NOT active, the calls were not found");
}
#else
static void wake_key(void) { on("wake"); }
static void wake_install(HMODULE g) { (void)g; say("wake: NOT active, for the 32-bit game only"); }
#endif

/* ---- between two frames ---- */
static void reread(void) { /* a changed ini counts within a second */
#ifndef TENX_LAB
    static double at; static FILETIME was; WIN32_FILE_ATTRIBUTE_DATA a; char v[64], all[400] = ""; double t = now_ms();
    if (t - at < 1000) return;
    at = t; if (!GetFileAttributesExA(ini, GetFileExInfoStandard, &a) || !CompareFileTime(&a.ftLastWriteTime, &was)) return;
    if (was.dwHighDateTime) {
        for (int i = 0; i < nswitches; i++) { GetPrivateProfileStringA("patches", switches[i].key, "0", v, sizeof v, ini); switches[i].value = atof(v); snprintf(all + strlen(all), sizeof all - strlen(all), " %s=%g", switches[i].key, switches[i].value); }
        say("keys now:%s", all);
    }
    was = a.ftLastWriteTime;
#endif
}
static void frame_end(void) {
    static int n, next = 1000; int m;
    reread(); if (edge.on) edge_alone();
    drop(&zc.k); FREE(zc.src); zc.on = 0; zc.cand = NULL; zc.nth = -1;
    for (int i = 0; i < 8; i++) if (zc.ok[i] < 0) zc.ok[i]++;
    w_lights = on("lights"); w_corners = on("corners"); w_copies = on("copies"); w_glass = on("glass"); w_marks = on("marks"); w_final = on("final"); wake_key();
    nwaits = 0;
    for (int k = 0; k < nlazy; k++) { lazy[k].was = lazy[k].used; lazy[k].used = lazy[k].waits = 0; if (++lazy[k].idle > 600) lazy[k--] = lazy[--nlazy]; } /* not seen for a while: another resolution */
    slot_waits = 0; if (nlazy) lazy_scan();
    if (++n < next) return;
    say("in %d frames: copies put off %d, needed after all %d, depth copies from the source %d; for glass %d of them, the card asked %d; corner shadows %d; final passes joined %d, apart %d; lights marked without shader %d; shadow tiles %d; own shaders made %d",
        n, n_.waited, n_.late, n_.depth, n_.glass, n_.asked, n_.corners, n_.joined, n_.apart, n_.marks, n_.tiles, n_.made);
    n = 0; next = min(next * 2, 1 << 20); m = n_.made; memset(&n_, 0, sizeof n_); n_.made = m;
}
static HRESULT STDMETHODCALLTYPE h_present(IDXGISwapChain *c, UINT i, UINT f) { HRESULT r; int real = c == g_chain && !(f & DXGI_PRESENT_TEST); if (real) frame_end(); r = show(c, i, f); if (real) { rehook(); pace(); } return r; }

/* ---- the start ---- */
static void forget(void) { /* the game made its device anew: nothing of the old one may be used again */
    for (int i = 0; i < OWNS; i++) { FREE(own[i].made); own[i].tried = 0; }
    for (int i = 0; i < 256; i++) { FREE(seen_ds[i].s); FREE(seen_bs[i].s); }
    for (int i = 0; i < ntiles; i++) tiles_drop(&tiles[i]);
    for (int i = 0; i < 4; i++) FREE(preds[i]);
    drop(&edge.k); drop(&zc.k); FREE(zc.src); FREE(zc.ro); FREE(gz_ro); FREE(gz_look); FREE(half.s); FREE(half.r); FREE(half.t);
    memset(known, 0, sizeof known); memset(seen_v, 0, sizeof seen_v); memset(&zc, 0, sizeof zc); memset(&half, 0, sizeof half); memset(lazy, 0, sizeof lazy);
    nknown = ntiles = nlazy = nwaits = edge.on = maybe = asked = 0; marked = 1; glass_z = gz_of = NULL; slot_waits = 0; s_own = s_cown = NULL; s_zv = NULL; s_zk = s_marks = s_masked = 0; s_ps = s_nrt = 0; s_reads = ~0u;
}
static void hook_all(void) {
    DXGI_SWAP_CHAIN_DESC d;
    vhook(g_dev, offsetof(ID3D11DeviceVtbl, CreatePixelShader), h_mps, &r_mps); vhook(g_dev, offsetof(ID3D11DeviceVtbl, CreateComputeShader), h_mcs, &r_mcs); vhook(g_dev, offsetof(ID3D11DeviceVtbl, CreateShaderResourceView), h_msrv, &r_msrv);
    first_ctx = nslots;
#define CTX(name, mine, real) vhook(g_ctx, offsetof(ID3D11DeviceContextVtbl, name), mine, &real)
    CTX(OMSetRenderTargets, h_om, r_om); CTX(OMSetRenderTargetsAndUnorderedAccessViews, h_omu, r_omu); CTX(OMSetDepthStencilState, h_dss, r_dss); CTX(OMSetBlendState, h_bs, r_bs);
    CTX(PSSetShader, h_ps, r_ps); CTX(CSSetShader, h_cs, r_cs); CTX(PSSetShaderResources, h_srv, r_srv); CTX(CSSetShaderResources, h_csrv, r_csrv); CTX(VSSetShaderResources, h_vsrv, r_vsrv);
    CTX(Draw, h_draw, r_draw); CTX(DrawIndexed, h_drawi, r_drawi); CTX(DrawIndexedInstanced, h_drawii, r_drawii); CTX(DrawInstanced, h_drawn, r_drawn);
    CTX(DrawIndexedInstancedIndirect, h_ind1, r_ind1); CTX(DrawInstancedIndirect, h_ind2, r_ind2); CTX(Dispatch, h_disp, r_disp); CTX(DispatchIndirect, h_dispi, r_dispi);
    CTX(CopyResource, h_copy, r_copy); CTX(CopySubresourceRegion, h_copys, r_copys); CTX(ClearRenderTargetView, h_clear, r_clear); CTX(ClearDepthStencilView, h_clearz, r_clearz);
    last_ctx = nslots; peek = (void **)((BYTE *)*(void **)g_ctx + offsetof(ID3D11DeviceContextVtbl, DrawIndexed)); peek_mine = (void *)h_drawi;
    s_flip = s_tear = 0; if (SUCCEEDED(IDXGISwapChain_GetDesc(g_chain, &d))) { s_flip = d.SwapEffect >= DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL; s_tear = s_flip && d.Flags & DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING; }
    if (s_flip) vhook(g_chain, offsetof(IDXGISwapChainVtbl, ResizeBuffers), h_resize, &r_resize);
}
static PFN_D3D11_CREATE_DEVICE_AND_SWAP_CHAIN r_make;
static HRESULT WINAPI h_make(IDXGIAdapter *a, D3D_DRIVER_TYPE t, HMODULE m, UINT f, const D3D_FEATURE_LEVEL *l, UINT n, UINT v, const DXGI_SWAP_CHAIN_DESC *sd, IDXGISwapChain **s, ID3D11Device **d, D3D_FEATURE_LEVEL *got, ID3D11DeviceContext **c) {
    DXGI_SWAP_CHAIN_DESC mine; HRESULT r = E_FAIL; int flip = 0;
    if (sd && s && (mine = *sd, flip_desc(&mine))) { r = r_make(a, t, m, f, l, n, v, &mine, s, d, got, c); flip = SUCCEEDED(r); }
    if (FAILED(r)) r = r_make(a, t, m, f, l, n, v, sd, s, d, got, c);
    if (FAILED(r) || !sd || !d || !*d || !s || !*s) return r;
    if (g_dev) { nslots = first_ctx; forget(); }
    g_dev = *d; g_chain = *s; ID3D11Device_GetImmediateContext(g_dev, &g_ctx); ID3D11DeviceContext_Release(g_ctx); hook_all();
    say("active: %ux%u, %s%s, %d own shaders%s", sd->BufferDesc.Width, sd->BufferDesc.Height, sd->Windowed ? "window" : "full screen", flip ? ", flip" : "", own[0].n ? OWNS : 0, own[0].n ? "" : ": lights, corners and final need them");
    return r;
}
static void install(void) {
    HMODULE game = GetModuleHandleA(NULL);
    for (int i = 0; i < OWNS && own[i].role; i++) {
        const char *r = own[i].role;
        if (!strcmp(r, "corners")) o_corners = &own[i];
        if (!strcmp(r, "half")) o_half = &own[i];
        if (!strcmp(r, "final")) o_final = &own[i];
        if (!strncmp(r, "depths", 6)) o_depths[r[6] == '2'] = &own[i];
    }
    InitializeCriticalSection(&k_lock); g_born = now_ms(); wake_install(game);
    *(void **)&r_make = hook_import(game, "d3d11.dll", "D3D11CreateDeviceAndSwapChain", h_make);
    if (!r_make) say("NOT active, this game does not start Direct3D 11 the known way");
}
