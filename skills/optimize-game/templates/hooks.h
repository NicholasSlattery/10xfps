/* How both graphics timers listen to Direct3D: they put their own functions into the tables of its objects. Nothing of the code changes. */
#pragma once
#include <stddef.h>

/* COM objects share a table of functions per class. Several classes can exist, so the originals are kept per table. */
typedef struct { void **vt; void *orig[96], *first[96]; } Table; /* first: as it was before anybody hooked on top of us */
static Table tables[32];
static volatile LONG ntables;
static CRITICAL_SECTION lock;

static void **orig(void *obj) {
    void **vt = *(void ***)obj;
    for (int i = 0; i < ntables; i++) if (tables[i].vt == vt) return tables[i].orig;
    return vt;
}
static void **first(void *obj) {
    void **vt = *(void ***)obj;
    for (int i = 0; i < ntables; i++) if (tables[i].vt == vt) return tables[i].first;
    return vt;
}
static int same_module(void *a, void *b) {
    HMODULE x = NULL, y = NULL; DWORD f = GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT;
    return GetModuleHandleExA(f, (LPCSTR)a, &x) && GetModuleHandleExA(f, (LPCSTR)b, &y) && x == y;
}
typedef struct { int at; void *mine; } Hook;
static void hook_object(const char *what, void *obj, const Hook *h, int n, int size) {
    void **vt = *(void ***)obj; DWORD old; int i = 0;
    EnterCriticalSection(&lock);
    while (i < ntables && tables[i].vt != vt) i++;
    /* A known table can still be new: after a trial device, games unload Direct3D and it returns at the same address, with its own functions in it.
     * Somebody else's function there means a hook on top of ours: hooking that again would make the two call each other until the stack is full. */
    if (i < 32 && (i == ntables || (vt[h[0].at] != h[0].mine && same_module(vt[h[0].at], vt)))) {
        if (VirtualProtect(vt, size * sizeof *vt, PAGE_READWRITE, &old)) {
            memcpy(tables[i].orig, vt, size * sizeof *vt);
            for (int k = 0; k < size; k++) if (i == ntables || same_module(vt[k], vt)) tables[i].first[k] = vt[k];
            tables[i].vt = vt;
            if (i == ntables) InterlockedIncrement(&ntables);
            for (int k = 0; k < n; k++) if (h[k].at < size) vt[h[k].at] = h[k].mine;
            VirtualProtect(vt, size * sizeof *vt, old, &old);
            say("%s: listening (%d functions)", what, size);
        } else say("%s: NOT listening", what);
    }
    LeaveCriticalSection(&lock);
}
#define SLOT(T, F) ((int)(offsetof(T##Vtbl, F) / sizeof(void *)))
#define REAL(T, F, obj) ((T##Vtbl *)orig(obj))->F

/* A table by address, filled once and read without a lock. */
static unsigned spot(uintptr_t p, unsigned n) { return (unsigned)((p >> 4) * 2654435761u >> 3) % n; }
#define TABLE_AT(NAME, TYPE, ARRAY, N, FIELD, KEYTYPE)                                         \
    static TYPE *NAME(KEYTYPE p, int make) {                                                   \
        unsigned i = spot((uintptr_t)p, N);                                                    \
        for (int k = 0; k < N && p; k++, i = (i + 1) % N) {                                    \
            if (ARRAY[i].FIELD == p) return &ARRAY[i];                                         \
            if (!ARRAY[i].FIELD) { if (!make) return NULL; ARRAY[i].FIELD = p; return &ARRAY[i]; } \
        }                                                                                      \
        return NULL;                                                                           \
    }
