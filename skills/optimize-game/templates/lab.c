/* The lab in @GAME@, made with 10xfps: the game stays open, and every idea is tried inside the same run.
 *
 * Loaded as @PROXY@.dll from the game's folder. It watches lab.ini in its own folder (outside the game): which build of patch.c to use and
 * what to flip. It loads a new build without a restart, changes sides every few frames, and writes the frame times of each side to lab.txt.
 * Nothing here changes a file of the game. Remove it with `fps lab off`. */
#ifdef TENX_TIMER11
#include "gpu-timer11.c"
#elif defined TENX_TIMER
#include "gpu-timer.c"
#else
#include "tenx.h"
#define COBJMACROS
#include <initguid.h>
#define SIDES 6
static volatile LONG side_now;
static void lab_frame(int source);
#endif
#include "behind.h"
#include "exports.h" /* passes every call on to the real @PROXY@.dll */
#include <d3d11.h>
#include <dxgi1_2.h>
#include <d3d9.h>

static char folder[MAX_PATH]; static FILE *out_file; static CRITICAL_SECTION writing;
static volatile LONG owner; /* whoever holds this may change the experiment */

static void note(const char *fmt, ...) {
    va_list a;
    EnterCriticalSection(&writing);
    if (out_file) { va_start(a, fmt); vfprintf(out_file, fmt, a); va_end(a); fputc('\n', out_file); fflush(out_file); }
    LeaveCriticalSection(&writing);
}

/* ---- the experiment ---- */

typedef struct { char kind, type, key[64]; BYTE *at, was[16], code[SIDES][16]; double v[SIDES]; int n, fights, ready; } Item; /* n: bytes of code, or which bit a skip or a shader has */
typedef struct { int id, every, settle, sides, hold, count; Item items[16]; } Trial;
static Trial cur, next_one;

typedef void (*Start)(const char *, const char *, void (*)(int)); typedef int (*Set)(const char *, double); typedef void (*Plain)(void);
typedef int (*Ask)(int, const char **, double *, long *, int *);
static HMODULE mine; static Set set_key; static Ask ask_key; static Plain all_off, retire; static char build[40] = "none";

static int width(char type) { return type == 'd' ? 8 : type == 'b' ? 1 : 4; }
static void as_bytes(char type, double v, BYTE *to) {
    float f = (float)v; int i = (int)v; memset(to, 0, 8);
    if (type == 'f') memcpy(to, &f, 4); else if (type == 'd') memcpy(to, &v, 8); else memcpy(to, &i, 4);
}
static void poke(BYTE *at, const BYTE *b, int n) {
    DWORD old;
    if (!VirtualProtect(at, n, PAGE_EXECUTE_READWRITE, &old)) return;
    memcpy(at, b, n);
    VirtualProtect(at, n, old, &old);
}
static int readable(BYTE *at) { MEMORY_BASIC_INFORMATION m; return at && VirtualQuery(at, &m, sizeof m) && m.State == MEM_COMMIT && !(m.Protect & (PAGE_NOACCESS | PAGE_GUARD)); }

