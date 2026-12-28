/* The lab keeps the game running at full speed while another window is in front, so that the user can go on using the PC. Three things slow a
 * game down there: it pauses itself when Windows tells it "you are not in front any more", it asks Windows who is in front, and Windows 11 puts
 * covered programs on the slow cores. All three are answered here, only while the lab is in the game. While the game really is behind, it cannot
 * catch the mouse and sees no keys. Exclusive fullscreen is out of reach: Windows itself minimizes such a game. */
#pragma once

static HWND kept; static WNDPROC kept_proc; static int behind_on, kept_wide;
static int really_away(void) {
    DWORD who = 0; HWND f = GetForegroundWindow();
    if (f) GetWindowThreadProcessId(f, &who);
    return who != GetCurrentProcessId();
}
static HWND WINAPI b_front(void) { HWND f = GetForegroundWindow(); return kept && really_away() ? kept : f; }
static HWND WINAPI b_active(void) { HWND f = GetActiveWindow(); return !f && kept && really_away() ? kept : f; }
static HWND WINAPI b_focus(void) { HWND f = GetFocus(); return !f && kept && really_away() ? kept : f; }
static BOOL WINAPI b_iconic(HWND w) { return w == kept ? FALSE : IsIconic(w); }
static BOOL WINAPI b_clip(const RECT *r) { return r && really_away() ? TRUE : ClipCursor(r); }
static BOOL WINAPI b_place(int x, int y) { return really_away() ? TRUE : SetCursorPos(x, y); }
static BOOL WINAPI b_where(POINT *p) { static POINT last; BOOL r; if (really_away()) { *p = last; return TRUE; } r = GetCursorPos(p); if (r) last = *p; return r; }
static SHORT WINAPI b_key(int k) { return really_away() ? 0 : GetAsyncKeyState(k); }

static LRESULT CALLBACK kept_window(HWND w, UINT m, WPARAM a, LPARAM b) {
    int lost = (m == WM_ACTIVATEAPP && !a) || (m == WM_ACTIVATE && LOWORD(a) == WA_INACTIVE) || m == WM_KILLFOCUS || (m == WM_NCACTIVATE && !a);
    if (lost && behind_on) {
        ClipCursor(NULL); ReleaseCapture(); /* the game would have let go of the mouse now */
        return kept_wide ? DefWindowProcW(w, m, a, b) : DefWindowProcA(w, m, a, b);
    }
    return kept_wide ? CallWindowProcW(kept_proc, w, m, a, b) : CallWindowProcA(kept_proc, w, m, a, b);
}

static BOOL CALLBACK biggest(HWND w, LPARAM to) {
    DWORD who; RECT r; LONG *best = (LONG *)to, size;
    GetWindowThreadProcessId(w, &who);
    if (who != GetCurrentProcessId() || !IsWindowVisible(w) || !GetClientRect(w, &r)) return TRUE;
    size = r.right * r.bottom;
    if (size > *best) { *best = size; kept = w; }
    return TRUE;
}
static void behind_doors(void) { /* the exe and the game's own DLLs. Some games fill their import table again while starting, so this is done more than once */
    static const struct { const char *name; void *mine; } h[] = {{"GetForegroundWindow", (void *)b_front}, {"GetActiveWindow", (void *)b_active}, {"GetFocus", (void *)b_focus}, {"IsIconic", (void *)b_iconic},
        {"ClipCursor", (void *)b_clip}, {"SetCursorPos", (void *)b_place}, {"GetCursorPos", (void *)b_where}, {"GetAsyncKeyState", (void *)b_key}};
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE, GetCurrentProcessId()); MODULEENTRY32 e; char home[MAX_PATH], self[MAX_PATH], *cut; HMODULE me = NULL;
    e.dwSize = sizeof e;
    GetModuleFileNameA(NULL, home, sizeof home);
    if ((cut = strrchr(home, '\\'))) cut[1] = 0;
    GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (char *)behind_doors, &me);
    if (snap != INVALID_HANDLE_VALUE && Module32First(snap, &e)) do {
        GetModuleFileNameA(e.hModule, self, sizeof self);
        if (e.hModule == me || _strnicmp(self, home, strlen(home))) continue;
        for (int i = 0; i < (int)(sizeof h / sizeof *h); i++) hook_import(e.hModule, "USER32.dll", h[i].name, h[i].mine);
    } while (Module32Next(snap, &e));
    if (snap != INVALID_HANDLE_VALUE) CloseHandle(snap);
}
static void full_power(void) { /* PROCESS_POWER_THROTTLING: "never" for the slow cores (1) and for the coarse clock (4) */
    struct { ULONG version, control, state; } p = {1, 1 | 4, 0};
    BOOL(WINAPI *set)(HANDLE, int, void *, DWORD) = (void *)GetProcAddress(GetModuleHandleA("kernel32.dll"), "SetProcessInformation");
    if (set && !set(GetCurrentProcess(), 4, &p, sizeof p)) { p.control = 1; set(GetCurrentProcess(), 4, &p, sizeof p); }
}
/* Once a second, from the lab's own thread. Returns 1 when it has just taken care of a window. */
static int behind_step(LONG frames) {
    static int turn; LONG best = 0;
    if (!behind_on || frames < 30) return 0;
    if (turn++ % 5 == 0) behind_doors();
    if (kept && IsWindow(kept)) return 0;
    kept = NULL; EnumWindows(biggest, (LPARAM)&best);
    if (!kept) return 0;
    kept_wide = IsWindowUnicode(kept);
    kept_proc = (WNDPROC)(kept_wide ? GetWindowLongPtrW(kept, GWLP_WNDPROC) : GetWindowLongPtrA(kept, GWLP_WNDPROC));
    if (!(kept_wide ? SetWindowLongPtrW(kept, GWLP_WNDPROC, (LONG_PTR)kept_window) : SetWindowLongPtrA(kept, GWLP_WNDPROC, (LONG_PTR)kept_window))) { kept = NULL; return 0; }
    if (really_away()) { SendMessageTimeoutA(kept, WM_ACTIVATEAPP, TRUE, 0, SMTO_ABORTIFHUNG, 500, NULL); SendMessageTimeoutA(kept, WM_ACTIVATE, WA_ACTIVE, 0, SMTO_ABORTIFHUNG, 500, NULL); } /* it may have paused already */
    return 1;
}
