#!/usr/bin/env python3
"""fps: the 10xfps command line. Python 3.10+, no packages needed. Every command takes --json."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
if sys.version_info < (3, 10):
    sys.exit("10xfps needs Python 3.10 or newer.")

from tenx import (Fail, __version__, actions, bench, caps, changes, choose, compact, crash, display, door, dunia, dxil, games, github, goal, gpu, hands, hunt, hw, kb, lab, launch, ledger,  # noqa: E402
                  live, look, mods, patch, profile, ready, recipes, rewrite, ride, scan, scene, search, sensors, session, shader, storage, switch, wiki, win)
from tenx import next as todo  # noqa: E402

ME = f'python "{Path(__file__).resolve()}"'


def show_fix(n: dict) -> str:
    return (f"  {n['id']}: {n['title']}\n      win {n['win']} on {'/'.join(n['bottleneck']) if isinstance(n['bottleneck'], list) else n['bottleneck']}"
            f" | risk {n['risk']} | {n['evidence']} | picture {n['visuals']} | matched {n['matched']}")


def slim(found: dict) -> dict:
    return {k: [{x: v for x, v in n.items() if x != "body"} for n in ns] for k, ns in found.items()}


def ask_wiki(name, appid):
    """PCGamingWiki is a bonus: without network everything else still works."""
    try:
        return wiki.look(name, appid)
    except Fail:
        return None


def exe_of(s: dict) -> str:
    if not s["exe"]:
        raise Fail("No game exe found. Give the exe itself instead of the game's name.")
    return Path(s["exe"]).name


def installed(name: str) -> list[dict]:
    return [m for m in changes.history() if m["game"] == name and not m["undone"]]


def timer_fits(s: dict) -> bool:
    """Can the graphics timer read this game?"""
    return bool(patch.timer_for(s, s["bits"])) and not s["anticheat"]


def rungs(s: dict) -> tuple:
    return ledger.CAREFUL if s["anticheat"] else ()


def do_games(a):
    data = games.installed()
    return data, "\n".join(f"{g['name']}  [{g['store']}{' ' + g['appid'] if g['appid'] else ''}]  {g['path']}"
                           for g in data) or "No games found. Pass a folder to `fps scan`."


def do_scan(a):
    s = scan.scan(games.find(a.game))
    h = hw.read()
    found = kb.candidates(set(s["facts"]) | set(h["facts"]), bool(s["anticheat"]))
    show = {k: v for k, v in s.items() if k != "facts"} | {"notes": slim(found)}
    if a.facts:
        show["facts"] = s["facts"] + h["facts"]
    L = [f"{s['name']}  ({s['size_gb']} GB, {s['store']}{' ' + s['appid'] if s['appid'] else ''})", f"  exe         {s['exe']}",
         f"  engine      {s['engine'] or 'unknown'} {s['engine_detail']}".rstrip(), f"  bits        {s['bits']}",
         f"  graphics    {', '.join(s['apis']) or 'not linked directly'}"
         + (f"  (may also load {', '.join(s['apis_possible'])})" if s["apis_possible"] else "")]
    for key, label in (("upscalers", "upscalers"), ("physx", "physx")):
        if s[key]:
            L.append(f"  {label:<11} " + ", ".join(f"{k} {v}" for k, v in s[key].items()))
    L.append(f"  anti-cheat  {', '.join(s['anticheat']) or 'none found in the files (ask if it is played online)'}")
    if s["benchmark_files"]:
        L.append(f"  benchmark   {', '.join(s['benchmark_files'])}"
                 + ("  (in the game's folder; Epic's launcher does not show it)" if s["store"] == "epic" else ""))
    if s["symbols"]:
        L.append(f"  symbols     {', '.join(s['symbols'])}: `profile` can name the game's real functions")
    if h["displays"]:
        L.append("  screen      " + display.line(h["displays"][0]))
    if s["resolution"]:
        L.append("  set to      " + "; ".join(f"{r['w']}x{r['h']} ({Path(r['file']).name})" for r in s["resolution"][:3]))
        s["warnings"] += [w for w in [display.fit(s["resolution"], h["displays"])] if w]
    if s["cap_settings"]:
        L.append("  cap/v-sync  " + "; ".join(dict.fromkeys(f"{c['key']}={c['value']} ({Path(c['file']).name})" for c in s["cap_settings"][:6])))
    L += [f"  ! {w}" for w in s["warnings"]]
    finished = ["", "FINISHED PATCH, measured, installed with one command:"] if (there := [] if s["anticheat"] else ready.fits(s["exe"])) else []
    for x in there:
        finished += [f"  {ME} install \"{a.game}\"   ({x['name']})", *(f"    {y}" for y in x["proof"])]
    if finished and not found["games"]:
        L += finished
    if found["games"]:
        L += finished
        L += ["", "Notes on this game (read first: fps kb show <id>)"] + [f"  {n['id']}: {n['title']} ({', '.join([n['evidence'], n['origin'], *(x['origin'] + ' too' for x in n['hides'])])})" for n in found["games"]]
    if found["fixes"]:
        L += ["", "Known fixes that match"] + [show_fix(n) for n in found["fixes"]]
    if found["blocked"]:
        L += ["", "Blocked, because they load code into a game with anti-cheat: " + ", ".join(n["id"] for n in found["blocked"])]
    if found["myths"]:
        L += ["", "Do not be fooled by: " + "; ".join(n["title"] for n in found["myths"])]
    L += ["", "BEFORE THE WORK, ask the user what they want. This prints the question, with what is there and how this PC differs:", f"  {ME} options \"{a.game}\""]
    L += ["", "Built-in benchmark and frame cap: fps wiki \"<game>\"", f"  {s['links']['pcgamingwiki']}"]
    return show, "\n".join(L)


def do_hw(a):
    h = hw.read()
    L = [f"{h.get('cpu')}  ({h.get('cores')} cores, {h.get('threads')} threads)"]
    L += [f"{g['name']}  driver {g.get('driver')} ({g.get('driver_date')})" for g in h["gpus"]]
    L += [("Screen: " if i == 0 else "Also: ") + display.line(d) for i, d in enumerate(h["displays"])]
    L += [f"[{f['level']}] {f['what']}\n    {f['do']}" for f in h["findings"]] or ["Nothing stands out."]
    return h, "\n".join(L)


def limit_of(name: str) -> str:
    try:
        kinds = [r.get("limit") for r in bench.read(name, "baseline")["runs"]]
    except Fail:
        return ""
    return max(set(kinds), key=kinds.count) or ""


def options(a, s: dict, h: dict) -> dict:
    found = kb.candidates(set(s["facts"]) | set(h["facts"]), bool(s["anticheat"]))
    return choose.look(s["name"], s["exe"], s["anticheat"], found, choose.machine(h, s["resolution"]), choose.target(a.for_) if a.for_ else None, limit_of(s["name"]))


def do_options(a):
    h = hw.read()
    try:
        s = scan.scan(games.find(a.game))
    except Fail:  # not installed here: the notes can still say what is known
        n = next((n for n in kb.search(a.game) if n["kind"] == "game"), None)
        if not n:
            raise
        exe = next((x[4:] for x in n["match"] if x.startswith("exe:")), None)
        s = {"name": n["title"], "exe": exe, "anticheat": [], "resolution": [], "facts": n["match"]}
        print(f"{n['title']} is not installed here. This is only what the notes know.", file=sys.stderr)
    o = options(a, s, h)
    return {**o, "results": [{k: v for k, v in x.items() if k != "body"} for x in o["results"]]}, choose.text(o, ME, a.game, a.for_ or "")


def may_install(s: dict, name: str | None) -> None:
    """A finished patch must keep the picture at least as well as the user asked for."""
    for n, exe in patch.ready().items():
        if exe == exe_of(s).lower() and name in (None, n) and not ledger.permits(s["name"], keeps := ready.about(n)["keeps"]):
            raise Fail(f"The user allows {ledger.fidelity(s['name'])}, and {n} only promises {keeps}: {ledger.LEVELS[keeps]}. Their choice stands unless they change it.")


def do_pack(a):
    s = scan.scan(games.find(a.game))
    may_install(s, a.name)
    device = choose.target(a.for_) if a.for_ else (ledger.read(s["name"])["goal"] or {}).get("target")
    if not device:
        raise Fail("For which machine? --for steam-deck, or --for \"gpu=..., screen=...\".")
    r = ready.pack(s, device, a.name)
    return r, f"{r['zip']}\n" + (f"WITHOUT {r['without']}: its shaders are not on this PC yet. Start the game here once after `fps install`, then pack again.\n" if r["without"] else "") + "\nWhat it says inside:\n\n" + r["text"]


def do_goal(a):
    s = scan.scan(games.find(a.game))
    h = hw.read()
    found = kb.candidates(set(s["facts"]) | set(h["facts"]), bool(s["anticheat"]))
    old = ledger.read(s["name"])["goal"] or {}
    o, start = options(a, s, h), a.start or old.get("start")
    if o["something"] and not start:
        raise Fail("There is something for this game already, so the user chooses first. Nothing was set.\n\n" + choose.text(o, ME, a.game, a.for_ or ""))
    if a.start == "finished" and not a.user_chose:
        raise Fail("Taking over what is there and stopping is the user's choice: --user-chose \"<their words>\". They did not say that? Then --start tuned.")
    there = o["for"] or old.get("target")
    if there:  # the machine it is for, not the one on this desk
        size = [int(x) for x in there["screen"].split("x")] if there.get("screen") else None
        h = {**h, "cpu": there.get("cpu", "unknown processor"), "gpus": [{"name": there["gpu"]}], "findings": [],
             "displays": [{"name": there["name"], "native": size, "max_hz": round(float(there.get("hz") or 60))}] if size else []}
        s = {**s, "resolution": []}
    hz = h["displays"][0]["max_hz"] if h["displays"] else None
    fidelity = a.fidelity or old.get("fidelity")
    order = list(ledger.LEVELS)
    if fidelity and start in ("finished", "tuned") and (less := [p["name"] for p in o["patches"] if order.index(ready.about(p["name"])["keeps"]) > order.index(fidelity)]):
        raise Fail(f"{less[0]} does not promise {fidelity}, only {ready.about(less[0])['keeps']}. Use --start own, or ask the user again.")
    b = ledger.set_goal(s["name"], a.times, a.complaint, hz, bool(s["anticheat"]), a.fps, start=a.start, chose=a.user_chose, quality=a.quality, target=o["for"], fidelity=fidelity, limited=a.limited_to)
    if start == "finished":
        text = goal.finished(s, b["chose"], b["quality"], o["patches"], o["fixes"], there)
    else:
        text = goal.brief(s, h, found, b["complaint"], a.times, bench.LIMITS.get(limit_of(s["name"])), ME, ask_wiki(s["name"], s["appid"]), b["fps"] if a.fps else None, b["quality"], start or "",
                          o["differences"] + [f"Idea: {x}" for x in o["hints"]] + [f"Idea, if {x}: {y}" for x, y in o["if_so"]], there, b.get("limited") or "")
    text += "\nOutput requirement: " + (f"{fidelity}: {ledger.LEVELS[fidelity]}" if fidelity else "not asked yet. Exact first; ask before anything else") + f".\nThe one next step, now and after every step: {ME} next \"{a.game}\""
    return {"brief": text, "goal": b}, text


def do_wiki(a):
    try:
        g = games.find(a.game)
    except Fail:  # not installed is fine here
        g = {"name": a.game, "appid": None}
    w = wiki.look(g["name"], g.get("appid"))
    return w, f"{w['title'] or g['name']}\n" + wiki.describe(w)


def do_install(a):
    s = scan.scan(games.find(a.game))
    may_install(s, a.name)
    r = ready.install(s, a.name)
    L = [f"{r['name']} is in {s['name']}, with {', '.join(f'{k}={v}' for k, v in r['values'].items())}.", *(f"  {x}" for x in r["proof"])]
    if r["version"] == "moved":
        L.append("Your version of the game is another one than it was measured on. Every place it changes was found in yours, with the same code around it, but nobody has run it there yet: read its log after the first start, and look at the picture.")
    if r["missing"] and r["now"]:
        L.append(f"WITHOUT {r['missing']}, so expect less than that number: they need shaders made from your own copy of the game, and in this version of the game they were not found.")
    elif r["missing"]:
        L += [f"ONE PART IS STILL MISSING ({r['missing']}), so expect less than that number. It needs shaders made from your own copy of the game, and the first start hands them over:",
              f"  1. start the game, wait for the main menu, close it\n  2. run this again: {ME} install \"{a.game}\""]
    elif r["unseen"]:
        L.append("The part made from your game's shaders covers the settings the game has run with so far. After a change of quality in the menu (Ultra to Extreme, for example) play once and run this again. Until then it steps aside at those settings, and the log says so.")
    return r, "\n".join(L + [f"Its log, once the game runs: {r['log']}", f"Out again: {ME} undo {r['id']}"])


def do_below_low(a):
    s = scan.scan(games.find(a.game))
    if s["anticheat"]:
        raise Fail(f"{s['name']} uses {', '.join(s['anticheat'])}. No replaced or added game file goes in.")
    if not dunia.fits(s["exe"]):
        raise Fail("This exists only for Far Cry 6 so far.")
    ledger.need_goal(s["name"], a.game)
    ledger.lock(s["name"], a.game, f"a trade ({dunia.TRADE})", a.user_asked, timer_fits(s), rungs(s))
    r = dunia.install(s)
    return r, "\n".join([f"{s['name']}: the menu's Low now goes below the game's lowest setting. The other levels stay as they were.", f"What it costs: {r['trade']}.",
                         "It works while Graphics Quality is on Low. For single-player or offline play. After an update of the game: undo it, then run this again.", f"Out again: {ME} undo {r['id']}"])


def do_preflight(a):
    found = hw.preflight()
    return found, hw.preflight_text(found)


def do_mods(a):
    try:
        g = games.find(a.game)
    except Fail:
        g = {"name": a.game, "appid": None}
    r = mods.look(g["name"], g.get("appid"))
    text = mods.describe(r)
    if g.get("path") and (ac := scan.scan(g)["anticheat"]):
        text = f"! {g['name']} uses {', '.join(ac)}: read this for settings only. No mod, DLL or replaced file goes in.\n\n{text}"
    return r, text


def do_look(a):
    r = look.compare([Path(p) for p in a.before], [Path(p) for p in a.after])

    def line(xs):
        return ", ".join(f"{n:.2f} (worst spot {p:.1f})" for p, n in xs)
    return r, "\n".join([f"Picture: {r['verdict'].upper()}. {r['why']}", f"  unchanged shots against each other: {line(r['noise'])}",
                         f"  before against after:               {line(r['change'])}", f"  heatmap: {r['heatmap']}"] + r["notes"])


def choose_on(name: str, on: str | None) -> str:
    """The machine these numbers come from, by the name its goal gave it."""
    t = (ledger.read(name)["goal"] or {}).get("target") or {}
    return "" if not on else t["id"] if on == t.get("id") else choose.target(on)["id"]


def say(x: str) -> None:
    print(x, file=sys.stderr, flush=True)


def played(a, sc: dict, exe: str, inside, tmp: Path) -> list[dict]:
    """`bench run --play`: a scene of the user's own, every run the same way."""
    scene.guard(sc)
    out = []
    with win.Watchdog(exe) as dog, scene.Driver(sc["name"], a.play, dog.check, say) as d:
        if a.runs > 1 and not scene.repeats(d.s):
            raise Fail("This scene has no way back to its start: one run for each start of the game. --runs 1")

        def take(during):
            if inside or door.active(sc["name"]):
                return (lab if inside else door).run(sc["name"], d.seconds, 0, True, during)
            csv = tmp / f"{a.label}-{len(list(tmp.glob(a.label + '-*.csv'))) + 1}.csv"
            with sensors.Watch() as w:
                bench.capture(exe, round(d.seconds) + 1, 0, csv, dog, during)
            m = {**bench.load(csv, exe), "load": w.summary()}
            csv.unlink()
            return m
        for i in range(a.runs):
            say(f"Run {i + 1} of {a.runs}: {d.seconds:.0f} s of {a.play}, hands off keyboard and mouse.")
            out.append(d.measured(take))
    return out


