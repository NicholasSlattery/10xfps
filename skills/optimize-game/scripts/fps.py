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

from tenx import Fail, __version__, bench, caps, changes, compact, display, games, github, goal, hw, kb, launch, look, mods, patch, profile, scan, sensors, storage, wiki  # noqa: E402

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
    if found["games"]:
        L += ["", "Notes on this game (read first: fps kb show <id>)"] + [f"  {n['id']}: {n['title']} ({n['evidence']}, {n['origin']})" for n in found["games"]]
    if found["fixes"]:
        L += ["", "Known fixes that match"] + [show_fix(n) for n in found["fixes"]]
    if found["blocked"]:
        L += ["", "Blocked, because they load code into a game with anti-cheat: " + ", ".join(n["id"] for n in found["blocked"])]
    if found["myths"]:
        L += ["", "Do not be fooled by: " + "; ".join(n["title"] for n in found["myths"])]
    L += ["", "Built-in benchmark and frame cap: fps wiki \"<game>\"", f"  {s['links']['pcgamingwiki']}"]
    return show, "\n".join(L)


def do_hw(a):
    h = hw.read()
    L = [f"{h.get('cpu')}  ({h.get('cores')} cores, {h.get('threads')} threads)"]
    L += [f"{g['name']}  driver {g.get('driver')} ({g.get('driver_date')})" for g in h["gpus"]]
    L += [("Screen: " if i == 0 else "Also: ") + display.line(d) for i, d in enumerate(h["displays"])]
    L += [f"[{f['level']}] {f['what']}\n    {f['do']}" for f in h["findings"]] or ["Nothing stands out."]
    return h, "\n".join(L)


def do_goal(a):
    s = scan.scan(games.find(a.game))
    h = hw.read()
    found = kb.candidates(set(s["facts"]) | set(h["facts"]), bool(s["anticheat"]))
    limit = None
    try:
        kinds = [r.get("limit") for r in bench.read(s["name"], "baseline")["runs"]]
        limit = bench.LIMITS.get(max(set(kinds), key=kinds.count))
    except Fail:
        pass
    text = goal.brief(s, h, found, a.complaint, a.times, limit, ME, ask_wiki(s["name"], s["appid"]))
    return {"brief": text}, text


def do_wiki(a):
    try:
        g = games.find(a.game)
    except Fail:  # not installed is fine here
        g = {"name": a.game, "appid": None}
    w = wiki.look(g["name"], g.get("appid"))
    return w, f"{w['title'] or g['name']}\n" + wiki.describe(w)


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


def do_bench(a):
    if a.what == "setup":
        p = bench.presentmon()
        return {"presentmon": str(p)}, f"PresentMon is ready: {p}\n\n{bench.ACCESS_HELP}"
    g = games.find(a.game)
    if a.what == "compare":
        r = bench.compare(g["name"], a.before, a.after)
        L = [f"{r['game']}: {r['before']} -> {r['after']}  ({r['runs'][0]} and {r['runs'][1]} runs, scene: {r['scene'] or 'not named'})", "",
             "| | Before | After | Change | Verdict |", "|---|---|---|---|---|"]
        L += [f"| {x['metric']} | {x['before']} | {x['after']} | {x['change']:+.0%} | {x['verdict']} |" for x in r["rows"]]
        L += ["", f"Limit: {', '.join(r['limit_before']) or 'unknown'} -> {', '.join(r['limit_after']) or 'unknown'}"] + r["notes"]
        return r, "\n".join(L)
    out = []
    if a.what == "import":
        for f in a.files:
            for m in bench.load_all(Path(f), a.process):
                bench.save(g["name"], a.label, m, a.scene)
                out.append(m)
    else:
        exe = a.process or Path(scan.scan(g)["exe"] or "").name
        if not exe:
            raise Fail("No game exe found. Pass --process name.exe")
        tmp = bench.runs_dir(g["name"]) / "raw"
        tmp.mkdir(exist_ok=True)
        for i in range(a.runs):
            print(f"Run {i + 1} of {a.runs}: play the scene. Recording {a.seconds} s of {exe} in {a.delay} s...",
                  file=sys.stderr, flush=True)
            csv = tmp / f"{a.label}-{len(list(tmp.glob(a.label + '-*.csv'))) + 1}.csv"
            time.sleep(a.delay)
            with sensors.Watch() as w:
                bench.capture(exe, a.seconds, 0, csv)
            m = bench.load(csv, exe)
            m["load"] = w.summary()
            bench.save(g["name"], a.label, m, a.scene)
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
    return out, "\n".join(L)


