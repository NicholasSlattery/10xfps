/* game: metroexodus.exe
 * build: 6a9047de
 * recipe: metro_light
 * best: real_detail=1 sun_shadow=2 grass_zones=1 grass_hidden=1 rt_half=1 tlas_rest=1 light_half=1
 * part: sun_shadow | gpu | +10 to +12%, single runs | the far zones of the sun shadow take turns
 * part: grass_zones | gpu | +3%, single runs | grass goes only into the shadow zones it can touch
 * part: grass_hidden | gpu | about +1%, single runs | grass behind hills and rocks is left out
 * part: rt_half | gpu | +1%, single runs | the probes of the bounced light every second frame
 * part: tlas_rest | gpu | +1 to +2%, single runs | the ray tracing structures every second frame
 * part: light_half | gpu | +5%, single run | the bounced light is traced every second frame and carried along in between
 * proof: 73.9 to 91.6 fps (+24%), 1% low 50.7 to 60.6, 4 to 6 runs a side, same picture. RTX 4060 laptop, 2560x1440, Ultra, the game's own benchmark with the detail distance of the real game
 * proof: nobody has played a whole evening with it yet. Look at a moving torch and at opened doors: there the light may trail
 * ini: ; Metro Exodus Enhanced Edition: draws and traces less for the same picture
 * ini: ; the built-in benchmark draws 50 times the detail distance of the real game. 1 = the same as in the real game. Changes nothing outside the benchmark
 * ini: real_detail=0
 * ini: ; sun shadow: 2 = the most speed, 1 = careful (everything within 15 m is redrawn every frame), 0 = off
 * ini: sun_shadow=0
 * ini: ; grass: draw a clump only into the shadow zones it can touch
 * ini: grass_zones=0
 * ini: ; grass: leave out what is hidden behind hills and rocks
 * ini: grass_hidden=0
 * ini: ; bounced light: refresh the probes every second frame while the camera moves slowly
 * ini: rt_half=0
 * ini: ; rays: rebuild the scene for them every second frame, unless you move fast or things come and go
 * ini: tlas_rest=0
 * ini: ; bounced light: trace and filter it every second frame, carry it along with the picture in between (counts from the start of the game;
 * ini: ; needs the seven shaders that `fps install` makes from your own copy of the game)
 * ini: light_half=0
 * ini: ; A TRADE, looks different: 1 = the engine's own upscaler instead of DLSS (counts from the start of the game)
 * ini: engine_tsr=0
 * ini: ; A TRADE while standing still: fog every second frame. It runs in every frame as soon as you move or turn
 * ini: fog_half=0
 * ini: ; NOT PROVEN YET, two parts for a more even beat, no more fps. In the lab they halved the jitter between frames, but no full benchmark was run with them.
 * ini: ; 1 = far shadow zones and light probes are worked on in the frames in which the bounced light rests (needs sun_shadow=2 and light_half=1)
 * ini: even_frames=0
 * ini: ; a frame that comes earlier than this share (in %) of the usual time after the last one waits for it: 97 was tried, 0 = off (counts from the start of the game)
 * ini: pace=0
 * ini: ; these count from the start of the game, all others within a second
 * ini: [start]
 * ini: keys=light_half even_frames engine_tsr pace
 *
 * ---- Metro Exodus Enhanced Edition: the far zones of the sun shadow take turns ----
 * The engine draws the landscape into a 4096 x 4096 shadow sheet with four zones (0 to 5, 15, 45 and 300 m) and does all four again
 * every frame. That is the most expensive step of the frame outdoors, and far shadows hardly change between two frames. Here a frame
 * draws some of the zones and keeps the others: their depth stays in the sheet and is read with the matrix it was drawn with, so a
 * shadow that is three frames old is still in the right place. After a fast turn, a jump or a loading screen all zones are drawn again. */
#include <math.h>

#define BUILD 0x6a9047de     /* the exe's time stamp. The addresses below are those of this version; `fps install` looks up where they are in yours */
#define SLICE 0xb0           /* a zone's data: +0x14 its crop (x, y, width, height inside its own quarter), +0x30 its matrices */
#define CASTERS 0x250        /* a zone's lists: +0x530 and +0x534 "still busy", +0x554 number of see-through things */
#define MARK 0x2a5c0000u
static const BYTE plans[4][4] = {{0, 0, 0, 0}, {8, 4, 8, 12}, {12, 10, 12, 6}, {14, 8, 14, 4}}; /* zones that rest in each of four frames, as bits. The last: sun_shadow=2 with even_frames=1 */
static BYTE *base;
static BYTE keep[4][SLICE]; static float seen_at[4][3], seen_dir[4][3]; static int good[4], resting, turn; static double last_ms;

/* even_frames: light_half works in the frames with an even number and rests in the odd ones (its shaders ask the same counter). What else takes turns goes
 * into the odd frames: zones 1 and 2, then 1 and 3, instead of one zone in each. Every zone is drawn as often as before. */
static unsigned frame_no(void) { return *(volatile unsigned *)(base + 0x16f95dc); }

