/* Changed shaders inside a finished patch: when the game makes a Direct3D 12 pipeline with one of the shaders listed in shaders.inc, ours goes in
 * instead. A shader is known by the hash of its whole code, so a game update switches this off, not the game. Direct3D refuses ours: the original
 * is used. An entry without code only saves the game's own shader to the folder [shaders] save= of the ini, so that a recipe can work on it.
 * shaders.inc is written by `fps lab keep --shader` or by a recipe; it holds changed copies of the game's shaders, so it never leaves this PC. */
#pragma once
#define COBJMACROS
#include <initguid.h>
#include <d3d12.h>
typedef struct { const char *key; UINT64 of; const BYTE *mine; SIZE_T n; } Changed;
#include "shaders.inc" /* static const Changed changed[] = {...}; */
#define NCHANGED (int)(sizeof changed / sizeof *changed)

typedef HRESULT(STDMETHODCALLTYPE *SxCompute)(void *, const D3D12_COMPUTE_PIPELINE_STATE_DESC *, REFIID, void **);
typedef HRESULT(STDMETHODCALLTYPE *SxGraphics)(void *, const D3D12_GRAPHICS_PIPELINE_STATE_DESC *, REFIID, void **);
typedef HRESULT(WINAPI *SxDevice)(void *, D3D_FEATURE_LEVEL, REFIID, void **);
typedef FARPROC(WINAPI *SxFind)(HMODULE, LPCSTR);
static SxCompute sx_compute_real; static SxGraphics sx_graphics_real; static SxDevice sx_device_real; static SxFind sx_find_real, sx_first;
static volatile LONG sx_seen[NCHANGED];

