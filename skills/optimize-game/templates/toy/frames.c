/* A pretend game with a real picture, to test the lab on: frames.exe d3d11|d3d9|d3d9ex|gl|none [seconds] [crash|polite]
 * Each frame: heavy() for `quality` ms, called through work(), then a picture. With "none" nothing is shown, as in a Vulkan game.
 * "polite" is a game that nearly stops while another window is in front, and is never in front itself. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <mmsystem.h>
#include <initguid.h>
#include <d3d11.h>
#include <d3d9.h>
#include <dbghelp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#pragma comment(lib, "winmm.lib")
#pragma comment(lib, "user32.lib")
#pragma comment(lib, "gdi32.lib")
#pragma comment(lib, "dbghelp.lib")
#define OK(x) do { HRESULT hr_ = (x); if (FAILED(hr_)) { printf("line %d: %08lx\n", __LINE__, hr_); return 1; } } while (0)

__declspec(dllexport) volatile float quality = 4; /* ms per frame: the setting a test changes in memory */
static volatile double sink;
static void burn(double ms) {
    LARGE_INTEGER f, a, b;
    QueryPerformanceFrequency(&f); QueryPerformanceCounter(&a);
    do { for (int i = 0; i < 200; i++) sink = sink * 1.0000001 + 0.5; QueryPerformanceCounter(&b); } while ((b.QuadPart - a.QuadPart) * 1000.0 / f.QuadPart < ms);
}
static void heavy(void) { burn(quality); }

/* A function whose first bytes are known, whatever the compiler does: call the function that is handed in. */
#pragma section(".stub", read, execute)
#ifdef _WIN64
__declspec(allocate(".stub")) __declspec(dllexport) const BYTE work[16] = {0x48, 0x83, 0xEC, 0x28, 0x90, 0xFF, 0xD1, 0x48, 0x83, 0xC4, 0x28, 0xC3};
#else
__declspec(allocate(".stub")) __declspec(dllexport) const BYTE work[16] = {0x8B, 0x44, 0x24, 0x04, 0x90, 0xFF, 0xD0, 0xC3};
#endif
typedef void(__cdecl *Work)(void (*)(void));

__declspec(noinline) void fall(volatile int *p) { *p = 1; }
static LONG WINAPI crash_file(EXCEPTION_POINTERS *e) { /* as games do it */
    MINIDUMP_EXCEPTION_INFORMATION i = {GetCurrentThreadId(), e, FALSE};
    HANDLE f = CreateFileA("crash.dmp", GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL);
    MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(), f, MiniDumpNormal, &i, NULL, NULL); CloseHandle(f);
    return EXCEPTION_EXECUTE_HANDLER;
}

static int resting; static WNDPROC plain_proc;
static LRESULT CALLBACK polite_window(HWND w, UINT m, WPARAM a, LPARAM b) { if (m == WM_ACTIVATEAPP) resting = !a; return CallWindowProcA(plain_proc, w, m, a, b); }
static void polite(HWND w) { /* told once, after four seconds, that it lost the front */
    static int n; static DWORD t0;
    if (!n++) { plain_proc = (WNDPROC)GetWindowLongPtrA(w, GWLP_WNDPROC); SetWindowLongPtrA(w, GWLP_WNDPROC, (LONG_PTR)polite_window); t0 = timeGetTime(); }
    if (t0 && timeGetTime() - t0 > 4000) { t0 = 0; SendMessageA(w, WM_ACTIVATEAPP, FALSE, 0); }
    if (resting || GetForegroundWindow() != w) Sleep(100);
}
static HWND window(void) { return CreateWindowA("STATIC", "frames toy", WS_POPUP | WS_VISIBLE, 40, 40, 320, 200, NULL, NULL, NULL, NULL); }

