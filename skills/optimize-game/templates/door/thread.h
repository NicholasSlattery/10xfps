/* The helper: the game's main thread only writes down what it wants from Direct3D (command lists it records itself, and the queues), and this thread does the calls,
 * one after the other, in the order they were written. Everything a call points at is copied when it is written down, as Direct3D itself would have read it then. */
enum { RING = 16 << 20, SNAP = 4096 };
typedef struct { unsigned op, size; Ctx *c; } Note; /* followed by the arguments */
static BYTE *ring; static __declspec(align(64)) volatile UINT64 written; static __declspec(align(64)) volatile UINT64 done; static __declspec(align(64)) volatile LONG asleep, wake;
static UINT64 seen_done; static DWORD main_tid, helper_tid; static volatile LONG threaded, sw_hooked; static HANDLE helper;
static volatile LONG64 h_sleeps, h_waits, h_wait_tsc, h_notes, h_full, h_direct;
static void run_note(Note *n);
/* which note was the last to use this allocator: another list may only start on it once that one is through */
static struct { void *volatile a; volatile UINT64 seq; } al_[4096]; static volatile LONG64 h_al;
static volatile UINT64 *al_of(void *a, int make) {
    unsigned h = (unsigned)(((UINT64)a >> 4) * 0x9E3779B97F4A7C15ull >> 52);
    for (int i = 0; i < 32; i++) { unsigned k = (h + i) & 4095; if (!k) continue; if (al_[k].a == a) return &al_[k].seq; if (!al_[k].a) { if (!make) break; al_[k].a = a; return &al_[k].seq; } }
    return &al_[0].seq; /* no room: all of those together */
}
static void wake_helper(void) { MemoryBarrier(); if (asleep) { InterlockedExchange(&wake, 1); WakeByAddressSingle((void *)&wake); } }
static DWORD WINAPI helper_main(void *x) {
    UINT64 r = done; (void)x; helper_tid = GetCurrentThreadId();
    for (;;) {
        UINT64 w = written;
        if (r == w) {
            int k = 0; while (k < 400 && written == r) { YieldProcessor(); k++; }
            if (written != r) continue;
            wake = 0; InterlockedExchange(&asleep, 1);
            if (written == r) { LONG no = 0; h_sleeps++; WaitOnAddress((void *)&wake, &no, 4, INFINITE); }
            InterlockedExchange(&asleep, 0); continue;
        }
        while (r != w) { Note *n = (Note *)(ring + r % RING); if (n->op) run_note(n); r += n->size; done = r; }
    }
}
static volatile LONG gave_up; static volatile DWORD present_tid; /* the thread that shows the pictures */
static int on_main(void);
static void wait_done(UINT64 upto) { /* anybody but the helper may wait for the helper */
    UINT64 t0; unsigned k = 0; ULONGLONG since = 0; if (done >= upto || GetCurrentThreadId() == helper_tid || gave_up) return;
    t0 = __rdtsc(); wake_helper();
    while (done < upto) {
        if (++k < 2000) { YieldProcessor(); continue; }
        wake_helper(); SwitchToThread(); if (k % 64) continue;
        if (!since) since = GetTickCount64(); else if (GetTickCount64() - since > PATIENCE) { if (!InterlockedExchange(&gave_up, 1)) say("the helper did not come back in time (at %llu of %llu): switched off", done, upto); return; }
    }
    t0 = __rdtsc() - t0; InterlockedIncrement64(&h_waits); InterlockedAdd64(&h_wait_tsc, t0);
}
static int on_main(void) { return GetCurrentThreadId() == main_tid; }
static void drain(void) { if (main_tid) wait_done(written); }
static void *note(Ctx *c, unsigned op, size_t bytes) { /* only the main thread writes */
    size_t need = (sizeof(Note) + bytes + 15) & ~15ull; UINT64 at = written; size_t left = RING - at % RING; Note *n;
    if (left < need) { /* does not fit before the end of the ring: a note that says nothing */
        while (at + left - seen_done > RING - 64) { seen_done = done; if (at + left - seen_done > RING - 64) { h_full++; wake_helper(); SwitchToThread(); } }
        n = (Note *)(ring + at % RING); n->op = 0; n->size = (unsigned)left; written = at += left;
    }
    while (at + need - seen_done > RING - 64) { seen_done = done; if (at + need - seen_done > RING - 64) { h_full++; wake_helper(); SwitchToThread(); } }
    n = (Note *)(ring + at % RING); n->op = op; n->size = (unsigned)need; n->c = c; return n + 1;
}
static void sent(void *args, int now) { /* the note is complete */
    static UINT64 last_wake; Note *n = (Note *)args - 1; UINT64 w = written + n->size; n->c->seq = w; if (n->c->al) *n->c->al = w; written = w;
    if (now || w - last_wake > 8192) { last_wake = w; wake_helper(); }
}
/* views the card reads while the list is being written (targets, depth, clears): the game may overwrite the slot a moment later, so keep a copy of the view */
typedef struct { ID3D12DescriptorHeap *h; SIZE_T at; UINT step; unsigned n; UINT64 half[2]; } Snap; static Snap snap_[4]; static ID3D12Device *snap_dev; static ID3D12DeviceVtbl *snap_vt;
static int snaps_ready(Ctx *c) {
    static const D3D12_DESCRIPTOR_HEAP_TYPE T[] = {D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 0, D3D12_DESCRIPTOR_HEAP_TYPE_RTV, D3D12_DESCRIPTOR_HEAP_TYPE_DSV};
    if (snap_dev) return 1; if (FAILED(LVT(c)->GetDevice(c->real, &IID_ID3D12Device, (void **)&snap_dev))) return 0;
    snap_vt = (ID3D12DeviceVtbl *)(ours(snap_dev) ? CTX(snap_dev)->was : *(void ***)snap_dev);
    for (int i = 0; i < 4; i++) if (i != 1) {
        D3D12_DESCRIPTOR_HEAP_DESC d = {T[i], SNAP, 0, 0}; if (FAILED(snap_vt->CreateDescriptorHeap(snap_dev, &d, &IID_ID3D12DescriptorHeap, (void **)&snap_[i].h))) { say("no room for views"); snap_dev = NULL; return 0; }
        ((void (STDMETHODCALLTYPE *)(void *, SIZE_T *))((void **)*(void **)snap_[i].h)[9])(snap_[i].h, &snap_[i].at); snap_[i].step = snap_vt->GetDescriptorHandleIncrementSize(snap_dev, T[i]);
    }
    return 1;
}
static D3D12_CPU_DESCRIPTOR_HANDLE snap(int type, D3D12_CPU_DESCRIPTOR_HANDLE h) {
    Snap *s = &snap_[type]; unsigned i = s->n++ % SNAP; D3D12_CPU_DESCRIPTOR_HANDLE to = {s->at + (SIZE_T)i * s->step}; if (!h.ptr) return h;
    if (i % (SNAP / 2) == 0) { s->half[!(i / (SNAP / 2))] = written; wait_done(s->half[i / (SNAP / 2)]); } /* this half was last used a whole round ago */
    snap_vt->CopyDescriptorsSimple(snap_dev, 1, to, h, (D3D12_DESCRIPTOR_HEAP_TYPE)type);
    return to;
}
static void helper_start(void) {
    if (helper) return; ring = (BYTE *)VirtualAlloc(NULL, RING, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE); if (!ring) return;
    main_tid = GetCurrentThreadId(); helper = CreateThread(NULL, 1 << 20, helper_main, NULL, 0, NULL); SetThreadPriority(helper, GetThreadPriority(GetCurrentThread())); say("helper started for thread %lu, priority %d", main_tid, GetThreadPriority(GetCurrentThread()));
}
/* does this list go through the notes now? Decided when it is reset. */
static int noted(Ctx *c) {
    if (!c->by_note) return 0;
    if (on_main()) return 1;
    wait_done(c->seq); c->by_note = 0; h_direct++; return 0; /* another thread goes on with it */
}
