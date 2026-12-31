/* Present on the helper as well: the game's main thread goes on with the next picture. At most one Present is outstanding, and the number of the next back buffer is known beforehand. */
#include <dxgi1_6.h>
#define SWT(c) (*(IDXGISwapChain4Vtbl **)&(c)->was) /* Microsoft's own table, read at every call: an overlay may have put itself in there */
typedef struct { IDXGISwapChain4 *o; UINT sync, flags; int one, next; } A_Present;
static volatile LONG present_on, sw_wrong, sw_hr; static volatile LONG64 sw_n; static void tick(void); static int sw_known, sw_at, sw_count; static Ctx *sw_cur;
static HRESULT real_present(Ctx *c, IDXGISwapChain4 *o, UINT sync, UINT flags, int one) { DXGI_PRESENT_PARAMETERS p = {0}; return one ? SWT(c)->Present1(o, sync, flags, &p) : SWT(c)->Present(o, sync, flags); }
static void present_note(Ctx *c, A_Present *A) {
    HRESULT r = real_present(c, A->o, A->sync, A->flags, A->one); int now; tick();
    now = (int)SWT(c)->GetCurrentBackBufferIndex(A->o); sw_n++;
#ifdef DOOR_TOY
    if (sw_n % 700 == 699) r = DXGI_STATUS_OCCLUDED; /* the toy hears about a covered window now and then */
#endif
    if (r != S_OK && InterlockedExchange(&sw_hr, r) != r) say("Present answered %08lx", r);
    if (now != A->next && r == S_OK) { if (!InterlockedExchange(&sw_wrong, 1)) say("the next back buffer is %d, not %d: Present goes back to the main thread", now, A->next); }
}
static HRESULT present(IDXGISwapChain4 *o, UINT sync, UINT flags, const DXGI_PRESENT_PARAMETERS *p, int one) {
    Ctx *c = CTX(o); int whole = (present_tid = GetCurrentThreadId(), 1) && (!p || (!p->DirtyRectsCount && !p->pScrollRect));
    static int hold; /* pictures to show the normal way first */
    if (hold > 0 && on_main()) hold--;
    if (on_main() && sw_hr != S_OK && sw_cur == c) { /* the one before was not simply shown (covered by another window, screen mode changed, card lost): the game hears exactly that before it shows anything more */
        HRESULT r; drain(); r = (HRESULT)InterlockedExchange(&sw_hr, S_OK); sw_known = 0; hold = 600; if (r != S_OK) { say("the game hears %08lx; Present stays on the main thread for a while", r); return r; }
    }
    if (hold <= 0 && threaded && present_on && !gave_up && !sw_wrong && helper && on_main() && whole && !(flags & ~(UINT)(DXGI_PRESENT_ALLOW_TEARING))) {
        A_Present *A; HRESULT r; wait_done(c->seq); /* the one before is out */
        if (sw_cur != c) { sw_cur = c; sw_known = 0; }
        if (!sw_known) { DXGI_SWAP_CHAIN_DESC1 d; drain(); if (FAILED(SWT(c)->GetDesc1(o, &d)) || d.SwapEffect < DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL) { say("no flip model, effect %d: Present stays", d.SwapEffect); present_on = 0; goto old; } sw_count = (int)d.BufferCount; sw_at = (int)SWT(c)->GetCurrentBackBufferIndex(o); sw_known = 1; say("Present on the helper: %d back buffers, at %d", sw_count, sw_at); }
        if (sw_hr != S_OK) return present(o, sync, flags, p, one); /* the wait above just brought it */
        A = note(c, 0xFFFE, sizeof *A); A->o = o; A->sync = sync; A->flags = flags; A->one = one; A->next = sw_at = (sw_at + 1) % sw_count; r = S_OK; sent(A, 1); return r;
    }
old: if (on_main()) drain(); sw_known = 0; { HRESULT r = one ? SWT(c)->Present1(o, sync, flags, p) : SWT(c)->Present(o, sync, flags); tick(); return r; }
}
static HRESULT STDMETHODCALLTYPE S_Present(IDXGISwapChain4 *o, UINT s, UINT f) { return present(o, s, f, NULL, 0); }
static HRESULT STDMETHODCALLTYPE S_Present1(IDXGISwapChain4 *o, UINT s, UINT f, const DXGI_PRESENT_PARAMETERS *p) { return present(o, s, f, p, 1); }
static UINT STDMETHODCALLTYPE S_Index(IDXGISwapChain4 *o) { Ctx *c = CTX(o); if (on_main() && sw_known && sw_cur == c && !sw_wrong) return (UINT)sw_at; if (on_main()) drain(); else wait_done(c->seq); return SWT(c)->GetCurrentBackBufferIndex(o); }
#define FIRST { Ctx *c = CTX(o); drain(); sw_known = 0; return SWT(c)
static HRESULT STDMETHODCALLTYPE S_Full(IDXGISwapChain4 *o, BOOL f, IDXGIOutput *t) FIRST->SetFullscreenState(o, f, t); }
static HRESULT STDMETHODCALLTYPE S_Resize(IDXGISwapChain4 *o, UINT n, UINT w, UINT h, DXGI_FORMAT f, UINT g) FIRST->ResizeBuffers(o, n, w, h, f, g); }
static HRESULT STDMETHODCALLTYPE S_Target(IDXGISwapChain4 *o, const DXGI_MODE_DESC *m) FIRST->ResizeTarget(o, m); }
static HRESULT STDMETHODCALLTYPE S_Resize1(IDXGISwapChain4 *o, UINT n, UINT w, UINT h, DXGI_FORMAT f, UINT g, const UINT *m, IUnknown *const *q) FIRST->ResizeBuffers1(o, n, w, h, f, g, m, q); }
static HRESULT STDMETHODCALLTYPE S_Stats(IDXGISwapChain4 *o, DXGI_FRAME_STATISTICS *s) { Ctx *c = CTX(o); drain(); return SWT(c)->GetFrameStatistics(o, s); }
static HRESULT STDMETHODCALLTYPE S_Last(IDXGISwapChain4 *o, UINT *n) { Ctx *c = CTX(o); drain(); return SWT(c)->GetLastPresentCount(o, n); }
static ULONG STDMETHODCALLTYPE S_Release(IDXGISwapChain4 *o) { Ctx *c = CTX(o); ULONG n = SWT(c)->AddRef(o); SWT(c)->Release(o); if (n > 2) return SWT(c)->Release(o); /* not the last one (an overlay takes and gives back one per picture): nothing to wait for */
    drain(); return SWT(c)->Release(o); }