static void show_side(int side) {
    int skip = 0, swap = 0;
    for (int i = 0; i < cur.count; i++) {
        Item *t = &cur.items[i]; BYTE b[8];
        if (!t->ready) continue;
        if (t->kind == 'p' && set_key) set_key(t->key, t->v[side]);
        if (t->kind == 'm') { as_bytes(t->type, t->v[side], b); poke(t->at, b, width(t->type)); }
        if (t->kind == 'c' && memcmp(t->at, t->code[side], t->n)) write_code(t->at, t->code[side], t->n);
        if (t->kind == 's' && t->v[side]) skip |= 1 << t->n;
        if (t->kind == 'r' && t->v[side]) swap |= 1 << t->n;
    }
#ifdef TENX_TIMER
    skipping = skip; swapping = swap;
#else
    (void)skip; (void)swap;
#endif
}
/* The game may write its own value again every frame. Then ours is put back, and counted. */
static void hold_values(int side) {
    for (int i = 0; i < cur.count; i++) {
        Item *t = &cur.items[i]; BYTE b[8];
        if (t->kind != 'm' || !t->ready) continue;
        as_bytes(t->type, t->v[side], b);
        if (memcmp(t->at, b, width(t->type))) { t->fights++; poke(t->at, b, width(t->type)); }
    }
}
static long effect_of[SIDES], effect_was; /* steps left out and shaders swapped, for each side */
static void put_back(void) {
    int effect = 0;
    if (!cur.id) return;
    show_side(0);
    for (int i = 0; i < cur.count; i++) {
        Item *t = &cur.items[i];
        if (t->kind == 'm' && t->ready) poke(t->at, t->was, width(t->type));
        if (t->kind == 'c' && t->ready && memcmp(t->at, t->was, t->n)) write_code(t->at, t->was, t->n);
        if (t->kind == 's' || t->kind == 'r') effect = 1;
        if (t->fights) note("F %d %s %d", cur.id, t->key, t->fights);
    }
#ifdef TENX_TIMER
    if (effect) note("N %d %ld %ld %ld %ld %ld %ld %ld", cur.id, took_effect, effect_of[0], effect_of[1], effect_of[2], effect_of[3], effect_of[4], effect_of[5]);
    took_effect = 0; effect_was = 0; memset(effect_of, 0, sizeof effect_of);
#else
    (void)effect; (void)effect_was;
#endif
    cur.id = 0; side_now = SIDES; /* belongs to no side until the next one has begun */
}

static volatile LONG frames_seen, chosen; static double frame_ms;
static int block, in_block, counted; static double sum, worst;
static int side_of(int b) { int turn = b / cur.sides, k = b % cur.sides; return turn & 1 ? cur.sides - 1 - k : k; } /* A B B A: a slow drift hits both */

/* Every frame's time, for a run that is to be compared with other runs. The game only fills the ring; the watcher writes the file. */
static float ring[1 << 16]; static volatile LONG recording, wrote, saved, start_after; static FILE *frames_file;
static void drain(void) {
    if (!frames_file) return;
    for (LONG n = wrote; saved < n; saved++) fprintf(frames_file, "%.4f\n", ring[saved & 0xFFFF]);
    fflush(frames_file);
}
static void record(int number) {
    char p[MAX_PATH];
    if (number == recording) return;
    recording = 0; drain();
    if (frames_file) { fputs("// complete\n", frames_file); fclose(frames_file); frames_file = NULL; }
    if (!number) return;
    snprintf(p, sizeof p, "%s\\frames-%d.csv", folder, number);
    if (!(frames_file = fopen(p, "w"))) return;
    fputs("MsBetweenPresents\n", frames_file);
    wrote = saved = 0; start_after = 16; recording = number;
}

static void lab_frame(int source) {
    static double last; static int votes[10]; double t = now_ms(), ms; int side, before;
    if (!chosen && ++votes[source] >= 5) chosen = source; /* one picture can pass two of the hooks; only one of them counts */
    if (source != chosen) return;
    ms = t - last; last = t; frame_ms = ms; InterlockedIncrement(&frames_seen);
    if (recording) { if (start_after > 0) start_after--; else if (wrote - saved < 0xFFFF) { ring[wrote & 0xFFFF] = (float)ms; wrote++; } }
    if (InterlockedCompareExchange(&owner, 1, 0)) return;
    if (cur.id) {
        side = cur.hold >= 0 ? cur.hold : side_of(block);
        if (in_block++ >= cur.settle) { counted++; sum += ms; if (ms > worst) worst = ms; }
        hold_values(side);
        if (in_block == cur.settle) side_now = side;
        if (counted >= cur.every && sum >= 50) { /* at least 50 ms, for very fast games */
            note("B %d %s %d %d %.3f %.3f", cur.id, build, side, counted, sum, worst);
            before = side; block++; counted = 0; sum = worst = 0;
#ifdef TENX_TIMER
            effect_of[side] += took_effect - effect_was; effect_was = took_effect;
#endif
            side = cur.hold >= 0 ? cur.hold : side_of(block);
            in_block = 0;
            if (side == before) in_block = cur.settle + 1; /* nothing changed, so nothing has to settle */
            else { side_now = SIDES; show_side(side); }
        }
    }
    InterlockedExchange(&owner, 0);
}

