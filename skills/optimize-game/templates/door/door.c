/* The door: a d3d12.dll in the game's folder that hands the game Direct3D objects with function tables of their own. It writes nothing into the game's memory, and nothing into
 * Windows' shared tables, which is what closed Far Cry 6. Built by scripts/tenx/door.py, which also writes calls.inc (from Microsoft's header).
 * Two ways to build it:
 *   finished patch: thread.h + swap.h + upload.h (the main thread's Direct3D calls and the picture's fresh data go beside it) and faster shaders from twins.inc.
 *   DOOR_LAB:       the same, and it measures: track.h (what each step costs), sweep.h (what the frame gains without it), grab.h (one step with everything it reads and writes, for `fps search`).
 * <DOOR_NAME>.ini next to this DLL. [patches]: thread, upload, shaders = 1 or 0. [door] out= the lab's folder, save= where to put originals of shaders a recipe still needs. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <initguid.h>
#include <d3d12.h>
#include <intrin.h>
#include <stdio.h>
#include <stddef.h>
#pragma comment(lib, "synchronization.lib")
#include "exports.h" /* everything else goes straight on to Windows */
#ifndef DOOR_NAME
#define DOOR_NAME "door"
#endif
#ifdef DOOR_LAB
#define SEE(x) x
enum { PATIENCE = 2000 };
#else
#define SEE(x)
enum { PATIENCE = 20000 };
#endif

static char here[MAX_PATH], ini[MAX_PATH], out_[MAX_PATH], save_[MAX_PATH]; /* folders end with \ */
static FILE *logf_; static CRITICAL_SECTION lock; static volatile LONG started;
static void say(const char *f, ...) {
    va_list a; if (!logf_) return;
    EnterCriticalSection(&lock); va_start(a, f); vfprintf(logf_, f, a); va_end(a); fputc('\n', logf_); fflush(logf_); LeaveCriticalSection(&lock);
}
static const char *in_out(const char *name) { static __declspec(thread) char p[2][MAX_PATH + 80]; static __declspec(thread) int k; k ^= 1; snprintf(p[k], sizeof p[k], "%s%s", out_, name); return p[k]; }

/* ---- an object with a table of its own ---- */
typedef struct Ctx {
    void **face; ID3D12GraphicsCommandList7 *real; /* a command list is a stand-in: 'face' is what the game holds, 'real' is Microsoft's */
    volatile UINT64 seq; int by_note; volatile UINT64 *al;
    void **was; char kind; int n, type; struct Up *up; int nup, up_sent; void *rec; int new_rt;
    struct { UINT64 magic; struct Ctx *of; void *rtti, *vt[160]; void **from; } tab[4]; /* Windows changes an object's table while it is used */
    /* lab: what a command list has set right now, all of it unknown after a reset */
    void *pso, *rs[2]; UINT64 root[2][64], rt[10]; int vw, vh; UINT consts[2][16][64]; int nconsts[2][16];
} Ctx;
#define MAGIC 0x3158464658303166ull
#define CTX(o) ((Ctx *)(*(void ***)(o))[-2])
#define LVT(c) (*(ID3D12GraphicsCommandList7Vtbl **)(c)->real)
#define SLOT(T, M) (offsetof(T##Vtbl, M) / sizeof(void *))
static int ours(void *o) { return (*(UINT64 **)o)[-3] == MAGIC; } /* in Microsoft's tables there is another table's end or a name there */
static void forget(Ctx *c) { memset((char *)c + offsetof(Ctx, pso), 0xFE, sizeof *c - offsetof(Ctx, pso)); }
static ID3D12DeviceVtbl *device_vt(void *d) { return (ID3D12DeviceVtbl *)(ours(d) ? (void *)CTX(d)->was : *(void **)d); } /* Microsoft's own functions, so that what we make is not wrapped */
static void adopt(void *o, char kind); static struct Ctx *stand_in(void **p, int type); static __declspec(thread) void *caller;
static volatile LONG upload, twins_on;
static UINT64 fnv(const void *p, SIZE_T n) { UINT64 h = 14695981039346656037ull; for (SIZE_T i = 0; i < n; i++) h = (h ^ ((const BYTE *)p)[i]) * 1099511628211ull; return n ? h : 0; }