def do_bench(a):
    if a.what == "setup":
        p = bench.presentmon()
        return {"presentmon": str(p)}, f"PresentMon is ready: {p}\n\n{bench.ACCESS_HELP}"
    g = games.find(a.game)
    if a.what == "compare":
        r = bench.compare(g["name"], a.before, a.after)
        L = [f"{r['game']}: {r['before']} -> {r['after']}  ({r['runs'][0]} and {r['runs'][1]} runs, scene: {r['scene'] or 'not named'})", "",
             "| | Before | After | Change | Verdict |", "|---|---|---|---|---|"]
        L += [f"| {x['metric']} | {x['before']} | {x['after']} | {'from 0' if x['change'] == float('inf') else format(x['change'], '+.0%')} | {x['verdict']} |" for x in r["rows"]]
        L += [f"| {x['metric']} | {x['before']} | {x['after']} | {x['change']:+.0%} | {x['verdict']} |" for x in r["power"]]
        L += ["", f"Limit: {', '.join(r['limit_before']) or 'unknown'} -> {', '.join(r['limit_after']) or 'unknown'}"] + r["notes"]
        b = ledger.read(g["name"])
        if b["goal"]:
            L += ["", f"In the books: {ME} tried \"{a.game}\" --step \"<which step>\" --cure <kind> --proof bench:{a.before}:{a.after}"]
            L.append(ledger.progress_text(b) + f". What is open: {ME} quit-check \"{a.game}\"")
            if r["rows"][0]["verdict"] == "better":
                L.append("After a win: price both sides again, and give the new list to a fresh round of helpers. What was hidden behind the old step is visible now.")
        return r, "\n".join(L)
    ledger.need_goal(g["name"], a.game)
    ledger.touch(g["name"])
    if a.what == "same":
        r = bench.same_place(g["name"], a.benchmark, a.real)
        ledger.benchmark(g["name"], r)
        return r, "\n".join(bench.describe_same(r))
    out = []
    if a.what == "import":
        for f in a.files:
            for m in bench.load_all(Path(f), a.process):
                bench.save(g["name"], a.label, m, a.scene, on=choose_on(g["name"], a.on))
                out.append(m)
    else:
        sc = scan.scan(g)
        exe = a.process or exe_of(sc)
        now = installed(g["name"])
        inside, through = lab.active(g["name"]), door.active(g["name"])  # then the lab or the door counts the frames
        names = sorted([f"{x['name']} ({x['id'][:15]})" for x in now if x["name"] not in ("lab", "door")] + (lab.held(lab.state(g["name"]), lab.folder(g["name"])) if inside else []) + (door.on(g["name"]) if through else []))
        trade = a.trade or any(m.get("trade") for m in now)
        tmp = bench.runs_dir(g["name"]) / "raw"
        tmp.mkdir(exist_ok=True)
        if a.play:
            out = played(a, sc, exe, inside, tmp)
            for m in out:
                bench.save(g["name"], a.label, m, scene.label(scene.read(g["name"], a.play)), names, trade)
        for i in range(0 if a.play else a.runs):
            print(f"Run {i + 1} of {a.runs}: play the scene. Recording {a.seconds} s of {exe} in {a.delay} s...",
                  file=sys.stderr, flush=True)
            if inside or through:
                m = (lab if inside else door).run(g["name"], a.seconds, a.delay, not a.background)
                bench.save(g["name"], a.label, m, a.scene, names, trade, a.benchmark)
                out.append(m)
                continue
            csv = tmp / f"{a.label}-{len(list(tmp.glob(a.label + '-*.csv'))) + 1}.csv"
            with win.Watchdog(exe, focus=False) as dog:
                dog.sleep(a.delay)  # time to click the game
                dog.focus = not a.background
                with sensors.Watch() as w:
                    bench.capture(exe, a.seconds, 0, csv, dog)
            m = bench.load(csv, exe)
            m["load"] = w.summary()
            bench.save(g["name"], a.label, m, a.scene, names, trade, a.benchmark)
            csv.unlink()  # the numbers are saved; the recording is megabytes per run
            out.append(m)
    L = [f"run {i + 1}: {m['avg_fps']} fps, 1% low {m['low1_fps']}, 0.1% low {m['low01_fps']}, "
         f"{m['hitches_per_min']} hitches/min" for i, m in enumerate(out)]
    limits = {m["limit"] for m in out if m.get("limit")}
    L += [bench.LIMITS[x] for x in sorted(limits)]
    L += [sensors.describe(out[-1]["load"])] if out and out[-1].get("load") else []
    L += bench.repeated_text(bench.repeated(bench.read(g["name"], a.label)["runs"]))
    held = next((m for m in out if m.get("cap")), None)
    if held:
        L += ["", caps.question(held["cap"], held.get("gpu_busy"), ask_wiki(g["name"], g.get("appid")))]
    if a.what == "run":
        if trade:
            L.append("Marked as a TRADE: a lower picture or generated frames are in. It never counts as the best result.")
        if a.benchmark and not ledger.read(g["name"]).get("benchmark"):
            L.append(f"First thing now, before any tuning: does this benchmark work like the real game? Record the user's own spot too, then {ME} bench same \"{a.game}\" {a.label} <label of the real spot>")
        if any(m.get("limit") in ("gpu", "cpu") for m in out):
            L.append(f"That is where to look, not a finding. Next: what does every step cost? {ME} price \"{a.game}\" --help")
    return out, "\n".join(L)


def do_apply(a):
    s = scan.scan(games.find(a.game))
    trade = a.trade
    if not a.dry_run:
        ledger.need_goal(s["name"], a.game)
        ledger.touch(s["name"])
        if ledger.fidelity(s["name"]) == "exact" and not a.as_chosen:
            if a.ini or trade:
                raise Fail("Exact mode excludes settings changes and trades after the baseline.")
            if not door.kept(a.name, a.put):
                rewrite.check_install(s, a.name, a.put)
        if a.as_chosen:
            if trade or a.put:
                raise Fail("--as-chosen is for the game's own quality settings (--ini), and nothing else in the same step.")
            ledger.as_chosen(s["name"])
        if a.ini and not (trade or a.same_picture or a.as_chosen):
            raise Fail("Does this setting change the picture? Say so: --same-picture, or --trade \"<what gets worse>\". Not sure? Then it is a trade until `fps look` says otherwise.")
        on = [x for x in a.ini if x.rpartition("=")[2].strip().lower() not in ("0", "false", "off", "none")]
        if made := ledger.looks_like_trade([Path(p).name for x in a.put for p in x.split("=") if p] + on):
            trade = trade or f"generated frames ({made})"
        if trade:
            ledger.lock(s["name"], a.game, f"a trade ({trade})", a.user_asked, timer_fits(s), rungs(s))
    m = changes.apply(s, a.name, a.put, a.ini, a.dry_run, a.anticheat_is_off, a.leaves, trade or "")
    if a.dry_run:
        return m, "Would change:\n" + "\n".join(f"  {'replace' if f['exists'] else 'create '} {f['path']}" for f in m["files"])
    return m, "Changed:\n" + "\n".join(f"  {f['path']}" for f in m["files"]) + f"\nUndo with: {ME} undo {m['id']}"


def do_snapshot(a):
    if a.done:
        m = changes.seal(a.game)
        L = [f"{k}: {', '.join(v) or 'nothing'}" for k, v in m["result"].items()]
        L += [f"NOT REVERSIBLE HERE, tell the user: {x} (no copy; the launcher's file check restores it)" for x in m["no_copy"]]
        return {"id": m["id"], **m["result"], "no_copy": m["no_copy"]}, "\n".join(L + [f"Undo: {ME} undo {m['id']}"])
    if not a.name:
        raise Fail("Give it a --name.")
    m = changes.snapshot(scan.scan(games.find(a.game)), a.name)
    return {"id": m["id"], "files": len(m["listing"])}, (
        f"Remembered {len(m['listing'])} files. Run the installer now. Right after it, always:\n  {ME} snapshot --done {m['id']}\nUndo: {ME} undo {m['id']}")


def do_launch(a):
    g = games.find(a.game)
    s = scan.scan(g)
    exe_of(s)
    b = ledger.read(g["name"])
    if len(a.told or "") < 20:
        drawn = b["prices"].get("gpu", {}).get("drawn_at")
        L = ["Not started yet. Tell the user first, in the chat. Did they write something since the last start? Answer that before anything else.",
             "Say how long it takes, what they will see, and what they have to do. The facts:",
             f"  - this is start number {b['launches'] + 1}" + (f"; the last one took {b['start_seconds']} s to get to a window" if b.get("start_seconds") else ""),
             "  - set to " + ("; ".join(f"{r['w']}x{r['h']}" for r in s["resolution"][:2]) or "a resolution the scan could not read")
             + (f", really drawn at {drawn} and scaled up" if drawn else "; with DLSS, FSR or XeSS it draws smaller than that: say which size"),
             "  - in it now: " + (", ".join(m["name"] for m in installed(g["name"])) or "nothing of ours"),
             *(["  - during tests the world may stand still or everything may flicker between two states: that is the test, not a crash and not a loading screen. Say so BEFORE it happens"] if lab.active(g["name"]) else []),
             "  - borderless window, not exclusive fullscreen: then pictures work, and the game goes on when the user clicks away. Ask the user to set it, if it is not",
             "  - does it ask about safe mode? The answer is no: safe mode can reset the settings"]
        if lab.active(g["name"]) and (st := lab.state(g["name"])).get("spot"):
            L.append(f"  - the place to go to: {st['spot']['text']}")
        if not lab.active(g["name"]) and not door.active(g["name"]) and not s["anticheat"]:
            L.append(f"  - the lab is not in it, so this start gives one answer. With `{ME} lab new \"{a.game}\"` one start gives dozens.")
        raise Fail("\n".join(L + [f"Then: {ME} launch \"{a.game}\" --told \"<what you told them>\""]))
    if lab.active(g["name"]) and not win.is_running(exe_of(s)):
        lab.calm(g["name"])
        lab.recover(g["name"])
    r = launch.start(g, s["exe"], a.options)
    ledger.launched(g["name"], r["seconds"])
    left = f"\nAt the spot again? {ME} lab run \"{a.game}\" goes on with {n} waiting ideas." if (n := len(lab.waiting(g["name"]))) else ""
    return r, (f"{r['exe']} is running after {r['seconds']} s, started through {r['through']}.{left}" if not r["problem"] else f"! STOPPED WAITING. {r['problem']}")


def do_stop(a):
    exe = exe_of(scan.scan(games.find(a.game)))
    if not win.is_running(exe):
        return {"closed": True}, f"{exe} is not running."
    ok = win.close(exe)
    return {"closed": ok}, f"{exe} closed by itself." if ok else (f"{exe} was asked to close and is still open. It may be asking something ("
                                                                   + ("; ".join(win.dialogs(exe)) or "look at the screen") + "). Ask the user to quit from its menu. Do not kill it.")


def do_profile(a):
    s = scan.scan(games.find(a.game))
    folder = bench.runs_dir(s["name"])
    if a.code:
        text = profile.disassemble(profile.load(folder, a.label), a.code)
        return {"code": text}, text
    if a.costs:
        r = profile.load(folder, a.label)
        if a.fps and ledger.read(s["name"])["goal"]:
            ledger.price_cpu(s["name"], r, a.label, a.fps)
        return {"costs": r["costs"], "tree": r["tree"]}, profile.cost_text(r, a.fps)
    if s["anticheat"]:
        raise Fail(f"{s['name']} uses {', '.join(s['anticheat'])}, which treats a profiler as an attack. Not done.")
    exe = a.process or Path(s["exe"] or "").name
    if a.delay:
        print(f"Recording {a.seconds} s of {exe} in {a.delay} s...", file=sys.stderr, flush=True)
        time.sleep(a.delay)
    ledger.touch(s["name"])
    with win.Watchdog(exe, focus=False) as dog:
        r = profile.record(exe, a.seconds, a.hz, a.threads)
    hangs = [n for n in dog.notes if "does not answer" in n]
    if len(hangs) < len(dog.notes):  # a game that hangs is worth a profile: it shows where. Anything else spoils the numbers
        raise Fail("The profile was thrown away. " + next(n for n in dog.notes if n not in hangs))
    path = folder / f"profile-{a.label}.json"
    path.write_text(json.dumps(r), "utf-8")
    return {k: v for k, v in r.items() if k != "functions"}, (
        ("".join("! " + n + " This profile shows where it is stuck, not where its time goes.\n" for n in hangs)) + profile.describe(r) + f"\n\nSee the hot instructions of one: {ME} profile \"{a.game}\" --label {a.label} --code \"<module+0x...>\""
        f"\nPut it in the price list: {ME} price \"{a.game}\" --profile {a.label} --fps <fps while recording>")