/* ---- reading lab.ini ---- */

static BYTE *address(const char *s) { /* 0x1234 in the exe, or engine.dll+0x1234 */
    const char *plus = strchr(s, '+'); char m[64]; HMODULE h;
    if (!plus) return (BYTE *)GetModuleHandleA(NULL) + strtoull(s, NULL, 16);
    snprintf(m, sizeof m, "%.*s", (int)(plus - s), s);
    h = GetModuleHandleA(m);
    return h ? (BYTE *)h + strtoull(plus + 1, NULL, 16) : NULL;
}
static int hex(const char *s, BYTE *to) {
    int n = 0; unsigned v;
    while (n < 16 && s[0] && s[1] && sscanf(s, "%2x", &v) == 1) { to[n++] = (BYTE)v; s += 2; }
    return n;
}

static void read_trial(const char *file) {
    char k[8], line[400], *w[10]; Trial *t = &next_one; int own_shaders = 0;
    memset(t, 0, sizeof *t);
    t->id = GetPrivateProfileIntA("lab", "id", 0, file); t->every = GetPrivateProfileIntA("lab", "every", 32, file);
    t->settle = max(1, GetPrivateProfileIntA("lab", "settle", 8, file)); t->hold = GetPrivateProfileIntA("lab", "hold", -1, file); t->sides = 1;
#ifdef TENX_TIMER
    nskips = 0;
#endif
    for (int i = 1; i <= 16; i++) {
        Item *x = &t->items[t->count]; int n = 0; char *c;
        snprintf(k, sizeof k, "%d", i);
        if (!GetPrivateProfileStringA("flip", k, "", line, sizeof line, file)) break;
        for (c = strtok(line, " "); c && n < 10; c = strtok(NULL, " ")) w[n++] = c;
        if (n < 2) continue;
        memset(x, 0, sizeof *x); x->kind = w[0][0]; snprintf(x->key, sizeof x->key, "%s", w[1]);
        int first = x->kind == 'm' ? 3 : 2, many = n - first;
        if (x->kind == 'm') x->type = n > 2 ? w[2][0] : 'i';
        for (int s = 0; s < SIDES; s++) {
            const char *v = many > 0 ? w[first + (s < many ? s : 0)] : (x->kind == 's' || x->kind == 'r') && s ? "1" : "0"; /* left out = as on side A */
            if (x->kind == 'c') { if (*v == '-') memset(x->code[s], 0, 16); else x->n = hex(v, x->code[s]); }
            else x->v[s] = atof(v);
        }
        if ((x->kind == 's' || x->kind == 'r') && many <= 0) many = 2;
        if (many > t->sides) t->sides = many < SIDES ? many : SIDES;
        if (x->kind == 'm' || x->kind == 'c') {
            x->at = address(x->key);
            if (!readable(x->at)) { note("U %d %s", t->id, x->key); continue; }
            memcpy(x->was, x->at, 16);
            for (int s = 0; s < SIDES && x->kind == 'c'; s++) if (w[first + (s < many ? s : 0)][0] == '-') memcpy(x->code[s], x->was, 16);
        }
        x->ready = 1;
        if (x->kind == 's') {
#ifdef TENX_TIMER
            x->n = nskips; if (nskips < 8) skip_add(x->key); else x->ready = 0;
#else
            note("U %d %s", t->id, x->key); x->ready = 0;
#endif
        }
        if (x->kind == 'r') {
#ifdef TENX_TIMER
            int r = swap_shader(strtoull(x->key, NULL, 16), x->n = own_shaders++);
            note("R %d %s %d", t->id, x->key, r);
#else
            note("U %d %s", t->id, x->key); x->ready = 0;
#endif
        }
        if (x->kind == 'v') { /* draw with your shader and with the game's, and compare what comes out */
#ifdef TENX_TIMER11
            int r = test_shader(t->id, strtoull(x->key, NULL, 16), max(1, (int)x->v[0]));
            note("R %d %s %d", t->id, x->key, r);
#else
            note("U %d %s", t->id, x->key); x->ready = 0;
#endif
        }
        t->count++;
    }
    (void)own_shaders;
#ifdef TENX_TIMER
    InterlockedIncrement(&skip_list);
#endif
}