/* ---- faster twins of compute shaders. The game keeps its own pipeline object; the twin is put in its place when it is set ---- */
enum { TWINS_MAX = 64 };
static struct { void *volatile old, *twin; UINT64 h; LONG bit; } tw[TWINS_MAX]; static volatile LONG ntw; static SRWLOCK twl = SRWLOCK_INIT;
static void *twin_of(void *p) { LONG n = ntw; if (twins_on) for (LONG i = 0; i < n; i++) if (tw[i].old == p && tw[i].bit & twins_on) return tw[i].twin; return p; }
static void twin_put(ID3D12Device *d, ID3D12RootSignature *rs, void *pso, UINT64 h, const void *code, SIZE_T size, LONG bit) {
    D3D12_COMPUTE_PIPELINE_STATE_DESC c = {0}; ID3D12PipelineState *t = NULL; HRESULT r; LONG k; c.pRootSignature = rs; c.CS.pShaderBytecode = code; c.CS.BytecodeLength = size;
    r = device_vt(d)->CreateComputePipelineState(d, &c, &IID_ID3D12PipelineState, (void **)&t);
    if (SUCCEEDED(r)) {
        AcquireSRWLockExclusive(&twl); for (k = 0; k < ntw && tw[k].old != pso; k++) {}
        if (k < TWINS_MAX) { if (k == ntw) IUnknown_AddRef((IUnknown *)pso); tw[k].twin = t; tw[k].bit = bit; tw[k].h = h; tw[k].old = pso; MemoryBarrier(); if (k == ntw) ntw++; }
        ReleaseSRWLockExclusive(&twl);
    }
    say(SUCCEEDED(r) ? "faster shader %016llx in place" : "faster shader %016llx refused: %08lx", h, r);
}
static void shader_save(const char *folder, const char *kind, UINT64 h, D3D12_SHADER_BYTECODE b) {
    char p[MAX_PATH + 80]; FILE *f; snprintf(p, sizeof p, "%s%s-%016llx.dxbc", folder, kind, h);
    if (GetFileAttributesA(p) == INVALID_FILE_ATTRIBUTES && (f = fopen(p, "wb"))) { fwrite(b.pShaderBytecode, 1, b.BytecodeLength, f); fclose(f); }
}
#ifdef DOOR_LAB
#include "track.h"
#include "grab.h"
#include "sweep.h"
#define DO(k) if (!left_out(c, k))
static void twin_make(ID3D12Device *d, const D3D12_COMPUTE_PIPELINE_STATE_DESC *was, void *pso) { (void)d; know_compute(pso, was); }
#else
#define DO(k)
#define GRAB(c, x, y, z, a, o)
#define GRABBED(c)
#define barriers_left_out(c, n, b) 0
#define left_out(c, k) 0
#ifdef DOOR_TWINS
#include "twins.inc" /* TWINS[] = {hash, bytes, size}: made on this PC from the player's own copy; WANTED[] = originals still to be saved */
#else
static const struct { UINT64 h; const BYTE *p; UINT n; } TWINS[1]; static const UINT64 WANTED[1];
#endif
static void twin_make(ID3D12Device *d, const D3D12_COMPUTE_PIPELINE_STATE_DESC *was, void *pso) {
    UINT64 h; if (!was->CS.BytecodeLength || was->CS.BytecodeLength > 128 << 10) return;
    h = fnv(was->CS.pShaderBytecode, was->CS.BytecodeLength);
    for (int k = 0; k < (int)(sizeof TWINS / sizeof *TWINS); k++) if (TWINS[k].n && TWINS[k].h == h) twin_put(d, was->pRootSignature, pso, h, TWINS[k].p, TWINS[k].n, 1);
    for (int k = 0; *save_ && k < (int)(sizeof WANTED / sizeof *WANTED); k++) if (h && WANTED[k] == h) { shader_save(save_, "cs", h, was->CS); say("saved the game's shader %016llx: run the install again", h); }
}
#endif
#define MADE(o, k) if (SUCCEEDED(r) && (o) && *(o)) adopt(*(void **)(o), k)
static void after_D_CreateComputePipelineState(Ctx *c, void *o, const D3D12_COMPUTE_PIPELINE_STATE_DESC *d, REFIID i, void **p, HRESULT r) { (void)c; (void)i; if (SUCCEEDED(r) && p && *p) twin_make(o, d, *p); }
static void after_P_LoadComputePipeline(Ctx *c, void *o, const wchar_t *n, const D3D12_COMPUTE_PIPELINE_STATE_DESC *d, REFIID i, void **p, HRESULT r) {
    ID3D12Device *v = NULL; (void)c; (void)o; (void)n; (void)i; if (FAILED(r) || !p || !*p) return;
    if (SUCCEEDED(ID3D12PipelineState_GetDevice((ID3D12PipelineState *)*p, &IID_ID3D12Device, (void **)&v))) { twin_make(v, d, *p); IUnknown_Release((IUnknown *)v); }
}
static void after_D_CreateCommandQueue(Ctx *c, void *o, const void *d, REFIID i, void **p, HRESULT r) { (void)c; (void)o; (void)d; (void)i; MADE(p, 'Q'); }
static void after_D_CreatePipelineLibrary(Ctx *c, void *o, const void *b, SIZE_T n, REFIID i, void **p, HRESULT r) { (void)c; (void)o; (void)b; (void)n; (void)i; MADE(p, 'P'); }
static void after_D_CreateCommandList(Ctx *c, void *o, UINT m, int k, void *a, void *s, REFIID i, void **p, HRESULT r) {
    (void)c; (void)o; (void)m; (void)a; (void)i; if (SUCCEEDED(r) && p && *p) { Ctx *n = stand_in(p, k); (void)s; if (n) { SEE(n->pso = s; gpu_start((ID3D12Device *)o); rec_open(n);) } }
}
static void after_D_CreateCommandList1(Ctx *c, void *o, UINT m, int k, int f, REFIID i, void **p, HRESULT r) { (void)c; (void)o; (void)m; (void)f; (void)i; if (SUCCEEDED(r) && p && *p) { stand_in(p, k); SEE(gpu_start((ID3D12Device *)o);) } }

