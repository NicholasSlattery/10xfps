/* The tools every 10xfps DLL shares: log, clock, pattern search, import hooks, safe code writing. With TENX_PATCH also switches,
 * byte patches and detours, and the DLL's entry. Your own code goes in patch.c, not in here. */
#pragma once
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <tlhelp32.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <stdint.h>
#include <string.h>

static char ini[MAX_PATH], logfile[MAX_PATH];

static void say(const char *fmt, ...) {
    FILE *f = fopen(logfile, "a");
    va_list a;
    if (!f) return;
    va_start(a, fmt); vfprintf(f, fmt, a); va_end(a);
    fputc('\n', f); fclose(f);
}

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

/* Send one module's calls to dll!function to yours instead. Safest hook there is: no code is changed. */
typedef struct { void **slot, *was, *mine; } Slot;
static Slot slots[64]; static int nslots;
static void *hook_import(HMODULE m, const char *dll, const char *function, void *mine) {
    BYTE *b = (BYTE *)m;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(b + ((IMAGE_DOS_HEADER *)m)->e_lfanew);
    DWORD rva = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress;
    if (!rva) return NULL;
    for (IMAGE_IMPORT_DESCRIPTOR *d = (IMAGE_IMPORT_DESCRIPTOR *)(b + rva); d->Name; d++) {
        if (_stricmp((char *)b + d->Name, dll) || !d->OriginalFirstThunk) continue;
        IMAGE_THUNK_DATA *names = (IMAGE_THUNK_DATA *)(b + d->OriginalFirstThunk), *at = (IMAGE_THUNK_DATA *)(b + d->FirstThunk);
        for (; names->u1.AddressOfData; names++, at++) {
            DWORD old; void *was;
            if (IMAGE_SNAP_BY_ORDINAL(names->u1.Ordinal)) {
                /* The D3D12 renderer may import the device factory by ordinal.
                 * Verify both exports and the installed address, never guess an ordinal. */
                if (_stricmp(dll, "d3d12.dll") || strcmp(function, "D3D12CreateDevice")) continue;
                HMODULE api = GetModuleHandleA(dll);
                FARPROC named = api ? GetProcAddress(api, function) : NULL;
                if (!named || (ULONG_PTR)named != at->u1.Function ||
                    GetProcAddress(api, MAKEINTRESOURCEA(IMAGE_ORDINAL(names->u1.Ordinal))) != named) continue;
            } else if (strcmp(((IMAGE_IMPORT_BY_NAME *)(b + names->u1.AddressOfData))->Name, function)) continue;
            was = (void *)at->u1.Function;
            if (!VirtualProtect(at, sizeof *at, PAGE_READWRITE, &old)) return NULL;
            at->u1.Function = (ULONG_PTR)mine;
            VirtualProtect(at, sizeof *at, old, &old);
            if (was != mine && nslots < 64) { slots[nslots].slot = (void **)&at->u1.Function; slots[nslots].was = was; slots[nslots++].mine = mine; }
            return was;
        }
    }
    return NULL;
}

/* Overwrite code while the game runs: every other thread is held still, and none may stand in the middle of those bytes. */
static int write_code(BYTE *at, const void *bytes, size_t n) {
    static volatile LONG busy; static HANDLE held[2048];
    DWORD old, me = GetCurrentThreadId(), pid = GetCurrentProcessId(); int done = 0;
    if (!VirtualProtect(at, n, PAGE_EXECUTE_READWRITE, &old)) return 0;
    while (InterlockedExchange(&busy, 1)) Sleep(0);
    for (int turn = 0; turn < 100 && !done; turn++) {
        HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0); THREADENTRY32 t; int count = 0, clear = 1;
        t.dwSize = sizeof t;
        if (snap != INVALID_HANDLE_VALUE) {
            if (Thread32First(snap, &t)) do {
                if (t.th32OwnerProcessID != pid || t.th32ThreadID == me || count >= 2048) continue;
                if ((held[count] = OpenThread(THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT, FALSE, t.th32ThreadID))) count++;
            } while (Thread32Next(snap, &t));
            CloseHandle(snap);
        }
        /* no memory, file or lock may be asked for from here on: a held thread could own it */
        for (int i = 0; i < count; i++) {
            CONTEXT c; uintptr_t ip;
            if (SuspendThread(held[i]) == (DWORD)-1) { CloseHandle(held[i]); held[i] = NULL; continue; }
            c.ContextFlags = CONTEXT_CONTROL;
            if (!GetThreadContext(held[i], &c)) continue;
#ifdef _WIN64
            ip = c.Rip;
#else
            ip = c.Eip;
#endif
            if (ip > (uintptr_t)at && ip < (uintptr_t)at + n) clear = 0;
        }
        if (clear) { memcpy(at, bytes, n); FlushInstructionCache(GetCurrentProcess(), at, n); done = 1; }
        for (int i = 0; i < count; i++) if (held[i]) { ResumeThread(held[i]); CloseHandle(held[i]); }
        if (!done) Sleep(1);
    }
    InterlockedExchange(&busy, 0);
    VirtualProtect(at, n, old, &old);
    return done;
}

