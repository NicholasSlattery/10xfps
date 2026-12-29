/* A pretend game to walk through, to test recorded play on: walk.exe [strange]
 * A menu (Enter starts, Down moves to another line that opens options, and only Backspace leaves those), a loading screen that takes a different time every time, then a street: W walks,
 * the mouse turns, Escape goes back to the menu. Somewhere on the way it gets slow. "strange": every second time the street is another one from its middle on. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <mmsystem.h>
#include <initguid.h>
#include <d3d11.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#pragma comment(lib, "winmm.lib")
#define OK(x) do { HRESULT hr_ = (x); if (FAILED(hr_)) { printf("line %d: %08lx\n", __LINE__, hr_); return 1; } } while (0)
enum { W = 640, H = 360, MENU, OPTIONS, LOADING, STREET };
static unsigned pixels[W * H]; static int where = MENU, line, held; static double at, turn, until, other; static int odd, visits;
__declspec(dllexport) volatile float quality = 1; /* how long a frame takes: what a test changes in memory */
static double now(void) { LARGE_INTEGER f, a; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&a); return a.QuadPart * 1000.0 / f.QuadPart; }

static LRESULT CALLBACK proc(HWND w, UINT m, WPARAM a, LPARAM b) {
    if (m == WM_INPUT) {
        RAWINPUT r; UINT n = sizeof r;
        if (GetRawInputData((HRAWINPUT)b, RID_INPUT, &r, &n, sizeof(RAWINPUTHEADER)) != (UINT)-1 && r.header.dwType == RIM_TYPEMOUSE && where == STREET) turn += r.data.mouse.lLastX * 0.0005;
    }
    if (m == WM_KEYUP && a == 'W') held = 0;
    if (m == WM_KEYDOWN && !(b & 0x40000000)) {
        if (a == 'W') held = 1;
        if (where == MENU && a == VK_DOWN) line ^= 1;
        if (where == MENU && a == VK_RETURN) { if (line) where = OPTIONS; else { where = LOADING; until = now() + 400 + rand() % 1600; } }
        if ((where == STREET && a == VK_ESCAPE) || (where == OPTIONS && a == VK_BACK)) { where = MENU; line = 0; }
    }
    if (m == WM_DESTROY) PostQuitMessage(0);
    return DefWindowProcA(w, m, a, b);
}

static void draw(void) {
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        int v;
        if (where == LOADING) v = 8;
        else if (where == MENU) v = (y / 40 % 2 && x > 60 && x < 300) ? 200 - 60 * ((y / 40 == 3) == line) : 30 + x / 20;
        else if (where == OPTIONS) v = (x / 30 + y / 30) % 2 ? 180 : 60;
        else { double s = (x - W / 2) / 200.0 + turn * 3 + other, d = at * 0.7; v = (int)(128 + 60 * sin(s * 3 + d * 2) * cos(y * 0.02 + d) + 50 * sin(s * 7 - d + y * 0.05)); }
        pixels[y * W + x] = 0xff000000u | (unsigned)v * 0x010101u;
    }
}

int main(int argc, char **argv) {
    WNDCLASSA c = {0}; HWND w; MSG m; double last, t; ID3D11Device *dev; ID3D11DeviceContext *ctx; IDXGISwapChain *sc; ID3D11Texture2D *tex; RAWINPUTDEVICE raw = {1, 2, 0, NULL};
    DXGI_SWAP_CHAIN_DESC d = {{W, H, {60, 1}, DXGI_FORMAT_B8G8R8A8_UNORM}, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 2, NULL, TRUE, DXGI_SWAP_EFFECT_DISCARD, 0};
    PFN_D3D11_CREATE_DEVICE_AND_SWAP_CHAIN make = (PFN_D3D11_CREATE_DEVICE_AND_SWAP_CHAIN)GetProcAddress(LoadLibraryA("d3d11.dll"), "D3D11CreateDeviceAndSwapChain");
    odd = argc > 1 && !strcmp(argv[1], "strange"); srand(GetTickCount());
    c.lpfnWndProc = proc; c.lpszClassName = "tenxwalk"; c.hInstance = GetModuleHandleA(NULL); RegisterClassA(&c);
    d.OutputWindow = w = CreateWindowExA(WS_EX_TOPMOST, "tenxwalk", "walk toy", WS_POPUP | WS_VISIBLE, 60, 60, W, H, NULL, NULL, c.hInstance, NULL);
    raw.hwndTarget = w; RegisterRawInputDevices(&raw, 1, sizeof raw); SetForegroundWindow(w);
    if (FAILED(make(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &d, &sc, &dev, NULL, &ctx))) OK(make(NULL, D3D_DRIVER_TYPE_WARP, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &d, &sc, &dev, NULL, &ctx));
    OK(IDXGISwapChain_GetBuffer(sc, 0, &IID_ID3D11Texture2D, (void **)&tex));
    for (last = now();;) {
        while (PeekMessageA(&m, NULL, 0, 0, PM_REMOVE)) { if (m.message == WM_QUIT) return 0; TranslateMessage(&m); DispatchMessageA(&m); }
        t = now();
        if (where == LOADING && t > until) { where = STREET; at = turn = 0; other = 0; visits++; ShowCursor(FALSE); }
        if (where == STREET && held) at += (t - last) * 0.001;
        if (odd && where == STREET && at > 1 && visits % 2 == 0) other = 1.5;
        last = t; draw();
        while (now() - t < (where == STREET && at > 2 ? 9 : 5) * quality) Sleep(0);
        ID3D11DeviceContext_UpdateSubresource(ctx, (ID3D11Resource *)tex, 0, NULL, pixels, W * 4, 0);
        IDXGISwapChain_Present(sc, 0, 0); timeGetTime();
    }
}