#include "upload.h"
#include "thread.h"
#include "calls.inc"
#ifdef DOOR_LAB
static void counts_tick(void) { /* counts.txt: calls a frame over the last 300 frames, and how many of them set what was set already */
    static unsigned was[256], ws[256]; FILE *f; if (frame % 300 || !(f = fopen(in_out("counts.txt"), "w"))) return;
    for (int j = 0; j < (int)(sizeof NAMES / sizeof *NAMES); j++) {
        unsigned n = 0, s = 0; int d = NAMES[j].id; for (int i = 0; i < min(naccs, 128); i++) n += accs[i].n[d], s += accs[i].same[d];
        if (n != was[d]) fprintf(f, "%s %.1f %.1f\n", NAMES[j].name, (n - was[d]) / 300.0, (s - ws[d]) / 300.0);
        was[d] = n; ws[d] = s;
    }
    fclose(f);
}
#endif
#include "swap.h"
#include "hand.h"

static HRESULT STDMETHODCALLTYPE any_QI(IUnknown *o, REFIID i, void **p) {
    Ctx *c = CTX(o); if (c->kind == 'Q' && !sw_hooked) { if (on_main()) drain(); else wait_done(c->seq); } /* Present asks the queue for its other side: by then everything has to be handed in */
    return ((IUnknownVtbl *)c->was)->QueryInterface(o, i, p);
}
static void learn(Ctx *c, void *o) { /* the object has a table that is not ours: give it our copy of that one */
    void **vt = *(void ***)o; int i = 0, n = 0; MEMORY_BASIC_INFORMATION m; HMODULE h;
    while (i < 4 && c->tab[i].from && c->tab[i].from != vt) i++;
    if (i == 4) { static int said; if (!said++) say("more than four tables for one object"); return; }
    if (!c->tab[i].from) {
        VirtualQuery(vt, &m, sizeof m);
        while (n < 160 && (char *)(vt + n + 1) <= (char *)m.BaseAddress + m.RegionSize && vt[n] && GetModuleHandleExA(6, (char *)vt[n], &h)) n++; /* 6: whose code is it, without holding on to it */
        c->tab[i].magic = MAGIC; c->tab[i].of = c; c->tab[i].rtti = vt[-1]; c->tab[i].from = vt; memcpy(c->tab[i].vt, vt, n * sizeof *vt); c->n = n;
        if (c->kind == 'Q') hook_Q(c->tab[i].vt, n); else if (c->kind == 'P') hook_P(c->tab[i].vt, n); else hook_D(c->tab[i].vt, n);
        c->tab[i].vt[0] = (void *)any_QI;
    }
    c->was = vt; *(void ***)o = c->tab[i].vt;
}
static void adopt(void *o, char kind) {
    Ctx *c; static int said[128]; if (ours(o)) return;
    if (!(c = (Ctx *)VirtualAlloc(NULL, sizeof *c, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE))) return;
    c->kind = kind; forget(c); learn(c, o); if (!said[(int)kind]++) say("%c: %d functions", kind, c->n);
}

