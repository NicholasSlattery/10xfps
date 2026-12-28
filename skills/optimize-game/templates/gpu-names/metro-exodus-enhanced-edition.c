/* exe: metroexodus.exe   Metro Exodus Enhanced Edition, the build whose exe has 25,443,840 bytes.
 * ushader_manager::_create_shader(this, name, ...) returns the effect; its techniques point at pipelines in the backend's table. */
typedef struct { void *fx; char name[150]; } Fx;
static Fx fxs[32768]; static BYTE *base;
TABLE_AT(fx_at, Fx, fxs, 32768, fx, void *)
typedef struct { void *pso; const char *name; } Named;
static Named named[65536];
TABLE_AT(named_at, Named, named, 65536, pso, void *)
typedef void *(*MakeShader)(void *, const char *, void *, void *);
static MakeShader real_make;

static void *my_make(void *self, const char *name, void *a, void *b) {
    void *fx = real_make(self, name, a, b);
    if (fx && name && *name) {
        Fx *f;
        EnterCriticalSection(&lock);
        if ((f = fx_at(fx, 1))) snprintf(f->name, sizeof f->name, "%s", name);
        LeaveCriticalSection(&lock);
    }
    return fx;
}

static void names_refresh(void) {
    BYTE *backend = *(BYTE **)(base + 0x15b0088), *table = backend ? *(BYTE **)(backend + 0x2c0) : NULL;
    if (!table) return;
    for (int i = 0; i < 32768; i++) if (fxs[i].fx) __try {
        BYTE *t = *(BYTE **)((BYTE *)fxs[i].fx + 0x138); int n = *(unsigned short *)((BYTE *)fxs[i].fx + 0x142);
        for (int k = 0; t && k < n && k < 64; k++) {
            unsigned at = *(unsigned *)(t + k * 0x28 + 4);
            void *pso = at < 200000 ? *(void **)(table + (size_t)at * 128 + 0x40) : NULL;
            Named *m = pso ? named_at(pso, 1) : NULL;
            if (m) m->name = fxs[i].name;
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
}

static const char *name_of(void *pso) {
    static double last = -10; Named *m = named_at(pso, 0);
    if (!m && base && now_s() - last > 3) { last = now_s(); names_refresh(); m = named_at(pso, 0); }
    return m ? m->name : NULL;
}

static void names_install(HMODULE game) {
    static const BYTE want[15] = {0x48, 0x89, 0x5c, 0x24, 0x08, 0x48, 0x89, 0x6c, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18};
    static const BYTE jump[6] = {0xFF, 0x25, 0, 0, 0, 0};
    BYTE *at = (BYTE *)game + 0xd7c780, *room = NULL; void *mine = (void *)my_make, *rest = at + 5; DWORD old; INT32 rel;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)((BYTE *)game + ((IMAGE_DOS_HEADER *)game)->e_lfanew);
    if (nt->OptionalHeader.SizeOfImage < 0x2000000 || memcmp(at, want, sizeof want)) { say("names: NOT active, another version of the game"); return; }
    for (uintptr_t p = (uintptr_t)game - 0x100000; !room && p > (uintptr_t)game - 0x70000000; p -= 0x100000)
        room = (BYTE *)VirtualAlloc((void *)(p & ~(uintptr_t)0xffff), 4096, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!room || !VirtualProtect(at, 5, PAGE_EXECUTE_READWRITE, &old)) { say("names: NOT active, no memory nearby"); return; }
    /* room: jump to my_make; room+16: the first instruction, then on with the original */
    memcpy(room, jump, 6); memcpy(room + 6, &mine, 8);
    memcpy(room + 16, at, 5); memcpy(room + 21, jump, 6); memcpy(room + 27, &rest, 8);
    real_make = (MakeShader)(void *)(room + 16);
    rel = (INT32)(room - (at + 5));
    at[0] = 0xE9; memcpy(at + 1, &rel, 4);
    VirtualProtect(at, 5, old, &old); FlushInstructionCache(GetCurrentProcess(), at, 5);
    base = (BYTE *)game; say("names: active");
}
