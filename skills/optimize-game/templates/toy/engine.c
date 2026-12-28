#include <windows.h>
static volatile double sink;
__declspec(dllexport) __declspec(noinline) int load_fur(int i) {
    ULONGLONG end = GetTickCount64() + 150;
    while (GetTickCount64() < end) for (int k = 0; k < 1000; k++) sink += k;
    return i;
}