/* ---- switches ---- */
static int want_thread, want_upload, want_twins;
static int key(const char *k, int d) { return GetPrivateProfileIntA("patches", k, d, ini); }
static void switches(void) { /* threads only once the swap chain is known: everything has to be handed in before Present goes into dxgi */
    threaded = want_thread && sw_hooked; present_on = want_thread; upload = want_upload; twins_on = want_twins;
}
#ifdef DOOR_LAB
static int want_record;
static void record_frame(void) { /* frames.bin: the length of every frame in ms, while real play is recorded */
    static FILE *f; static LARGE_INTEGER was, hz; LARGE_INTEGER now; float ms; QueryPerformanceCounter(&now); if (!hz.QuadPart) QueryPerformanceFrequency(&hz);
    if (want_record) { if (!f) f = fopen(in_out("frames.bin"), "wb"); else { ms = (float)((now.QuadPart - was.QuadPart) * 1000.0 / hz.QuadPart); fwrite(&ms, 4, 1, f); if (!(frame % 60)) fflush(f); } } else if (f) { fclose(f); f = NULL; }
    was = now;
}
static void live(void) { /* live.ini in the lab's folder, looked at once a second */
    static FILETIME seen; static ULONGLONG last; WIN32_FILE_ATTRIBUTE_DATA a; char p[MAX_PATH + 80]; ULONGLONG now = GetTickCount64();
    if (now - last < 1000) return; last = now; snprintf(p, sizeof p, "%slive.ini", out_);
    if (!GetFileAttributesExA(p, GetFileExInfoStandard, &a) || !CompareFileTime(&a.ftLastWriteTime, &seen)) return;
    seen = a.ftLastWriteTime; want_thread = GetPrivateProfileIntA("door", "thread", 0, p); want_upload = GetPrivateProfileIntA("door", "upload", 0, p); want_twins = GetPrivateProfileIntA("door", "twins", -1, p);
    sweep_rounds = GetPrivateProfileIntA("door", "rounds", 4, p); want_record = GetPrivateProfileIntA("door", "record", 0, p); twins_load(); switches();
    say("live: thread %d upload %d twins %d. helper slept %lld, was waited for %lld times, ring full %lld; copies moved %lld, %lld MB", want_thread, want_upload, want_twins, h_sleeps, h_waits, h_full, up_moved, up_bytes >> 20);
}
static void tick(void) { InterlockedIncrement(&frame); record_frame(); gpu_read(); grab_tick(); sweep_tick(); counts_tick(); live(); } /* at every Present, on the thread that does it */
static void report(void) {}
#else
static void tick(void) {}
static void report(void) { /* after every hand-in. "active" is said once, when the helper really runs: fps quit-check reads it */
    static int first; static volatile LONG said; if (!first) { first = 1; switches(); } if (!threaded && want_thread && sw_hooked && !gave_up) threaded = 1;
    if (helper && !said && !InterlockedExchange(&said, 1)) say("active: helper thread on, early upload %s, %ld faster shaders so far", upload ? "on" : "off", ntw);
}
#endif

static void begin(HMODULE me) {
    static volatile LONG ready; char p[MAX_PATH + 40], *b;
    if (InterlockedExchange(&started, 1)) { while (!ready) Sleep(1); return; }
    GetModuleHandleExA(5, (char *)begin, &me); /* 5: stays loaded */ InitializeCriticalSection(&lock);
    GetModuleFileNameA(me, here, sizeof here); if ((b = strrchr(here, '\\'))) b[1] = 0;
    snprintf(ini, sizeof ini, "%s" DOOR_NAME ".ini", here); GetPrivateProfileStringA("door", "out", here, out_, sizeof out_ - 2, ini); GetPrivateProfileStringA("door", "save", "", save_, sizeof save_ - 2, ini);
    if (*out_ && out_[strlen(out_) - 1] != '\\') strcat(out_, "\\"); if (*save_ && save_[strlen(save_) - 1] != '\\') strcat(save_, "\\");
    snprintf(p, sizeof p, "%s" DOOR_NAME ".log", out_); logf_ = fopen(p, "w");
    want_thread = key("thread", 0); want_upload = key("upload", 0); want_twins = key("shaders", 0) ? -1 : 0;
    say("loaded: thread %d, upload %d, shaders %d", want_thread, want_upload, want_twins != 0);
    SEE(CreateDirectoryA(in_out("shaders"), NULL); CreateDirectoryA(in_out("use"), NULL); CreateDirectoryA(in_out("grab"), NULL); track_start();)
    ready = 1;
}
HRESULT WINAPI my_device(IUnknown *a, D3D_FEATURE_LEVEL l, REFIID i, void **o) {
    static PFN_D3D12_CREATE_DEVICE real; HRESULT r;
    if (!real) { char p[MAX_PATH]; GetSystemDirectoryA(p, MAX_PATH - 20); strcat(p, "\\d3d12.dll"); real = (PFN_D3D12_CREATE_DEVICE)GetProcAddress(LoadLibraryA(p), "D3D12CreateDevice"); }
    begin(NULL); r = real(a, l, i, o); say("device: %08lx", r);
    if (SUCCEEDED(r) && o && *o) adopt(*o, 'D');
    return r;
}
BOOL WINAPI DllMain(HINSTANCE d, DWORD why, LPVOID x) { (void)d; (void)why; (void)x; return TRUE; }
