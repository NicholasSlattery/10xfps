/* game: metroexodus.exe
 * ini: ; 2 = the most speed, 1 = careful (everything within 15 m is redrawn every frame), 0 = off. Off until you have measured it yourself
 * ini: sun_shadow=0
 *
 * ---- Metro Exodus Enhanced Edition: the far zones of the sun shadow take turns ----
 * The engine draws the landscape into a 4096 x 4096 shadow sheet with four zones (0 to 5, 15, 45 and 300 m) and does all four again
 * every frame. That is the most expensive step of the frame outdoors, and far shadows hardly change between two frames. Here a frame
 * draws some of the zones and keeps the others: their depth stays in the sheet and is read with the matrix it was drawn with, so a
 * shadow that is three frames old is still in the right place. After a fast turn, a jump or a loading screen all zones are drawn again. */
#include <math.h>

#define BUILD 0x6a9047de     /* the exe's time stamp; every address below belongs to it */
#define SLICE 0xb0           /* a zone's data: +0x14 its rectangle, +0x30 its matrices */
#define CASTERS 0x250        /* a zone's lists: +0x530 and +0x534 "still busy", +0x554 number of see-through things */
#define MARK 0x2a5c0000u
static const BYTE plans[3][4] = {{0, 0, 0, 0}, {8, 4, 8, 12}, {12, 10, 12, 6}}; /* zones that rest in each of four frames, as bits */
static BYTE *base;
static BYTE keep[4][SLICE]; static float seen_at[4][3], seen_dir[4][3]; static int good[4], resting, turn; static double last_ms;

typedef void (*Zone)(BYTE *, int); typedef void (*Self)(BYTE *); typedef void (*Flush)(void *);
static Zone real_spawn, real_filter, real_filter_fwd, real_draw; static Self real_prepare;
typedef void (*ClearColour)(void *list, size_t view, const float *colour, UINT n, const RECT *r);

static int rests(int zone) { return resting >> zone & 1; }

/* Works out a zone's matrices and starts looking for what casts a shadow there. Called for 3, 2, 1, 0: the first call decides. */
static void my_spawn(BYTE *sun, int zone) {
    if (zone == 3) {
        const float *at = (float *)(base + 0x27c0560), *dir = (float *)(base + 0x27c0570); double t = now_ms(); int level = on("sun_shadow");
        int plan = *(int *)(base + 0x164f2e0) || level < 1 || level > 2 ? 0 : plans[level][turn++ & 3]; /* r_sun_4vp draws all zones at once: leave it alone */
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
        const int *r = (int *)(sun + zone * SLICE + 0x14); static int said;
        memcpy(keep[zone], sun + zone * SLICE, SLICE);
        good[zone] = r[2] > r[0] && r[3] > r[1] && r[2] <= 16384 && r[3] <= 16384;
        if (said < 4) { said++; say("sun_shadow: zone %d is %d,%d to %d,%d", zone, r[0], r[1], r[2], r[3]); }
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
        for (int z = 0; z < 4; z++) if (!rests(z)) memcpy(c + 1 + 4 * n++, keep[z] + 0x14, 16);
        c[0] = n; *pos += 1 + 4 * n;
    }
}
static void my_clear(void *list, size_t view, const float *colour, UINT n, const RECT *r) {
    static const float none[4]; unsigned mark; RECT part[4]; ClearColour real = (ClearColour)(*(void ***)list)[0x180 / 8];
    memcpy(&mark, colour, 4);
    if ((mark & ~15u) != MARK) { real(list, view, colour, n, r); return; }
    for (int z = 0; z < 4; z++) if (!(mark >> z & 1)) { memcpy(&part[n], keep[z] + 0x14, sizeof *part); n++; }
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

static void install(void) {
    static const struct { DWORD at; int len; const char *code; void *mine, *real; } hooks[] = {
        {0xe2b170, 6, "\x40\x55\x53\x57\x41\x57", (void *)my_filter, &real_filter},
        {0xe2aba0, 7, "\x40\x55\x57\x41\x56\x41\x57", (void *)my_filter_fwd, &real_filter_fwd},
        {0xe2a1e0, 11, "\x40\x53\x41\x56\x48\x81\xec\xf8\x00\x00\x00", (void *)my_draw, &real_draw},
        {0xe2d740, 5, "\x48\x89\x5c\x24\x18", (void *)my_prepare, &real_prepare},
        {0xe2db60, 7, "\x48\x8b\xc4\x48\x89\x58\x08", (void *)my_spawn, &real_spawn}};
    HMODULE game = GetModuleHandleA(NULL); IMAGE_NT_HEADERS *nt;
    base = (BYTE *)game; nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)game)->e_lfanew);
#ifndef TENX_LAB
    if (!on("sun_shadow")) { say("sun_shadow: off"); return; }
#endif
    if (nt->FileHeader.TimeDateStamp != BUILD) { say("sun_shadow: NOT active, another version of the game"); return; }
    for (int i = 0; i < 5; i++) if (memcmp(base + hooks[i].at, hooks[i].code, hooks[i].len)) { say("sun_shadow: NOT active, the code is not what was expected"); return; }
    if (memcmp(base + 0x40f315, "\xff\x90\x80\x01\x00\x00", 6)) { say("sun_shadow: NOT active, the code is not what was expected"); return; }
    /* The hooks stay in place ('+') and ask the key once per frame, so that no frame is half old and half new. */
    if (!clear_call(base + 0x40f315)) return;
    for (int i = 0; i < 5; i++) detour("+sun_shadow", base + hooks[i].at, hooks[i].code, hooks[i].len, hooks[i].mine, hooks[i].real);
}