typedef void (*Zone)(BYTE *, int); typedef void (*Self)(BYTE *); typedef void (*Flush)(void *);
static Zone real_spawn, real_filter, real_filter_fwd, real_draw; static Self real_prepare;
typedef void (*ClearColour)(void *list, size_t view, const float *colour, UINT n, const RECT *r);

static int rests(int zone) { return resting >> zone & 1; }
/* A zone's whole quarter of the sheet, as left, top, right, bottom. The size follows the shadow quality, as in the engine (0xe2daa4). */
static RECT quarter(int zone) {
    static const int sizes[] = {0x400, 0x500, 0x600, 0x800}; unsigned q = *(unsigned *)(base + 0x27bffd8); int n = q < 4 ? sizes[q] : 0xc00; RECT r;
    r.left = (zone & 1) * n; r.top = (zone >> 1) * n; r.right = r.left + n; r.bottom = r.top + n;
    return r;
}

/* Works out a zone's matrices and starts looking for what casts a shadow there. Called for 3, 2, 1, 0: the first call decides. */
static void my_spawn(BYTE *sun, int zone) {
    if (zone == 3) {
        float *detail = (float *)(base + 0x164e138); /* r_lod: the game uses 1, the map of the benchmark sets 50 */
        if (on("real_detail") && *detail > 1.f) *detail = 1.f;
        const float *at = (float *)(base + 0x27c0560), *dir = (float *)(base + 0x27c0570); double t = now_ms(); int level = on("sun_shadow"), even = on("even_frames") && level == 2;
        int plan = *(int *)(base + 0x164f2e0) || level < 1 || level > 2 ? 0 : even ? plans[3][frame_no() & 3] : plans[level][turn++ & 3]; /* r_sun_4vp draws all zones at once: leave it alone */
        if (t - last_ms > 100) memset(good, 0, sizeof good); /* no sun for a while: the sheet may hold anything */
        last_ms = t; resting = 0;
        for (int z = 1; z < 4; z++) {
            float same = 0, moved = 0;
            for (int k = 0; k < 3; k++) { same += dir[k] * seen_dir[z][k]; moved += (at[k] - seen_at[z][k]) * (at[k] - seen_at[z][k]); }
            if ((plan >> z & 1) && good[z] && same > 0.9986f && moved < 1) resting |= 1 << z; /* 3 degrees, 1 m */
        }
        for (int z = 0; z < 4; z++) if (!rests(z)) { memcpy(seen_at[z], at, 12); memcpy(seen_dir[z], dir, 12); }
    }
    real_spawn(sun, zone);
    if (rests(zone)) memcpy(sun + zone * SLICE, keep[zone], SLICE);
    else {
        memcpy(keep[zone], sun + zone * SLICE, SLICE);
        good[zone] = zone < 3 || base[0x2fd3de7]; /* the engine can leave the farthest zone out: then there is nothing to keep */
    }
}
/* A resting zone needs no list of things to draw. "Not busy" is what the engine itself writes when zone 3 is switched off. */
static void my_filter(BYTE *sun, int zone) {
    if (rests(zone)) *(volatile int *)(sun + 0x530 + zone * CASTERS) = 0; else real_filter(sun, zone);
}
static void my_filter_fwd(BYTE *sun, int zone) {
    if (!rests(zone)) { real_filter_fwd(sun, zone); return; }
    *(volatile int *)(sun + 0x554 + zone * CASTERS) = 0;
    *(volatile int *)(sun + 0x534 + zone * CASTERS) = 0;
}
static void my_draw(BYTE *sun, int zone) { if (!rests(zone)) real_draw(sun, zone); }

/* The engine wipes the whole sheet first. Its command list also knows "wipe these rectangles", so that is used instead. */
static void my_prepare(BYTE *sun) {
    unsigned *pos = (unsigned *)(base + 0x164a7d8), *c;
    if (resting && *pos > 0x3f00) ((Flush)(base + 0xd71f70))(base + 0x164a7c0); /* room for what follows, in one piece */
    real_prepare(sun);
    if (!resting) return;
    c = *(unsigned **)(base + 0x164a7d0) + *pos;
    if (*pos >= 8 && c[-8] == 0x70000002) c[-7] = MARK | resting; /* wipe colour: has no such command, see my_clear */
    if (*pos >= 3 && c[-3] == 0x70000003) {
        unsigned n = 0;
        c[-3] = 0x70000004; /* depth, stencil, how many, rectangles */
        for (int z = 0; z < 4; z++) if (!rests(z)) { RECT r = quarter(z); memcpy(c + 1 + 4 * n++, &r, 16); }
        c[0] = n; *pos += 1 + 4 * n;
    }
}
static void my_clear(void *list, size_t view, const float *colour, UINT n, const RECT *r) {
    static const float none[4]; unsigned mark; RECT part[4]; ClearColour real = (ClearColour)(*(void ***)list)[0x180 / 8];
    memcpy(&mark, colour, 4);
    if ((mark & ~15u) != MARK) { real(list, view, colour, n, r); return; }
    for (int z = 0; z < 4; z++) if (!(mark >> z & 1)) part[n++] = quarter(z);
    real(list, view, none, n, part);
}