def do_watch(a):
    if a.delay:
        time.sleep(a.delay)
    if a.stops:
        r = sensors.stops(a.seconds)
        return r, sensors.describe_stops(r)
    with sensors.Watch() as w:
        time.sleep(a.seconds)
    s = w.summary()
    return s, sensors.describe(s)


def do_patch(a):
    if a.what == "new":
        p = patch.new(scan.scan(games.find(a.game)), a.name, a.proxy, a.ready, a.gpu_timer)
        if a.ready or a.gpu_timer:
            return {"folder": str(p)}, f"Written to {p}\nNext: {ME} patch build --name {a.name}"
        return {"folder": str(p)}, (f"Write your code between the lines in {p / 'patch.c'}\nThen: {ME} patch build --name {a.name}\n"
                                    f"Still trying things out? Do that in the lab, without restarts: {ME} lab new \"{a.game}\"")
    r = patch.build(a.name)
    return r, (f"Built {r['dll']} ({r['bits']}-bit), build {r['build']}. Its log says the same number when the game runs it.\nInstall, with undo: {ME} apply \"<game>\" --name {a.name} --put \"{r['dll']}\" "
               f"--put \"{r['ini']}\" --leaves {a.name}.log\nThen measure with each key in {a.name}.ini on and off.")


def do_gpu(a):
    if a.frame:
        r = gpu.frame(a.name, a.start, a.end)
        return r, gpu.describe_frame(r)
    r = gpu.read(a.name, a.start, a.end, a.detail, a.only or "")
    return r, gpu.describe(r, a.top)


def do_manual(a):
    if not (a.trade or a.same_picture or a.as_chosen):
        raise Fail("Does it change the picture? --same-picture, or --trade \"<what gets worse>\". Setting the quality the user chose, before the first run: --as-chosen.")
    g = games.find(a.game)
    if a.as_chosen:
        ledger.as_chosen(g["name"])
        a.trade = ledger.looks_like_trade([a.what])
    if a.trade:
        s = scan.scan(g)
        ledger.need_goal(g["name"], a.game)
        ledger.lock(g["name"], a.game, f"a trade ({a.trade})", a.user_asked, timer_fits(s), rungs(s))
    m = changes.manual(g["name"], a.what, a.was, a.now, a.trade or "")
    return m, f"Written down: {a.what}, {a.was} -> {a.now}. `{ME} undo {m['id']}` will tell how to put it back."


def wish(a) -> dict:
    return {"flips": a.flip, "mem": a.mem, "code": a.code, "skip": a.skip, "shaders": a.shader}


def booked(name: str, arg: str, r: dict) -> str:
    """Put a try into the books, if it says which step and which cure."""
    if r["verdict"] not in ("faster", "slower", "nothing"):
        return ""
    if r["step"] and (r["free"] or r["cure"]):
        t = ledger.tried(name, r["step"], r["cure"], f"lab:{r['id']}")
        return f"\nIn the books for: {t['step'][:100]}. {ledger.closed(ledger.read(name), t['step'])[1]}"
    return f"\nNot in the books yet: {ME} tried \"{arg}\" --step \"<which step>\" " + ("" if r["free"] else "--cure <kind> ") + f"--proof lab:{r['id']}"


def run_queue(name: str, arg: str, minutes: float, focus: bool) -> tuple[list, str]:
    """Every idea that can be tested, one after the other. What was found so far is saved after each, so a crash costs one idea and no more."""
    def tell(x):
        print(x, file=sys.stderr, flush=True)
    lab.recover(name)
    done, L, end = [], [], time.time() + 60 * minutes
    while time.time() < end:
        q = next((x for x in lab.waiting(name) if x["ready"]), None)
        if not q:
            break
        if not q["worth_now"] and q["worth"] and not q["free"]:
            lab.mark(name, q["id"], state="skipped", note="leaving the whole step out gave nothing")
            L.append(f"-  {q['what']}: skipped, leaving the whole step out gave nothing")
            continue
        tell(f"{q['what']} (up to {q['worth']:g}%)")
        lab.mark(name, q["id"], state="running")
        try:
            r = lab.attempt(name, q["what"], q["seconds"], q["step"], q["cure"], q["free"], tell, focus, **q["wish"])
            if r["verdict"] in ("too noisy", "too short"):
                r = lab.attempt(name, q["what"], 2 * q["seconds"], q["step"], q["cure"], q["free"], tell, focus, **q["wish"])
        except Fail as e:
            if not win.pids(lab.state(name)["exe"]):
                q = lab.recover(name)[0]
                L += [f"X  {q['what']}: THE GAME CLOSED during it. " + ("Second time: it is out of the queue." if q["state"] != "waiting" else "It goes to the end of the queue."),
                      f"Where and why: {ME} crash \"{arg}\". " + lab.comeback(lab.state(name))]
                break
            if "NOT TESTED. The charger" in str(e) or "STOPPED EARLY" in str(e) or "does not answer" in str(e) or "without the lab" in str(e):
                lab.mark(name, q["id"], state="waiting")
                L.append(str(e))
                break
            lab.mark(name, q["id"], state="waiting", ready=False, note=str(e).splitlines()[0][:200])
            L.append(f"?  {q['what']}: not tested. {str(e).splitlines()[0][:200]}")
            continue
        except BaseException:
            lab.mark(name, q["id"], state="waiting")
            raise
        if r["verdict"] == "not comparable":
            lab.mark(name, q["id"], state="waiting")
            L.append("STOPPED: " + next((x for x in r["notes"] if x.startswith("Side A ran at")), "not comparable"))
            break
        if r["verdict"] == "never run":
            lab.mark(name, q["id"], state="waiting", ready=False, note="its code was never reached")
        else:
            lab.mark(name, q["id"], state="done", note=f"try {r['id']}: {r['verdict']} ({r['gain']:+.1%})")
        done.append(r)
        L.append(f"{'+' if r['verdict'] == 'faster' and not r['free'] else ' '}  {r['gain']:+6.1%}  {r['verdict']:<9} {'if free: ' if r['free'] else ''}{q['what']}" + booked(name, arg, r).replace("\n", "\n             "))
        ledger.touch(name)
    left = lab.waiting(name)
    code = [q for q in left if not q["ready"]]
    if len(left) > len(code):
        L.append(f"{len(left) - len(code)} more can be tested: run this again.")
    if code:
        L.append(f"{len(code)} need code or a correction first: " + "; ".join(f"{q['id']} {q['what'][:60]}" + (f" ({q['note'][:80]})" if q["note"] else "") for q in code[:6]))
    if not left:
        L.append("The queue is empty. New ideas: price again, and start a fresh round of helpers.")
    return done, "\n".join(L)


def share_of_frame(name: str, step: str) -> float | None:
    for p in ledger.read(name)["prices"].values():
        for x in p["steps"]:
            if x["step"] == step and p["frame_ms"]:
                return x.get("wall", x["ms"]) / p["frame_ms"]
    return None


def do_rewrite(a):
    s = scan.scan(games.find(a.game))
    patch.allowed(s)
    ledger.need_goal(s["name"], a.game)
    try:
        if a.what == "new":
            r = rewrite.new(s, a.project, a.step, a.target, a.contract)
            return r, (f"Project: {r['folder']}\nRecord completed calls with capture.h, then implement original.py and fast.py. "
                       "Read references/exact-rewrites.md. Only run trusted local adapters.")
        if a.what == "run":
            r = rewrite.run(s, a.project, a.candidate, a.seed, a.count, a.rounds, a.timeout)
        else:
            d = rewrite.directory(s["name"], a.project)
            rewrite.project_info(s, d)
            r = rewrite.read(d / "report.json")
            if r["fingerprint"] != rewrite.fingerprint(d):
                raise Fail("Stale replay. Run rewrite run again.")
        return r, rewrite.describe(r)
    except OSError as e:
        raise Fail(f"Cannot read or write the replay project: {e}") from e


def with_scene(a, g: dict, go):
    """Runs `go(driver)`, with a scene of the user's own that plays itself if --play names one."""
    if not a.play:
        return go(None)
    sc = scan.scan(g)
    scene.guard(sc)
    with win.Watchdog(exe_of(sc)) as dog, scene.Driver(g["name"], a.play, dog.check, say) as d:
        if not scene.repeats(d.s):
            raise Fail("This scene has no way back to its start, and here the same way is needed several times.")
        return go(d)


def door_test() -> list[dict]:
    r = door.selftest(say)
    if bad := [t for t in r if not t["ok"]]:
        raise Fail("\n".join(["The door does not work here, so it goes near no game:"] + [f"  {t['test']}: {t['got']}" for t in bad]))
    return r


def do_door(a):
    g = games.find(a.game)
    name = g["name"]
    if a.what == "out":
        door.out(name)
        return {}, f"The door is out of {name}. What the search found stays in {door.folder(name)}"
    ledger.need_goal(name, a.game)
    ledger.touch(name)
    if a.what == "in":
        s = scan.scan(g)
        door.fits(s)
        if not door.tested():
            say("The door was never tried on this PC, or it changed. First the pretend game, about four minutes, a small window shows up.")
            door_test()
        r = door.put(s)
        return r, f"The door is in {name}. Next: {ME} next \"{a.game}\"\nOut again: {ME} door out \"{a.game}\""
    if a.what == "steps":
        r = door.steps(name, not a.background)
        return r, ledger.price_text(ledger.read(name))
    if a.what == "walls":
        r = door.walls(name, a.rounds, not a.background)
        return r, door.describe_walls(r)
    if a.what == "grab":
        r = door.grab(name, [x.lower() for x in a.values], not a.background)
        return [str(x) for x in r], (f"{len(r)} steps saved with all they read and write ({storage.human(sum(x.stat().st_size for x in r))}). With the game closed: {ME} search \"{a.game}\""
                                     + "".join(f"\n  {x}" for x in door.why_not(name)[-8:]))
    if a.what == "bundle":
        r = door.bundle(name, a.rounds, not a.background, say)
        return r, (f"{len(r['files'])} faster shaders in use: {r['ms']:+.2f} ms a frame, {r['percent']:+.1f}%" + ("" if r["sure"] else ", inside the noise") + (f". {len(r['dropped'])} did not earn their place." if r["dropped"] else ".")
                   + f"\nThe proof: {ME} door prove \"{a.game}\" --name <name> --scene \"<the place>\"")
    if a.what == "set":
        v = {}
        for x in a.values:
            k, _, y = x.partition("=")
            if (k, y) not in (("thread", "0"), ("thread", "1"), ("upload", "0"), ("upload", "1"), ("twins", "0"), ("twins", "-1")):
                raise Fail("thread=1 or 0, upload=1 or 0, twins=0 (no faster shader) or twins=-1 (all).")
            v[k] = int(y)
        r = door.live(name, **v)
        return r, ", ".join(f"{k}={r[k]}" for k in ("thread", "upload", "twins")) + ". It counts within a second, in the running game."
    if a.what == "prove":
        if any(m.get("trade") for m in installed(name)):
            raise Fail("Undo the installed trade before this comparison.")
        now = [f"{x['name']} ({x['id'][:15]})" for x in installed(name) if x["name"] != "door"]
        where = scene.label(scene.read(name, a.play)) if a.play else a.scene
        with_scene(a, g, lambda d: door.prove(name, a.name, a.runs, a.seconds, where, now, not a.background, say, d))
        data, text = do_bench(argparse.Namespace(what="compare", game=a.game, before=f"{a.name}-off", after=f"{a.name}-on"))
        n = 0
        for x in bench.read(name, f"{a.name}-on")["runs"][0]["replays"]:
            try:
                ledger.tried(name, x["step"], "rewrite", f"bench:{a.name}-off:{a.name}-on", what="a faster version of the shader, found by the search")
                n += 1
            except Fail:  # too cheap to be in the price list
                continue
        return data, text + (f"\n{n} shaders are in the books with this proof." if n else "")
    if a.what == "keep":
        r = door.keep(scan.scan(g), a.name)
        return r, (f"Built in {r['folder']}, {r['shaders']} faster shaders. The picture: {r['level']} ({ledger.LEVELS[r['level']]}).\nClose the game, then:\n  {ME} door out \"{a.game}\"\n  {ME} apply \"{a.game}\" --name {a.name} "
                   + " ".join(f'--put "{x}"' for x in [*r["dlls"], r["ini"]]) + f" --leaves {a.name}.log\nStart it once: the log must say `active`. These shaders are made from the user's own copy of the game: for this PC, never to be shared.")
    log = door.folder(name) / "door.log"
    text = "\n".join(log.read_text("utf-8", "replace").splitlines()[-40:]) if log.is_file() else "No log yet: the game has not run with the door."
    return {"log": text}, text


def do_search(a):
    g = games.find(a.game)
    name, where = g["name"], door.folder(g["name"])
    ledger.need_goal(name, a.game)
    ledger.touch(name)
    if (a.show or a.text) and len(a.hash) != 1:
        raise Fail("One shader, please.")
    if a.show:
        h = a.hash[0].lower()
        (where / "text").mkdir(parents=True, exist_ok=True)
        to = where / "text" / f"{h}.ll"
        to.write_text(dxil.named(recipes.text_of(search.original(where, h))), "utf-8")
        return {"file": str(to)}, (f"{to}\nChange a copy of it, then: {ME} search \"{a.game}\" {h} --text <your file>\nIt is checked on the saved frames like everything else, and the search goes on from there. "
                                   "It is the game's own code: it stays on this PC.")
    if win.is_running(exe_of(scan.scan(g))) and not a.beside:
        raise Fail(f"The game is running, and the search needs the graphics card for itself: its times would be worthless. {ME} stop \"{a.game}\"")
    limit = ledger.fidelity(name)
    if a.near and not limit:
        raise Fail(f"Near is the user's choice: {ledger.LEVELS['near']}. Ask, then {ME} goal \"{a.game}\" --fidelity near")
    if a.near and limit == "exact":
        raise Fail("The user chose exact. Only change it if they ask.")
    mode = "exact" if limit in ("", "exact") else "near"
    r = [search.one(where, a.hash[0].lower(), mode, tell=say, text=Path(a.text).read_text("utf-8"))] if a.text else search.run(where, a.hash, mode, say)
    return r, search.describe(r) + f"\nThen: {ME} next \"{a.game}\""


def do_next(a):
    s = scan.scan(games.find(a.game))
    d = todo.decide(todo.gather(s, timer_fits(s), rungs(s)))
    return d, todo.describe(d, ME, a.game)