/* called by our dxgi.dll (dxgi.c) with a swap chain the renderer has just made */
__declspec(dllexport) void door_swapchain(void *o, void *q) {
    void **vt = *(void ***)o, **v; Ctx *c; int n = 0; HMODULE h; if (!q || !ours(q) || CTX(q)->kind != 'Q' || ours(o) || !(c = (Ctx *)VirtualAlloc(NULL, sizeof *c, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE))) return;
    while (n < 60 && GetModuleHandleExA(6, (char *)vt[n], &h)) n++;
    c->kind = 'S'; c->was = vt; c->n = n; c->tab[0].magic = MAGIC; c->tab[0].of = c; c->tab[0].rtti = vt[-1]; v = c->tab[0].vt; memcpy(v, vt, n * sizeof *v);
#define PUT(M, F) if (offsetof(IDXGISwapChain4Vtbl, M) / 8 < n) v[offsetof(IDXGISwapChain4Vtbl, M) / 8] = (void *)F
    PUT(Release, S_Release); PUT(Present, S_Present); PUT(Present1, S_Present1); PUT(GetCurrentBackBufferIndex, S_Index); PUT(SetFullscreenState, S_Full); PUT(ResizeBuffers, S_Resize); PUT(ResizeTarget, S_Target); PUT(ResizeBuffers1, S_Resize1); PUT(GetFrameStatistics, S_Stats); PUT(GetLastPresentCount, S_Last);
    *(void ***)o = v; sw_hooked = 1; say("swap chain: %d functions", n);
}
