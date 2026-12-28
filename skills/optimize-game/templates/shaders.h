/* Changed shaders inside a finished patch: when the game makes a Direct3D 12 pipeline with one of the shaders listed in shaders.inc, ours goes in
 * instead. A shader is known by the hash of its whole code, so a game update switches this off, not the game. Direct3D refuses ours: the original
 * is used.
 * Shaders that belong together (role 0, 1, 2... under one key; role 0 is the first of a frame) are only used while the game uses every one of them. At
 * other settings it takes other versions of some, and half a set draws a wrong picture. So the game keeps its own pipelines, and ours go in when a
 * command list asks for them.
 * An entry without code only saves the game's own shader to the folder [shaders] save= of the ini, so that a recipe can work on it.
 * shaders.inc is written by `fps lab keep --shader` or by a recipe; it holds changed copies of the game's shaders, so it never leaves this PC. */
#pragma once
#define COBJMACROS
#include <initguid.h>
#include <d3d12.h>
typedef struct { const char *key; UINT64 of; const BYTE *mine; SIZE_T n; int role; } Changed; /* role -1: on its own */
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
    int n = 0, of = 0, role = changed[k].role;
    if (FAILED(r)) { say("%s: NOT active for %016llx, Direct3D refused it (%08lx), the original is used", changed[k].key, changed[k].of, r); return; }
    if (InterlockedExchange(&sx_seen[k], 1)) return;
    if (role >= 0) { say("%s: %016llx is ready, role %d", changed[k].key, changed[k].of, role); return; }
    for (int i = 0; i < NCHANGED; i++) if (!strcmp(changed[i].key, changed[k].key)) { of++; n += sx_seen[i] != 0; }
    say("%s: shader %d of %d in place (%016llx)", changed[k].key, n, of, changed[k].of);
    if (n == of) setting(changed[k].key)->asked++; /* several count as used when all of them are there */
}

/* ---- sets ---- */
typedef void(STDMETHODCALLTYPE *SxSet)(void *, void *);
typedef HRESULT(STDMETHODCALLTYPE *SxList)(void *, UINT, int, void *, void *, REFIID, void **);
typedef HRESULT(STDMETHODCALLTYPE *SxList1)(void *, UINT, int, int, REFIID, void **);
#define SX_ROLES 16
static struct { void *theirs, *mine; int k; } sx_pairs[64]; static volatile LONG sx_npairs;
static struct { void **table; SxSet real; } sx_tables[8]; static volatile LONG sx_ntables;
static struct { volatile ULONGLONG at[SX_ROLES]; volatile LONG on, told; volatile ULONGLONG since, last; } sx_sets[NCHANGED]; /* by the first entry with that key */
static SxList sx_list_real; static SxList1 sx_list1_real;
static SRWLOCK sx_lock = SRWLOCK_INIT;