def do_act(a):
    g = games.find(a.game)
    name = g["name"]
    if a.what == "list":
        every = [actions.read(name, x) for x in actions.names(name)]
        return {"actions": every, "presets": actions.presets(name)}, "\n".join([*map(actions.describe, every), *(f"preset {x}" for x in actions.presets(name))]) or (
            f"Nothing yet. The most useful one, shown once by the user: {ME} act teach \"{a.game}\" {actions.LOAD} --text \"from the main menu into the newest save, until I can walk\"")
    s = scan.scan(g)
    exe = exe_of(s)
    if a.what == "preset" and a.save:
        actions.save_preset(name, a.name, a.ini, a.file, Path(s["exe"]).parent)
        return {}, f"Preset {a.name} saved. It goes in with: {ME} act preset \"{a.game}\" {a.name} --as-chosen (before the first measurement), --same-picture or --trade \"<what gets worse>\""
    if a.what == "preset":
        p = actions.preset(name, a.name)
        if win.is_running(exe):
            raise Fail("Close the game first: it writes its settings when it ends.")
        ledger.need_goal(name, a.game)
        if a.as_chosen:
            ledger.as_chosen(name)
        elif ledger.fidelity(name) == "exact":
            raise Fail("Exact mode excludes settings changes and trades after the baseline.")
        elif a.trade:
            ledger.lock(name, a.game, f"a trade ({a.trade})", a.user_asked, timer_fits(s), rungs(s))
        elif not a.same_picture:
            raise Fail("Does this preset change the picture? --as-chosen, --same-picture, or --trade \"<what gets worse>\".")
        for m in installed(name):
            if m["name"].startswith("preset-"):
                changes.undo(m["id"])
        m = changes.apply(s, f"preset-{a.name}", [f"{x}={y}" for x, y in p["files"]], p["ini"], trade=a.trade or "")
        return m, f"Preset {a.name} is set. Undo with: {ME} undo {m['id']}"
    scene.allowed(s)
    if a.what in ("teach", "write"):
        r = actions.teach(name, exe, a.name, a.text, a.mark, tell=say) if a.what == "teach" else actions.write(name, exe, a.name, a.text, a.steps)
        return r, actions.describe(r)
    scene.guard(s, a.saves, a.no_saves or "")
    if a.what == "recover":
        r = actions.recover(g, s["exe"], a.end_frozen or "", say)
        if ledger.read(name)["goal"]:
            ledger.launched(name, r["seconds"])
        return r, (f"! {r['problem']}" if r["problem"] else f"{exe} runs again" + (", ended by force before" if r["forced"] else "")
                   + (", and the save is loaded." if r["loaded"] else f". Load the save by hand. Next time {ME} act teach \"{a.game}\" {actions.LOAD} spares you that."))
    r = actions.do(name, a.name, say)
    shot = win.shots(exe, scene.folder(name), "now")[0]
    return {**r, "shot": str(shot)}, f"{a.name} done in {r['seconds']:g} s: {shot}" + ("\nThat was its first time, and it learned the screens. Look at the picture: is this where it should end?" if r["first_time"] else "")


def do_lab(a):
    if a.what == "selftest" and a.only == "door":
        r = door_test()
        return r, f"All {len(r)} checks passed: the door works on this PC."
    if a.what == "selftest":
        r = lab.selftest(lambda x: print(x, file=sys.stderr, flush=True), a.api, a.bits, "warp" if a.warp else "hw", a.only)
        if not r["ok"]:
            raise Fail("\n".join(["The lab does not work here:"] + [f"  {t['test']}: {t['got']}" for t in r["tests"] if not t["ok"]] + r["notes"]))
        return r, "\n".join([f"All {len(r['tests'])} checks passed: the lab works on this PC."] + r["notes"])
    g = games.find(a.game)
    name = g["name"]
    if a.what != "off":
        ledger.need_goal(name, a.game)
        ledger.touch(name)
    if a.what == "new":
        s = scan.scan(g)
        patch.allowed(s)
        if a.ready and ledger.fidelity(name) == "exact":
            raise Fail("Start a clean lab for exact rewrites.")
        if not lab.tested():
            do_lab(argparse.Namespace(what="selftest", api="d3d11", bits=64, warp=False, only=""))
        r = lab.new(s, a.proxy, False if a.no_timer else a.timer, a.ready, not a.let_it_pause)
        return r, (hw.preflight_text(hw.preflight()) + f"\n\nThe lab is in {name} (as {r['proxy']}.dll). Your code: {Path(r['folder']) / 'patch.c'}\nStart the game once and leave it open at the bad spot: {ME} launch \"{a.game}\"\nNot sure where it is slowest? Ride or walk through the level: {ME} lab tour \"{a.game}\"\n"
                   f"Then one idea after the other, without a restart:\n  {ME} lab try \"{a.game}\" \"what if X were free\" --free --flip my_key\n"
                   + ("Every graphics step gets a price as well: " + f"{ME} price \"{a.game}\" --gpu\n" if r["timer"] else "") + f"Out again: {ME} lab off \"{a.game}\"")
    if a.what == "try":
        if a.cure and a.cure not in lab.CURES:
            raise Fail("--cure is one of: " + "; ".join(f"{k} ({v})" for k, v in lab.CURES.items()))
        step = ledger.match(ledger.read(name), a.step) if a.step else ""
        r = lab.attempt(name, a.idea, a.seconds, step, a.cure or "", a.free, lambda x: print(x, file=sys.stderr, flush=True), not a.background, a.whole, **wish(a))
        return r, lab.describe(r) + booked(name, a.game, r)
    if a.what == "ride":
        go = (lambda d: ride.ride(name, a.idea, a.seconds, a.parts, a.every, a.wait, not a.background, play=d, tell=say))
        r = with_scene(a, g, go)
        first = next((t for t in r["ideas"] if t["verdict"] in ("faster", "slower", "nothing")), None)
        return r, ride.describe(r) + (f"\nIn the books, one by one: {ME} tried \"{a.game}\" --step \"<which step>\" --cure <kind> --proof lab:{first['id']}" if first else "")
    if a.what == "same":
        r = ride.same(name, a.shader, a.draws, a.seconds, not a.background)
        return r, ride.describe_same(r)
    if a.what == "watts":
        r = ride.watts(name, a.turns, a.seconds, not a.background, lambda x: print(x, file=sys.stderr, flush=True), **wish(a))
        return r, ride.describe_watts(r)
    if a.what == "add":
        if a.cure and a.cure not in lab.CURES:
            raise Fail("--cure is one of: " + "; ".join(f"{k} ({v})" for k, v in lab.CURES.items()))
        step = ledger.match(ledger.read(name), a.step) if a.step else ""
        q = lab.add(name, a.idea, step, a.cure or "", a.free, a.worth, share_of_frame(name, step), a.by or "", a.risky, a.seconds, **wish(a))
        place = [x["id"] for x in lab.waiting(name)].index(q["id"]) + 1
        return q, f"Idea {q['id']}, number {place} of {len(lab.waiting(name))} in the queue (up to {q['worth']:g}%)" + ("." if q["ready"] else f". Not testable yet: write its code, then `lab add` it under another name with --flip, and `lab drop {q['id']}`.")
    if a.what == "drop":
        if len(a.why) < 15:
            raise Fail("--why: one real sentence.")
        q = lab.mark(name, a.number, state="dropped", note=a.why)
        return q, f"Dropped: {q['what']}"
    if a.what == "queue":
        lab.recover(name)
        w, every = lab.waiting(name), lab.state(name).get("queue", [])
        L = [f"{q['id']:>3}  up to {q['worth_now']:5.1f}%  {q['what']}" + "".join(f"  [{x}]" for x in (q["by"], "risky" if q["risky"] else "", "" if q["ready"] else "needs code", "crashed the game" if q["crashes"] else "") if x) for q in w]
        gone = [q for q in every if q["state"] != "waiting"]
        return every, "\n".join((L or ["Nothing waits."]) + ([f"{len(gone)} dealt with:"] + [f"     {q['what']}: {q['state']}{', ' + q['note'] if q['note'] else ''}" for q in gone[-15:]] if gone else []))
    if a.what == "run":
        return run_queue(name, a.game, a.minutes, not a.background)
    if a.what == "spot":
        r = lab.spot(name, a.text or "", a.here)
        L = [f"The spot: {r['text']}" + (f" ({r['fps']} fps when saved)" if r["fps"] else "")]
        L += [f"Now: {r['now_fps'] or '?'} fps. " + (f"The pictures are {'alike' if r['same'] else 'NOT ALIKE'} ({r['likeness']}; the same place gives 0.9 or more)." if "same" in r else "Open both pictures: is it the same place, the same view?")] if r["running"] and not a.text else []
        return r, "\n".join(L + [f"  {x}" for x in r["pictures"]] + ([f"No picture: {r['no_picture']}"] if r.get("no_picture") else []))
    if a.what == "tour":
        r = lab.tour(name, a.seconds, focus=not a.background)
        return r, lab.describe_tour(r)
    if a.what == "ceiling":
        p = ledger.read(name)["prices"].get("gpu")
        if not p:
            raise Fail(f"First the price list: {ME} price \"{a.game}\" --gpu")
        steps = [x["step"] for x in p["steps"]][:8]
        r = lab.ceiling(name, steps, tell=lambda x: print(x, file=sys.stderr, flush=True), focus=not a.background)
        fps, dream = r["sides"][1]["fps"], ledger.progress(ledger.read(name))["dream"]
        L = [f"Without {', '.join(x[:40] for x in steps)}: {r['sides'][0]['fps']} -> {fps} fps ({r['verdict']})."]
        L.append("That is a wall for making THESE steps cheaper, and for nothing else. It cannot see a broken library, a lock or a thread that does everything: a bug like the PhysX one that UnhobbleX cures keeps this number low "
                 "whatever you leave out here, and its cure gave up to 15 times. Never a reason to stop.")
        L.append(f"What is left, {1000 / max(fps, 1):.1f} ms per frame, is not in these steps. " + (f"The goal of {dream:g} fps needs more than they hold: the missing part is on the other side. Look there now: {ME} hunt \"{a.game}\"" if dream and fps < dream else "Room enough here: go down the price list."))
        return r, "\n".join(L)
    if a.what == "set":
        r = lab.set_values(name, a.values, a.reset)
        return r, "Held now: " + (", ".join([f"{k}={v}" for k, v in r["set"].items()] + [f"{k} at {v.split()[1]} during every test" for k, v in r["hold"].items()]) or "nothing, all keys are as in patch.ini") + ("" if a.values or a.reset else ". (--reset lets go of everything)")
    if a.what == "prove":
        mode = ledger.fidelity(name)
        if mode == "exact" and not a.exact:
            raise Fail("Exact mode needs --exact project/candidate.")
        if a.trade and (mode in ("visual", "exact") or a.exact or a.same_picture):
            raise Fail("A trade conflicts with the chosen output requirement.")
        if not (a.trade or a.same_picture or a.exact):
            raise Fail("Is the picture the same with it? `lab look` and your own eyes say so. Then: --same-picture, or --trade \"<what gets worse>\".")
        before = sorted(f"{x['name']} ({x['id'][:15]})" for x in installed(name) if x["name"] != "lab")
        a.name = a.name or time.strftime("proof-%m%d-%H%M")
        trade = bool(a.trade) or any(m.get("trade") for m in installed(name))
        if trade and (a.exact or mode in ("exact", "visual")):
            raise Fail("Undo the installed trade before this comparison.")
        def verify(items):
            return rewrite.evidence(scan.scan(g), a.exact, rewrite.enabled(items))
        if a.play and not a.scene:
            a.scene = scene.label(scene.read(name, a.play))
        with_scene(a, g, lambda d: lab.prove(name, a.name, a.runs, a.seconds, before, a.scene or "", not a.background, say, trade, a.everything, verify=verify if a.exact else None, play=d, **wish(a)))
        return do_bench(argparse.Namespace(what="compare", game=a.game, before=f"{a.name}-off", after=f"{a.name}-on"))
    if a.what == "look":
        r = lab.look(name, **wish(a))
        return r, f"Picture with the change: {r['verdict'].upper()}. {r['why']}\n  look yourself: {r['shots']['A'][0]}\n                 {r['shots']['B'][0]}\n  heatmap: {r['heatmap']}\n" + "\n".join(r["notes"])
    if a.what == "keep":
        s = scan.scan(g)
        values = dict(x.split("=", 1) if "=" in x else (x, "1") for x in a.values)
        refs = rewrite.for_keep(s, values, a.shader, a.verified_by or "") if a.verified_by or ledger.fidelity(name) == "exact" else []
        r = lab.to_patch(s, a.name, values, a.shader)
        if refs:
            rewrite.receipt(name, r, refs)
        return r, (f"Built {r['dll']}, build {r['build']}. This is the patch on its own, without the lab.\n"
                   + (f"Nothing calls {', '.join(r['unused'][:8])}. Forgotten in install()?\n" if r["unused"] else "") +
                   ("Exact on recorded fields only. Check the integrated result in motion.\n" if refs else "Check stills and motion. Disclose any permitted trade with --trade.\n") +
                   f"Install it: close the game, then\n  {ME} lab off \"{a.game}\"\n  {ME} apply \"{a.game}\" --name {a.name} --put \"{r['dll']}\" --put \"{r['ini']}\" --leaves {a.name}.log\n"
                   f"Start the game once more and go to the spot: {a.name}.log must say build {r['build']}, no NOT active, and \"on but not used yet: none\".")
    if a.what == "off":
        r = lab.off(name)
        still = [f"  {m['name']} ({m['id']})" + (f", a trade: {m['trade']}" if m.get("trade") else "") for m in installed(name)]
        return r, "\n".join([f"The lab is out of {name}. Your code and all results stay in {lab.folder(name)}"] + [f"  left: {x}" for x in r["left"]]
                             + (["Still changed in this game. Was one of these only for testing (a window mode, a frame cap)? Then `fps undo` it now:"] + still if still else [])
                             + ["Settings you changed inside the game or in its files by hand are not in this list: put those back too."])
    r = lab.status(name)
    L = [f"Installed: {'yes' if r['installed'] else 'no'}. Game: {'running' if r['running'] else 'not running'}" + (f", lab inside, {r['fps'] or '?'} fps, build {r['build']}." if r["lab_inside"] else "."),
         f"Your code: {r['patch']}", f"{r['tries']} tries so far. Held: " + (", ".join(f"{k}={v}" for k, v in r["set"].items()) or "nothing")]
    if st := lab.state(name):
        L += [f"Spot: {st['spot']['text']}"] if st.get("spot") else ["No spot saved: `fps lab spot` makes the way back after a crash short."]
        L += [f"{len(lab.waiting(name))} ideas in the queue."] if lab.waiting(name) else []
    L += [f"! It waits for an answer: {x}" for x in r["dialogs"]] + ([f"Last time it ended {r['ended']}."] if "ended" in r else []) + [f"  exception {x}" for x in r.get("last_errors", [])]
    return r, "\n".join(L)


