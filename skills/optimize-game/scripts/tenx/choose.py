"""Before the work: what is there already for this game, how does this PC differ from the one it was measured on, and what does the user want?

A result belongs to a PC. Somebody with another card, a smaller screen or a Steam Deck can still start from it, if they are told what will probably carry
over and what will not. Nothing in here predicts a number."""
from __future__ import annotations

import re
from pathlib import Path

from . import Fail, changes, kb, ready

KEYS = ("gpu", "vram", "cpu", "cores", "screen", "hz", "os", "laptop", "watts")
QUALITY = ("low", "medium", "high", "ultra", "as it is")
STARTS = {"finished": "use what others already made, see that it works, stop there",
          "tuned": "start from what others made, then look for what this very machine gains most from",
          "own": "leave it aside and look for something new"}


# --- machines --------------------------------------------------------------------------------------------------------

def short(gpu: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"NVIDIA|GeForce|\bAMD\b|Intel(?:\(R\))?|\(TM\)|\(R\)|\bGraphics\b|\bGPU\b", "", gpu or "", flags=re.I)).strip() or (gpu or "").strip()


def vendor(gpu: str) -> str:
    return next((v for v, pat in (("nvidia", r"nvidia|geforce|\b[rg]tx\b"), ("amd", r"\bamd\b|radeon|\brx\s*\d|van\s?gogh"), ("intel", r"intel|\barc\b|iris|\buhd\b")) if re.search(pat, gpu or "", re.I)), "")


def rays(gpu: str) -> str:
    """Can it trace rays in hardware? By its name, so only what is certain."""
    if re.search(r"\bRTX\b|\bRX\s*[679]\d{3}|\bArc\b|RDNA\s*[234]|van\s?gogh", gpu or "", re.I):
        return "yes"
    return "no" if re.search(r"\bGTX\s*\d|\bRX\s*[45]\d{2}\b|\bRX\s*5\d{3}\b|\bUHD\b", gpu or "", re.I) else ""


def _main_gpu(names: list[str]) -> str:
    """The one games should run on."""
    return next((n for n in names if re.search(r"nvidia|geforce|radeon.* rx|\barc\b", n, re.I)), names[0] if names else "")


def machine(hw: dict, size: list[dict] | None = None) -> dict:
    """This PC in a few words. `size`: what the game is set to, otherwise the screen's own."""
    names = [g.get("name") or "" for g in hw.get("gpus", [])]
    gpu = _main_gpu(names)
    mb = (hw.get("nvidia") or {}).get("memory.total") if vendor(gpu) == "nvidia" else next((g.get("vram_mb") for g in hw["gpus"] if g.get("name") == gpu), None) if names else None
    d = (hw.get("displays") or [None])[0]
    w = size[0] if size else {"w": d["native"][0], "h": d["native"][1]} if d else None
    out = {"gpu": gpu, "vram": f"{_num(mb) / 1024:.0f}" if _num(mb) >= 1024 else "", "cpu": re.sub(r"\(R\)|\(TM\)", "", hw.get("cpu") or ""), "cores": str(hw.get("cores") or ""),
           "screen": f"{w['w']}x{w['h']}" if w else "", "hz": str(d["max_hz"]) if d else "", "os": "windows" if "windows" in (hw.get("os") or "").lower() else "linux",
           "laptop": "yes" if hw.get("battery") else "no"}
    if (dev := next((n for n in devices() if hw.get("product") and hw["product"] in n.get("products", [])), None)):
        out.update(_of(dev))
    return {k: v for k, v in out.items() if v}


def devices() -> list[dict]:
    return [n for n in kb.load() if n.get("kind") == "device"]


def _of(note: dict) -> dict:
    return {**{k: note[k] for k in (*KEYS, "handheld", "shared") if note.get(k)}, "name": note["title"], "id": note["id"]}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def target(text: str) -> dict:
    """The machine the game is optimized FOR, if it is another one: a name from knowledge/devices, or gpu=..., vram=..., screen=1920x1080, hz=144."""
    for n in devices():
        if _slug(text) in (n["id"], *map(_slug, n.get("names", []))):
            return _of(n)
    out = {}
    for part in text.split(",") if "=" in text else ():
        k, _, v = (x.strip() for x in part.partition("="))
        if k not in KEYS or not v or (k == "screen" and not pixels({"screen": v})):
            raise Fail(f"{part.strip()!r}: write key=value, with one of {', '.join(KEYS)}; screen=1920x1080.")
        out[k] = v
    if "gpu" not in out:
        raise Fail(f"I do not know {text!r}. Known: {', '.join(n['id'] for n in devices())}. Any other machine: --for \"gpu=Radeon RX 6600, vram=8, cpu=Ryzen 5 5600, cores=6, screen=1920x1080, hz=144\" (only gpu is a must; ask the user for it).")
    return {"os": "windows", **out, "name": short(out["gpu"]) + (f", {out['screen']}" if out.get("screen") else ""), "id": _slug(short(out["gpu"]) + " " + out.get("screen", ""))}