def do_apply(a):
    s = scan.scan(games.find(a.game))
    m = changes.apply(s, a.name, a.put, a.ini, a.dry_run, a.anticheat_is_off, a.leaves)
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
    r = launch.start(g, scan.scan(g)["exe"] or "", a.options)
    return r, "\n".join([f"{r['exe']} is running, started through {r['through']}."]
                        + [f"! It is waiting for an answer: {x}\n  Ask the user to answer it. Safe mode can reset settings." for x in r["dialogs"]])


def do_profile(a):
    s = scan.scan(games.find(a.game))
    folder = bench.runs_dir(s["name"])
    if a.code:
        text = profile.disassemble(profile.load(folder, a.label), a.code)
        return {"code": text}, text
    if a.costs:
        r = profile.load(folder, a.label)
        return {"costs": r["costs"], "tree": r["tree"]}, profile.cost_text(r, a.fps)
    if s["anticheat"]:
        raise Fail(f"{s['name']} uses {', '.join(s['anticheat'])}, which treats a profiler as an attack. Not done.")
    exe = a.process or Path(s["exe"] or "").name
    if a.delay:
        print(f"Recording {a.seconds} s of {exe} in {a.delay} s...", file=sys.stderr, flush=True)
        time.sleep(a.delay)
    r = profile.record(exe, a.seconds, a.hz, a.threads)
    path = folder / f"profile-{a.label}.json"
    path.write_text(json.dumps(r), "utf-8")
    return {k: v for k, v in r.items() if k != "functions"}, (
        profile.describe(r) + f"\n\nSee the hot instructions of one: {ME} profile \"{a.game}\" --label {a.label} --code \"<module+0x...>\"")


def do_watch(a):
    if a.delay:
        time.sleep(a.delay)
    with sensors.Watch() as w:
        time.sleep(a.seconds)
    s = w.summary()
    return s, sensors.describe(s)


def do_patch(a):
    if a.what == "new":
        p = patch.new(scan.scan(games.find(a.game)), a.name, a.proxy)
        return {"folder": str(p)}, f"Write your code between the lines in {p / 'patch.c'}\nThen: {ME} patch build --name {a.name}"
    r = patch.build(a.name)
    return r, (f"Built {r['dll']} ({r['bits']}-bit)\nInstall, with undo: {ME} apply \"<game>\" --name {a.name} --put \"{r['dll']}\" "
               f"--put \"{r['ini']}\" --leaves {a.name}.log\nThen measure with each key in {a.name}.ini on and off.")