/* The engine's "wipe colour" call is made through a table, in 6 bytes: call [rax+180h]. Those become a call to my_clear, by way of a jump nearby. */
static int clear_call(BYTE *at) {
    BYTE *room = NULL, call[6] = {0xE8, 0, 0, 0, 0, 0x90}; void *mine = (void *)my_clear; INT32 rel;
    for (uintptr_t p = (uintptr_t)base - 0x100000; !room && p > (uintptr_t)base - 0x70000000; p -= 0x100000) /* within reach of a short call */
        room = (BYTE *)VirtualAlloc((void *)(p & ~(uintptr_t)0xffff), 4096, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!room) { say("sun_shadow: NOT active, no memory nearby"); return 0; }
    memcpy(room, "\xFF\x25\0\0\0\0", 6); memcpy(room + 6, &mine, 8);
    rel = (INT32)(room - (at + 5)); memcpy(call + 1, &rel, 4);
    return patch("+sun_shadow", at, "\xff\x90\x80\x01\x00\x00", call, 6);
}

/* ---- grass ----
 * grass_zones: the sun draws every clump within 96 m into each of its first three zones, also where a zone cannot show it. Here a zone gets only
 * the clumps that can touch its square. grass_hidden: clumps in a 2 m cell that the engine's own copy of the depth calls hidden are left out.
 * The engine's own lists are put back after each call. */
#define GRASS_MODELS 0x2804e8 /* word: how many models. Model m sits at +0x510 + 40*m */
#define GROW 0.35f           /* metres of doubt around everything: wind, clumps pushed aside, leaning blades */
#define SIDE 128             /* cells of 2 m on each side; grass ends at 96 m */
#define MOST 0x40000

typedef struct { float lo[4], hi[4]; int used, shown, ring; } Cell;
typedef struct { BYTE matrix[0x40]; const void *depth; int w, h, pitch; float fw, fh; float room[4]; } Eye; /* visibility_context: +0x40, 48, 4c, 50, 54, 58 */
typedef void (*Grass)(BYTE *self, void *technique, BYTE shadow, float clip);
typedef int (*Visible)(Eye *eye, const float *box, const void *matrix);
typedef void (*Fetch)(unsigned frame);
static Grass real_grass;

static Cell cells[SIDE * SIDE]; static int touched[SIDE * SIDE], ntouched;
static BYTE **room;                     /* our own lists of clumps, the engine's are never written to */
/* Exactly what the engine sets up in r_detail_server::_update_visiblem (0xd83a97 to 0xd83b68). */
static int open_eye(Eye *e, unsigned frame) {
    BYTE *z;
    memcpy(e->matrix, base + (*(int *)(base + 0x164c1d8) == 1 ? 0x27c0620 : 0x27c0150), 0x40);
    ((Fetch)(base + 0xdb36e0))(frame);  /* does nothing when this frame's copy is already there */
    z = *(BYTE **)(base + 0x27c1820);
    if (!z || !(e->depth = *(void **)(z + 0xd80))) return 0;
    e->w = *(int *)(z + 0xd88); e->h = *(int *)(z + 0xd8c); e->pitch = *(int *)(z + 0xd90);
    if (e->w < 8 || e->h < 8 || e->w > 8192 || e->h > 8192 || e->pitch < e->w) return 0;
    e->fw = (float)e->w; e->fh = (float)e->h;
    return 1;
}
static int seen(Eye *e, const float *box) { return ((Visible)(base + 0xdb4140))(e, box, e->matrix); }

static int cell_of(const float *at, const float *cam) {
    int x = (int)floorf(at[0] * 0.5f) - (int)floorf(cam[0] * 0.5f) + SIDE / 2, z = (int)floorf(at[2] * 0.5f) - (int)floorf(cam[2] * 0.5f) + SIDE / 2;
    x = x < 0 ? 0 : x >= SIDE ? SIDE - 1 : x; z = z < 0 ? 0 : z >= SIDE ? SIDE - 1 : z; /* the outermost cells simply grow */
    return z * SIDE + x;
}
/* Farthest the model reaches from its origin: sphere centre at +0x20, radius at +0x2c. */
static float reach(const BYTE *model) {
    const float *s = (const float *)(model + 0x20);
    return sqrtf(s[0] * s[0] + s[1] * s[1] + s[2] * s[2]) + s[3];
}

/* The sun draws every clump within 96 m into each of its first three zones, also where a zone cannot show it. Here a zone gets only the clumps
 * that can touch its square. The zone's matrix (position from the left) is the engine's current projection while this runs. */