def describe(m: dict) -> str:
    parts = [m.get("name", "") if m.get("handheld") else "", short(m.get("gpu", "")) or "unknown graphics card",
             f"{m['vram']} GB video memory" + (" (shared with the processor)" if m.get("shared") else "") if m.get("vram") else "", m.get("cpu", ""),
             f"{m['cores']} cores" if m.get("cores") else "", m.get("screen", "") + (f" at up to {m['hz']} Hz" if m.get("hz") else ""), "laptop" if m.get("laptop") == "yes" else "", "Linux (Proton)" if m.get("os") == "linux" else ""]
    return ", ".join(p for p in parts if p)


def _num(x) -> float:
    m = re.match(r"\s*(\d+(?:\.\d+)?)", str(x or ""))
    return float(m[1]) if m else 0.0


def pixels(m: dict) -> int:
    w = re.match(r"(\d+)x(\d+)$", m.get("screen", ""))
    return int(w[1]) * int(w[2]) if w else 0


def differences(there: dict, here: dict) -> list[str]:
    """What is different here, and what that does to a result from there. Only what follows from how frames are made; no numbers are guessed."""
    L, a, b = [], there, here
    ga, gb, va, vb = short(a.get("gpu", "")), short(b.get("gpu", "")), vendor(a.get("gpu", "")), vendor(b.get("gpu", ""))
    if va and vb and va != vb:
        L.append(f"Graphics card of another maker ({gb}, not {ga}): the same step costs something else, and DLSS exists on one side only. Take the changes from there, not the numbers.")
    elif ga.lower() != gb.lower() and ga and gb:
        L.append(f"Another graphics card ({gb}, not {ga}): the order of what is dear may be another one.")
    if rays(b.get("gpu", "")) == "no" and rays(a.get("gpu", "")) == "yes":
        L.append(f"{gb} has no ray tracing hardware: changes to ray tracing give nothing here, and a game that insists on it does not start.")
    if b.get("shared"):
        L.append(f"{b.get('vram', 'All')} GB of memory for processor and graphics together, and one path to it: less traffic on one side helps the other.")
    elif _num(a.get("vram")) and _num(b.get("vram")) and abs(_num(a["vram"]) - _num(b["vram"])) >= 1.5:
        L.append(f"{b['vram']} GB of video memory instead of {a['vram']}: " + ("textures may not fit, and that hitches. Watch it first (`fps watch`)." if _num(b["vram"]) < _num(a["vram"]) else "more room for textures."))
    pa, pb = pixels(a), pixels(b)
    if pa and pb and not 0.9 < pb / pa < 1.1:
        L.append(f"{b['screen']} instead of {a['screen']}, {pb / pa:.0%} of the pixels: " + ("what is paid per pixel (light, reflections, upscaler, post effects) weighs less; shadow maps, triangles and the processor weigh more."
                 if pb < pa else "what is paid per pixel (light, reflections, upscaler, post effects) weighs more, so cures for it should give more."))
    if _num(a.get("cores")) and _num(b.get("cores")) and _num(b["cores"]) <= 0.7 * _num(a["cores"]):
        L.append(f"{b['cores']} processor cores instead of {a['cores']}: the processor may be the limit here. Changes that gave nothing there because the graphics card was the limit deserve another try.")
    if b.get("handheld"):
        L.append(f"A handheld with {b.get('watts', 'few')} W for processor and graphics together: a millisecond saved on one side leaves power for the other, and for the battery.")
    elif a.get("laptop") == "yes" and b.get("laptop") == "no":
        L.append("A desktop, not a laptop: more power and cooling, so the processor becomes the limit earlier.")
    elif a.get("laptop") == "no" and b.get("laptop") == "yes":
        L.append("A laptop, not a desktop: power and heat are often the limit, and the charger has to be in.")
    if b.get("os") == "linux" and a.get("os") != "linux":
        L.append("Linux with Proton: Direct3D is translated to Vulkan, so the driver's share is another one, and a patch DLL needs a launch option to be loaded.")
    if _num(b.get("hz")) >= 1.3 * _num(a.get("hz")) > 0:
        L.append(f"A {b['hz']} Hz screen, {a['hz']} Hz there: more frames to fill, and the processor has to keep up with that.")
    return L


