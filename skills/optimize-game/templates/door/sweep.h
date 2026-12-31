/* lab: what is every step really worth? The steps of sweep.txt are left out in turns, with the untouched frame before each. One line = one group: a name, then any of
 *   16 hex digits                 every step with this shader          @w<width>h<height>n<targets>  all draws like that (n0 = depth only)
 *   @all                          every draw, compute step and ray: what is left is the processor and the waiting
 *   @waits @builds @rays          the card's waits for itself between compute steps, ray tracing builds, rays
 *   @thread=0 @upload=0 @twins=5  the door's own switches at another value */
enum { GROUPS = 256, KEYS = 96, SETTLE = 12, RUN = 40 };
typedef struct { char name[64]; int n, all, waits, builds, rays, cls, w[KEYS], h[KEYS], t[KEYS], set[3], to[3]; UINT64 key[KEYS]; } Group;
static Group *sg; static int sgn, sweep_rounds = 4; static Group *volatile sg_now;
static int want_thread, want_upload, want_twins; static void switches(void);

static int left_out(Ctx *c, int kind) { /* 0 draw, 1 compute, 2 rays, 3 indirect, 5 ray tracing build */
    Group *g = sg_now; UINT64 k; if (!g) return 0;
    if (kind == 5) return g->builds || g->all;
    if (g->all) return 1;
    if (kind == 2) return g->rays;
    if (g->n && (k = key_of(c->pso))) for (int i = 0; i < g->n; i++) if (g->key[i] == k) return 1;
    if (g->cls && kind != 1 && !(kind == 3 && compute_now(c))) for (int i = 0; i < g->cls; i++) if (c->vw == g->w[i] && c->vh == g->h[i] && (c->rt[9] > 8 ? 0 : (int)c->rt[9]) == g->t[i]) return 1;
    return 0;
}
static int barriers_left_out(Ctx *c, UINT n, const D3D12_RESOURCE_BARRIER *b) { /* a price test, never a fix: the order of the work is no longer sure then */
    D3D12_RESOURCE_BARRIER k[64]; UINT m = 0; const int soft = 8 | 0x40 | 0x80; if (!sg_now || !sg_now->waits || n > 64) return 0;
    for (UINT i = 0; i < n; i++) {
        if (b[i].Type == D3D12_RESOURCE_BARRIER_TYPE_UAV) continue;
        if (b[i].Type == D3D12_RESOURCE_BARRIER_TYPE_TRANSITION && !((b[i].Transition.StateBefore | b[i].Transition.StateAfter) & ~soft) && b[i].Transition.StateBefore && b[i].Transition.StateAfter) continue;
        k[m++] = b[i];
    }
    if (m) LVT(c)->ResourceBarrier(c->real, m, k);
    return 1;
}
static void group_on(Group *g) {
    static int had[3]; int *v[3] = {&want_thread, &want_upload, &want_twins};
    for (int i = 0; i < 3; i++) if (g) { had[i] = *v[i]; if (g->set[i]) *v[i] = g->to[i]; } else *v[i] = had[i];
    sg_now = g; switches();
}
static int sweep_read(void) {
    FILE *g = fopen(in_out("sweep.txt"), "r"); static char l[8192]; if (!g) return 0;
    if (!sg) sg = (Group *)VirtualAlloc(NULL, sizeof(Group) * GROUPS, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!sg) { fclose(g); return 0; }
    memset(sg, 0, sizeof(Group) * GROUPS); sgn = 0;
    while (sgn < GROUPS && fgets(l, sizeof l, g)) {
        Group *s = &sg[sgn]; char *p = strtok(l, " \r\n"); if (!p) continue;
        snprintf(s->name, sizeof s->name, "%s", p); sgn++;
        while ((p = strtok(NULL, " \r\n"))) {
            int v; if (!strcmp(p, "@all")) s->all = 1; else if (!strcmp(p, "@waits")) s->waits = 1; else if (!strcmp(p, "@builds")) s->builds = 1; else if (!strcmp(p, "@rays")) s->rays = 1;
            else if (sscanf(p, "@thread=%d", &v) == 1) s->set[0] = 1, s->to[0] = v; else if (sscanf(p, "@upload=%d", &v) == 1) s->set[1] = 1, s->to[1] = v; else if (sscanf(p, "@twins=%d", &v) == 1) s->set[2] = 1, s->to[2] = v;
            else if (*p == '@') { if (s->cls < KEYS && sscanf(p, "@w%dh%dn%d", &s->w[s->cls], &s->h[s->cls], &s->t[s->cls]) == 3) s->cls++; }
            else if (s->n < KEYS) s->key[s->n++] = _strtoui64(p, NULL, 16);
        }
    }
    fclose(g); DeleteFileA(in_out("sweep.txt")); return sgn;
}
static void sweep_tick(void) {
    static FILE *out; static int at = -1, round, part, k; static LARGE_INTEGER last, f; static double sum, big; LARGE_INTEGER q; double ms;
    if (at < 0) {
        if (frame % 32 || !sweep_read() || !(out = fopen(in_out("sweep.tmp"), "w"))) return;
        QueryPerformanceFrequency(&f); at = round = part = k = 0; say("sweep: %d groups, %d rounds", sgn, sweep_rounds);
    }
    QueryPerformanceCounter(&q); ms = (q.QuadPart - last.QuadPart) * 1e3 / f.QuadPart; last = q; if (++k <= SETTLE) { sum = big = 0; return; }
    sum += ms; if (ms > big) big = ms;
    if (k < SETTLE + RUN) return;
    fprintf(out, "%d,%s,%s,%.4f\n", round, part ? sg[at].name : "-", part ? "out" : "base", (sum - big) / (RUN - 1)); fflush(out); k = 0; /* without its slowest frame */
    if (!part) { part = 1; group_on(&sg[at]); return; }
    part = 0; group_on(NULL); if (++at < sgn) return;
    at = 0; if (++round < sweep_rounds) return;
    at = -1; fclose(out); MoveFileExA(in_out("sweep.tmp"), in_out("sweep.csv"), MOVEFILE_REPLACE_EXISTING); say("sweep done");
}