static void sun_grass(BYTE *self, void *technique, float clip, unsigned models) {
    static struct { BYTE **list; unsigned n; } was[1024];
    const float *m4 = (const float *)(base + 0x164a860); float m[16], sx, sy; unsigned used = 0;
    memcpy(m, m4, sizeof m);
    if (!on("grass_zones") || !models || (m[0] == 1 && m[5] == 1 && m[10] == 1) || models > 1024 || !room || fabsf(m[3]) + fabsf(m[7]) + fabsf(m[11]) > 1e-6f || fabsf(m[15] - 1) > 1e-3f) { real_grass(self, technique, 1, clip); return; } /* only a parallel light */
    sx = sqrtf(m[0] * m[0] + m[4] * m[4] + m[8] * m[8]); sy = sqrtf(m[1] * m[1] + m[5] * m[5] + m[9] * m[9]);
    for (unsigned k = 0; k < models; k++) {
        BYTE *g = self + 0x510 + 40 * k, *a = *(BYTE **)(g + 8), *b = *(BYTE **)(g + 0x10); float far_out; unsigned kept = 0;
        was[k].list = *(BYTE ***)(g + 0x18); was[k].n = *(unsigned *)(g + 0x24);
        if (!was[k].n || !a || used + was[k].n > MOST) continue;
        far_out = reach(a);
        if (b && reach(b) > far_out) far_out = reach(b);
        for (unsigned i = 0; i < was[k].n; i++) {
            const float *at = (const float *)was[k].list[i]; float r = far_out * fabsf(at[3]) + GROW;
            if (fabsf(at[0] * m[0] + at[1] * m[4] + at[2] * m[8] + m[12]) <= 1 + r * sx && fabsf(at[0] * m[1] + at[1] * m[5] + at[2] * m[9] + m[13]) <= 1 + r * sy)
                room[used + kept++] = was[k].list[i];
        }
        if (kept < was[k].n) { *(BYTE ***)(g + 0x18) = room + used; *(unsigned *)(g + 0x24) = kept; }
        used += kept;
    }
    real_grass(self, technique, 1, clip);
    for (unsigned k = 0; k < models; k++) { BYTE *g = self + 0x510 + 40 * k; *(BYTE ***)(g + 0x18) = was[k].list; *(unsigned *)(g + 0x24) = was[k].n; }
}

static void my_grass(BYTE *self, void *technique, BYTE shadow, float clip) {
    static struct { BYTE **list; unsigned n; } was[1024];
    const float *cam = (const float *)(base + 0x27c0560); unsigned models = *(WORD *)(self + GRASS_MODELS), used = 0; Eye eye;
    if (shadow) { sun_grass(self, technique, clip, models); return; }
    if (!on("grass_hidden") || !models || models > 1024 || !room || !open_eye(&eye, *(volatile unsigned *)(base + 0x16f95dc))) { real_grass(self, technique, shadow, clip); return; }
    for (int i = 0; i < ntouched; i++) cells[touched[i]].used = 0;
    ntouched = 0;
    /* 1: a box around the clumps of each cell */
    for (unsigned m = 0; m < models; m++) {
        BYTE *g = self + 0x510 + 40 * m, *a = *(BYTE **)(g + 8), *b = *(BYTE **)(g + 0x10); float far_out;
        was[m].list = *(BYTE ***)(g + 0x18); was[m].n = *(unsigned *)(g + 0x24);
        if (!was[m].n || !a) continue;
        far_out = reach(a);
        if (b && reach(b) > far_out) far_out = reach(b);
        for (unsigned i = 0; i < was[m].n; i++) {
            const float *at = (const float *)was[m].list[i]; float r = far_out * fabsf(at[3]) + GROW; int c = cell_of(at, cam); Cell *p = &cells[c];
            if (!p->used) {
                int dx = abs(c % SIDE - SIDE / 2), dz = abs(c / SIDE - SIDE / 2);
                p->used = 1; p->shown = 1; p->ring = dx > dz ? dx : dz; touched[ntouched++] = c;
                for (int k = 0; k < 3; k++) { p->lo[k] = at[k] - r; p->hi[k] = at[k] + r; }
                p->lo[3] = p->hi[3] = 0;
            } else for (int k = 0; k < 3; k++) {
                if (at[k] - r < p->lo[k]) p->lo[k] = at[k] - r;
                if (at[k] + r > p->hi[k]) p->hi[k] = at[k] + r;
            }
        }
    }
    /* 2: one question per cell */
    for (int i = 0; i < ntouched; i++) {
        Cell *p = &cells[touched[i]];
        p->shown = p->ring < 2 || seen(&eye, p->lo); /* lo and hi follow each other: the engine's box layout */
    }
    /* 3: our own lists, in the engine's order */
    for (unsigned m = 0; m < models; m++) {
        BYTE *g = self + 0x510 + 40 * m; unsigned kept = 0;
        if (!was[m].n || !*(BYTE **)(g + 8) || used + was[m].n > MOST) continue;     /* no room: this model stays as the engine made it */
        for (unsigned i = 0; i < was[m].n; i++) if (cells[cell_of((float *)was[m].list[i], cam)].shown) room[used + kept++] = was[m].list[i];
        if (kept == was[m].n) continue;
        *(BYTE ***)(g + 0x18) = room + used; *(unsigned *)(g + 0x24) = kept;
        used += kept;
    }
    real_grass(self, technique, shadow, clip);
    for (unsigned m = 0; m < models; m++) { BYTE *g = self + 0x510 + 40 * m; *(BYTE ***)(g + 0x18) = was[m].list; *(unsigned *)(g + 0x24) = was[m].n; }
}