int main(int argc, char **argv) {
    const char *api = argc > 1 ? argv[1] : "d3d11"; double end = (argc > 2 ? atof(argv[2]) : 60) * 1000; HWND w = window(); MSG m; DWORD t0 = timeGetTime();
    ID3D11Device *dev = NULL; ID3D11DeviceContext *ctx = NULL; IDXGISwapChain *sc = NULL; ID3D11Texture2D *tex; ID3D11RenderTargetView *rtv = NULL; IDirect3DDevice9 *d9 = NULL; HDC dc = GetDC(w);
    SetUnhandledExceptionFilter(crash_file);
    if (!strcmp(api, "d3d11")) {
        DXGI_SWAP_CHAIN_DESC d = {{320, 200, {60, 1}, DXGI_FORMAT_R8G8B8A8_UNORM}, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 2, w, TRUE, DXGI_SWAP_EFFECT_DISCARD, 0}; /* copied to the screen, so not held at its refresh rate */
        PFN_D3D11_CREATE_DEVICE_AND_SWAP_CHAIN make = (PFN_D3D11_CREATE_DEVICE_AND_SWAP_CHAIN)GetProcAddress(LoadLibraryA("d3d11.dll"), "D3D11CreateDeviceAndSwapChain");
        if (FAILED(make(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &d, &sc, &dev, NULL, &ctx))) OK(make(NULL, D3D_DRIVER_TYPE_WARP, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &d, &sc, &dev, NULL, &ctx));
        OK(IDXGISwapChain_GetBuffer(sc, 0, &IID_ID3D11Texture2D, (void **)&tex)); OK(ID3D11Device_CreateRenderTargetView(dev, (ID3D11Resource *)tex, NULL, &rtv));
    } else if (!strncmp(api, "d3d9", 4)) {
        D3DPRESENT_PARAMETERS p = {320, 200, D3DFMT_UNKNOWN, 1, D3DMULTISAMPLE_NONE, 0, D3DSWAPEFFECT_DISCARD, w, TRUE, FALSE, 0, 0, 0, D3DPRESENT_INTERVAL_IMMEDIATE}; HMODULE l = LoadLibraryA("d3d9.dll");
        if (api[4]) {
            HRESULT(WINAPI *make)(UINT, IDirect3D9Ex **) = (void *)GetProcAddress(l, "Direct3DCreate9Ex"); IDirect3D9Ex *d;
            OK(make(D3D_SDK_VERSION, &d)); OK(IDirect3D9Ex_CreateDeviceEx(d, 0, D3DDEVTYPE_HAL, w, D3DCREATE_HARDWARE_VERTEXPROCESSING, &p, NULL, (IDirect3DDevice9Ex **)&d9));
        } else {
            IDirect3D9 *(WINAPI *make)(UINT) = (void *)GetProcAddress(l, "Direct3DCreate9"); IDirect3D9 *d = make(D3D_SDK_VERSION);
            OK(IDirect3D9_CreateDevice(d, 0, D3DDEVTYPE_HAL, w, D3DCREATE_HARDWARE_VERTEXPROCESSING, &p, &d9));
        }
    } else if (!strcmp(api, "gl")) {
        PIXELFORMATDESCRIPTOR p = {sizeof p, 1, PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER, PFD_TYPE_RGBA, 32}; HMODULE g = LoadLibraryA("opengl32.dll");
        HGLRC(WINAPI *make)(HDC) = (void *)GetProcAddress(g, "wglCreateContext"); BOOL(WINAPI *use)(HDC, HGLRC) = (void *)GetProcAddress(g, "wglMakeCurrent"); BOOL(WINAPI *every)(int);
        SetPixelFormat(dc, ChoosePixelFormat(dc, &p), &p); use(dc, make(dc));
        if ((every = (void *)((PROC(WINAPI *)(LPCSTR))(void *)GetProcAddress(g, "wglGetProcAddress"))("wglSwapIntervalEXT"))) every(0);
    }
    int shy = argc > 3 && !strcmp(argv[3], "polite");
    if (shy) SetWindowLongPtrA(w, GWL_EXSTYLE, WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW);
    for (int n = 0; timeGetTime() - t0 < end; n++) {
        float c[4] = {(n % 100) / 100.f, 0.4f, 0.2f, 1};
        while (PeekMessageA(&m, NULL, 0, 0, PM_REMOVE)) { if (m.message == WM_QUIT) return 0; DispatchMessageA(&m); }
        if (!IsWindow(w)) return 0;
        if (shy) polite(w);
        ((Work)(void *)work)(heavy);
        if (sc) { ID3D11DeviceContext_OMSetRenderTargets(ctx, 1, &rtv, NULL); ID3D11DeviceContext_ClearRenderTargetView(ctx, rtv, c); OK(IDXGISwapChain_Present(sc, 0, 0)); }
        else if (d9) { IDirect3DDevice9_Clear(d9, 0, NULL, D3DCLEAR_TARGET, D3DCOLOR_XRGB(n % 255, 90, 40), 1, 0); if (api[4]) OK(IDirect3DDevice9Ex_PresentEx((IDirect3DDevice9Ex *)d9, NULL, NULL, NULL, NULL, 0)); else OK(IDirect3DDevice9_Present(d9, NULL, NULL, NULL, NULL)); }
        else if (!strcmp(api, "gl")) SwapBuffers(dc);
        if (argc > 3 && !strcmp(argv[3], "crash") && timeGetTime() - t0 > end / 2) fall(NULL);
    }
    return 0;
}
