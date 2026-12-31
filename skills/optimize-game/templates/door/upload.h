static void report(void);
/* The game fetches the frame's fresh data from normal memory on the drawing queue: the card draws nothing meanwhile. Here the card's own copy unit fetches it into a
 * side buffer in video memory while the picture before is still being drawn, and the drawing queue only copies it to its place inside the card, at the same point of
 * its work as before. Same bytes, same order. Anything unusual goes the old way. */
enum { UP_ROOM = 96 << 20, UP_LISTS = 16, UP_TICKETS = 8192, UP_MAX = 512 };
typedef struct Up { ID3D12Resource *src; UINT64 from, to, n; int ticket; } Up; /* what a list still wants fetched */
typedef struct { UINT64 end, fence; int state; } Ticket; /* a piece of the side buffer. state 1 = recorded, 2 = sent and done at 'fence', 3 = given up */
static ID3D12CommandQueue *up_q; static ID3D12Resource *up_side; static ID3D12Fence *up_f, *up_done; static HANDLE up_ev; static UINT64 up_v, up_dv, up_head, up_tail; static unsigned up_first, up_next; static Ticket up_t[UP_TICKETS]; static SRWLOCK up_l = SRWLOCK_INIT; static int up_state;
static struct { ID3D12CommandAllocator *a; ID3D12GraphicsCommandList *l; UINT64 v; } up_c[UP_LISTS]; static unsigned up_cn;
static volatile LONG64 up_moved, up_bytes, up_full, up_twice, up_other, up_busy;
static void up_start(ID3D12GraphicsCommandList7 *l, Ctx *c) {
    ID3D12Device *d = NULL; ID3D12DeviceVtbl *D; D3D12_COMMAND_QUEUE_DESC qd = {D3D12_COMMAND_LIST_TYPE_COPY}; D3D12_HEAP_PROPERTIES hp = {D3D12_HEAP_TYPE_DEFAULT}; HRESULT r = 0;
    D3D12_RESOURCE_DESC rd = {D3D12_RESOURCE_DIMENSION_BUFFER, 0, UP_ROOM, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR};
    up_state = -1; if (FAILED(LVT(c)->GetDevice(c->real, &IID_ID3D12Device, (void **)&d))) { say("upload: no device"); return; }
    D = device_vt(d);
    r |= D->CreateCommandQueue(d, &qd, &IID_ID3D12CommandQueue, (void **)&up_q); r |= D->CreateFence(d, 0, 0, &IID_ID3D12Fence, (void **)&up_f); r |= D->CreateFence(d, 0, 0, &IID_ID3D12Fence, (void **)&up_done);
    r |= D->CreateCommittedResource(d, &hp, 0, &rd, D3D12_RESOURCE_STATE_COMMON, NULL, &IID_ID3D12Resource, (void **)&up_side);
    for (int i = 0; i < UP_LISTS && !r; i++) { r |= D->CreateCommandAllocator(d, D3D12_COMMAND_LIST_TYPE_COPY, &IID_ID3D12CommandAllocator, (void **)&up_c[i].a); if (!r) r |= D->CreateCommandList(d, 0, D3D12_COMMAND_LIST_TYPE_COPY, up_c[i].a, NULL, &IID_ID3D12GraphicsCommandList, (void **)&up_c[i].l); if (!r) r |= ID3D12GraphicsCommandList_Close(up_c[i].l); }
    say("upload: %s (%08lx)", r ? "not possible" : "ready", r); if (!r) up_state = 1;
}
static void up_drop(Ctx *c) { /* the list starts again and what it wanted was never sent */
    if (!c->nup) return;
    AcquireSRWLockExclusive(&up_l); for (int i = 0; i < c->nup; i++) up_t[c->up[i].ticket % UP_TICKETS].state = 3; ReleaseSRWLockExclusive(&up_l); c->nup = 0;
}
static int heap_type(ID3D12Resource *r) { D3D12_HEAP_PROPERTIES p; D3D12_HEAP_FLAGS f; return SUCCEEDED(ID3D12Resource_GetHeapProperties(r, &p, &f)) ? (int)p.Type : 0; }
static void copy_buffer(Ctx *c, ID3D12GraphicsCommandList7 *o, ID3D12Resource *dst, UINT64 to, ID3D12Resource *src, UINT64 from, UINT64 n) {
    UINT64 at = 0, size = (n + 511) & ~255ull; int ticket = -1;
    if (upload && c->type == D3D12_COMMAND_LIST_TYPE_DIRECT && n && n <= UP_ROOM / 4 && !c->up_sent && heap_type(src) == D3D12_HEAP_TYPE_UPLOAD) {
        if (!c->up && !(c->up = (Up *)VirtualAlloc(NULL, sizeof(Up) * UP_MAX, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE))) goto old;
        if (c->nup >= UP_MAX) goto old;
        AcquireSRWLockExclusive(&up_l);
        if (!up_state) up_start(o, c);
        if (up_state > 0) {
            UINT64 done = ID3D12Fence_GetCompletedValue(up_done);
            while (up_first != up_next && (up_t[up_first % UP_TICKETS].state == 3 || (up_t[up_first % UP_TICKETS].state == 2 && up_t[up_first % UP_TICKETS].fence <= done))) up_tail = up_t[up_first++ % UP_TICKETS].end;
            at = up_head; if (at % UP_ROOM + size > UP_ROOM) at += UP_ROOM - at % UP_ROOM;
            if (at + size - up_tail <= UP_ROOM && up_next - up_first < UP_TICKETS) { ticket = (int)(up_next++ % UP_TICKETS); up_t[ticket].end = up_head = at + size; up_t[ticket].state = 1; } else InterlockedIncrement64(&up_full);
        }
        ReleaseSRWLockExclusive(&up_l);
        if (ticket < 0) goto old;
        at = at % UP_ROOM + (from & 255); /* same place within 256 bytes as in the game's buffer */
        c->up[c->nup++] = (Up){src, from, at, n, ticket}; LVT(c)->CopyBufferRegion(o, dst, to, up_side, at, n); InterlockedIncrement64(&up_moved); InterlockedAdd64(&up_bytes, n); return;
    }
    if (upload) InterlockedIncrement64(&up_other);
old: LVT(c)->CopyBufferRegion(o, dst, to, src, from, n);
}
/* just before the drawing queue gets its lists: hand over the fetching and let the drawing queue wait for it. Returns 1 if up_after is needed */
static int up_before(Ctx *q, ID3D12CommandQueue *o, UINT n, ID3D12CommandList *const *l) {
    int any = 0, k; UINT64 v; ID3D12CommandList *one;
    if (up_state <= 0) return 0;
    for (UINT i = 0; i < n; i++) if (ours((void *)l[i])) { Ctx *c = CTX(l[i]); any += c->nup; if (c->up_sent && !c->nup) InterlockedIncrement64(&up_twice); }
    if (!any) return 0;
    AcquireSRWLockExclusive(&up_l);
    k = up_cn++ % UP_LISTS; v = ID3D12Fence_GetCompletedValue(up_f);
    if (up_c[k].v > v) { InterlockedIncrement64(&up_busy); ID3D12Fence_SetEventOnCompletion(up_f, up_c[k].v, NULL); } /* sixteen bursts behind: wait */
    ID3D12CommandAllocator_Reset(up_c[k].a); ID3D12GraphicsCommandList_Reset(up_c[k].l, up_c[k].a, NULL);
    for (UINT i = 0; i < n; i++) if (ours((void *)l[i])) {
        Ctx *c = CTX(l[i]);
        for (int j = 0; j < c->nup; j++) { Up *u = &c->up[j]; ID3D12GraphicsCommandList_CopyBufferRegion(up_c[k].l, up_side, u->to, u->src, u->from, u->n); up_t[u->ticket].state = 2; up_t[u->ticket].fence = up_dv + 1; }
        if (c->nup) { c->nup = 0; c->up_sent = 1; }
    }
    ID3D12GraphicsCommandList_Close(up_c[k].l); one = (ID3D12CommandList *)up_c[k].l; ID3D12CommandQueue_ExecuteCommandLists(up_q, 1, &one);
    up_c[k].v = ++up_v; ID3D12CommandQueue_Signal(up_q, up_f, up_v); ((ID3D12CommandQueueVtbl *)q->was)->Wait(o, up_f, up_v);
    return 1; /* still locked */
}
static void up_after(Ctx *q, ID3D12CommandQueue *o) { ((ID3D12CommandQueueVtbl *)q->was)->Signal(o, up_done, ++up_dv); ReleaseSRWLockExclusive(&up_l); }
static void execute_lists(Ctx *q, ID3D12CommandQueue *o, UINT n, ID3D12CommandList *const *l) {
    ID3D12CommandList *few[128], **real = n <= 128 ? few : malloc(n * sizeof *real); int u = up_before(q, o, n, l);
    for (UINT i = 0; i < n; i++) real[i] = ours((void *)l[i]) ? (ID3D12CommandList *)CTX(l[i])->real : l[i];
    ((ID3D12CommandQueueVtbl *)q->was)->ExecuteCommandLists(o, n, real); if (u) up_after(q, o); if (real != few) free(real);
    report();
}