# --- results from other machines -------------------------------------------------------------------------------------

def results(game_ids: set[str]) -> list[dict]:
    return [n for n in kb.load() if n.get("kind") == "result" and n.get("game") in game_ids]


def distance(a: dict, b: dict) -> float:
    """How far apart are two machines? Only to put the most similar one first."""
    ga, gb = short(a.get("gpu", "")).lower(), short(b.get("gpu", "")).lower()
    d = 0.0 if ga == gb else 3.0 if vendor(ga) == vendor(gb) else 5.0
    d += 2.0 * (a.get("os") != b.get("os")) + 1.0 * (a.get("laptop") != b.get("laptop")) + 2.0 * (bool(a.get("handheld")) != bool(b.get("handheld")))
    for x, y in ((pixels(a), pixels(b)), (_num(a.get("vram")), _num(b.get("vram"))), (_num(a.get("cores")), _num(b.get("cores")))):
        if x and y:
            d += min(2.0, max(x, y) / min(x, y) - 1)
    return d


def result_line(r: dict) -> str:
    before, after = _num(r["before"]), _num(r["after"])
    low = f", 1% low {r['low1_before']} to {r['low1_after']}" if r.get("low1_after") else ""
    return (f"{r['what']}: {before:g} to {after:g} fps ({after / before - 1:+.0%}){low}, {r['runs']} runs a side ({r['evidence']}). {r['settings']}. On: {describe(r)}. Scene: {r['scene']}"
            + (f". A TRADE: {r['trade']}" if r.get("trade") else ""))


# --- what the notes say about other machines -------------------------------------------------------------------------

OP = re.compile(r"(vendor|vram|cores|hz|os|handheld|laptop|rays|screen|limit)\s*(!=|<=|>=|=|<|>)\s*(\S+)$")


def holds(rule: str, m: dict) -> bool | None:
    """'vendor!=nvidia', 'vram<8', 'screen<2560x1440', 'limit=cpu', several with +. None: nobody knows that yet."""
    known: bool | None = True
    for part in rule.split("+"):
        k = OP.match(part.strip())
        if not k:
            raise Fail(f"cannot read the condition {part.strip()!r}")
        key, op, want = k.groups()
        if key == "screen":
            have, want = pixels(m), pixels({"screen": want})
        elif key in ("vram", "cores", "hz"):
            have, want = _num(m.get(key)), _num(want)
        else:
            if op not in ("=", "!="):
                raise Fail(f"{key} can only be = or !=")
            have = {"vendor": vendor(m.get("gpu", "")), "rays": rays(m.get("gpu", ""))}.get(key, m.get(key) or ("no" if key in ("handheld", "laptop") else ""))
        if not want:
            raise Fail(f"cannot read the condition {part.strip()!r}")
        if not have:
            known = None
        elif not {"=": lambda: have == want, "!=": lambda: have != want, "<": lambda: have < want, ">": lambda: have > want, "<=": lambda: have <= want, ">=": lambda: have >= want}[op]():
            return False
    return known


def hints(note: dict) -> list[tuple[str, str]]:
    """The lines under '## On another PC' of a game note: '- if <condition>: what to do there'."""
    part = re.search(r"(?ms)^## On another PC\n(.*?)(?=^## |\Z)", note["body"])
    return [(m[1].strip(), re.sub(r"\s+", " ", m[2]).strip()) for m in re.finditer(r"(?ms)^- if ([^:\n]+): (.+?)(?=^- |\Z)", part[1])] if part else []


# --- the choice ------------------------------------------------------------------------------------------------------

def look(name: str, exe: str | None, anticheat: list[str], found: dict, here: dict, wanted: dict | None = None, limit: str = "") -> dict:
    """Everything the question to the user needs."""
    m = {**(wanted or here), **({"limit": limit} if limit and not wanted else {})}
    notes = found["games"]
    inside = {c["name"] for c in changes.history() if c["game"] == name and not c["undone"]}
    patches = [{**p, "version": ready.version(p, exe), "installed": p["name"] in inside} for p in ([] if anticheat else ready.fits(exe))]
    there = sorted(results({n["id"] for n in notes}), key=lambda r: (bool(r.get("trade")), distance(r, m)))
    made = [n["id"] for n in found["fixes"] if re.search(r"appid:|exe:|dll:", n["matched"]) and n["visuals"] == "same" and n["win"] not in ("none", "low")]
    all_ = [x for n in notes for x in (n, *(kb.parse(Path(h["path"])) for h in n["hides"]))]  # the user's own note must not hide what came in later
    maybe = [(rule, t, holds(rule, m)) for rule, t in dict.fromkeys(h for n in all_ for h in hints(n))]
    return {"game": name, "here": here, "for": wanted, "patches": patches, "results": there, "notes": [n["id"] for n in notes], "fixes": made, "differences": differences(there[0], m) if there else [],
            "hints": [t for _, t, yes in maybe if yes], "if_so": [(r, t) for r, t, yes in maybe if yes is None], "something": bool(patches or there or made)}