/* The whole set was bound within the last moment? Decided once a frame, at role 0, so that no frame is half and half. */
static int sx_whole(int k) {
    int g = 0, all = 1; ULONGLONG now = GetTickCount64(); const char *key = changed[k].key;
    while (strcmp(changed[g].key, key)) g++;
    if (changed[k].role < SX_ROLES) sx_sets[g].at[changed[k].role] = now;
    for (int i = 0; i < NCHANGED; i++) if (changed[i].role >= 0 && changed[i].role < SX_ROLES && !strcmp(changed[i].key, key) && now - sx_sets[g].at[changed[i].role] > 300) all = 0;
    if (!changed[k].role) sx_sets[g].on = all && setting(key)->value;
    if (now - sx_sets[g].last > 1000) sx_sets[g].since = now; /* the first frame, or the first one after loading */
    sx_sets[g].last = now;
    if (all && sx_sets[g].on) {
        sx_sets[g].since = now;
        if (InterlockedExchange(&sx_sets[g].told, 1) != 1) { say("%s: all of its shaders are in use", key); setting(key)->asked++; }
    } else if (now - sx_sets[g].since > 5000 && setting(key)->value && InterlockedExchange(&sx_sets[g].told, 2) != 2)
        say("%s: NOT in use, the game takes other shaders at these settings. The rest of the patch goes on", key);
    return all && sx_sets[g].on;
}
static void STDMETHODCALLTYPE sx_set(void *list, void *pso) {
    void **table = *(void ***)list; SxSet real = NULL;
    for (int i = 0; i < sx_ntables; i++) if (sx_tables[i].table == table) real = sx_tables[i].real;
    if (!real) real = sx_tables[0].real;
    for (int i = 0; i < sx_npairs; i++) if (sx_pairs[i].theirs == pso) { if (sx_whole(sx_pairs[i].k)) pso = sx_pairs[i].mine; break; }
    real(list, pso);
}
static void sx_hook_list(void *list) {
    void **table = *(void ***)list, **at = table + offsetof(ID3D12GraphicsCommandListVtbl, SetPipelineState) / sizeof(void *); DWORD old;
    for (int i = 0; i < sx_ntables; i++) if (sx_tables[i].table == table) return;
    AcquireSRWLockExclusive(&sx_lock);
    for (int i = 0; i < sx_ntables; i++) if (sx_tables[i].table == table) { ReleaseSRWLockExclusive(&sx_lock); return; }
    if (sx_ntables < 8 && *at != (void *)sx_set && VirtualProtect(at, sizeof *at, PAGE_READWRITE, &old)) {
        sx_tables[sx_ntables].table = table; sx_tables[sx_ntables].real = (SxSet)*at; InterlockedIncrement(&sx_ntables);
        *at = (void *)sx_set; VirtualProtect(at, sizeof *at, old, &old);
    }
    ReleaseSRWLockExclusive(&sx_lock);
}
static HRESULT STDMETHODCALLTYPE sx_list(void *d, UINT m, int t, void *a, void *p, REFIID i, void **o) {
    HRESULT r = sx_list_real(d, m, t, a, p, i, o);
    if (SUCCEEDED(r) && o && *o && (t == D3D12_COMMAND_LIST_TYPE_DIRECT || t == D3D12_COMMAND_LIST_TYPE_COMPUTE)) sx_hook_list(*o);
    return r;
}
static HRESULT STDMETHODCALLTYPE sx_list1(void *d, UINT m, int t, int f, REFIID i, void **o) {
    HRESULT r = sx_list1_real(d, m, t, f, i, o);
    if (SUCCEEDED(r) && o && *o && (t == D3D12_COMMAND_LIST_TYPE_DIRECT || t == D3D12_COMMAND_LIST_TYPE_COMPUTE)) sx_hook_list(*o);
    return r;
}
/* The game gets its own pipeline, ours is kept next to it. Theirs is held as well, so that its address never comes back as something else. */
static HRESULT sx_pair(void *d, const D3D12_COMPUTE_PIPELINE_STATE_DESC *a, D3D12_COMPUTE_PIPELINE_STATE_DESC *b, int k, REFIID i, void **o) {
    void *theirs = NULL, *mine = NULL; HRESULT r = sx_compute_real(d, a, i, o), q;
    if (FAILED(r) || !o || !*o) return r;
    q = sx_compute_real(d, b, &IID_ID3D12PipelineState, &mine);
    if (FAILED(q)) { sx_done(k, q); return r; }
    if (FAILED(IUnknown_QueryInterface((IUnknown *)*o, &IID_ID3D12PipelineState, &theirs))) return r;
    AcquireSRWLockExclusive(&sx_lock);
    if (sx_npairs < 64) { sx_pairs[sx_npairs].theirs = theirs; sx_pairs[sx_npairs].mine = mine; sx_pairs[sx_npairs].k = k; InterlockedIncrement(&sx_npairs); }
    ReleaseSRWLockExclusive(&sx_lock);
    sx_done(k, q);
    return r;
}
static HRESULT STDMETHODCALLTYPE sx_compute(void *d, const D3D12_COMPUTE_PIPELINE_STATE_DESC *a, REFIID i, void **o) {
    D3D12_COMPUTE_PIPELINE_STATE_DESC b = *a; int k = sx_swap(&b.CS); HRESULT r;
    if (k < 0) return sx_compute_real(d, a, i, o);
    memset(&b.CachedPSO, 0, sizeof b.CachedPSO);
    if (changed[k].role >= 0) return sx_pair(d, a, &b, k, i, o);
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
    if (SUCCEEDED(r) && o && *o) {
        void **vt = *(void ***)*o, *four = NULL; int sets = 0;
        for (int k = 0; k < NCHANGED; k++) sets |= changed[k].role >= 0 && changed[k].mine;
        if (sets) {
            sx_slot(&vt[offsetof(ID3D12DeviceVtbl, CreateCommandList) / sizeof(void *)], (void *)sx_list, &sx_list_real);
            if (SUCCEEDED(IUnknown_QueryInterface((IUnknown *)*o, &IID_ID3D12Device4, &four)) && four) {
                sx_slot(&(*(void ***)four)[offsetof(ID3D12Device4Vtbl, CreateCommandList1) / sizeof(void *)], (void *)sx_list1, &sx_list1_real);
                IUnknown_Release((IUnknown *)four);
            }
        }
        sx_slot(&vt[11], (void *)sx_compute, &sx_compute_real); sx_slot(&vt[10], (void *)sx_graphics, &sx_graphics_real);
    }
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
