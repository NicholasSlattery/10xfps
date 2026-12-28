/* A pretend game: 5 ms of work per frame in burn() (named only in the .pdb), and once a second 150 ms in load_fur(), called from engine.dll. */
#include <windows.h>
#include <stdio.h>
#pragma comment(lib, "version.lib")
__declspec(dllimport) int load_fur(int);
static volatile double sink;
__declspec(noinline) double burn(int n) {
    double x = 1;
    for (int i = 0; i < n; i++) x = x * 1.0000001 + 0.5 / x;
    return x;
}
__declspec(noinline) __declspec(dllexport) void frame(int i, int n) {
    char pad[600];
    memset(pad, i, sizeof pad);
    sink = burn(n) + pad[i % 600];
    if (i % 100 == 50) sink += load_fur(i);
    Sleep(1);
}
int main(int argc, char **argv) {
    LARGE_INTEGER f, a, b;
    DWORD unused;
    int n = 100000, frames = argc > 1 ? atoi(argv[1]) : 400;
    GetFileVersionInfoSizeA("kernel32.dll", &unused); /* so that version.dll is imported */
    QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&a); sink = burn(n); QueryPerformanceCounter(&b);
    n = (int)(n * 0.005 / ((b.QuadPart - a.QuadPart) / (double)f.QuadPart));
    puts("FrameTime");
    for (int i = 0; i < frames; i++) {
        QueryPerformanceCounter(&a); frame(i, n); QueryPerformanceCounter(&b);
        printf("%.3f\n", (b.QuadPart - a.QuadPart) * 1000.0 / f.QuadPart);
        fflush(stdout);
    }
    return 0;
}