static void use_build(const char *file) {
    static char have[MAX_PATH]; char want[MAX_PATH], own_ini[MAX_PATH], own_log[MAX_PATH], *a, *b; Start start; HMODULE m;
    GetPrivateProfileStringA("lab", "patch", "", want, sizeof want, file);
    if (!strcmp(want, have)) return;
    snprintf(have, sizeof have, "%s", want);
    if (all_off) {
        all_off();
        for (LONG f = frames_seen, k = 0; frames_seen - f < 6 && k < 60; k++) Sleep(5); /* let the game finish what it began with the old one */
        retire();
    }
    set_key = NULL; ask_key = NULL; all_off = retire = NULL; mine = NULL; snprintf(build, sizeof build, "none");
    if (!want[0]) return;
    m = LoadLibraryA(want);
    start = m ? (Start)GetProcAddress(m, "tenx_start") : NULL;
    if (!start) { note("P failed cannot load %s (error %lu)", want, GetLastError()); return; }
    a = strrchr(want, '-'); snprintf(build, sizeof build, "%s", a ? a + 1 : want);
    if ((b = strchr(build, '.'))) *b = 0;
    snprintf(own_ini, sizeof own_ini, "%s\\patch.ini", folder); snprintf(own_log, sizeof own_log, "%s\\patch.log", folder);
    mine = m; DeleteFileA(own_log);
    start(own_ini, own_log, lab_frame);
    set_key = (Set)GetProcAddress(m, "tenx_set"); ask_key = (Ask)GetProcAddress(m, "tenx_switch");
    all_off = (Plain)GetProcAddress(m, "tenx_off"); retire = (Plain)GetProcAddress(m, "tenx_retire");
    note("P %s loaded", build);
}

static void tell_keys(const char *tag) {
    const char *k; double v; long asked; int edits;
    for (int i = 0; ask_key && ask_key(i, &k, &v, &asked, &edits); i++) note("%s %s %s %g %ld %d", tag, build, k, v, asked, edits);
}

static void read_all(void) {
    char file[MAX_PATH], list[4000], v[64];
    snprintf(file, sizeof file, "%s\\lab.ini", folder);
    while (InterlockedCompareExchange(&owner, 1, 0)) Sleep(0);
    put_back();
    InterlockedExchange(&owner, 0);
    tell_keys("Z"); /* how often each key was asked, up to the end of the last experiment */
    use_build(file);
    if (set_key && GetPrivateProfileStringA("patches", NULL, "", list, sizeof list, file)) /* values that stay as they are for now */
        for (char *k = list; *k; k += strlen(k) + 1) { GetPrivateProfileStringA("patches", k, "0", v, sizeof v, file); set_key(k, atof(v)); }
    tell_keys("K");
#ifdef TENX_TIMER
    unswap_all();
#endif
    read_trial(file);
    for (int i = 0; i < next_one.count; i++) if (next_one.items[i].kind == 'p' && !set_key) {
        note("U %d %s", next_one.id, next_one.items[i].key); next_one.items[i].ready = 0;
    }
    while (InterlockedCompareExchange(&owner, 1, 0)) Sleep(0);
    cur = next_one; block = in_block = counted = 0; sum = worst = 0; side_now = SIDES;
#ifdef TENX_TIMER
    mark = cur.id; /* 0 too: what runs after an experiment is the plain game again, and the price list reads only that */
#endif
    if (cur.id) {
        show_side(cur.hold >= 0 ? cur.hold : 0);
        note("C %d %s %d", cur.id, build, cur.sides);
    } else side_now = 0;
    InterlockedExchange(&owner, 0);
    record(GetPrivateProfileIntA("lab", "record", 0, file));
}