#ifdef TENX_PATCH
/* ---- switches: one key in the ini's [patches] each. In the lab they change while the game runs ---- */
typedef struct { char key[48]; volatile double value; volatile LONG asked; int edits; } Switch;
static Switch switches[128]; static volatile LONG nswitches, making;

static Switch *setting(const char *key) {
    static struct { const char *asked; Switch *is; } known[512]; /* the same text at the same place: no search. A hook asks this for every draw */
    Switch *s = NULL; char v[64]; unsigned at = (unsigned)(((uintptr_t)key >> 3) * 0x9E3779B1u) >> 23;
    if (known[at].asked == key && (s = known[at].is) && !strcmp(s->key, key)) return s;
    s = NULL;
    for (int i = 0; i < nswitches; i++) if (!strcmp(switches[i].key, key)) { known[at].is = &switches[i]; known[at].asked = key; return &switches[i]; }
    while (InterlockedExchange(&making, 1)) Sleep(0);
    for (int i = 0; i < nswitches; i++) if (!strcmp(switches[i].key, key)) s = &switches[i];
    if (!s && nswitches < 127) {
        s = &switches[nswitches];
        strncpy(s->key, key, sizeof s->key - 1);
        GetPrivateProfileStringA("patches", key, "0", v, sizeof v, ini); /* off unless switched on */
        s->value = atof(v);
        InterlockedIncrement(&nswitches);
    }
    InterlockedExchange(&making, 0);
    return s ? s : &switches[127];
}
/* Ask these inside your function, every time it runs, so that the lab can switch it while the game plays. */
static double amount(const char *key) { Switch *s = setting(key); s->asked++; return s->value; }
static int on(const char *key) { return (int)amount(key); }

/* ---- changed code: in place while its key is on, the original bytes while it is off ---- */
typedef struct { Switch *s; const char *name; BYTE *at, was[32], mine[32]; int n, in; } Edit;
static Edit edits[128]; static int nedits;
static int edit_set(Edit *e, int in) {
    if (e->in != in && write_code(e->at, in ? e->mine : e->was, e->n)) e->in = in;
    return e->in == in;
}

/* The code is not what was expected. A game update, or did we change that place ourselves a moment ago? */
static int not_expected(const char *name, BYTE *at, int n) {
    for (int i = 0; at && i < nedits; i++) if (edits[i].in && at < edits[i].at + edits[i].n && edits[i].at < at + n) {
        say("%s: NOT active, your own \"%s\" already sits at this place. One function gets one detour: put both cures into one hook", name, edits[i].name);
        return 0;
    }
    say("%s: NOT active, the code is not what was expected (game update?)", name);
    return 0;
}

/* Overwrite code, only if the bytes there are the expected ones. A game update then switches the patch off, not the game.
 * Call it always, not inside if (on(...)): it follows its key by itself. A name that starts with '+' stays in place whatever the keys say. */
static int patch(const char *name, BYTE *at, const void *expected, const void *bytes, size_t n) {
    Edit *e = &edits[nedits]; int always = name[0] == '+';
    if (!at || memcmp(at, expected, n)) return not_expected(name, at, (int)n);
    if (n > sizeof e->was || nedits >= 128) { say("%s: NOT active, at most 32 bytes and 128 patches", name); return 0; }
    e->s = always ? NULL : setting(name); e->name = name; e->at = at; e->n = (int)n; e->in = 0;
    memcpy(e->was, at, n); memcpy(e->mine, bytes, n);
    nedits++;
    if (e->s) e->s->edits++;
    if (!always && !(int)e->s->value) { say("%s: ready, switched off", name); return 1; }
    if (!edit_set(e, 1)) { say("%s: NOT active, memory is locked", name); return 0; }
    say("%s: active", name);
    return 1;
}