static void install_grass(void) {
    if (memcmp(base + 0xe31cb0, "\x44\x88\x44\x24\x18", 5) || memcmp(base + 0xdb4140, "\x4c\x8b\xdc\x49\x89\x5b\x20\x57", 8) || memcmp(base + 0xdb36e0, "\x89\x4c\x24\x08\x53\x48\x81\xec", 8)) { say("grass: NOT active, the code is not what was expected"); return; }
    if (!(room = (BYTE **)malloc(MOST * sizeof *room))) { say("grass: NOT active, no memory"); return; }
    detour("+grass", base + 0xe31cb0, "\x44\x88\x44\x24\x18", 5, (void *)my_grass, &real_grass); /* r_detail_server::_render_groups */
}

/* ---- tlas_rest ---- */
/* Build this frame? Remembers what the last build saw. `other`: 1 = the probe trace probably rests this frame, 0 = it runs, -1 = no such plan. */
typedef struct { int have, rested; unsigned entries, unused, dying; float eye[3], dir[3]; double t; } Tlas;
static int tlasWant(Tlas *s, int mode, int other, unsigned entries, unsigned unused, unsigned dying, const float *eye, const float *dir, double t) {
    float d2 = 0, dot = 0; int rest;
    for (int k = 0; k < 3; k++) { d2 += (eye[k] - s->eye[k]) * (eye[k] - s->eye[k]); dot += dir[k] * s->dir[k]; }
    rest = s->have && t - s->t < 100 && entries == s->entries && unused == s->unused && dying == s->dying && d2 < 1 && dot > 0.9f;
    if (mode != 3 && s->rested) rest = 0;                                      /* never two in a row */
    if (mode == 1 && other == 1) rest = 0;                                     /* the frame that is light already does the building */
    if (mode == 2 && other == 0) rest = 0;                                     /* or: build in the frame that traces the probes */
    if (!rest) { memcpy(s->eye, eye, 12); memcpy(s->dir, dir, 12); s->entries = entries; s->unused = unused; s->dying = dying; }
    s->t = t; s->have = 1; s->rested = rest;
    return !rest;
}
/* dxrt_animate (dc1290) first runs its queues of arrivals and departures and then, with raytrace_anim = 0, leaves (dc139e: cmp, je dc1abf):
 * no skinning for rays, no refit, no new top level. That is the engine's own way out, only this one function reads the setting (three
 * places, dc139e dc1576 dc1645), and the structures it leaves behind belong together. Used here for single frames. */
static int tlasEnter(int other) {
    static Tlas s; int mode = on("tlas_rest"), *anim = (int *)(base + 0x164c9b8), was = *anim;
    if (mode < 1 || mode > 3 || !was) { s.have = 0; return was; }
    if (!tlasWant(&s, mode, other, *(volatile unsigned *)(base + 0x2f64950), *(volatile unsigned *)(base + 0x2fc63dc), *(volatile WORD *)(base + 0x27c377a),
                  (const float *)(base + 0x27c0560), (const float *)(base + 0x27c0570), now_ms())) *anim = 0;
    return was;
}
static void tlasLeave(int was) { int *anim = (int *)(base + 0x164c9b8); if (*anim != was) *anim = was; }

/* ---- fog volume every second frame while the camera is (nearly) still ----
 * fog_half=1  VIA_solver::compute (0xe0dc00: via_compute + via_integrate) rests every second frame, but only if the view has turned less than
 *             a quarter of a fog cell and moved less than 2 cm since its last run. Otherwise it runs in every frame, as before.
 * fog_half=2  rests every second frame whatever the camera does. For the price tag only: the fog swims when you turn.
 * 0 = the original. The fog is 9 tenths its own past, which the engine moves along with the camera itself; that is the reprojection used here.
 * The trap: the solver keeps two pasts at +0x10 and +0x18, reads [frame & 1] and writes the other. Running every second frame it would read the
 * same old one for ever. So remember the one written last and make sure it is the one to be read (two pointers change places, no reference count changes). */