/* ---- counting frames without the timer: Direct3D 9, 10, 11, 12 and OpenGL. Vulkan: frame_done() in patch.c ---- */

typedef HRESULT(STDMETHODCALLTYPE *PresentFn)(void *, UINT, UINT); typedef HRESULT(STDMETHODCALLTYPE *Present1Fn)(void *, UINT, UINT, const void *);
typedef BOOL(WINAPI *SwapFn)(HDC);
static PresentFn real_present; static Present1Fn real_present1; static SwapFn real_swap;
/* "Nobody can see you" (DXGI_STATUS_OCCLUDED) is no reason to stop drawing while the lab measures. */
#define SEEN(r) (behind_on && (r) == DXGI_STATUS_OCCLUDED ? S_OK : (r))
static HRESULT STDMETHODCALLTYPE lab_present(void *s, UINT a, UINT b) { HRESULT r = real_present(s, a, b); if (!(b & DXGI_PRESENT_TEST)) lab_frame(2); return SEEN(r); }
static HRESULT STDMETHODCALLTYPE lab_present1(void *s, UINT a, UINT b, const void *p) { HRESULT r = real_present1(s, a, b, p); if (!(b & DXGI_PRESENT_TEST)) lab_frame(3); return SEEN(r); }
static BOOL WINAPI lab_swap(HDC d) { BOOL r = real_swap(d); lab_frame(6); return r; }

static void slot(void *object, int at, void *to, void *real) { /* all objects of a class share one table of functions */
    void **vt = *(void ***)object; DWORD old;
    if (vt[at] == to || !VirtualProtect(&vt[at], sizeof(void *), PAGE_READWRITE, &old)) return;
    *(void **)real = vt[at]; vt[at] = to;
    VirtualProtect(&vt[at], sizeof(void *), old, &old);
}
static void listen(void) {
    static int dxgi, gl; HWND w = NULL; HMODULE m;
    if (!dxgi && GetModuleHandleA("dxgi.dll") && (GetModuleHandleA("d3d11.dll") || GetModuleHandleA("d3d12.dll") || GetModuleHandleA("d3d10.dll")) && (m = LoadLibraryA("d3d11.dll"))) {
        DXGI_SWAP_CHAIN_DESC d = {{16, 16, {60, 1}, DXGI_FORMAT_R8G8B8A8_UNORM}, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 2, NULL, TRUE, DXGI_SWAP_EFFECT_FLIP_DISCARD, 0};
        PFN_D3D11_CREATE_DEVICE_AND_SWAP_CHAIN make = (PFN_D3D11_CREATE_DEVICE_AND_SWAP_CHAIN)GetProcAddress(m, "D3D11CreateDeviceAndSwapChain"); ID3D11Device *dev = NULL; IDXGISwapChain *s = NULL; void *one = NULL;
        d.OutputWindow = w = CreateWindowA("STATIC", "", WS_POPUP, 0, 0, 16, 16, NULL, NULL, NULL, NULL); dxgi = 1;
        if (make && SUCCEEDED(make(NULL, D3D_DRIVER_TYPE_WARP, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &d, &s, &dev, NULL, NULL)) && s) {
#ifdef TENX_TIMER11
            hook_swapchain(s); /* the game's window was made where the timer did not look: all windows share this table */
#else
            if (SUCCEEDED(IDXGISwapChain_QueryInterface(s, &IID_IDXGISwapChain1, &one)) && one) { slot(one, 22, lab_present1, &real_present1); IDXGISwapChain1_Release((IDXGISwapChain1 *)one); }
            slot(s, 8, lab_present, &real_present);
#endif
            IDXGISwapChain_Release(s); note("L dxgi");
        }
        if (dev) ID3D11Device_Release(dev);
        DestroyWindow(w);
    }
    if (!gl && GetModuleHandleA("opengl32.dll")) { /* whichever module swaps the buffers: the exe, SDL2, GLFW */
        HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE, GetCurrentProcessId()); MODULEENTRY32 e; void *was; gl = 1;
        e.dwSize = sizeof e;
        if (snap != INVALID_HANDLE_VALUE && Module32First(snap, &e)) do {
            if (e.hModule != GetModuleHandleA("opengl32.dll") && _stricmp(e.szModule, "gdi32.dll") && (was = hook_import(e.hModule, "GDI32.dll", "SwapBuffers", lab_swap)) && was != (void *)lab_swap) { real_swap = (SwapFn)was; note("L opengl in %s", e.szModule); }
        } while (Module32Next(snap, &e));
        if (snap != INVALID_HANDLE_VALUE) CloseHandle(snap);
    }
}