def do_manual(a):
    m = changes.manual(games.find(a.game)["name"], a.what, a.was, a.now)
    return m, f"Written down: {a.what}, {a.was} -> {a.now}. `{ME} undo {m['id']}` will tell how to put it back."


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
        return n, Path(n["path"]).read_text("utf-8")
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
    cmd("games", do_games, "list installed games (Steam, Epic, GOG, Ubisoft, Xbox)")
    c = cmd("scan", do_scan, "what a game is made of, and which known fixes match it")
    c.add_argument("game", help="name, folder or exe")
    c.add_argument("--facts", action="store_true", help="also list every fact notes can match on")
    cmd("hw", do_hw, "this PC, and what is quietly costing frames (read-only)")
    c = cmd("goal", do_goal, 'turn "optimize my game" into the brief to work from')
    c.add_argument("game")
    c.add_argument("--complaint", help="what the user said is wrong, in their words")
    c.add_argument("--times", default="10x")
    c = cmd("bench", do_bench, "record frame times and compare them honestly")
    b = c.add_subparsers(dest="what", required=True)
    b.add_parser("setup", parents=[common], help="download PresentMon and explain the one-time permission")
    for name in ("run", "import"):
        x = b.add_parser(name, parents=[common])
        x.add_argument("game")
        if name == "import":
            x.add_argument("files", nargs="+", help="PresentMon, CapFrameX or MangoHud CSV files")
        else:
            x.add_argument("--runs", type=int, default=3)
            x.add_argument("--seconds", type=int, default=60)
            x.add_argument("--delay", type=int, default=5)
        x.add_argument("--label", required=True, help="baseline, dxvk, ...")
        x.add_argument("--scene", help="the exact spot, so it can be repeated")
        x.add_argument("--process", help="exe name, if the scan picked the wrong one")
    x = b.add_parser("compare", parents=[common])
    x.add_argument("game")
    x.add_argument("before")
    x.add_argument("after")
    c = cmd("wiki", do_wiki, "ask PCGamingWiki: built-in benchmark, frame cap, how to lift it and what breaks")
    c.add_argument("game")
    c = cmd("mods", do_mods, "mods and bug fixes other people already made for this game, each judged")
    c.add_argument("game")
    c = cmd("look", do_look, "does it still look the same? Butteraugli on screenshots")
    c.add_argument("--before", nargs="+", required=True, help="two or more shots of the unchanged game, same spot")
    c.add_argument("--after", nargs="+", required=True, help="one or more shots with the change")
    c = cmd("apply", do_apply, "change files, with a backup and an undo")
    c.add_argument("game")
    c.add_argument("--name", required=True)
    c.add_argument("--put", action="append", default=[], metavar="SRC[=DEST]", help="copy a file in; DEST is relative to the exe's folder")
    c.add_argument("--ini", action="append", default=[], metavar="FILE::SECTION::KEY=VALUE")
    c.add_argument("--leaves", action="append", default=[], metavar="PATTERN", help="a log or cache the fix writes next to the exe; undo removes it too")
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("--anticheat-is-off", action="store_true",
                   help="only when the user confirmed they start the game offline with anti-cheat disabled")
    c = cmd("launch", do_launch, "start the game through its own store, so it is signed in")
    c.add_argument("game")
    c.add_argument("options", nargs="*", help="launch options, after --")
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
    c.add_argument("--delay", type=float, default=0)
    c = cmd("patch", do_patch, "start and build a native patch: a DLL the game loads by itself")
    c.add_argument("what", choices=["new", "build"])
    c.add_argument("game", nargs="?")
    c.add_argument("--name", required=True)
    c.add_argument("--proxy", help="which DLL to stand in for; the default is the first that fits")
    c = cmd("snapshot", do_snapshot, "remember a game folder before running someone else's installer; --done right after it")
    c.add_argument("game", help="the game, or with --done the snapshot's id")
    c.add_argument("--name")
    c.add_argument("--done", action="store_true", help="note what the installer did and drop the copies it did not need")
    c = cmd("manual", do_manual, "write down a setting changed by hand, so it can be put back")
    c.add_argument("game")
    c.add_argument("--what", required=True, help="where and which, e.g. 'Graphics menu, shadow quality'")
    c.add_argument("--was", required=True)
    c.add_argument("--now", required=True)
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
    c = cmd("kb", do_kb, "the knowledge base: search, show, new, check, share, sync")
    c.add_argument("what", choices=["search", "show", "new", "check", "share", "sync"])
    c.add_argument("args", nargs="*")
    c.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="for `new`: put this comparison in the note")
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
        return 1
    print(json.dumps(data, indent=1, ensure_ascii=False) if a.json else text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
