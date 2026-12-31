/* The second half of the door: tells our d3d12.dll about the swap chain the renderer makes. Everything else goes straight on to Windows' dxgi.dll. */
#define COBJMACROS
#include <windows.h>
#include <initguid.h>
#include <dxgi1_6.h>
#include <intrin.h>
#include "exports-dxgi.h"
#ifndef DOOR_RENDERER /* which file makes the picture; without it: whoever is not part of Windows */
#define DOOR_RENDERER NULL
#endif
static HMODULE me; static void (*tell)(void *, void *);
typedef struct { UINT64 magic, pad; void *rtti, *vt[80]; void **was; } Tab; /* a table of its own per factory */
#define TAB(o) ((Tab *)((char *)*(void ***)(o) - offsetof(Tab, vt)))
#define FT(o) ((IDXGIFactory2Vtbl *)TAB(o)->was)
static void made_one(void *s, void *q) { /* looked up now: the game may make its factory before it loads Direct3D 12 */
    char m[MAX_PATH], *b; HMODULE h; GetModuleFileNameA(me, m, sizeof m);
    if (!tell && (b = strrchr(m, '\\'))) { strcpy(b + 1, "d3d12.dll"); if ((h = GetModuleHandleA(m))) *(void **)&tell = (void *)GetProcAddress(h, "door_swapchain"); }
    if (tell) tell(s, q);
}
static HRESULT STDMETHODCALLTYPE C0(IDXGIFactory2 *f, IUnknown *q, DXGI_SWAP_CHAIN_DESC *d, IDXGISwapChain **s) { HRESULT r = FT(f)->CreateSwapChain(f, q, d, s); if (SUCCEEDED(r) && s && *s) made_one(*s, q); return r; }
static HRESULT STDMETHODCALLTYPE C1(IDXGIFactory2 *f, IUnknown *q, HWND w, const DXGI_SWAP_CHAIN_DESC1 *d, const DXGI_SWAP_CHAIN_FULLSCREEN_DESC *u, IDXGIOutput *o, IDXGISwapChain1 **s) { HRESULT r = FT(f)->CreateSwapChainForHwnd(f, q, w, d, u, o, s); if (SUCCEEDED(r) && s && *s) made_one(*s, q); return r; }
static int wanted(const char *m) { static const char *who = DOOR_RENDERER; char w[MAX_PATH]; UINT n; if (who) return strstr(m, who) || strstr(m, "overlay64"); /* its calls may come through the shop's overlay */
    n = GetWindowsDirectoryA(w, MAX_PATH); return *m && _strnicmp(m, w, n); }
static HRESULT made(HRESULT r, void **o, void *who) {
    HMODULE h = NULL; char m[MAX_PATH] = ""; void **vt; Tab *t; int n = 0; if (FAILED(r) || !o || !*o) return r;
    GetModuleHandleExA(6, (char *)who, &h); GetModuleFileNameA(h, m, sizeof m); if (!wanted(m)) return r;
    vt = *(void ***)*o; if (vt[-3] == (void *)0x5441424846583130ull || !(t = (Tab *)VirtualAlloc(NULL, sizeof *t, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE))) return r;
    while (n < 80 && GetModuleHandleExA(6, (char *)vt[n], &h)) n++;
    t->magic = 0x5441424846583130ull; t->rtti = vt[-1]; t->was = vt; memcpy(t->vt, vt, n * sizeof *vt); t->vt[offsetof(IDXGIFactory2Vtbl, CreateSwapChain) / 8] = (void *)C0; if (n > offsetof(IDXGIFactory2Vtbl, CreateSwapChainForHwnd) / 8) t->vt[offsetof(IDXGIFactory2Vtbl, CreateSwapChainForHwnd) / 8] = (void *)C1;
    *(void ***)*o = t->vt; return r;
}
static void *real(const char *n) { static HMODULE h; if (!h) { char p[MAX_PATH]; GetSystemDirectoryA(p, MAX_PATH - 20); strcat(p, "\\dxgi.dll"); h = LoadLibraryA(p); } return (void *)GetProcAddress(h, n); }
HRESULT WINAPI my_f0(REFIID i, void **o) { return made(((HRESULT (WINAPI *)(REFIID, void **))real("CreateDXGIFactory"))(i, o), o, _ReturnAddress()); }
HRESULT WINAPI my_f1(REFIID i, void **o) { return made(((HRESULT (WINAPI *)(REFIID, void **))real("CreateDXGIFactory1"))(i, o), o, _ReturnAddress()); }
HRESULT WINAPI my_f2(UINT f, REFIID i, void **o) { return made(((HRESULT (WINAPI *)(UINT, REFIID, void **))real("CreateDXGIFactory2"))(f, i, o), o, _ReturnAddress()); }
BOOL WINAPI DllMain(HINSTANCE d, DWORD why, LPVOID x) { (void)x; if (why == DLL_PROCESS_ATTACH) me = d; return TRUE; }