/* Direct3D 9 gives every device a table of its own, so the game's is caught when it is made. */
#ifndef TENX_TIMER
typedef HRESULT(STDMETHODCALLTYPE *Present9)(void *, const RECT *, const RECT *, HWND, const RGNDATA *);
typedef HRESULT(STDMETHODCALLTYPE *PresentEx9)(void *, const RECT *, const RECT *, HWND, const RGNDATA *, DWORD);
typedef HRESULT(STDMETHODCALLTYPE *Make9)(IDirect3D9 *, UINT, D3DDEVTYPE, HWND, DWORD, D3DPRESENT_PARAMETERS *, IDirect3DDevice9 **);
typedef HRESULT(STDMETHODCALLTYPE *MakeEx9)(IDirect3D9Ex *, UINT, D3DDEVTYPE, HWND, DWORD, D3DPRESENT_PARAMETERS *, D3DDISPLAYMODEEX *, IDirect3DDevice9Ex **);
static Present9 real_present9, real_plain9; static PresentEx9 real_present9x, real_chain9; static Make9 real_make9, real_make9x; static MakeEx9 real_makeex9;
static IDirect3D9 *(WINAPI *real_nine)(UINT); static HRESULT(WINAPI *real_nine_ex)(UINT, IDirect3D9Ex **); static FARPROC(WINAPI *lab_real_gpa)(HMODULE, LPCSTR);
static HRESULT STDMETHODCALLTYPE lab_plain9(void *d, const RECT *a, const RECT *b, HWND w, const RGNDATA *g) { HRESULT r = real_plain9(d, a, b, w, g); lab_frame(4); return r; }
static HRESULT STDMETHODCALLTYPE lab_present9(void *d, const RECT *a, const RECT *b, HWND w, const RGNDATA *g) { HRESULT r = real_present9(d, a, b, w, g); lab_frame(5); return r; }
static HRESULT STDMETHODCALLTYPE lab_present9x(void *d, const RECT *a, const RECT *b, HWND w, const RGNDATA *g, DWORD f) { HRESULT r = real_present9x(d, a, b, w, g, f); lab_frame(7); return r; }
static HRESULT STDMETHODCALLTYPE lab_chain9(void *d, const RECT *a, const RECT *b, HWND w, const RGNDATA *g, DWORD f) { HRESULT r = real_chain9(d, a, b, w, g, f); lab_frame(8); return r; }
static void device9(IDirect3DDevice9 *d, int ex) {
    IDirect3DSwapChain9 *s = NULL;
    if (ex) { slot(d, 17, lab_present9, &real_present9); slot(d, 121, lab_present9x, &real_present9x); } else slot(d, 17, lab_plain9, &real_plain9);
    if (SUCCEEDED(IDirect3DDevice9_GetSwapChain(d, 0, &s)) && s) { slot(s, 3, lab_chain9, &real_chain9); IDirect3DSwapChain9_Release(s); }
    note("L d3d9%s", ex ? "ex" : "");
}
static HRESULT STDMETHODCALLTYPE my_make9(IDirect3D9 *o, UINT a, D3DDEVTYPE t, HWND w, DWORD f, D3DPRESENT_PARAMETERS *p, IDirect3DDevice9 **d) { HRESULT r = real_make9(o, a, t, w, f, p, d); if (SUCCEEDED(r) && d && *d) device9(*d, 0); return r; }
static HRESULT STDMETHODCALLTYPE my_make9x(IDirect3D9 *o, UINT a, D3DDEVTYPE t, HWND w, DWORD f, D3DPRESENT_PARAMETERS *p, IDirect3DDevice9 **d) { HRESULT r = real_make9x(o, a, t, w, f, p, d); if (SUCCEEDED(r) && d && *d) device9(*d, 1); return r; }
static HRESULT STDMETHODCALLTYPE my_makeex9(IDirect3D9Ex *o, UINT a, D3DDEVTYPE t, HWND w, DWORD f, D3DPRESENT_PARAMETERS *p, D3DDISPLAYMODEEX *m, IDirect3DDevice9Ex **d) { HRESULT r = real_makeex9(o, a, t, w, f, p, m, d); if (SUCCEEDED(r) && d && *d) device9((IDirect3DDevice9 *)*d, 1); return r; }
static IDirect3D9 *WINAPI my_nine(UINT v) { IDirect3D9 *o = real_nine(v); if (o) slot(o, 16, my_make9, &real_make9); return o; }
static HRESULT WINAPI my_nine_ex(UINT v, IDirect3D9Ex **o) { HRESULT r = real_nine_ex(v, o); if (SUCCEEDED(r) && o && *o) { slot(*o, 16, my_make9x, &real_make9x); slot(*o, 20, my_makeex9, &real_makeex9); } return r; }
static FARPROC WINAPI lab_gpa(HMODULE m, LPCSTR n) {
    FARPROC p = lab_real_gpa(m, n);
    if (!p || (ULONG_PTR)n < 0x10000) return p;
    if (!strcmp(n, "Direct3DCreate9") && p != (FARPROC)my_nine) { *(FARPROC *)&real_nine = p; return (FARPROC)my_nine; }
    if (!strcmp(n, "Direct3DCreate9Ex") && p != (FARPROC)my_nine_ex) { *(FARPROC *)&real_nine_ex = p; return (FARPROC)my_nine_ex; }
    return p;
}
static void doors(HMODULE m) { /* the exe and the game's own DLLs, not Windows' */
    char p[MAX_PATH] = "", w[MAX_PATH] = ""; void *was;
    GetModuleFileNameA(m, p, sizeof p); GetWindowsDirectoryA(w, sizeof w);
    if (!m || !_strnicmp(p, w, strlen(w))) return;
    if ((was = hook_import(m, "d3d9.dll", "Direct3DCreate9", my_nine)) && was != (void *)my_nine) *(void **)&real_nine = was;
    if ((was = hook_import(m, "d3d9.dll", "Direct3DCreate9Ex", my_nine_ex)) && was != (void *)my_nine_ex) *(void **)&real_nine_ex = was;
    if ((was = hook_import(m, "KERNEL32.dll", "GetProcAddress", lab_gpa)) && was != (void *)lab_gpa) *(void **)&lab_real_gpa = was;
}
typedef struct { ULONG flags; void *full, *base; void *at; ULONG size; } Loaded;
static void CALLBACK lab_dll(ULONG why, const Loaded *d, void *context) { (void)context; if (why == 1) { doors((HMODULE)d->at); doors(GetModuleHandleA(NULL)); } }
static void watch_doors(void) {
    LONG(NTAPI *notify)(ULONG, void *, void *, void **) = (void *)GetProcAddress(GetModuleHandleA("ntdll.dll"), "LdrRegisterDllNotification"); static void *cookie;
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE, GetCurrentProcessId()); MODULEENTRY32 e; e.dwSize = sizeof e;
    lab_real_gpa = GetProcAddress;
    if (snap != INVALID_HANDLE_VALUE && Module32First(snap, &e)) do doors(e.hModule); while (Module32Next(snap, &e));
    if (snap != INVALID_HANDLE_VALUE) CloseHandle(snap);
    if (notify) notify(0, (void *)lab_dll, NULL, &cookie);
}
#endif