/* Lead a function of the game to `mine`; `*real` calls the original. `n` = whole instructions at its start, 5 bytes or more, none of
 * them a jump, a call or relative to its own address: `fps code "<game>" <address>` prints this line ready to use. */
static int detour(const char *name, BYTE *at, const void *expected, int n, void *mine, void *real) {
    static BYTE *room; static int used; BYTE *r, code[32]; INT32 rel;
    if (!at || memcmp(at, expected, n)) return not_expected(name, at, n);
    if (n < 5 || n > 32) { say("%s: NOT active, 5 to 32 bytes are needed", name); return 0; }
#ifdef _WIN64
    static const BYTE jump[6] = {0xFF, 0x25, 0, 0, 0, 0}; void *rest = at + n;
    for (uintptr_t p = ((uintptr_t)at & ~(uintptr_t)0xffff) - 0x10000; !room && p > (uintptr_t)at - 0x70000000 && p > 0x10000; p -= 0x10000) /* within reach of a short jump */
        room = (BYTE *)VirtualAlloc((void *)p, 8192, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!room || used > 8192 - 64) { say("%s: NOT active, no memory nearby", name); return 0; }
    r = room + used;
    if ((INT64)(r - at) > 0x7fff0000 || (INT64)(r - at) < -0x7fff0000) { say("%s: NOT active, too far from the first detour", name); return 0; }
    memcpy(r, jump, 6); memcpy(r + 6, &mine, 8);                                        /* to mine */
    memcpy(r + 14, at, n); memcpy(r + 14 + n, jump, 6); memcpy(r + 20 + n, &rest, 8);   /* the original */
    *(void **)real = r + 14;
    rel = (INT32)(r - (at + 5));
#else
    if (!room) room = (BYTE *)VirtualAlloc(NULL, 8192, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!room || used > 8192 - 64) { say("%s: NOT active, no memory", name); return 0; }
    r = room + used;
    memcpy(r, at, n); r[n] = 0xE9; rel = (INT32)((at + n) - (r + n + 5)); memcpy(r + n + 1, &rel, 4);
    *(void **)real = r;
    rel = (INT32)((BYTE *)mine - (at + 5));
#endif
    used += 64;
    memset(code, 0x90, sizeof code); code[0] = 0xE9; memcpy(code + 1, &rel, 4);
    return patch(name, at, expected, code, n);
}

static void (*frame_hook)(int);
/* Vulkan, or no frames counted in the lab? Call this once per frame from a function you detoured. Does nothing outside the lab. */
static void frame_done(void) { if (frame_hook) frame_hook(9); }

static void install(void);
#ifdef TENX_PARTS
static void install_parts(void); /* parts/<name>.c next to patch.c, each with its own install_<name>(): made by the lab */
#define INSTALL() do { install(); install_parts(); } while (0)
#else
#define INSTALL() install()
#endif

#ifdef TENX_LAB
__declspec(dllexport) void tenx_start(const char *i, const char *l, void (*frame)(int)) {
    snprintf(ini, sizeof ini, "%s", i); snprintf(logfile, sizeof logfile, "%s", l); frame_hook = frame;
    INSTALL();
}
/* Returns the number of code changes that follow this key. A key nobody asked for yet is made: its function may not have run so far. */
__declspec(dllexport) int tenx_set(const char *key, double v) {
    Switch *s = setting(key);
    s->value = v;
    for (int k = 0; k < nedits; k++) if (edits[k].s == s) edit_set(&edits[k], (int)v != 0);
    return s->edits;
}
__declspec(dllexport) int tenx_switch(int i, const char **key, double *value, long *asked, int *n) {
    if (i >= nswitches) return 0;
    *key = switches[i].key; *value = switches[i].value; *asked = switches[i].asked; *n = switches[i].edits;
    return 1;
}
/* A newer build takes over: everything off first, a few frames later all hooks out. The DLL itself stays, a thread may still be in it. */
__declspec(dllexport) void tenx_off(void) { for (int i = 0; i < nswitches; i++) tenx_set(switches[i].key, 0); }
__declspec(dllexport) void tenx_retire(void) {
    for (int k = nedits - 1; k >= 0; k--) edit_set(&edits[k], 0);
    for (int k = nslots - 1; k >= 0; k--) if (*slots[k].slot == slots[k].mine) {
        DWORD old;
        if (VirtualProtect(slots[k].slot, sizeof(void *), PAGE_READWRITE, &old)) { *slots[k].slot = slots[k].was; VirtualProtect(slots[k].slot, sizeof(void *), old, &old); }
    }
    frame_hook = NULL;
}
BOOL WINAPI DllMain(HINSTANCE dll, DWORD why, LPVOID reserved) { (void)reserved; if (why == DLL_PROCESS_ATTACH) DisableThreadLibraryCalls(dll); return TRUE; }
#else
#ifdef TENX_SHADERS
#ifdef TENX_SHADERS11
#include "shaders11.h"
#else
#include "shaders.h"
#endif
#endif
/* Is what the ini switches on really at work? A hook can sit in the right place and never be reached, which looks exactly like a cure that does
 * nothing. So the log says after each minute which keys were used so far, until all of them were. */