def do_scene(a):
    if a.what == "do":
        exe = exe_of(scan.scan(games.find(a.game)))
        sc = scan.scan(games.find(a.game))
        scene.guard(sc, a.saves, a.no_saves or "")
        p = hands.parse(a.steps)
        win.show(exe)
        with win.Watchdog(exe) as dog, hands.Hands(exe) as h:
            h.play(p["events"], p["seconds"], None, dog.check)
        shots = win.shots(exe, scene.folder(sc["name"]), "now")
        return {"shots": [str(x) for x in shots]}, "Done. What the game shows now: " + ", ".join(map(str, shots))
    g = games.find(a.game)
    name = g["name"]
    if a.what == "list":
        every = [scene.read(name, x) for x in scene.names(name)]
        return every, "\n".join(map(scene.describe, every)) or f"No scenes for {name} yet. The user plays one: {ME} scene record \"{a.game}\" --name <name> --text \"<which place>\". Or write it from steps: {ME} scene write --help"
    sc = scan.scan(g)
    if a.what == "saves":
        if a.put_back is not None:
            r = scene.put_back(name, exe_of(sc), a.put_back)
            return r, f"{r['files']} save files are as they were at {r['from']}. What was there until now: {r['before'] or 'nothing'}"
        r = scene.guard(sc, a.saves, a.no_saves or "")
        return r, f"Saves: {', '.join(r['folders']) or r.get('why')}. Copy: {r['zip'] or 'none'}"
    scene.allowed(sc)
    if a.what == "write":
        s = scene.write(name, exe_of(sc), a.name, a.text, a.way, a.run, a.back)
        return s, scene.describe(s) + f"\nPlay it once and look: {ME} scene check \"{a.game}\" {a.name}"
    if a.what == "record":
        s = scene.record(name, exe_of(sc), a.name, a.text, a.mark, a.way, not a.no_back, tell=say)
        return s, scene.describe(s) + f"\nNow let it play itself, hands off: {ME} scene check \"{a.game}\" {a.name}"
    safe = scene.guard(sc, a.saves, a.no_saves or "")
    if a.what == "check":
        s = scene.check(name, a.name, a.times, say)
        text = scene.describe(s)
    else:
        with win.Watchdog(exe_of(sc)) as dog, scene.Driver(name, a.name, dog.check, say) as d:
            d.loop(a.minutes * 60)
            s = {"rounds": len(d.windows)}
        text = f"{s['rounds']} rounds of {a.name} played."
    if safe["zip"] and (new := scene.changed_saves(safe["zip"])):
        text += f"\nThe game wrote {len(new)} save files meanwhile, for example {new[0]}. The copy from before is {safe['zip']}. Back, with the game closed: {ME} scene saves \"{a.game}\" --put-back"
    return s, text


def do_session(a):
    g = games.find(a.game)
    name = g["name"]
    if a.what == "stop":
        session.end(name)
        return {}, "The recording ends now."
    if a.what == "list":
        every = [session.read(name, x) for x in session.names(name)]
        return [{k: v for k, v in x.items() if k != "parts"} for x in every], "\n".join(f"{x['name']}  {x['play_seconds'] / 60:.0f} min of play, {x['avg_fps']} fps, 1% low {x['low1_fps']}" for x in every) or "None yet."
    if a.what == "show":
        r = session.read(name, a.name or "")
        return r, session.describe(r)
    if a.what == "against":
        r = session.against(name, a.label, a.name or "", a.play_seconds)
        return r, session.describe_against(r)
    if a.what == "turns":
        r = switch.turns(name, a.seconds, say)
        return r, switch.describe(r)
    s = scan.scan(g)
    if a.what == "ready" and not a.lab and s["bits"] == 64 and "d3d12" in [*s["apis"], *s["apis_possible"]] and not switch.installed(name):  # it records more, and lives in games that the old timer closed
        if door.active(name):
            return {"door": True}, f"The recorder is in {name} already (the door)."
        return do_door(argparse.Namespace(what="in", game=a.game))
    if a.what == "ready":
        r = session.prepare(s, say)
        return r, (f"The recorder is in {name}" + (" already" if r["already"] else f" (as {r['proxy']}.dll)") + (f", with the {r['timer']} timer for graphics steps." if r["timer"] else ", counting frames; no graphics timer.")
                   + f"\nThen, while the user plays: {ME} session record \"{a.game}\"\nOut again: {ME} lab off \"{a.game}\"")
    if a.presentmon:
        r = session.external(name, Path(exe_of(s)).name, a.minutes or 60, say)
        return r, session.describe(r) + "\nPresentMon only. GPU work overlap is unknown."
    if door.active(name):
        r = door.record(name, a.minutes or 10, a.wait, say)
        if r.get("price"):
            ledger.price_gpu(name, r["price"], f"{r['play_seconds'] / 60:.0f} minutes of real play, session {r['name']}", drawn_by="d3d12")
        return r, session.describe(r) + f"\n{r['saved']} steps saved for the search. The prices of real play are in the books.\nNext: {ME} next \"{a.game}\""
    r = session.record(name, a.minutes or 60, a.wait, tell=say)
    return r, session.describe(r) + f"\nWhat every step cost in real play, into the books: {ME} price \"{a.game}\" --session {r['name']}"


def do_keys(a):
    s = scan.scan(games.find(a.game))
    if a.values:
        patch.allowed(s)
        if any("=" not in x for x in a.values):
            raise Fail("Write key=value; 0 = off.")
        r = switch.set_keys(s["name"], exe_of(s), dict(x.split("=", 1) for x in a.values))
        return r, f"{r['patch']}: {', '.join(a.values)}. " + ("It counts now, in the running game." if r["now"] else "It counts from the next start of the game." if r["needs_restart"] else "It counts when the game starts.")
    there = switch.installed(s["name"])
    return there, "\n".join(f"{p['name']} ({p['ini']})\n" + "\n".join(f"  {k['key']}={k['value']:<4} {k['what'][:150]}" + (" [from the start of the game]" if k["start"] else "") for k in p["keys"]) for p in there) or f"No finished patch with keys is in {s['name']}."


def do_hunt(a):
    s = scan.scan(games.find(a.game))
    ledger.need_goal(s["name"], a.game)
    ledger.touch(s["name"])
    folder = bench.runs_dir(s["name"])
    found = sorted(folder.glob("profile-*.json"), key=lambda p: p.stat().st_mtime)
    p = profile.load(folder, a.label) if a.label else json.loads(found[-1].read_text("utf-8")) if found else None
    cpu = ledger.read(s["name"])["prices"].get("cpu")
    leads = hunt.look(s, p, a.fps or (cpu or {}).get("fps"))
    ledger.hunted(s["name"], leads, bool(p))
    return leads, hunt.describe(leads, bool(p)) + ("\nThis game has anti-cheat: nothing of this goes into it. Look for a setting, a launch option or a driver switch that avoids it." if s["anticheat"] else "")


def do_price(a):
    s = scan.scan(games.find(a.game))
    name = s["name"]
    ledger.need_goal(name, a.game)
    ledger.touch(name)
    if a.profile:
        if not a.fps:
            raise Fail("--fps: the frame rate while that profile was recorded.")
        ledger.price_cpu(name, profile.load(bench.runs_dir(name), a.profile), a.profile, a.fps)
    if a.gpu:
        if not timer_fits(s):
            raise Fail("The timer reads Direct3D 12 (64-bit) and Direct3D 11 games only. Take the numbers from RenderDoc, PIX or Nsight: --gpu-steps \"shadows=2.4\" ... --fps <fps> --source <tool>")
        where = str(lab.folder(name) / "gpu-steps.txt") if a.gpu is True else a.gpu
        end = gpu.read(where)["seconds"]
        r = gpu.read(where, max(0, end - a.last), 1e9, a.detail)
        ledger.price_gpu(name, r, f"the graphics timer, last {a.last:g} s", gpu.drawn_at(r), lab._timer(lab._saved(name)) if a.gpu is True else "")
    if a.session is not None:
        r = session.read(name, a.session)
        if not r.get("price"):
            raise Fail("That session has no graphics timing in it.")
        ledger.price_gpu(name, r["price"], f"{r['play_seconds'] / 60:.0f} minutes of real play, session {r['name']}", gpu.drawn_at(r["price"]), r["api"])
    for which, steps in (("gpu", a.gpu_steps), ("cpu", a.cpu_steps)):
        if steps:
            if not a.fps:
                raise Fail("--fps: the frame rate while these were measured.")
            ledger.price_by_hand(name, which, a.fps, steps, a.source)
    b = ledger.read(name)
    return b["prices"], ledger.price_text(b)


def do_tried(a):
    s = games.find(a.game)
    ledger.need_goal(s["name"], a.game)
    ledger.touch(s["name"])
    t = ledger.tried(s["name"], a.step, a.cure or "", a.proof, a.why_not or "", a.what or "")
    ok, why = ledger.closed(ledger.read(s["name"]), t["step"])
    return t, f"{t['result']} ({t['gain']:+.1%}) on {t['step'][:100]}\n" + (f"This step is dealt with: {why}." if ok else f"This step is still open: {why}.")


def do_quit_check(a):
    s = scan.scan(games.find(a.game))
    if a.user_said_stop:
        ledger.stop(s["name"], a.user_said_stop)
    r = ledger.quit_check(s["name"], timer_fits(s), rungs(s))
    text = ledger.quit_text(r)
    if not r["ok"] and not a.json:
        raise Fail(text)
    return r, text


def do_status(a):
    name = games.find(a.game)["name"]
    text = ledger.status(name, a.suspect or "", a.next or "")
    return {"line": text}, text


def do_report(a):
    s = scan.scan(games.find(a.game))
    r = ledger.quit_check(s["name"], timer_fits(s), rungs(s))
    if not r["ok"]:
        raise Fail("No report yet.\n" + ledger.quit_text(r))
    text = ledger.report(s["name"], [m for m in changes.history() if m["game"] == s["name"]])
    return {"report": text}, text


def do_shots(a):
    s = scan.scan(games.find(a.game))
    spot = storage.home() / "looks" / f"{time.strftime('%Y%m%d-%H%M%S')}-{a.name}"
    got = win.shots(a.process or exe_of(s), spot, a.name, a.count, a.every)
    return [str(p) for p in got], "\n".join(["Open them and look: sharp? right place? any overlay in a corner?"] + [f"  {p}" for p in got])


def do_crash(a):
    if Path(a.game).suffix.lower() in (".dmp", ".mdmp") and Path(a.game).is_file():
        files, puts = [Path(a.game)], []
    else:
        s = scan.scan(games.find(a.game))
        files = crash.newest(s["name"], Path(s["path"]), exe_of(s), a.days)
        puts = [Path(f["path"]).name for m in installed(s["name"]) for f in m.get("files", []) if f["path"].lower().endswith(".dll")]
        if not files:
            raise Fail(f"No crash file from the last {a.days:g} days. Windows writes one to %LOCALAPPDATA%\\CrashDumps only when that is switched on; the lab's own notes: `fps lab status`.")
    r = crash.read(files[0])
    r["ours"] = crash.ours(r, puts)
    return r, crash.describe(r, puts) + (f"\n{len(files) - 1} older ones: " + ", ".join(p.name for p in files[1:6]) if files[1:] else "")


def opened(a):
    s = scan.scan(games.find(a.game))
    if s["anticheat"]:
        raise Fail(f"{s['name']} uses {', '.join(s['anticheat'])}, which treats reading its memory as an attack. Not done.")
    return s, *live.open_game(exe_of(s), s["exe"])


def do_live(a):
    s, main_, mods_, p = opened(a)
    try:
        if a.names or a.settings is not None:
            r = live.names(main_, a.names, bool(p)) if a.names else live.settings(main_, a.settings)
            if a.names:
                L = [f"{x['at']:#x}  {x['kind']:<8} {x['name'][:140]}" + (f"  = {x['i']}" + (f" / {x['f']}" if x["f"] else "") if "i" in x else "") for x in r]
            else:
                L = [x["name"] + (f"  (in a table at {x['table']:#x})" if x["table"] else "") for x in r]
            return r, "\n".join(L[:a.most] + ([f"... {len(L) - a.most} more: a narrower pattern, or --most"] if len(L) > a.most else [])) or "Nothing with that name."
        if a.text:
            r = live.text(main_, a.text)
            L = []
            for x in r:
                L.append(f"\"{x['text']}\" at {x['at']:#x}")
                L += [f"  used by code at {u['at']:#x}, in the function at {u['in']:#x}" for u in x["code"]]
                L += [f"  table entry at {t['at']:#x}: " + "  ".join(f"{v['at']:#x}={v['i']}" + (f"/{v['f']}" if v["f"] else "") for v in t["values"]) for t in x["pointers"]]
            return r, "\n".join(L) or "That name is not in the exe." + ("" if p else " (Read from the file. Some games are packed there: try again while it runs.)")
        if not p:
            raise Fail("The game is not running.")
        if a.peek:
            r = live.peek(p, main_, a.peek)
            return r, "\n".join(f"{x['at']}:{x['type']} = {x['value']}" for x in r)
        if a.find is None:
            raise Fail("Give --text, --names, --settings, --find or --peek.")
        r = live.search(p, main_, a.find, a.type, lab.folder(s["name"]).name, a.again)
        return {"places": len(r), "at": [f"{x:#x}" for x in r[:50]]}, f"{len(r)} places hold {a.find:g}" + (": " + ", ".join(f"{x:#x}" for x in r[:20]) if r else ".") + (
            "\nChange it in the game's menu, then search again with the new value and --again." if len(r) > 5 else f"\nTry one: {ME} lab try \"{a.game}\" \"<what>\" --mem {r[0]:#x}:{a.type}={a.find:g},<other value>" if r else "")
    finally:
        if p:
            p.close()