/* ---- the watcher ---- */

static LONG CALLBACK trouble(EXCEPTION_POINTERS *e) { /* the last errors before a crash, so that the guilty address is known */
    static volatile LONG said; DWORD c = e->ExceptionRecord->ExceptionCode; HMODULE m = NULL; char p[MAX_PATH] = "?", *s; void *at = e->ExceptionRecord->ExceptionAddress;
    if ((c != EXCEPTION_ACCESS_VIOLATION && c != EXCEPTION_ILLEGAL_INSTRUCTION && c != EXCEPTION_INT_DIVIDE_BY_ZERO && c != EXCEPTION_PRIV_INSTRUCTION) || InterlockedIncrement(&said) > 40) return EXCEPTION_CONTINUE_SEARCH;
    GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (char *)at, &m);
    if (m) GetModuleFileNameA(m, p, sizeof p);
    s = strrchr(p, '\\');
    note("X %08lx %s+0x%llx", c, s ? s + 1 : p, (unsigned long long)((BYTE *)at - (BYTE *)m));
    return EXCEPTION_CONTINUE_SEARCH;
}

static DWORD WINAPI watcher(void *unused) {
    char file[MAX_PATH]; FILETIME seen = {0}; LONG before = 0; int quiet = 0;
    (void)unused;
    snprintf(file, sizeof file, "%s\\lab.ini", folder);
    for (int k = 0;; k++) {
        WIN32_FILE_ATTRIBUTE_DATA a;
        if (GetFileAttributesExA(file, GetFileExInfoStandard, &a) && CompareFileTime(&a.ftLastWriteTime, &seen)) { seen = a.ftLastWriteTime; read_all(); }
        drain();
        if (k % 10 == 9) { /* once a second */
            LONG now = frames_seen;
            note("H %.0f %ld %ld %s", now_ms(), now, chosen, build);
            if (cur.id && k % 50 == 49) { /* what was reached so far: a benchmark that ends the game leaves no time to say it at the end */
#ifdef TENX_TIMER
                note("n %d %ld %ld %ld %ld %ld %ld %ld", cur.id, took_effect, effect_of[0], effect_of[1], effect_of[2], effect_of[3], effect_of[4], effect_of[5]);
#endif
                tell_keys("z");
            }
            if (behind_step(now)) note("W 1");
            quiet = now == before ? quiet + 1 : 0; before = now;
#ifdef TENX_TIMER
#ifndef TENX_D3D12_RENDERER
            if (!chosen && !chains && quiet >= 8) listen(); /* the timer's own hooks see nothing: not Direct3D 12 after all. With a swap chain it is only a long loading time */
#endif
#else
            if (!chosen && quiet >= 2) listen();
#endif
        }
        Sleep(100);
    }
}