def text(o: dict, me: str, arg: str, device: str = "") -> str:
    m, L = o["for"] or o["here"], [f"# {o['game']}: what is there, and what to ask", "", f"This PC: {describe(o['here'])}"]
    if o["for"]:
        L.append(f"Optimized for: {describe(o['for'])}")
    L += ["", "## Already there"]
    for p in o["patches"]:
        fits = {"same": "it fits this version of the game", "moved": "measured on another version of the game, but all of its places were found in this one", "changed": "it does NOT fit this version of the game: `install` refuses it, but an agent can bring it up to date", "": "the version could not be checked"}[p["version"]] + (", and it is IN THE GAME ALREADY" if p["installed"] else "")
        L += [f"- A finished patch, {p['name']}: {fits}. Its parts:"] + [f"    {x['key']}: {x['what']} ({x['side']} side; alone there: {x['alone']})" for x in p["parts"]]
    L += [f"- {result_line(r)}" + ("" if i else "   <- the machine most like this one") for i, r in enumerate(o["results"][:4])]
    if o["fixes"]:
        L.append("- Known fixes for exactly this game or its libraries: " + ", ".join(o["fixes"]) + " (`fps scan` says how good the evidence is)")
    if not o["something"]:
        L.append("- Nothing yet. This would be the first result for this game" + (f". Read its note anyway: {', '.join(o['notes'])}" if o["notes"] else "."))
    if o["results"]:
        L += ["", "## What is different here"] + ([f"- {x}" for x in o["differences"]] or ["- Nothing that matters. The result from there is a fair guide, but only a measurement here is a result."])
    if o["hints"] or o["if_so"]:
        L += ["", "## What could give more on this machine (ideas, nobody measured them there)"] + [f"- {x}" for x in o["hints"]] + [f"- Only if it turns out that {r}: {t}" for r, t in o["if_so"]]
    q, n = ["", "## Ask the user this, in one message, in your own words. Leave out what they already said."], 1
    if o["something"]:
        best = "tuned" if o["differences"] or not o["patches"] or any(p["version"] == "changed" for p in o["patches"]) else "finished"
        q.append(f"{n}. There is something for this game already. Say in two sentences what it gave, on which machine, and the one or two differences above that matter most. Then:")
        for k, words in (("finished", "**Use it.** Minutes. What others made goes in, one look that it works, done."),
                         ("tuned", "**Use it, then tune it for this machine.** Hours. " + ("The ideas above come first." if o["hints"] or o["if_so"] else "Then look for what is dear here.")),
                         ("own", "**Look for something new.** Hours, with an open end. The note says what failed already, so nobody tries that again.")):
            q.append(f"   - {words}" + (" Recommend this one." if k == best else "") + f"   [--start {k}]")
        n += 1
    q.append(f"{n}. Which picture quality do they want to play at: low, medium, high, ultra, or as it is now? It is set before the first measurement, on both sides, so it never counts as a win.   [--quality ...]")
    q.append(f"{n + 1}. " + (f"It is for {o['for'].get('name')}: can they run something there and copy files over? Only a measurement there is a result." if o["for"] else
                              f"Is it for this PC, or for another one ({', '.join(d['title'] for d in devices())}, a friend's PC)?   [--for ...]"))
    q.append(f"{n + 2}. Where does it feel worst? And which frame rate would be enough? Without an answer it is what the screen can show: {m.get('hz', 'unknown')} Hz.   [--complaint ... --fps ...]")
    q.append(f"{n + 3}. How close must the picture stay? Byte for byte the same (exact); off by no more than the smallest step a pixel can store, which nobody can see (near, a little faster); looks the same to the eye (visual); or are small losses all right too (trade)?   [--fidelity exact|near|visual|trade]")
    q += ["", "Then:", f"  {me} goal \"{arg}\" --quality <...> --fidelity <...>" + (" --start <...>" if o["something"] else "") + (f" --for \"{device}\"" if device else "") + " --complaint \"<their words>\"",
          "They cannot answer now (asleep, away)? " + ("--start tuned " if o["something"] else "") + "--quality \"as it is\", and say in the first status that you chose that for them."]
    return "\n".join(L + q)