typedef void (*OfFog)(BYTE *, size_t, size_t, size_t);
static OfFog of_real_fog;
static struct { BYTE *self; void *last; unsigned frame; int have, runs, rests; float view[16]; } fogv;
static void of_eye(const float *m, float *rot, float *pos) { /* works for both ways to store a view matrix */
    int cols = fabsf(m[3]) + fabsf(m[7]) + fabsf(m[11]) > 1e-3f; /* the shift sits in the 4th column */
    for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) rot[i * 3 + j] = cols ? m[j * 4 + i] : m[i * 4 + j];
    for (int i = 0; i < 3; i++) { pos[i] = 0; for (int j = 0; j < 3; j++) pos[i] -= rot[i * 3 + j] * (cols ? m[j * 4 + 3] : m[12 + j]); }
}
static int of_quiet(const float *now, const float *then) {
    float r0[9], r1[9], p0[3], p1[3], far2 = 0;
    of_eye(now, r0, p0); of_eye(then, r1, p1);
    for (int i = 0; i < 9; i++) if (!(fabsf(r0[i] - r1[i]) < .002f)) return 0; /* also when it is not a number */
    for (int i = 0; i < 3; i++) far2 += (p0[i] - p1[i]) * (p0[i] - p1[i]);
    return far2 < .02f * .02f;
}
static void my_fog(BYTE *self, size_t b, size_t c, size_t d) {
    int mode = on("fog_half"); unsigned f = *(volatile unsigned *)(base + 0x16f95dc); void **slot = (void **)(self + 0x10);
    const float *view = (const float *)(base + 0x27c05a0);
    if (!*(volatile int *)(base + 0x164e540)) { fogv.have = 0; of_real_fog(self, b, c, d); return; } /* r_via 0: it only clears */
    if (mode && fogv.have && fogv.self == self && f == fogv.frame + 1 && (slot[0] == fogv.last || slot[1] == fogv.last) && (mode == 2 || of_quiet(view, fogv.view))) {
        fogv.rests++; fogv.have = 2; /* have 2: rested once, so the next one runs: its frame is not frame + 1 */
        return;
    }
    if (fogv.have == 2 && fogv.self == self && slot[f & 1] != fogv.last && slot[~f & 1] == fogv.last) { slot[~f & 1] = slot[f & 1]; slot[f & 1] = fogv.last; }
    of_real_fog(self, b, c, d);
    if (!mode) { fogv.have = 0; return; }
    fogv.self = self; fogv.last = slot[~f & 1]; fogv.frame = f; fogv.have = 1; memcpy(fogv.view, view, sizeof fogv.view);
    if (!(++fogv.runs & 1023)) say("fog_half: %d runs, %d rests; eye matrix %.3f %.3f %.3f %.3f / %.3f %.3f %.3f %.3f", fogv.runs, fogv.rests, view[0], view[1], view[2], view[3], view[12], view[13], view[14], view[15]);
}
/* ---- rt_half: the probes of the bounced light (DDGI) ----
 * They are traced in every second frame while the camera stays within 25 cm and 3 degrees; the frame after counts double, so that light changes
 * as fast as before. Every command is checked before it is left out. */
typedef void (*RtPass)(BYTE *);
static RtPass rtAnimate, rtUpdate, rtTrace, rtProcess;
static volatile LONG rtReady;
static struct {
    unsigned frame;
    int started, half, have, pending, rest, missed, failed;
    double time;
    BYTE *renderer, *resources;
    void *views[5];
    BYTE grid[12], origin[12], spacing[12];
    float eye[3], dir[3];
} rt;
#define RT_I(a) (*(volatile unsigned *)(base + (a)))
#define RT_PTR(a) (*(BYTE **)(base + (a)))
#define RT_POS RT_I(0x164a7d8)
#define RT_BUF ((unsigned *)RT_PTR(0x164a7d0))
static void rtKick(void) {
    ((RtPass)(base + 0xd71f70))(base + 0x164a7c0);
}
/* One renderer producer, engine frame tag also used by RTX_compute. */
static void rtFrame(void) {
    unsigned f = RT_I(0x16f95dc);
    if (!rtReady || (rt.started && f == rt.frame)) return;
    int h = on("rt_half");
    double t = now_ms();
    if (!rt.started || f != rt.frame + 1u || t - rt.time > 100.0 ||
        rt.pending || h != rt.half)
        rt.have = rt.missed = 0;
    rt.half = h;
    rt.started = 1; rt.frame = f; rt.time = t;
    rt.pending = rt.rest = 0;
}
static void rtMyAnimate(BYTE *self) {
    rtFrame();
    { int was = tlasEnter(rt.half ? (rt.have && !rt.missed) : -1); rtAnimate(self); tlasLeave(was); }
}
static void rtMyUpdate(BYTE *self) {
    rtFrame();
    rtUpdate(self);  /* always advance the origin, scroll and publish matrices */
}
static int rtStable(BYTE *self) {
    BYTE *res = RT_PTR(0x27c1820);
    const float *eye = (const float *)(base + 0x27c0560);
    const float *dir = (const float *)(base + 0x27c0570);
    float d2 = 0, dot = 0;
    int same = rt.have && rt.renderer == self && rt.resources == res &&
        !memcmp(rt.grid, base + 0x27c3610, 12) &&
        !memcmp(rt.origin, base + 0x164feb0, 12) &&
        !memcmp(rt.spacing, base + 0x164fee0, 12);
    if (!res || self != base + 0x27bffc0) return 0;
    for (int i = 0; i < 5; ++i) {
        BYTE *tex = *(BYTE **)(res + 0xa08 + i * 8);
        void *view = tex ? *(void **)(tex + 0x40) : NULL;
        if (!view || view != rt.views[i]) same = 0;
        rt.views[i] = view;
    }
    for (int i = 0; i < 3; ++i) {
        float delta = eye[i] - rt.eye[i];
        d2 += delta * delta; dot += dir[i] * rt.dir[i];
    }
    memcpy(rt.eye, eye, 12); memcpy(rt.dir, dir, 12);
    memcpy(rt.grid, base + 0x27c3610, 12);
    memcpy(rt.origin, base + 0x164feb0, 12);
    memcpy(rt.spacing, base + 0x164fee0, 12);
    rt.renderer = self; rt.resources = res;
    return same && d2 < 0.0625f && dot > 0.9986f && dot < 1.002f;
}
/* Validate complete records, never pattern-search pointer data. The engine's
 * NOP is one dword (40f270). Preserve matrices, constants and transitions.
 * 0x1f takes transient references on replay, balanced inside execute_commands.
 */
