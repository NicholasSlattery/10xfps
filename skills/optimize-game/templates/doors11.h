/* The ways a program gets at Direct3D 11: from its import tables, or by asking for the function's address. Used by the timer in the lab and by
 * finished patches with changed shaders. `arrived` hears of every new device, and of the swap chain that was made with it. */
#pragma once
#include <d3d11.h>

typedef void (*Arrived11)(ID3D11Device *d, IDXGISwapChain *s);
typedef FARPROC(WINAPI *Find11)(HMODULE, LPCSTR);
static Arrived11 arrived11; static UINT drop_flags11; /* creation flags that are taken away */
static PFN_D3D11_CREATE_DEVICE real_make11; static PFN_D3D11_CREATE_DEVICE_AND_SWAP_CHAIN real_makes11; static Find11 real_find11, first_find11;
static __declspec(thread) int finding11;

static HRESULT WINAPI my_make11(IDXGIAdapter *a, D3D_DRIVER_TYPE t, HMODULE m, UINT f, const D3D_FEATURE_LEVEL *l, UINT n, UINT v, ID3D11Device **d, D3D_FEATURE_LEVEL *g, ID3D11DeviceContext **c) {
    HRESULT r = real_make11(a, t, m, f & ~drop_flags11, l, n, v, d, g, c);
    if (SUCCEEDED(r) && d && *d) arrived11(*d, NULL);
    return r;
}
static HRESULT WINAPI my_makes11(IDXGIAdapter *a, D3D_DRIVER_TYPE t, HMODULE m, UINT f, const D3D_FEATURE_LEVEL *l, UINT n, UINT v, const DXGI_SWAP_CHAIN_DESC *w, IDXGISwapChain **s, ID3D11Device **d, D3D_FEATURE_LEVEL *g, ID3D11DeviceContext **c) {
    HRESULT r = real_makes11(a, t, m, f & ~drop_flags11, l, n, v, w, s, d, g, c);
    if (SUCCEEDED(r) && d && *d) arrived11(*d, s ? *s : NULL);
    return r;
}
static FARPROC WINAPI my_find11(HMODULE m, LPCSTR n) {
    FARPROC p;
    if (finding11) return first_find11(m, n); /* an overlay that hooked on top of us and is now called by us: straight to Windows */
    finding11 = 1; p = real_find11(m, n); finding11 = 0;
    if (!p || (ULONG_PTR)n < 0x10000) return p;
    if (!strcmp(n, "D3D11CreateDevice") && p != (FARPROC)my_make11) { *(FARPROC *)&real_make11 = p; return (FARPROC)my_make11; }
    if (!strcmp(n, "D3D11CreateDeviceAndSwapChain") && p != (FARPROC)my_makes11) { *(FARPROC *)&real_makes11 = p; return (FARPROC)my_makes11; }
    return p;
}
/* Only the game's own modules: not Windows, not us, and not an overlay, which would then hook our function instead of Direct3D's. */
static int not_the_games(HMODULE m) {
    static const char *others[] = {"gameoverlay", "rtsshooks", "discordhook", "nvspcap", "graphics-hook", "eosovh", "igo64", "igo32"};
    char p[MAX_PATH] = "", w[MAX_PATH] = ""; const char *name; HMODULE me = NULL;
    GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (char *)not_the_games, &me);
    if (!m || m == me) return 1;
    GetModuleFileNameA(m, p, sizeof p); GetWindowsDirectoryA(w, sizeof w);
    if (!_strnicmp(p, w, strlen(w))) return 1;
    name = strrchr(p, '\\') ? strrchr(p, '\\') + 1 : p;
    for (int i = 0; i < (int)(sizeof others / sizeof *others); i++) if (!_strnicmp(name, others[i], strlen(others[i]))) return 1;
    return 0;
}
static int doors11(HMODULE m) {
    void *was; int found = 0;
    if (not_the_games(m)) return 0;
    if ((was = hook_import(m, "d3d11.dll", "D3D11CreateDevice", (void *)my_make11))) { found = 1; if (was != (void *)my_make11) *(void **)&real_make11 = was; }
    if ((was = hook_import(m, "d3d11.dll", "D3D11CreateDeviceAndSwapChain", (void *)my_makes11))) { found = 1; if (was != (void *)my_makes11) *(void **)&real_makes11 = was; }
    if ((was = hook_import(m, "KERNEL32.dll", "GetProcAddress", (void *)my_find11))) { found = 1; if (was != (void *)my_find11) *(void **)&real_find11 = was; }
    return found;
}
typedef struct { ULONG flags; void *full, *base; void *at; ULONG size; } Loaded11;
/* Some games fill their import table a second time while they start, which wipes the hook. So the exe's is set again with every DLL that is loaded. */
static void CALLBACK loaded11(ULONG why, const Loaded11 *d, void *context) { (void)context; if (why == 1) { doors11((HMODULE)d->at); doors11(GetModuleHandleA(NULL)); } }
static int doors11_install(Arrived11 to) {
    LONG(NTAPI *notify)(ULONG, void *, void *, void **) = (void *)GetProcAddress(GetModuleHandleA("ntdll.dll"), "LdrRegisterDllNotification"); static void *cookie;
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE, GetCurrentProcessId()); MODULEENTRY32 e; int found = 0; e.dwSize = sizeof e;
    arrived11 = to; first_find11 = real_find11 = (Find11)GetProcAddress(GetModuleHandleA("kernel32.dll"), "GetProcAddress");
    if (snap != INVALID_HANDLE_VALUE && Module32First(snap, &e)) do found |= doors11(e.hModule); while (Module32Next(snap, &e));
    if (snap != INVALID_HANDLE_VALUE) CloseHandle(snap);
    if (notify) notify(0, (void *)loaded11, NULL, &cookie);
    return found && notify;
}
