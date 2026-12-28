"""Look for the one thing that is broken, instead of the hundred things that could be a little cheaper.

A price list finds what is expensive. It does not find what is wrong: UnhobbleX made Metro: Last Light up to 15 times faster in PhysX scenes
(its developer's test) because one library did on one core what many could do. No step of the price list says so. This lists where such a thing could sit."""
from __future__ import annotations

import re
from pathlib import Path

from . import pe, scan as scans

# file name -> what is known about its kind, and the bold thing to try. Strong: this very library has been the broken thing before
LIBRARIES = [
    (r"physxloader\.dll|physxcore.*\.dll|physxdevice.*\.dll", True, "PhysX 2: its effects run on one core", "run its tasks on all cores or put a newer build in (note unhobblex)"),
    (r"physx3?.*\.dll|nvcloth.*\.dll|apex_.*\.dll", False, "physics, cloth or destruction", "is `simulate` waited for on one thread? More workers, fewer sub-steps, or its result one frame later"),
    (r"(gfsdk_|nvhair).*\.dll", False, "NVIDIA GameWorks: closed effects, often far more triangles or samples than one can see", "cap what goes in, or put your own version of the effect in its place"),
    (r"nvngx_dlssd?\.dll|libxess\.dll|amd_fidelityfx.*\.dll|ffx_.*\.dll", False, "upscaler", "another version or another upscaler altogether: price it against this one, same input size"),
    (r"msvcr(71|80|90|100)\.dll|nedmalloc.*\.dll|smartheap.*\.dll", False, "an old memory manager with one lock for everybody", "send malloc and free to a modern one (mimalloc)"),
    (r"(mono|mono-2\.0.*|lua5?1?|luaplus.*|python\d*)\.dll", False, "scripts, run line by line or with an old garbage collector", "a compiling version (LuaJIT, newer Mono), or the three hottest scripts as native code"),
    (r"(fmod|fmodex.*|openal32|xaudio2_7|x3daudio.*|mss32)\.dll", False, "sound", "is it mixed on the main thread, or updated far more often than anyone hears?"),
    (r"d3dcompiler_\d+\.dll", False, "shaders compiled while playing", "build them once while loading, keep them on disk"),
]
LOCKS = re.compile(r"entercriticalsection|srwlock|heap|allocat|malloc|\bfree\b|spinlock|mutex|interlocked.*wait", re.I)
DEVICES = re.compile(r"xinput|deviceio|getrawinput|joyget|getfileattributes|createfile|querydirectory|regquery|regopen", re.I)
ONE_CORE, OTHERS = 0.75, 0.5


def _slug(x: str) -> str:
    return re.sub(r"[^a-z0-9.]+", " ", x.lower()).strip()[:50].strip()