static int rtSpan(RtPass pass, BYTE *self, int count, int omit) {
    static const unsigned xy[8][2] = {
        {1,3564},{198,18},{198,18},{198,18},{198,3},{25,18},{396,3},{25,36}
    };
    unsigned *dispatches[8], n = 0;
    if (RT_POS > 0x3c00) rtKick();
    unsigned *buf = RT_BUF, start = RT_POS;
    pass(self);
    unsigned end = RT_POS;
    if (buf != RT_BUF || end < start || end >= 0x4000) return 0;
    for (unsigned i = start; i < end;) {
        unsigned *p = buf + i, len;
        switch (*p) {
        case 0x70000001: len = 1; break;
        case 0x7000001a: len = 18; break;
        case 0x7000001b: case 0x7000001e: case 0x70000030: len = 6; break;
        case 0x7000001f:
            len = 15;
            if (end-i < len || n >= (unsigned)count || p[11] != 1 ||
                p[12] != xy[n][0] || p[13] != xy[n][1] || p[14] != 1) return 0;
            dispatches[n++] = p;
            break;
        default: return 0;
        }
        if (len > end-i) return 0;
        i += len;
    }
    if (n != (unsigned)count) return 0;
    if (omit) for (unsigned j = 0; j < n; ++j)
        for (int k = 0; k < 15; ++k) dispatches[j][k] = 0x70000001u;
    return 1;
}
static void rtMismatch(void) {
    rt.failed = 1; rt.have = rt.missed = rt.rest = rt.pending = 0;
    say("rt_half: off from here on, the command list is not what was expected");
}
/* Match e41284, vector ID 60. No global cvar modification. */
static void rtRate(const float v[4]) {
    if (RT_POS + 7 >= 0x4000) rtKick();
    unsigned pos = RT_POS, *p = RT_BUF + pos;
    p[0] = 0x7000001b; p[1] = 0x3c;
    memcpy(p + 2, v, 16);
    RT_POS = pos + 6;
}
static void rtMyTrace(BYTE *self) {
    if (!rtReady || !rt.started || rt.failed || !rt.half ||
        rt.frame != RT_I(0x16f95dc) || rt.pending || !RT_I(0x164fca8) ||
        !RT_I(0x164fcd8) || RT_I(0x164fd68) || RT_I(0x164fd98) || RT_I(0x164fe88)) {
        rt.have = rt.missed = rt.pending = rt.rest = 0;
        rtTrace(self);
        return;
    }
    int stable = rtStable(self);
    rt.rest = stable && !rt.missed && !(on("even_frames") && rt.frame & 1); /* trace in the frames in which the light rests */
    rt.pending = 1;
    if (!rtSpan(rtTrace, self, 1, rt.rest)) rtMismatch();
}
static void rtMyProcess(BYTE *self) {
    if (!rtReady || !rt.pending || rt.failed) { rtProcess(self); return; }
    rt.pending = 0;
    float orig[4], adjusted[4];
    int compensate = !rt.rest && rt.missed && rt.half;
    if (compensate) {
        memcpy(orig, base + 0x164ff48, 4);
        memcpy(orig + 1, base + 0x164ffd8, 4);
        memcpy(orig + 2, base + 0x1650008, 4);
        memcpy(orig + 3, base + 0x16500c8, 4);
        memcpy(adjusted, orig, 16);
        adjusted[0] *= adjusted[0];
        rtRate(adjusted);
    }
    int ok = rtSpan(rtProcess, self, 8, rt.rest);
    if (compensate) rtRate(orig);
    if (!ok) { rtMismatch(); return; }
    rt.have = 1; rt.missed = rt.rest;
}
/* A call (e8) or jump (e9) to exactly there? */
/* ---- pace ----
 * The engine's clock ticks once per frame, whenever the main thread gets there: early after a light frame, late after a heavy one, and everything that moves
 * jumps by that much. The main thread waits for others later in the frame anyway, so a frame that comes too early spends that time here, before the clock is read. */