def do_code(a):
    _, main_, mods_, p = opened(a)
    try:
        m, rva = live.address(a.address, mods_, main_)
        r = live.code(m, rva)
        L = [f"{r['name']}, {r['size']} bytes" + ("" if p else " (from the file; packed games show nonsense here, then read it while the game runs)")]
        L += [f"  {x['at']:#x}  {x['text']}" for x in r["code"][:a.lines]] + ([f"  ... {max(0, len(r['code']) - a.lines) + r['more']} more"] if len(r["code"]) > a.lines or r["more"] else [])
        if a.callers:
            r["callers"] = live.users(m, r["start"])
            L += [f"{len(r['callers'])} places use it:"] + [f"  {u['at']:#x} {u['how']} it, in the function at {u['in']:#x}" for u in r["callers"][:30]]
        return r, "\n".join(L + ["To replace or time it: " + r["detour"]])
    finally:
        if p:
            p.close()


def do_shader(a):
    where = lab.folder(games.find(a.game)["name"])
    if a.what == "show":
        text = shader.show(where, a.hash)
        return {"code": text}, text
    if not a.source:
        raise Fail("--source: your .hlsl file.")
    p = shader.build(Path(a.source), a.hash, a.target, where / "replace", a.entry, a.half, a.define)
    return {"file": str(p)}, f"Built {p}\nCompare it with the game's own, inside the running game: {ME} lab try \"{a.game}\" \"<what>\" --shader {a.hash}\nDirect3D 11: does it draw the same, byte for byte? {ME} lab same \"{a.game}\" --shader {a.hash}"


def do_compact(a):
    s = scan.scan(games.find(a.game))
    if a.apply:
        m = compact.apply(s, a.algo, a.force)
        return {k: v for k, v in m.items() if k != "packed"}, (
            f"{storage.human(m['before'])} -> {storage.human(m['now'])} on disk, {storage.human(m['before'] - m['now'])} saved "
            f"({len(m['packed'])} files, {a.algo}).\nMeasure again: loading and hitches must not get worse.\nUndo: {ME} undo {m['id']}")
    e = compact.estimate(s, a.algo)
    L = [f"{e['game']}: {storage.human(e['on_disk'])} on disk. {a.algo} would save about {storage.human(e['saving'])} "
         f"({e['saving'] / max(1, e['on_disk']):.0%}). Nothing was changed."]
    L += ["It ships DirectStorage: do not compress it."] if e["directstorage"] else []
    return {**e, "files": len(e["files"])}, "\n".join(L)


def do_storage(a):
    r = storage.report()
    L = [f"{storage.human(r['total'])} in {r['folder']}"]
    L += [f"  {storage.human(n):>10}  {storage.WHAT[k]}" for k, n in r["kept"].items() if n]
    L += [f"  {storage.human(n):>10}  {storage.WHAT[k]}: `{ME} clean` removes it" for k, n in r["can_go"].items() if n]
    return r, "\n".join(L + [f"Cleans itself: such files go after {storage.DAYS} days, or sooner above {storage.human(storage.LIMIT)}."])


def do_clean(a):
    n = storage.clean()
    return {"freed": n}, f"Freed {storage.human(n)}. Backups of changes still in place, results and notes were kept."


def do_uninstall(a):
    r = storage.remove(a.notes_too)
    L = [f"Freed {storage.human(r['freed'])}."] + ([f"Left in {r['folder']}: {', '.join(r['left'])}"] if r["left"] else [])
    return r, "\n".join(L + ["Two things only the user can do:", "  remove the skill or plugin itself from their agent",
                             '  take back the recording permission, as administrator: net localgroup "Performance Log Users" "%USERNAME%" /delete'])


def do_changes(a):
    hist = [m for m in changes.history() if not a.id or a.id in m["id"]]
    if a.id and len(hist) == 1 and hist[0]["kind"] == "snapshot":
        d = changes.diff(hist[0])
        return d, "\n".join(f"{k}: {', '.join(v) or 'nothing'}" for k, v in d.items())
    data = [{k: v for k, v in m.items() if k not in ("listing", "packed")} for m in hist]
    return data, "\n".join(f"{'undone ' if m['undone'] else 'active '} {m['id']}  {m['game']}: {m['name']}" for m in hist) or "No changes made."


def do_undo(a):
    if a.all:
        r = changes.undo_all(games.find(a.id)["name"] if a.id else None)
        return r, "\n".join([f"Undone: {len(r['undone'])}"] + [f"  {x}" for x in r["undone"]] + [f"  left: {x}" for x in r["left"]]
                            + [f"  FAILED {x}" for x in r["failed"]])
    if not a.id:
        raise Fail("Which one? Give an id from `fps changes`, or --all.")
    r = changes.undo(a.id, a.force)
    return r, "\n".join([f"Undone: {r['id']}"] + [f"  restored {x}" for x in r["restored"]] + [f"  left: {x}" for x in r["left"]])


def do_vet(a):
    v = github.vet(a.repo)
    return v, "\n".join([f"{v['repo']}: {v['verdict'].upper()} (score {v['score']}, lower is better)"]
                        + [f"  - {x}" for x in v["against"]] + [f"  + {x}" for x in v["for"]]
                        + ["This is a smell test, not a virus scan. Read what the tool does before running it."])


def do_get(a):
    r = github.get(a.repo, a.file, a.accept_unproven, a.keep)
    return r, (f"{r['vet']['repo']} {r['version']} ({r['vet']['verdict']})\n  {r['file'] or a.file}\n  sha256 {r['sha256']}"
               + (" (matches GitHub)" if r["checked_against_github"] else " (GitHub gives no checksum for this file)")
               + (f"\n  extracted to {r['extracted']}" if r["extracted"] else "\n  not extracted: open it with 7-Zip"))


def do_radar(a):
    r = github.radar(kb.load(), a.discover, a.days)
    L = ["## Newer than the note"] + [f"- **{u['id']}** {u['seen']} -> {u['latest']} ({u['date']}) https://github.com/{u['repo']}/releases" for u in r["updates"]]
    L += [] if r["updates"] else ["Every tool is at the version its note describes."]
    if a.discover:
        L += ["", "## New repos worth a look"] + [f"- [{n['repo']}](https://github.com/{n['repo']}) {n['stars']} stars, {n['verdict']}: {n['about']}" for n in r["new"]]
        L += ["", f"{r['hidden']} more were hidden because they fail the trust check."]
    return r, "\n".join(L)