def look(s: dict, profile: dict | None, fps: float | None) -> list[dict]:
    """Leads, the strong ones first. Each is a question with a test, not a finding."""
    out: list[dict] = []

    def lead(name, what, try_, strong):
        if not any(x["id"] == _slug(name) for x in out):
            out.append({"id": _slug(name), "what": what, "try": try_, "strong": strong})
    ms = 1000 / fps if fps else None

    def price(share):
        return f"{share * ms:.1f} ms of a {ms:.1f} ms frame" if ms else f"{share:.0%} of its time"
    if profile and profile["threads"]:
        busy = sorted(profile["threads"], key=lambda t: -t["cpu"])
        first, rest = busy[0], busy[1:]
        if first["cpu"] >= ONE_CORE and max((t["cpu"] for t in rest), default=0) <= OTHERS:
            top = next((n for n, x in first["total"] if x >= 0.1), first["total"][0][0] if first["total"] else "?")
            lead("one thread does it all", f"thread {first['name'] or first['id']} is {first['cpu']:.0%} busy, the next one {max((t['cpu'] for t in rest), default=0):.0%}. Largest part: {top}",
                 "--cure parallel: split its largest loop over all cores, or hand whole jobs to idle threads", True)
        for t in busy[:2]:
            if t["waits"] and t["waiting"] >= 0.25:
                name, x = t["waits"][0]
                if x >= 0.15:
                    who = re.sub(r"<[^<>]*>", "", re.sub(r"<[^<>]*>", "", name.split(" (in ")[0].split("!")[-1]))
                    lead(f"{'::'.join(who.split('::')[-2:])} waits", f"thread {t['name'] or t['id']}, one of the two busiest, stands still {t['waiting']:.0%} of the time, mostly in {name}: {price(x)}",
                         "--cure no-wait: who holds it up, and does it have to wait at all? Result one frame later, a finer lock, no Sleep", True)
            for kind, words in (("locks and memory", LOCKS), ("asking devices or files", DEVICES)):
                x = sum(v for n, v in t["self"] if words.search(n.split("!")[-1]))
                if x >= 0.05:
                    names = [n for n, _ in t["self"] if words.search(n.split("!")[-1])][:2]
                    lead(kind, f"{price(x)} on thread {t['name'] or t['id']}: {', '.join(names)}", "who calls it that often, and is the answer ever another one? Own allocator, remembered answers", True)
        own = (profile.get("exe") or "").lower()
        parts: dict = {}
        for n, x in busy[0]["self"]:
            m = re.split(r"[!+]", n)[0].lower()
            if m.endswith(".dll") and m != own and not re.match(r"(ntdll|kernel|win32u|user32|gdi|vcruntime|ucrt|msvc|d3d|dxgi|nvwgf|nvoglv|amdxx|atidxx|igd|patch-|combase|unknown)", m):
                parts[m] = parts.get(m, 0) + x
        for m, x in parts.items():
            if x >= 0.05:
                lead(m, f"this library alone takes {price(x)} on the busiest thread", "--cure replace: a newer or another library in its place, or its work on other cores", True)
        gpu = (profile.get("load") or {}).get("gpu", {}).get("busy")
        if gpu is not None and gpu < 85 and first["cpu"] < ONE_CORE:
            lead("nobody is busy", f"graphics card {gpu:.0f}% busy, busiest thread {first['cpu']:.0%}: everybody waits for somebody", "a cap, a Sleep, or processor and graphics card taking turns instead of working side by side", True)
    root = Path(s["path"])
    files = [(Path(rel).name, name) for rel, name in sorted(scans.listing(root)[0].real.items()) if rel.endswith(".dll")]
    for words, strong, what, try_ in LIBRARIES:
        if mine := {short: name for short, name in files if re.fullmatch(words, short)}:
            files = [x for x in files if x[0] not in mine]
            lead(next(iter(mine)), what + ": " + ", ".join(f"{short} {(pe.parse(root / name) or {}).get('version') or ''}".strip() for short, name in list(mine.items())[:4]), try_, strong)
    if apis := [a for a in ("d3d8", "ddraw", "d3d9", "opengl") if a in s.get("apis", [])]:
        lead(f"{apis[0]} driver", f"{apis[0]}: the driver does its work on one thread", "--cure replace: a translation to Vulkan (note dxvk)", False)
    return sorted(out, key=lambda x: not x["strong"])


def describe(leads: list[dict], profiled: bool) -> str:
    L = ["One broken thing beats twenty trimmed ones. These are places where such a thing could sit; each is a question, not a finding.", ""]
    for x in leads:
        L += [f" {'>' if x['strong'] else ' '} {x['id']}", f"     {x['what']}", f"     bold try: {x['try']}"]
    L += [] if leads else ["  Nothing stands out by itself."]
    L += [] if profiled else ["", "Without a profile this only sees files. Record the bad spot (`fps profile`), then run this again."]
    return "\n".join(L + ["", "> must be answered before the work may stop: --step \"hunt: <name>\" with a result, or --proof \"none:<what you looked at, and what you saw>\".",
                          "Then look past this list. What does this game do that no other game of its kind needs? What did somebody else's fix for this engine change? Which part is",
                          "ten years older than the rest? What would the developers have thrown out with one more year? Put your own lead in the books the same way."])