static void (*real_clock)(BYTE *);
static void my_clock(BYTE *clock) {
    static double last, usual; static HANDLE timer; double t = now_ms(), d = t - last, until, p = amount("pace");
    if (p > 0 && p < 100 && usual > 0 && usual < 40 && d < usual && (timer || (timer = CreateWaitableTimerExA(NULL, NULL, 2 /* high resolution */, TIMER_ALL_ACCESS)))) {
        until = last + usual * p / 100; if (until > t + 4) until = t + 4;
        while ((d = until - now_ms()) > 0) if (d > .7) { LARGE_INTEGER w; w.QuadPart = -(LONGLONG)((d - .5) * 10000); if (!SetWaitableTimer(timer, &w, 0, NULL, NULL, 0)) break; WaitForSingleObject(timer, 10); } else YieldProcessor();
        t = now_ms();
    }
    d = t - last; last = t;
    if (d < 100) { if (usual <= 0) usual = d; if (d > usual * 1.5) d = usual * 1.5; usual += (d - usual) / 32; } /* the usual time of a frame, slowly */
    real_clock(clock);
}

static int goes(const BYTE *at, BYTE how, const BYTE *to) { INT32 rel; memcpy(&rel, at + 1, 4); return *at == how && at + 5 + rel == to; }
static void install_probes(void) {
    static const struct { DWORD rva; int len; const char *bytes; void *hook, *real; } h[] = {
        {0xdc1290,9,"\x40\x55\x53\x57\x48\x8d\x6c\x24\x80",(void *)rtMyAnimate,&rtAnimate},
        {0xe3fc10,9,"\x40\x53\x48\x81\xec\x80\x00\x00\x00",(void *)rtMyUpdate,&rtUpdate},
        {0xe40040,8,"\x48\x8b\xc4\x53\x48\x83\xec\x70",(void *)rtMyTrace,&rtTrace},
        {0xe40450,8,"\x48\x8b\xc4\x53\x48\x83\xec\x70",(void *)rtMyProcess,&rtProcess}
    };
    if (memcmp(base+0xd71f70,"\x40\x57\x48\x83\xec\x20",6) ||
        !goes(base+0xe21c21,0xe8,base+0xe3fc10) ||
        !goes(base+0xe21c61,0xe9,base+0xe40040) ||
        !goes(base+0xe1ea89,0xe8,base+0xe40450) ||
        memcmp(base+0xe41284,"\xc7\x04\x91\x1b\x00\x00\x70\xc7\x44\x91\x04\x3c\x00\x00\x00",15)) {
        say("rt_half: NOT active, the code is not what was expected"); return;
    }
    for (int i=0; i<4; ++i)
        if (memcmp(base+h[i].rva,h[i].bytes,h[i].len)) {
            say("rt_half: NOT active, the code at %lx is not what was expected",h[i].rva); return;
        }
    for (int i=0; i<4; ++i)
        if (!detour("+rt_half",base+h[i].rva,h[i].bytes,h[i].len,h[i].hook,h[i].real)) return;
    InterlockedExchange(&rtReady,1);
}

static void install(void) {
    static const struct { DWORD at; int len; const char *code; void *mine, *real; } hooks[] = {
        {0xe2b170, 6, "\x40\x55\x53\x57\x41\x57", (void *)my_filter, &real_filter},
        {0xe2aba0, 7, "\x40\x55\x57\x41\x56\x41\x57", (void *)my_filter_fwd, &real_filter_fwd},
        {0xe2a1e0, 11, "\x40\x53\x41\x56\x48\x81\xec\xf8\x00\x00\x00", (void *)my_draw, &real_draw},
        {0xe2d740, 5, "\x48\x89\x5c\x24\x18", (void *)my_prepare, &real_prepare},
        {0xe2db60, 7, "\x48\x8b\xc4\x48\x89\x58\x08", (void *)my_spawn, &real_spawn}};
    HMODULE game = GetModuleHandleA(NULL); IMAGE_NT_HEADERS *nt;
    base = (BYTE *)game; nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)game)->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != BUILD) { say("NOT active, the game was updated: run fps install again"); return; }
    install_grass();
    detour("+fog_half", base + 0xe0dc00, "\x48\x8b\xc4\x88\x50\x10", 6, (void *)my_fog, &of_real_fog);
    patch("engine_tsr", base + 0xdce53c, "\x74\x07\xe8", "\xeb\x07\xe8", 3); /* je -> jmp: past DLSS, as when the card has none */
    install_probes();
#ifndef TENX_LAB
    if (amount("pace") > 0) /* switched off, the clock stays as the game has it */
#endif
    detour("+pace", base + 0x5d6420, "\x48\x89\x5c\x24\x10", 5, (void *)my_clock, &real_clock);
    for (int i = 0; i < 5; i++) if (memcmp(base + hooks[i].at, hooks[i].code, hooks[i].len)) { say("sun_shadow: NOT active, the code is not what was expected"); return; }
    if (memcmp(base + 0x40f315, "\xff\x90\x80\x01\x00\x00", 6)) { say("sun_shadow: NOT active, the code is not what was expected"); return; }
    /* The hooks stay in place ('+') and ask the key once per frame, so that no frame is half old and half new. */
    if (!clear_call(base + 0x40f315)) return;
    for (int i = 0; i < 5; i++) detour("+sun_shadow", base + hooks[i].at, hooks[i].code, hooks[i].len, hooks[i].mine, hooks[i].real);
}