BOOL WINAPI DllMain(HINSTANCE dll, DWORD why, LPVOID reserved) {
    (void)reserved;
    if (why == DLL_PROCESS_ATTACH) {
        char at[MAX_PATH], p[MAX_PATH], *cut;
        DisableThreadLibraryCalls(dll);
        GetModuleFileNameA(NULL, at, sizeof at - 40);
        if ((cut = strrchr(at, '\\'))) *cut = 0;
        snprintf(p, sizeof p, "%s\\" TENX_NAME ".ini", at);
        GetPrivateProfileStringA("lab", "folder", "", folder, sizeof folder, p);
        if (!folder[0]) return TRUE;
        behind_on = GetPrivateProfileIntA("lab", "behind", 1, p);
        if (behind_on) full_power();
        InitializeCriticalSection(&writing);
        snprintf(p, sizeof p, "%s\\lab.txt", folder);
        out_file = fopen(p, "w");
        snprintf(ini, sizeof ini, "%s\\loader.ini", folder); snprintf(logfile, sizeof logfile, "%s\\lab.log", folder);
        DeleteFileA(logfile);
        note("I %lu " TENX_BUILD, GetCurrentProcessId());
        AddVectoredExceptionHandler(1, trouble);
#ifdef TENX_TIMER
        timer_install();
#else
        watch_doors();
#endif
        snprintf(p, sizeof p, "%s\\lab.ini", folder);
        use_build(p); /* patches that must be there before the game starts */
        CloseHandle(CreateThread(NULL, 0, watcher, NULL, 0, NULL));
    }
    if (why == DLL_PROCESS_DETACH && folder[0]) note("E");
    return TRUE;
}