static int roll_call(void) {
    static char all[4000], used[2000], idle[2000], before[2000] = "?"; char v[64];
    {
        used[0] = idle[0] = 0;
        GetPrivateProfileStringA("patches", NULL, "", all, sizeof all, ini);
        for (char *k = all; *k; k += strlen(k) + 1) {
            int was = 0; char *to; GetPrivateProfileStringA("patches", k, "0", v, sizeof v, ini);
            if (!(int)atof(v)) continue;
            for (int i = 0; i < nswitches; i++) if (!strcmp(switches[i].key, k)) was = switches[i].asked > 0 || switches[i].edits > 0;
            to = was ? used : idle;
            snprintf(to + strlen(to), sizeof used - strlen(to), " %s", k);
        }
        if (strcmp(idle, before)) say("used so far:%s; on but not used yet:%s", used[0] ? used : " none", idle[0] ? idle : " none");
        strcpy(before, idle);
    }
    return !idle[0];
}
/* A changed ini counts within a second, so that a patch can be switched on and off while the game runs. Not the keys under [start]: what they do is
 * decided when the game starts, and half of it switched later would be a mix nobody has tried. */
static void reread(void) {
    static FILETIME seen; static char late[1000]; WIN32_FILE_ATTRIBUTE_DATA a; char v[64], word[64];
    if (!GetFileAttributesExA(ini, GetFileExInfoStandard, &a) || !CompareFileTime(&a.ftLastWriteTime, &seen)) return;
    if (!seen.dwHighDateTime) { late[0] = ' '; GetPrivateProfileStringA("start", "keys", "", late + 1, sizeof late - 2, ini); strcat(late, " "); }
    seen = a.ftLastWriteTime;
    for (int i = 0; i < nswitches; i++) {
        Switch *s = &switches[i]; double x;
        snprintf(word, sizeof word, " %s ", s->key);
        if (strstr(late, word)) continue;
        GetPrivateProfileStringA("patches", s->key, "0", v, sizeof v, ini); x = atof(v);
        if (x == s->value) continue;
        s->value = x;
        for (int k = 0; k < nedits; k++) if (edits[k].s == s) edit_set(&edits[k], (int)x != 0);
        say("%s is now %g", s->key, x);
    }
}
static DWORD WINAPI keeper(void *unused) {
    int done = 0;
    (void)unused; say("the ini is watched: this patch reads its keys again when it changes");
    for (int second = 1;; second++) {
        Sleep(1000); reread();
        if (!done && second < 14400 && second % 60 == 20) done = roll_call();
    }
}
BOOL WINAPI DllMain(HINSTANCE dll, DWORD why, LPVOID reserved) {
    (void)reserved;
    if (why == DLL_PROCESS_ATTACH) {
        char folder[MAX_PATH], *cut;
        DisableThreadLibraryCalls(dll);
        GetModuleFileNameA(NULL, folder, sizeof folder - 40);
        if ((cut = strrchr(folder, '\\'))) *cut = 0;
        snprintf(ini, sizeof ini, "%s\\" TENX_NAME ".ini", folder);
        snprintf(logfile, sizeof logfile, "%s\\" TENX_NAME ".log", folder);
        DeleteFileA(logfile);
        say(TENX_NAME " loaded, build " TENX_BUILD);
#ifdef TENX_SHADERS
        shaders_install();
#endif
        INSTALL();
        CloseHandle(CreateThread(NULL, 0, keeper, NULL, 0, NULL));
    }
    return TRUE;
}
#endif
#endif