static void sx_save(int k, D3D12_SHADER_BYTECODE b) {
    char to[MAX_PATH], p[MAX_PATH + 40]; FILE *f;
    GetPrivateProfileStringA("shaders", "save", "", to, sizeof to, ini);
    if (!to[0] || InterlockedExchange(&sx_seen[k], 1)) return;
    snprintf(p, sizeof p, "%s\\%016llx.dxbc", to, changed[k].of);
    if ((f = fopen(p, "wb"))) { fwrite(b.pShaderBytecode, 1, b.BytecodeLength, f); fclose(f); say("%s: saved the game's own %016llx", changed[k].key, changed[k].of); }
}
/* Returns which entry was put in place, or -1. */
static int sx_swap(D3D12_SHADER_BYTECODE *b) {
    UINT64 h = 14695981039346656037ull; const BYTE *p = (const BYTE *)b->pShaderBytecode;
    if (!p) return -1;
    for (SIZE_T k = 0; k < b->BytecodeLength; k++) h = (h ^ p[k]) * 1099511628211ull;
    for (int k = 0; k < NCHANGED; k++) if (changed[k].of == h) {
        if (!changed[k].mine) { sx_save(k, *b); return -1; }
        if (!(int)setting(changed[k].key)->value) return -1;
        b->pShaderBytecode = changed[k].mine; b->BytecodeLength = changed[k].n;
        return k;
    }
    return -1;
}
static void sx_done(int k, HRESULT r) {
    int n = 0, of = 0;
    if (FAILED(r)) { say("%s: NOT active for %016llx, Direct3D refused it (%08lx), the original is used", changed[k].key, changed[k].of, r); return; }
    if (InterlockedExchange(&sx_seen[k], 1)) return;
    for (int i = 0; i < NCHANGED; i++) if (!strcmp(changed[i].key, changed[k].key)) { of++; n += sx_seen[i] != 0; }
    say("%s: shader %d of %d in place", changed[k].key, n, of);
    if (n == of) setting(changed[k].key)->asked++; /* a set counts as used when all of it is there */
}
static HRESULT STDMETHODCALLTYPE sx_compute(void *d, const D3D12_COMPUTE_PIPELINE_STATE_DESC *a, REFIID i, void **o) {
    D3D12_COMPUTE_PIPELINE_STATE_DESC b = *a; int k = sx_swap(&b.CS); HRESULT r;
    if (k < 0) return sx_compute_real(d, a, i, o);
    memset(&b.CachedPSO, 0, sizeof b.CachedPSO);
    r = sx_compute_real(d, &b, i, o); sx_done(k, r);
    return FAILED(r) ? sx_compute_real(d, a, i, o) : r;
}
static HRESULT STDMETHODCALLTYPE sx_graphics(void *d, const D3D12_GRAPHICS_PIPELINE_STATE_DESC *a, REFIID i, void **o) {
    D3D12_GRAPHICS_PIPELINE_STATE_DESC b = *a; int v = sx_swap(&b.VS), p = sx_swap(&b.PS); HRESULT r;
    if (v < 0 && p < 0) return sx_graphics_real(d, a, i, o);
    memset(&b.CachedPSO, 0, sizeof b.CachedPSO);
    r = sx_graphics_real(d, &b, i, o);
    if (v >= 0) sx_done(v, r);
    if (p >= 0) sx_done(p, r);
    return FAILED(r) ? sx_graphics_real(d, a, i, o) : r;
}
static void sx_slot(void **at, void *mine, void *real) {
    DWORD old;
    if (*at == mine) return;
    if (!VirtualProtect(at, sizeof *at, PAGE_READWRITE, &old)) { say("shaders: NOT active, no way into the device"); return; }
    *(void **)real = *at; MemoryBarrier(); *at = mine;
    VirtualProtect(at, sizeof *at, old, &old);
}
static HRESULT WINAPI sx_device(void *adapter, D3D_FEATURE_LEVEL level, REFIID i, void **o) { /* engines unload Direct3D after a trial device: then its table is a fresh one */
    HRESULT r = sx_device_real(adapter, level, i, o);
    if (SUCCEEDED(r) && o && *o) { void **vt = *(void ***)*o; sx_slot(&vt[11], (void *)sx_compute, &sx_compute_real); sx_slot(&vt[10], (void *)sx_graphics, &sx_graphics_real); }
    return r;
}
static __declspec(thread) int sx_inside;
static FARPROC WINAPI sx_find(HMODULE m, LPCSTR name) {
    FARPROC p;
    if (sx_inside) return sx_first(m, name); /* an overlay that hooked on top of us and is now called by us: straight to Windows */
    sx_inside = 1; p = sx_find_real(m, name); sx_inside = 0;
    if (p && (ULONG_PTR)name > 0xffff && !strcmp(name, "D3D12CreateDevice") && p != (FARPROC)sx_device) { sx_device_real = (SxDevice)p; return (FARPROC)sx_device; }
    return p;
}
/* Some games fill their import table a second time while they start, which wipes the hook without a word. So it is set again with every DLL that
 * is loaded: Direct3D is loaded right before it is looked up. */
static int sx_again(void) {
    HMODULE game = GetModuleHandleA(NULL); void *was = hook_import(game, "KERNEL32.dll", "GetProcAddress", (void *)sx_find), *dev = hook_import(game, "d3d12.dll", "D3D12CreateDevice", (void *)sx_device);
    if (was && was != (void *)sx_find) sx_find_real = (SxFind)was;
    if (dev && dev != (void *)sx_device) sx_device_real = (SxDevice)dev;
    return was || dev;
}
static void CALLBACK sx_loaded(ULONG why, const void *data, void *context) { (void)data; (void)context; if (why == 1) sx_again(); }
static void shaders_install(void) {
    static void *cookie; LONG(NTAPI *notify)(ULONG, void *, void *, void **) = (void *)GetProcAddress(GetModuleHandleA("ntdll.dll"), "LdrRegisterDllNotification");
    sx_first = sx_find_real = (SxFind)GetProcAddress(GetModuleHandleA("kernel32.dll"), "GetProcAddress");
    if (!notify || !sx_first || !sx_again() || notify(0, (void *)sx_loaded, NULL, &cookie)) say("shaders: NOT active, the game finds Direct3D in another way");
}