def do_kb(a):
    if a.what == "search":
        hits = kb.search(" ".join(a.args))
        return [{k: v for k, v in n.items() if k != "body"} for n in hits], "\n".join(
            f"{n['id']}  [{n['kind']}, {n['evidence']}, {n['origin']}]  {n['title']}" for n in hits[:15]) or "Nothing yet."
    if a.what == "show":
        n = next((n for n in kb.load() if n["id"] == (a.args or [""])[0]), None)
        if not n:
            raise Fail("No such note. Try `fps kb search`.")
        text = Path(n["path"]).read_text("utf-8")
        for x in n["hides"]:
            text += f"\n======== Another note on the same thing ({x['origin']}, checked {x['checked']}). Read it too: {x['path']}\n" + Path(x["path"]).read_text("utf-8")
        return n, text
    if a.what == "new":
        s = scan.scan(games.find(" ".join(a.args)))
        table = ""
        if a.compare:
            _, table = do_bench(argparse.Namespace(what="compare", game=s["path"], before=a.compare[0], after=a.compare[1]))
        p = kb.new(s, hw.read(), table)
        return {"path": str(p)}, f"Fill in every TODO: {p}\nThen: {ME} kb check \"{p}\""
    if a.what == "check":
        paths = [Path(x) for x in a.args] or sorted((kb.SKILL_DIR / "knowledge").glob("*/*.md"))
        bad = [b for p in paths for b in kb.check(p)]
        if bad:
            raise Fail("\n".join(bad))
        return {"checked": len(paths)}, f"{len(paths)} notes are fine."
    if a.what == "share":
        url = kb.share_url(Path(a.args[0]))
        return {"url": url}, f"Show the user the note, then this link. They read it and click; nothing is sent before that:\n{url}"
    if a.what == "result":
        s = scan.scan(games.find(" ".join(a.args)))
        if not a.compare or not a.settings:
            raise Fail("Needs --compare <before> <after> and --settings \"<quality, upscaler, what else matters>\". --what <name of the patch or fix>, --trade if the picture got worse.")
        t = bench.compare(s["name"], *a.compare)
        kept = (ledger.read(s["name"])["goal"] or {}).get("target") or {}
        h = hw.read()
        m = choose.machine(h, s["resolution"]) if not t["on"] else kept if kept.get("id") == t["on"] else choose.target(t["on"])
        note = next(iter(kb.candidates(set(s["facts"]) | set(h["facts"]), False)["games"]), None)
        p = kb.result(note["id"] if note else "-".join("".join(c if c.isalnum() else " " for c in s["name"].lower()).split()), s["name"], m, t, a.of or a.compare[1], a.settings, a.trade or "")
        return {"path": str(p)}, f"{p.read_text('utf-8')}\nSaved: {p}\nIt helps the next one with such a machine, also when it says that nothing was gained. Offer the user to share it: {ME} kb share \"{p}\""
    n = kb.sync()
    return {"synced": n}, f"{n} notes synced."


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="fps", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    sub = p.add_subparsers(dest="cmd", required=True)

    def cmd(name, fn, text):
        c = sub.add_parser(name, help=text, description=text, parents=[common])
        c.set_defaults(fn=fn)
        return c

    def picture(c):
        c.add_argument("--same-picture", action="store_true", help="the picture stays as it is")
        c.add_argument("--trade", metavar="WHAT", help="what gets worse in the picture, or: generated frames. Locked until quit-check passes")
        c.add_argument("--user-asked", metavar="WORDS", help="the user asked for exactly this: their words")
        c.add_argument("--as-chosen", action="store_true", help="this brings the game to the quality from `goal --quality`; only before the first measurement")
    cmd("games", do_games, "list installed games (Steam, Epic, GOG, Ubisoft, Xbox)")
    c = cmd("scan", do_scan, "what a game is made of, and which known fixes match it")
    c.add_argument("game", help="name, folder or exe")
    c.add_argument("--facts", action="store_true", help="also list every fact notes can match on")
    cmd("hw", do_hw, "this PC, and what is quietly costing frames (read-only)")
    c = cmd("goal", do_goal, 'turn "optimize my game" into the brief to work from')
    c.add_argument("game")
    c.add_argument("--complaint", help="what the user said is wrong, in their words")
    c.add_argument("--times", default="10x")
    c.add_argument("--fps", type=float, help="the frame rate to reach; without it, what the screen can show")
    c.add_argument("--limited-to", metavar="WHAT", help="the user holds the machine back on purpose: \"30 W\", \"battery\", \"60 percent power\". It makes a target hard that is already reached")
    c.add_argument("--quality", choices=choose.QUALITY, help="the picture quality the user wants to play at; set before the first measurement")
    c.add_argument("--fidelity", choices=list(ledger.LEVELS), help="the largest allowed difference. " + "; ".join(f"{k}: {v}" for k, v in ledger.LEVELS.items()))
    c.add_argument("--start", choices=list(choose.STARTS), help="what the user chose: " + "; ".join(f"{k} = {v}" for k, v in choose.STARTS.items()))
    c.add_argument("--user-chose", metavar="WORDS", help="with --start finished: their own words")
    c.add_argument("--for", dest="for_", metavar="MACHINE", help="it is for another machine: steam-deck, or \"gpu=..., vram=8, screen=1920x1080, hz=144\"")
    c = cmd("options", do_options, "before the work: what is there for this game, how this PC differs from where it was measured, and what to ask the user")
    c.add_argument("game")
    c.add_argument("--for", dest="for_", metavar="MACHINE", help="another machine: steam-deck, or \"gpu=..., vram=8, screen=1920x1080, hz=144\"")
    c = cmd("pack", do_pack, "the finished patch as a zip for another machine, such as a Steam Deck, with the steps in it")
    c.add_argument("game")
    c.add_argument("--for", dest="for_", metavar="MACHINE")
    c.add_argument("--name", help="which patch, if there are several")
    c = cmd("bench", do_bench, "record frame times and compare them honestly")
    b = c.add_subparsers(dest="what", required=True)
    b.add_parser("setup", parents=[common], help="download PresentMon and explain the one-time permission")
    for name in ("run", "import"):
        x = b.add_parser(name, parents=[common])
        x.add_argument("game")
        if name == "import":
            x.add_argument("files", nargs="+", help="PresentMon, CapFrameX or MangoHud CSV files")
            x.add_argument("--on", metavar="MACHINE", help="recorded on another machine: steam-deck, ...")
        else:
            x.add_argument("--runs", type=int, default=3)
            x.add_argument("--seconds", type=int, default=60)
            x.add_argument("--delay", type=int, default=5)
            x.add_argument("--benchmark", action="store_true", help="this is the game's built-in benchmark, not the real game")
            x.add_argument("--trade", action="store_true", help="the picture is lower than the user's own settings, or frames are generated")
            x.add_argument("--background", action="store_true", help="do not mind when another window is in front")
            x.add_argument("--play", metavar="SCENE", help="a scene of your own that plays itself (`fps scene`); it decides how long a run is")
        x.add_argument("--label", required=True, help="baseline, dxvk, ...")
        x.add_argument("--scene", help="the exact spot, so it can be repeated")
        x.add_argument("--process", help="exe name, if the scan picked the wrong one")
    x = b.add_parser("same", parents=[common], help="does the built-in benchmark work like the real game?")
    x.add_argument("game")
    x.add_argument("benchmark", help="label recorded with --benchmark")
    x.add_argument("real", help="label recorded in the user's own spot")
    x = b.add_parser("compare", parents=[common])
    x.add_argument("game")
    x.add_argument("before")
    x.add_argument("after")
    c = cmd("wiki", do_wiki, "ask PCGamingWiki: built-in benchmark, frame cap, how to lift it and what breaks")
    c.add_argument("game")
    c = cmd("install", do_install, "put a finished, measured patch into the game: one command, with undo. Now for: " + ", ".join(patch.ready().values()))
    c.add_argument("game")
    c.add_argument("--name", help="which one, if there are several")
    c = cmd("below-low", do_below_low, "Far Cry 6: make its lowest setting lower than the menu allows. A trade: the picture loses things. One added pair of files, with undo")
    c.add_argument("game")
    c.add_argument("--user-asked", metavar="WORDS", help="the user asked for exactly this: their words")
    c = cmd("preflight", do_preflight, "what to ask the user once before the first start: charger, recording, overlays, memory")
    c.add_argument("game", nargs="?", help="not needed: it looks at the PC")
    c = cmd("mods", do_mods, "mods and bug fixes other people already made for this game, each judged")
    c.add_argument("game")
    c = cmd("look", do_look, "does it still look the same? Butteraugli on screenshots")
    c.add_argument("--before", nargs="+", required=True, help="two or more shots of the unchanged game, same spot")
    c.add_argument("--after", nargs="+", required=True, help="one or more shots with the change")
    c = cmd("apply", do_apply, "change files, with a backup and an undo")
    c.add_argument("game")
    c.add_argument("--name", required=True)
    c.add_argument("--put", action="append", default=[], metavar="SRC[=DEST]", help="copy a file in; DEST is relative to the exe's folder")
    c.add_argument("--ini", action="append", default=[], metavar="FILE::SECTION::KEY=VALUE",
                   help="For XML use FILE::ELEMENT::ATTRIBUTE=VALUE on a unique element with an existing attribute.")
    c.add_argument("--leaves", action="append", default=[], metavar="PATTERN", help="a log or cache the fix writes next to the exe; undo removes it too")
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("--anticheat-is-off", action="store_true",
                   help="only when the user confirmed they start the game offline with anti-cheat disabled")
    picture(c)
    c = cmd("launch", do_launch, "start the game through its own store, so it is signed in")
    c.add_argument("game")
    c.add_argument("options", nargs="*", help="launch options, after --")
    c.add_argument("--told", metavar="TEXT", help="what you told the user before this start: how long, what they will see, what to do")
    c = cmd("stop", do_stop, "ask the game to close, the polite way; never by force")
    c.add_argument("game")
    c = cmd("rewrite", do_rewrite, "capture and replay a function or shader offline before testing in the lab")
    b = c.add_subparsers(dest="what", required=True)
    for name in ("new", "run", "show"):
        x = b.add_parser(name, parents=[common])
        x.add_argument("game")
        x.add_argument("project", help="short lower-case name")
        if name == "new":
            x.add_argument("--step", required=True, help="price list entry or hitch description")
            x.add_argument("--target", required=True, help="lab key=value or shader:hash")
            x.add_argument("--contract", required=True, help="what input, return value, writes and effects mean")
        if name == "run":
            x.add_argument("--candidate", action="append", required=True, help="trusted local adapter name without .py, repeat for alternatives")
            x.add_argument("--seed", type=int, default=1)
            x.add_argument("--count", type=int, default=128)
            x.add_argument("--rounds", type=int, default=5)
            x.add_argument("--timeout", type=int, default=30, help="seconds per worker")
    c = cmd("lab", do_lab, "keep the game open and try ideas inside it: change, build, compare on against off, about 15 seconds each")
    b = c.add_subparsers(dest="what", required=True)
    for name, text in (("new", "put the lab into the game (undo: lab off)"), ("try", "one idea: flips it on and off while the game runs, and says what it gives"),
                       ("look", "does the picture change? same spot, on and off, judged by Butteraugli"), ("set", "hold keys at a value while playing, or a value in memory during every test; without any: what is held"),
                       ("add", "put an idea in the queue, tested in the order of what it could give"), ("queue", "the ideas that wait, the most promising first"),
                       ("run", "test everything in the queue, one after the other; goes on where it stopped after a crash"), ("drop", "take an idea out of the queue, with a reason"),
                       ("spot", "save the place where everything is measured, or compare with it after a restart"), ("tour", "ride or walk through the level: where is it slowest, and what is dear there"), ("ceiling", "leave out the dearest graphics steps all at once: a wall for these steps, never a reason to stop"),
                       ("ride", "up to five ideas in turns while a benchmark or a ride goes on: each meets every part of the way"),
                       ("same", "does your version of a shader draw the same, byte for byte? Direct3D 11, inside the running game"), ("watts", "what a change does to power: off and on in turns, in one start of the game"),
                       ("prove", "three runs with it and three without, in turns, in one start of the game: the proof"), ("keep", "make the lab's code a patch of its own"), ("status", "is it in, does it answer, what happened last"), ("off", "take the lab out of the game")):
        x = b.add_parser(name, parents=[common], help=text, description=text)
        x.add_argument("game")
        if name == "new":
            x.add_argument("--proxy", help="which DLL to stand in for")
            x.add_argument("--ready", metavar="PATCH", help="start from a finished patch: " + ", ".join(patch.ready()))
            x.add_argument("--let-it-pause", action="store_true", help="do not keep the game running while another window is in front (only if keeping it running makes trouble)")
            x.add_argument("--timer", choices=list(patch.TIMERS), help="which stopwatch for graphics steps, if the scan guesses wrong")
            x.add_argument("--no-timer", action="store_true", help="without the stopwatch for graphics steps")
        if name == "add":
            x.add_argument("--worth", type=float, metavar="PERCENT", help="what it could give; without it, taken from the step's price")
            x.add_argument("--by", metavar="WHO", help="which helper it came from")
            x.add_argument("--risky", action="store_true", help="may crash the game: tested last")
        if name == "drop":
            x.add_argument("number", type=int)
            x.add_argument("--why", required=True)
        if name == "run":
            x.add_argument("--minutes", type=float, default=9, help="stop after about this long; run it again to go on")
        if name == "tour":
            x.add_argument("--seconds", type=float, default=60)
        if name in ("run", "ceiling", "tour"):
            x.add_argument("--background", action="store_true", help="do not mind when another window is in front")
        if name == "spot":
            x.add_argument("text", nargs="?", help="which save, where to go, where to stand and look")
            x.add_argument("--here", action="store_true", help="yes, this is the saved place: take today's picture and speed as the usual ones")
        if name == "set":
            x.add_argument("--reset", action="store_true", help="let go of everything that is held")
        if name in ("try", "add"):
            x.add_argument("idea", help="one sentence")
            x.add_argument("--step", help="which step of the price list this is about; the result then goes into the books")
            x.add_argument("--cure", help="kind of cure: " + ", ".join(lab.CURES))
            x.add_argument("--free", action="store_true", help="not a cure, only the question: what if this step cost nothing?")
            x.add_argument("--seconds", type=float, default=20, help="at most; it stops as soon as the answer is clear")
        if name == "try":
            x.add_argument("--whole", action="store_true", help="with --free --flip: this key leaves out the entire graphics step, not a part of it")
            x.add_argument("--background", action="store_true", help="do not mind when another window is in front")
        if name == "prove":
            x.add_argument("--exact", action="append", metavar="PROJECT/CANDIDATE", help="one passing replay per key or shader")
            x.add_argument("--name", help="the runs are saved as <name>-off and <name>-on")
            x.add_argument("--scene", help="the exact spot; without it, the saved one, and the picture must fit it")
            x.add_argument("--everything", action="store_true", help="all keys that are held against none of them: the number for the whole package")
            x.add_argument("--runs", type=int, default=3)
            x.add_argument("--seconds", type=float, default=30, help="per run")
            x.add_argument("--same-picture", action="store_true", help="checked with `lab look`")
            x.add_argument("--trade", metavar="WHAT", help="what gets worse in the picture; then it never counts as the best result")
            x.add_argument("--background", action="store_true")
        if name == "ride":
            x.add_argument("--idea", action="append", required=True, metavar="TEXT", help="\"name: key=1 skip:<step> shader:<hash> 0x1234:f=1,0.5\", up to five times")
            x.add_argument("--seconds", type=float, default=60, help="at most; it ends earlier when the game does")
            x.add_argument("--parts", type=int, default=6, help="judge the way in this many pieces as well")
            x.add_argument("--every", type=int, default=16, metavar="FRAMES", help="change the idea after this many frames")
            x.add_argument("--wait", type=float, default=0, metavar="S", help="the game is about to start: wait this long for it")
        if name == "same":
            x.add_argument("--shader", required=True, metavar="HASH", help="your version of it must be built already")
            x.add_argument("--draws", type=int, default=12)
            x.add_argument("--seconds", type=float, default=30, help="at most")
        if name == "watts":
            x.add_argument("--turns", type=int, default=8)
            x.add_argument("--seconds", type=float, default=10, help="per turn")
        if name in ("ride", "prove"):
            x.add_argument("--play", metavar="SCENE", help="a scene of your own (`fps scene`) plays itself: every run goes the same way")
        if name in ("ride", "same", "watts"):
            x.add_argument("--background", action="store_true", help="do not mind when another window is in front")
        if name in ("try", "add", "look", "prove", "watts"):
            x.add_argument("--flip", action="append", default=[], metavar="KEY[=0,1]", help="a key of patch.c, with a value per side")
            x.add_argument("--mem", action="append", default=[], metavar="0xADDR:f=1,0.5", help="a value in memory (f, i, d, b)")
            x.add_argument("--code", action="append", default=[], metavar="0xADDR=C3", help="other bytes over a function's start; C3 returns at once")
            x.add_argument("--skip", action="append", default=[], metavar="STEP", help="leave out graphics steps: shader hash, part of the name, or 4096x4096")
            x.add_argument("--shader", action="append", default=[], metavar="HASH", help="your version of a shader, built with `shader build`; several with commas, or `all`")
        if name in ("set", "keep"):
            x.add_argument("values", nargs="*", metavar="KEY=VALUE")
        if name == "keep":
            x.add_argument("--verified-by", help="name of the winning whole-package lab proof with exact replays")
            x.add_argument("--name", required=True)
            x.add_argument("--shader", action="append", default=[], metavar="HASH", help="changed shaders that go into the patch; `all` = everything in the replace folder")
    x = b.add_parser("selftest", parents=[common], help="does the lab work on this PC? tries it on two pretend games")
    x.add_argument("--api", default="d3d11", choices=["d3d11", "d3d9", "d3d9ex", "gl"])
    x.add_argument("--bits", type=int, default=64, choices=[64, 32])
    x.add_argument("--warp", action="store_true", help="without a graphics card")
    x.add_argument("--only", default="", choices=["code", "d3d11", "d3d12", "scene", "door"], help="one part, while working on it; does not count as passed. scene: presses keys, so hands off. door: the Direct3D 12 door and the shader search, tested apart from the rest")
    c = cmd("scene", do_scene, "a benchmark of your own from real play, for games whose benchmark is missing or draws something else: it plays itself, again and again, and checks that it went the same way")
    b = c.add_subparsers(dest="what", required=True)
    for name, text in (("record", "the user plays it once and presses a key at the start, at the end, and back at the start"), ("write", "make it from steps, for an agent that plays by itself"),
                       ("check", "play it a few times: does it go the same way, and what is the smallest gain it can prove?"), ("play", "round after round, as a stress test"),
                       ("do", "send a few steps once, and take a picture: to find the way through a menu"), ("list", "the scenes of this game"), ("saves", "where the saves are, a copy of them now, or back to the copy")):
        x = b.add_parser(name, parents=[common], help=text, description=text)
        x.add_argument("game")
        if name in ("check", "play"):
            x.add_argument("name")
        if name in ("record", "write"):
            x.add_argument("--name", required=True, help="short, lower case: dark-corridor")
            x.add_argument("--text", required=True, help="which save or level, where, what happens")
        if name == "record":
            x.add_argument("--mark", default="f8", help="the key that says `here`; take one the game does not use")
            x.add_argument("--way", action="store_true", help="also keep what is done until the first mark: the way from the main menu")
            x.add_argument("--no-back", action="store_true", help="only two marks: no way back, so it plays once for each start of the game")
        if name == "write":
            for part, text in scene.PARTS.items():
                x.add_argument(f"--{part}", nargs="+", default=[], metavar="STEP", required=part == "run", help=text + ": key:enter hold:w+shift:2 look:900:0:0.8 click:left:0.5,0.4 wheel:-1 wait:2")
        if name == "do":
            x.add_argument("steps", nargs="+", metavar="STEP", help="key:enter  hold:w:2  look:900:0:0.8  click:left:0.5,0.4  wait:2")
        if name == "check":
            x.add_argument("--times", type=int, default=4)
        if name == "play":
            x.add_argument("--minutes", type=float, default=5)
        if name == "saves":
            x.add_argument("--put-back", nargs="?", const="", metavar="COPY", help="the newest copy, or this one; only with the game closed")
        if name in ("check", "play", "do", "saves"):
            x.add_argument("--saves", action="append", default=[], metavar="FOLDER", help="where the game keeps its saves, if the guess is wrong")
            x.add_argument("--no-saves", metavar="WHY", help="there is nothing to lose, and how you know")
    c = cmd("session", do_session, "record real play: where is it slow, what is dear there, and does the benchmark draw the same thing?")
    b = c.add_subparsers(dest="what", required=True)
    for name, text in (("ready", "put the recorder into the game (out again: lab off)"), ("record", "until the game closes, the time is up, or `session stop`"), ("stop", "end the recording"), ("show", "what a recording says"), ("list", "all recordings of this game"),
                       ("against", "does a benchmark stand for real play? its runs against a session"), ("turns", "what does the installed patch give in real play? switched on and off while the user plays")):
        x = b.add_parser(name, parents=[common], help=text, description=text)
        x.add_argument("game")
        if name == "against":
            x.add_argument("label", help="runs recorded with the lab in the game")
            x.add_argument("--play-seconds", type=int, nargs=2, action="append", default=[], metavar=("START", "END"),
                           help="restrict to verified gameplay intervals, e.g. to exclude a movie. Repeat for more.")
        if name in ("show", "against"):
            x.add_argument("--name", help="which session; the newest without it")
        if name == "record":
            x.add_argument("--minutes", type=float, help="of real play with the door in the game (10), else of recording (60)")
            x.add_argument("--presentmon", action="store_true", help="external frame times for a running game, no GPU pass timing")
            x.add_argument("--wait", type=float, default=600, metavar="S", help="for the game to start")
        if name == "ready":
            x.add_argument("--lab", action="store_true", help="the lab's recorder instead of the door, for a 64-bit Direct3D 12 game")
        if name == "turns":
            x.add_argument("--seconds", type=float, default=160)
    c = cmd("next", do_next, "the one next step for this game, from the files. Run it whenever you do not know what to do, and after every step")
    c.add_argument("game")
    c = cmd("door", do_door, "a door between a 64-bit Direct3D 12 game and Windows: prices, walls, saved frames, faster shaders, all in one start")
    b = c.add_subparsers(dest="what", required=True)
    for name, text in (("in", "put it into the closed game"), ("out", "take it out again"), ("steps", "what every graphics step costs right now"), ("walls", "leave out each step in turns, then all: what is each worth, and what holds the game up at the end?"),
                       ("grab", "save the dearest compute steps with everything they read and write, for the search"), ("bundle", "all faster shaders at once against none; halves only where they lose"),
                       ("set", "thread=1 upload=1 twins=-1: what is on in the running game"), ("prove", "everything that is on against nothing, 3 runs a side, in one start"), ("keep", "what is on as a build of its own, without the recording"), ("log", "the end of its log")):
        x = b.add_parser(name, parents=[common], help=text, description=text)
        x.add_argument("game")
        if name in ("grab", "set"):
            x.add_argument("values", nargs="*", metavar="HASH" if name == "grab" else "KEY=VALUE")
        if name in ("walls", "bundle"):
            x.add_argument("--rounds", type=int, default=4 if name == "walls" else 8)
        if name in ("prove", "keep"):
            x.add_argument("--name", required=True)
        if name == "prove":
            x.add_argument("--scene", default="", help="the save, the place, where you look")
            x.add_argument("--play", metavar="SCENE", help="a scene of your own plays itself")
            x.add_argument("--runs", type=int, default=3)
            x.add_argument("--seconds", type=float, default=20)
        if name in ("steps", "walls", "grab", "bundle", "prove"):
            x.add_argument("--background", action="store_true", help="do not mind when another window is in front")
    c = cmd("search", do_search, "with the game closed: hundreds of versions of each saved shader, checked on real frames; the fastest right one stays")
    c.add_argument("game")
    c.add_argument("hash", nargs="*", help="only these; all saved ones without it")
    c.add_argument("--near", action="store_true", help=ledger.LEVELS["near"] + ". The user's choice")
    c.add_argument("--show", action="store_true", help="write the shader's own text to a file, to change it by hand")
    c.add_argument("--text", metavar="FILE", help="start from your changed text")
    c.add_argument("--beside", action="store_true", help="although the game is running; the times are worth little")
    c = cmd("act", do_act, "ready-made actions in the game: load the save, set a preset, come back after a freeze")
    b = c.add_subparsers(dest="what", required=True)
    for name, text in (("teach", "the user does it once, between two presses of F8"), ("write", "make one from steps"), ("do", "play it, and check that the game shows its end"), ("list", "what there is"),
                       ("preset", "save or set a graphics preset, with undo"), ("recover", "from frozen, crashed or closed back into the save")):
        x = b.add_parser(name, parents=[common], help=text, description=text)
        x.add_argument("game")
        if name in ("teach", "write", "do", "preset"):
            x.add_argument("name", help=f"such as {actions.LOAD}" if name != "preset" else "such as ultra")
        if name in ("teach", "write"):
            x.add_argument("--text", required=True, help="where it starts and where it ends")
        if name == "teach":
            x.add_argument("--mark", default="f8", help="the key that says `here`")
        if name == "write":
            x.add_argument("--steps", nargs="+", required=True, metavar="STEP", help="key:enter  hold:w:2  look:900:0:0.8  click:left:0.5,0.4  wait:2")
        if name == "preset":
            x.add_argument("--save", action="store_true", help="save it instead of setting it")
            x.add_argument("--ini", action="append", default=[], metavar="FILE::SECTION::KEY=VALUE")
            x.add_argument("--file", action="append", default=[], help="a whole config file, as it is now")
            picture(x)
        if name == "recover":
            x.add_argument("--end-frozen", metavar="WORDS", help="the user allowed ending a frozen game by force: their words")
        if name in ("do", "recover"):
            x.add_argument("--saves", action="append", default=[], metavar="FOLDER", help="where the game keeps its saves, if the guess is wrong")
            x.add_argument("--no-saves", metavar="WHY", help="there is nothing to lose, and how you know")
    c = cmd("keys", do_keys, "the switches of the installed patch, and what they do; key=0 switches one off, also while the game runs")
    c.add_argument("game")
    c.add_argument("values", nargs="*", metavar="KEY=VALUE")
    c = cmd("hunt", do_hunt, "where could the ONE broken thing sit? one thread, one library, one lock: what a price list does not show")
    c.add_argument("game")
    c.add_argument("--label", help="which profile; the newest without it")
    c.add_argument("--fps", type=float, help="the frame rate while that profile was recorded")
    c = cmd("price", do_price, "the price list: what every step of a frame costs, on the processor and on the graphics card")
    c.add_argument("game")
    c.add_argument("--profile", metavar="LABEL", help="take the processor's side from this profile")
    c.add_argument("--gpu", nargs="?", const=True, metavar="FILE", help="take the graphics side from the timer in the lab (or from this timer or file)")
    c.add_argument("--last", type=float, default=20, metavar="S", help="with --gpu: the last seconds of the recording")
    c.add_argument("--detail", action="store_true", help="with --gpu: every shader a step of its own. For full-screen effects, which all draw into pictures of one size")
    c.add_argument("--session", nargs="?", const="", metavar="NAME", help="the graphics side from a recording of real play; the newest without a name")
    c.add_argument("--gpu-steps", nargs="+", metavar="NAME=MS", help="the graphics side by hand, from RenderDoc, PIX or Nsight")
    c.add_argument("--cpu-steps", nargs="+", metavar="NAME=MS")
    c.add_argument("--source", default="", help="which tool those come from")
    c.add_argument("--fps", type=float, help="the frame rate while it was measured")
    c = cmd("tried", do_tried, "put a measured result in the books: which step, which kind of cure, what came out")
    c.add_argument("game")
    c.add_argument("--step", required=True, help="part of its name in the price list, or \"hitch at 12 s\"")
    c.add_argument("--cure", help=", ".join(lab.CURES))
    c.add_argument("--proof", required=True, help="lab:<number of the try>, or bench:<label before>:<label after>; for a lead of `hunt` also none:<what you looked at, and what you saw>")
    c.add_argument("--why-not", help="why a step that would give something is not cured; needs a free test as proof")
    c.add_argument("--what", help="what you did, in one line")
    c = cmd("quit-check", do_quit_check, "may the work stop? lists what is still open")
    c.add_argument("game")
    c.add_argument("--user-said-stop", metavar="WORDS", help="only when the user said so: their words")
    c = cmd("status", do_status, "one line for the user, from the books. Send it at least every 10 minutes")
    c.add_argument("game")
    c.add_argument("--suspect", help="what you think costs most now")
    c.add_argument("--next", help="what you do next")
    c = cmd("report", do_report, "the final report, from the books; refuses until quit-check passes")
    c.add_argument("game")
    c = cmd("shots", do_shots, "pictures of the running game")
    c.add_argument("game")
    c.add_argument("--name", default="shot")
    c.add_argument("--count", type=int, default=1)
    c.add_argument("--every", type=float, default=0.5, metavar="S")
    c.add_argument("--process")
    c = cmd("crash", do_crash, "read the game's newest crash file: what, where, who called it, and is it our patch")
    c.add_argument("game", help="the game, or a .dmp file")
    c.add_argument("--days", type=float, default=2)
    c = cmd("live", do_live, "look into the running game: where a setting lives, and its value now")
    c.add_argument("game")
    c.add_argument("--text", metavar="NAME", help="find a setting's name, the code that uses it and the values next to it")
    c.add_argument("--names", metavar="PATTERN", help="the developers' own names of functions and values, with * and ?; needs the .pdb some games ship")
    c.add_argument("--settings", nargs="?", const="", metavar="START", help="names of hidden settings written in the exe, all or those that start like this")
    c.add_argument("--most", type=int, default=100, metavar="N", help="with --names or --settings: show this many")
    c.add_argument("--find", type=float, metavar="VALUE", help="every place in memory with this value")
    c.add_argument("--again", action="store_true", help="only among the places found last time")
    c.add_argument("--type", choices=list(live.TYPES), default="f", help="f number with a point, i whole number, d long number, b one byte")
    c.add_argument("--peek", nargs="+", metavar="0xADDR:f")
    c = cmd("code", do_code, "a function's machine code, who calls it, and the line that lets you replace it")
    c.add_argument("game")
    c.add_argument("address", help="0x1234 in the exe, or engine.dll+0x1234")
    c.add_argument("--callers", action="store_true")
    c.add_argument("--lines", type=int, default=80)
    c = cmd("shader", do_shader, "read a graphics shader the timer saved, or build your own version of it")
    c.add_argument("what", choices=["show", "build"])
    c.add_argument("game")
    c.add_argument("hash", help="from the price list with --detail")
    c.add_argument("--source", help="your .hlsl file")
    c.add_argument("--target", default="cs_5_1", help="cs_5_1, ps_6_0, ...")
    c.add_argument("--entry", default="main")
    c.add_argument("--half", action="store_true", help="real 16-bit numbers (float16_t, half); target 6_2 or newer")
    c.add_argument("--define", action="append", default=[], metavar="NAME=1", help="for a source with variants")
    c = cmd("profile", do_profile, "which functions in the running game eat the time, and which one is stuck during a hitch")
    c.add_argument("game")
    c.add_argument("--label", default="last")
    c.add_argument("--seconds", type=float, default=20)
    c.add_argument("--delay", type=float, default=0)
    c.add_argument("--hz", type=int, default=250)
    c.add_argument("--threads", type=int, default=8, help="how many of the busiest threads")
    c.add_argument("--process")
    c.add_argument("--code", metavar="FUNCTION", help="show this recorded function's machine code with the hot spots")
    c.add_argument("--costs", action="store_true", help="show a recorded profile as a price list and a call tree of the main thread")
    c.add_argument("--fps", type=float, help="with --costs: the fps while recording, to print milliseconds per frame")
    c = cmd("watch", do_watch, "load, clocks, power and heat of CPU and graphics card while the game runs, and what is not used")
    c.add_argument("--seconds", type=float, default=30)
    c.add_argument("--stops", action="store_true", help="does the whole computer stop now and then, and which program is at work then? For hitches with a steady beat")
    c.add_argument("--delay", type=float, default=0)
    c = cmd("patch", do_patch, "start and build a native patch: a DLL the game loads by itself")
    c.add_argument("what", choices=["new", "build"])
    c.add_argument("game", nargs="?")
    c.add_argument("--name", required=True)
    c.add_argument("--proxy", help="which DLL to stand in for; the default is the first that fits")
    c.add_argument("--ready", metavar="PATCH", help="start from a finished patch: " + ", ".join(patch.ready()))
    c.add_argument("--gpu-timer", action="store_true", help="a stopwatch for every graphics step of a Direct3D 12 game; read it with `gpu`")
    c = cmd("gpu", do_gpu, "price list of every graphics step, from the timer made with `patch new --gpu-timer`")
    c.add_argument("name", help="the timer's name, or a gpu-steps.txt")
    c.add_argument("--from", dest="start", type=float, default=0, metavar="S", help="seconds after the first picture")
    c.add_argument("--to", dest="end", type=float, default=1e9, metavar="S")
    c.add_argument("--detail", action="store_true", help="a row per shader instead of per target")
    c.add_argument("--frame", action="store_true", help="one whole frame in order: what runs when, and which queue waits for what")
    c.add_argument("--only", metavar="TEXT", help="only steps with this in their name or size, such as 4096x4096")
    c.add_argument("--top", type=int, default=20)
    c = cmd("snapshot", do_snapshot, "remember a game folder before running someone else's installer; --done right after it")
    c.add_argument("game", help="the game, or with --done the snapshot's id")
    c.add_argument("--name")
    c.add_argument("--done", action="store_true", help="note what the installer did and drop the copies it did not need")
    c = cmd("manual", do_manual, "write down a setting changed by hand, so it can be put back")
    c.add_argument("game")
    c.add_argument("--what", required=True, help="where and which, e.g. 'Graphics menu, shadow quality'")
    c.add_argument("--was", required=True)
    c.add_argument("--now", required=True)
    picture(c)
    c = cmd("changes", do_changes, "everything this tool changed")
    c.add_argument("id", nargs="?")
    c = cmd("undo", do_undo, "put files back")
    c.add_argument("id", nargs="?", help="with --all: only this game")
    c.add_argument("--all", action="store_true", help="everything, newest first")
    c.add_argument("--force", action="store_true")
    c = cmd("compact", do_compact, "make the game smaller on disk with Windows' own compression; without --apply it only estimates")
    c.add_argument("game")
    c.add_argument("--apply", action="store_true")
    c.add_argument("--algo", choices=compact.ALGOS, default="xpress8k")
    c.add_argument("--force", action="store_true", help="even with DirectStorage")
    cmd("storage", do_storage, "how much disk this tool uses, and for what")
    cmd("clean", do_clean, "delete downloads, caches and leftovers now")
    c = cmd("uninstall", do_uninstall, "delete everything this tool stored (undo everything first)")
    c.add_argument("--notes-too", action="store_true", help="also the notes you wrote")
    c = cmd("vet", do_vet, "does this GitHub repo look real?")
    c.add_argument("repo")
    c = cmd("get", do_get, "vet a repo, download one release file, verify its checksum")
    c.add_argument("repo")
    c.add_argument("file", help="file name or pattern, e.g. '*windows.zip'")
    c.add_argument("--accept-unproven", action="store_true", help="only after the user said yes")
    c.add_argument("--keep", action="store_true", help="a tool that stays in use where it is: never cleaned up automatically")
    c = cmd("radar", do_radar, "newer versions of known fixes, and new fixes nobody has written up yet")
    c.add_argument("--discover", action="store_true")
    c.add_argument("--days", type=int, default=90)
    c = cmd("kb", do_kb, "the knowledge base: search, show, new, result, check, share, sync")
    c.add_argument("what", choices=["search", "show", "new", "result", "check", "share", "sync"])
    c.add_argument("args", nargs="*")
    c.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="for `new` and `result`: the two labels")
    c.add_argument("--what", dest="of", metavar="PATCH", help="for `result`: what was in the game")
    c.add_argument("--settings", help="for `result`: quality, upscaler, what else matters")
    c.add_argument("--trade", metavar="WHAT", help="for `result`: what got worse in the picture")
    a = p.parse_args(argv)
    try:
        data, text = a.fn(a)
        if a.cmd not in ("uninstall", "storage"):
            try:
                storage.tidy()
            except OSError:
                pass  # housekeeping never gets in the way
    except Fail as e:
        print(json.dumps({"error": str(e)}) if a.json else f"error: {e}", file=sys.stdout if a.json else sys.stderr)
        remind(a)
        return 1
    print(json.dumps(data, indent=1, ensure_ascii=False) if a.json else text)
    remind(a)
    if a.cmd == "rewrite" and a.what == "run" and not any(x["matched"] for x in data["candidates"]):
        return 1
    return 0


def remind(a) -> None:
    if a.cmd not in ("status", "uninstall") and (text := ledger.due()):
        print(text, file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
