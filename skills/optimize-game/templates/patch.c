/* An engine patch for @GAME@, made with 10xfps. Loaded as @PROXY@.dll from the game's folder; delete that file to remove it.
 *
 * Rules: check the expected bytes before every patch, one ini switch per patch, one log line per patch, never touch files.
 * Settings: @NAME@.ini   Log: @NAME@.log   (both next to the exe) */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include "exports.h" /* passes every call on to the real @PROXY@.dll */

static char ini[MAX_PATH], logfile[MAX_PATH];

static void say(const char *fmt, ...) {
    FILE *f = fopen(logfile, "a");
    va_list a;
    if (!f) return;
    va_start(a, fmt); vfprintf(f, fmt, a); va_end(a);
    fputc('\n', f); fclose(f);
}

static int on(const char *key) { return GetPrivateProfileIntA("patches", key, 0, ini); } /* off unless switched on */

/* Milliseconds, for timing the code you suspect: measure first, patch second. */
static double now_ms(void) {
    static LARGE_INTEGER f; LARGE_INTEGER t;
    if (!f.QuadPart) QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&t);
    return t.QuadPart * 1000.0 / f.QuadPart;
}

/* The one place in the module's code that matches "48 8B ?? 05"; NULL when there is none or more than one. */
static BYTE *find(HMODULE m, const char *pattern) {
    int want[128], n = 0; BYTE *hit = NULL;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)((BYTE *)m + ((IMAGE_DOS_HEADER *)m)->e_lfanew);
    IMAGE_SECTION_HEADER *s = IMAGE_FIRST_SECTION(nt);
    const char *p = pattern;
    while (*p && n < 128) {
        if (*p == ' ') { p++; continue; }
        want[n++] = *p == '?' ? -1 : (int)strtoul(p, NULL, 16);
        while (*p && *p != ' ') p++;
    }
    for (int i = 0; i < nt->FileHeader.NumberOfSections; i++, s++) {
        if (!(s->Characteristics & IMAGE_SCN_MEM_EXECUTE) || s->Misc.VirtualSize < (DWORD)n) continue;
        BYTE *b = (BYTE *)m + s->VirtualAddress, *end = b + s->Misc.VirtualSize - n;
        for (; b <= end; b++) {
            int k = 0;
            while (k < n && (want[k] < 0 || b[k] == want[k])) k++;
            if (k == n) { if (hit) return NULL; hit = b; }
        }
    }
    return hit;
}

/* Overwrite code, only if the bytes there are the expected ones. A game update then switches the patch off, not the game. */
static int patch(const char *name, BYTE *at, const void *expected, const void *bytes, size_t n) {
    DWORD old;
    if (!at || memcmp(at, expected, n)) { say("%s: NOT active, the code is not what was expected (game update?)", name); return 0; }
    if (!VirtualProtect(at, n, PAGE_EXECUTE_READWRITE, &old)) { say("%s: NOT active, memory is locked", name); return 0; }
    memcpy(at, bytes, n);
    VirtualProtect(at, n, old, &old);
    FlushInstructionCache(GetCurrentProcess(), at, n);
    say("%s: active", name);
    return 1;
}

/* Send one module's calls to dll!function to yours instead. Safest hook there is: no code is changed.
 * For functions that are not imported, use MinHook (github.com/TsudaKageyu/minhook). */
static void *hook_import(HMODULE m, const char *dll, const char *function, void *mine) {
    BYTE *b = (BYTE *)m;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(b + ((IMAGE_DOS_HEADER *)m)->e_lfanew);
    DWORD rva = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress;
    if (!rva) return NULL;
    for (IMAGE_IMPORT_DESCRIPTOR *d = (IMAGE_IMPORT_DESCRIPTOR *)(b + rva); d->Name; d++) {
        if (_stricmp((char *)b + d->Name, dll) || !d->OriginalFirstThunk) continue;
        IMAGE_THUNK_DATA *names = (IMAGE_THUNK_DATA *)(b + d->OriginalFirstThunk), *slots = (IMAGE_THUNK_DATA *)(b + d->FirstThunk);
        for (; names->u1.AddressOfData; names++, slots++) {
            DWORD old; void *was;
            if (IMAGE_SNAP_BY_ORDINAL(names->u1.Ordinal)) continue;
            if (strcmp(((IMAGE_IMPORT_BY_NAME *)(b + names->u1.AddressOfData))->Name, function)) continue;
            was = (void *)slots->u1.Function;
            if (!VirtualProtect(slots, sizeof *slots, PAGE_READWRITE, &old)) return NULL;
            slots->u1.Function = (ULONG_PTR)mine;
            VirtualProtect(slots, sizeof *slots, old, &old);
            return was;
        }
    }
    return NULL;
}

/* ---- your patches ---- */

/* Example: time every call, to prove the suspicion before writing a cure.
 * static int (*real_thing)(int);
 * static int my_thing(int x) { double t = now_ms(); int r = real_thing(x); t = now_ms() - t; if (t > 5) say("thing took %.1f ms", t); return r; } */

static void install(void) {
    HMODULE game = GetModuleHandleA(NULL);
    say("@NAME@ loaded");
    (void)game; (void)on; (void)find; (void)patch; (void)hook_import; (void)now_ms;
    /*
    if (on("time_thing"))
        say("time_thing: %s", (real_thing = hook_import(game, "Some.dll", "Thing", my_thing)) ? "active" : "NOT active, import not found");
    if (on("skip_wait"))
        patch("skip_wait", find(game, "FF 15 ?? ?? ?? ?? 85 C0"), "\xFF\x15", "\x90\x90", 2);
    */
}

/* ---------------------- */

BOOL WINAPI DllMain(HINSTANCE dll, DWORD why, LPVOID reserved) {
    (void)reserved;
    if (why == DLL_PROCESS_ATTACH) {
        char folder[MAX_PATH], *cut;
        DisableThreadLibraryCalls(dll);
        GetModuleFileNameA(NULL, folder, sizeof folder - 40);
        if ((cut = strrchr(folder, '\\'))) *cut = 0;
        snprintf(ini, sizeof ini, "%s\\@NAME@.ini", folder);
        snprintf(logfile, sizeof logfile, "%s\\@NAME@.log", folder);
        DeleteFileA(logfile);
        install();
    }
    return TRUE;
}
