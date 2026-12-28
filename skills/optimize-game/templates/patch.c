/* An engine patch for @GAME@, made with 10xfps.
 *
 * In the lab this file is built and swapped into the running game by itself (`fps lab try`), and its keys are flipped on and off inside one
 * run. `fps lab keep` turns it into a DLL of its own, which the game loads from its folder; delete that DLL to remove it.
 * Rules: check the expected bytes before every patch, one key per patch, one log line per patch, never touch files. The tools are in tenx.h. */
#define TENX_PATCH
#include "tenx.h"
#ifndef TENX_LAB
#include "exports.h" /* passes every call on to the real DLL this one stands in for */
#endif

/* ---- your patches ---- */

/* 1. Time the suspect, to prove the suspicion before writing a cure:
 *    static int (*real_thing)(int);
 *    static int my_thing(int x) { double t = now_ms(); int r = real_thing(x); t = now_ms() - t; if (t > 5) say("thing took %.1f ms", t); return r; }
 * 2. What if it were free? A key that leaves it out. If fps does not move, look elsewhere:
 *    static void my_update(void *self) { if (!on("no_update")) real_update(self); }
 * 3. The cure, for example every second frame:
 *    static void my_update(void *self) { static unsigned n; if (on("half_update") && n++ & 1) return; real_update(self); } */

static void install(void) {
    HMODULE game = GetModuleHandleA(NULL);
    (void)game;
    /*
    hook_import(game, "Some.dll", "Thing", my_thing);                                                       returns the original
    detour("half_update", (BYTE *)game + 0x1234, "\x48\x89\x5C\x24\x08", 5, my_update, &real_update);       a function of the game itself
    patch("skip_wait", find(game, "FF 15 ?? ?? ?? ?? 85 C0"), "\xFF\x15", "\x90\x90", 2);                   bytes; follows its key by itself
    */
}

/* ---------------------- */
