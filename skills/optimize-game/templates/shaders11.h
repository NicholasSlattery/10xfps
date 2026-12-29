/* Changed shaders inside a finished patch, Direct3D 11: when the game makes one of the shaders listed in shaders.inc, it gets ours instead. A shader
 * is known by the hash of its whole code, so a game update switches this off, not the game. Direct3D refuses ours: the original is used.
 * An entry without code only saves the game's own shader to the folder [shaders] save= of the ini, so that a recipe can work on it.
 * shaders.inc is written by `fps lab keep --shader` or by a recipe; it can hold changed copies of the game's shaders, so it never leaves this PC. */
#pragma once
#define COBJMACROS
#include <initguid.h>
#include "hooks.h"
#include "doors11.h"
typedef struct { const char *key; UINT64 of; const BYTE *mine; SIZE_T n; int role; } Changed; /* role: only for Direct3D 12 */
#include "shaders.inc" /* static const Changed changed[] = {...}; */
#define NCHANGED (int)(sizeof changed / sizeof *changed)
static volatile LONG sx_seen[NCHANGED];

static void sx_save(int k, const void *code, SIZE_T n) {
    char to[MAX_PATH], p[MAX_PATH + 40]; FILE *f;
    GetPrivateProfileStringA("shaders", "save", "", to, sizeof to, ini);
    if (!to[0] || InterlockedExchange(&sx_seen[k], 1)) return;
    snprintf(p, sizeof p, "%s\\%016llx.dxbc", to, changed[k].of);
    if ((f = fopen(p, "wb"))) { fwrite(code, 1, n, f); fclose(f); say("%s: saved the game's own %016llx", changed[k].key, changed[k].of); }
}
/* Which entry goes in place of this shader? -1: none. */
static int sx_mine(const void *code, SIZE_T n) {
    UINT64 h = 14695981039346656037ull;
    for (SIZE_T k = 0; code && k < n; k++) h = (h ^ ((const BYTE *)code)[k]) * 1099511628211ull;
    for (int k = 0; k < NCHANGED; k++) if (changed[k].of == h) {
        if (!changed[k].mine) { sx_save(k, code, n); return -1; }
        return (int)setting(changed[k].key)->value ? k : -1;
    }
    return -1;
}
static void sx_done(int k, HRESULT r) {
    int n = 0, of = 0;
    if (FAILED(r)) { say("%s: NOT active for %016llx, Direct3D refused it (%08lx), the original is used", changed[k].key, changed[k].of, r); return; }
    if (InterlockedExchange(&sx_seen[k], 1)) return;
    for (int i = 0; i < NCHANGED; i++) if (!strcmp(changed[i].key, changed[k].key)) { of++; n += sx_seen[i] != 0; }
    say("%s: shader %d of %d in place (%016llx)", changed[k].key, n, of, changed[k].of);
    if (n == of) setting(changed[k].key)->asked++; /* several count as used when all of them are there */
}
#define SX_MAKE(NAME, F, TYPE)                                                                                                                 \
    static HRESULT STDMETHODCALLTYPE NAME(ID3D11Device *d, const void *b, SIZE_T n, ID3D11ClassLinkage *l, TYPE **o) {                          \
        int k = o && !l ? sx_mine(b, n) : -1; HRESULT r; /* o = NULL: the game only asks whether the code is valid */                           \
        if (k >= 0) { r = REAL(ID3D11Device, F, d)(d, changed[k].mine, changed[k].n, NULL, o); sx_done(k, r); if (SUCCEEDED(r)) return r; }      \
        return REAL(ID3D11Device, F, d)(d, b, n, l, o);                                                                                         \
    }
SX_MAKE(sx_ps, CreatePixelShader, ID3D11PixelShader)
SX_MAKE(sx_vs, CreateVertexShader, ID3D11VertexShader)
SX_MAKE(sx_cs, CreateComputeShader, ID3D11ComputeShader)
static void sx_device(ID3D11Device *d, IDXGISwapChain *s) {
    static const Hook h[] = {{SLOT(ID3D11Device, CreatePixelShader), (void *)sx_ps}, {SLOT(ID3D11Device, CreateVertexShader), (void *)sx_vs}, {SLOT(ID3D11Device, CreateComputeShader), (void *)sx_cs}};
    (void)s; hook_object("shaders, device", d, h, 3, sizeof(ID3D11DeviceVtbl) / sizeof(void *));
}
static void shaders_install(void) {
    InitializeCriticalSection(&lock);
    if (!doors11_install(sx_device)) say("shaders: NOT active, the game finds Direct3D in another way");
}
