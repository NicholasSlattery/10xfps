"""The one next step, out of the files. Whoever reads a list of twelve steps starts with the ninth; whoever is told one thing does it.

The order is the point: everything is recorded in one go while the user plays, the walls are found before anything is written, the search runs with the game closed, all winners go in at once, and a
small thing never gets a start of the game for itself."""
from __future__ import annotations

import json
from pathlib import Path

from . import door, lab, ledger, session, win

PLAY = 300  # seconds of real play that say enough; ten minutes are asked for
OWN_START = 0.03  # of the frame: less than this only as part of a bundle


def gather(scan: dict, timer: bool, rungs: tuple) -> dict:
    """What the files say. Only facts, so that `decide` can be tested without a game."""
    game = scan["name"]
    b, where = ledger.read(game), door.folder(game)
    goal = b["goal"] or {}
    played = 0
    for n in session.names(game):
        if (session.folder(game) / n / "session.json").stat().st_mtime >= goal.get("since", 0):
            played = max(played, session.read(game, n)["play_seconds"])
    use = list((where / "use").glob("*.cso"))
    bundle = json.loads((where / "bundle.json").read_text("utf-8")) if (where / "bundle.json").is_file() else {}
    big = [s for s in ledger.dear(b) if ledger._cost(s) >= ledger.BIG * (b["prices"][s["side"]]["frame_ms"] or 1) and not ledger.closed(b, s["step"])[0]] if b["prices"] else []
    return {"game": game, "goal": bool(goal), "careful": bool(goal.get("careful") or scan["anticheat"]), "start": goal.get("start"), "door": bool(door.active(game)), "lab": bool(lab.active(game)),
            "running": bool(scan.get("exe")) and win.is_running(Path(scan["exe"]).name), "played": played, "priced": bool(b["prices"].get("gpu")), "walls": bool(b.get("walls")), "wall": ledger.wall(b) if goal else None,
            "hunt": bool(b.get("hunt")), "waiting": len(lab.waiting(game)), "saved": sorted({p.name[:16] for p in door.saved_of(game)}), "searched": sorted(p.stem for p in (where / "found").glob("*.json")),
            "winners": len(use), "bundled": bool(bundle) and bundle["at"] >= max((p.stat().st_mtime for p in use), default=0), "won": len(bundle.get("files", [])),
            "proven": any(t["result"] == "faster" and t.get("bench") and t["at"] > bundle.get("at", 0) for t in b["tries"]), "big": [f"{s['step'][:80]} ({ledger._cost(s):.1f} ms, {s['side'].upper()})" for s in big[:3]],
            "bold_tries": sum(not t["free"] and t["result"] != "nothing to do" for t in b["tries"]), "quit": ledger.quit_check(game, timer, rungs) if goal else {"ok": False, "open": [], "done": []}}


def decide(s: dict) -> dict:
    """{"stage", "do": commands with {arg} and {fps} in them, "why", "tell": what the user hears}."""
    def step(stage, do, why, tell=""):
        return {"stage": stage, "do": do, "why": why, "tell": tell}
    left = s["quit"]["open"]
    start = [] if s["running"] else ['{fps} launch {arg} --told "..."']
    if not s["goal"]:
        return step("goal", ["{fps} options {arg}", '{fps} goal {arg} --quality <...> --fidelity <...> --complaint "<their words>"'], "Ask what `options` prints, all of it in one message. Nothing is measured or changed before that.")
    if s["quit"]["ok"]:
        return step("report", ["{fps} report {arg}", "{fps} kb new {arg}"], "quit-check passes. The report comes from the books, and the note saves the next person this work.")
    if s["careful"]:
        return step("careful", ["{fps} quit-check {arg}"], "Anti-cheat: nothing goes into this game. " + (left[0] if left else ""))
    if s["start"] == "finished":
        return step("finished", ["{fps} install {arg}", *start], "The user chose what is there already. " + (left[0] if left else ""))
    if not (s["door"] or s["lab"] or s["priced"]):
        return step("recorder", ["{fps} session ready {arg}"], "All hooks go in at once, before anybody plays: frame times, the price of every graphics step, the processor's work, saved frames for the search. The game has to be closed.")
    if s["played"] < PLAY and not s["walls"]:
        return step("record", [*start, "{fps} session record {arg} --minutes 10"], "Ten minutes of real play say where it is slow and what costs the most there. Menus and loading do not count.",
                    "Please play for about ten minutes, as you always do, best through the places that feel worst. I tell you when it is enough.")
    if s["door"]:
        if not s["walls"]:
            return step("walls", [*start, "{fps} door walls {arg}"], "Every step is left out in turns, then all of them: what is each worth at most, and is the wall the graphics card or the engine's own code? A few minutes in one start. "
                        "The picture breaks meanwhile; say so.")
        if not s["hunt"]:
            return step("hunt", ["{fps} hunt {arg}"], "The recording holds a look at the processor. One broken thing beats twenty trimmed ones.")
        if not s["saved"] and not s["searched"]:
            return step("grab", [*start, "{fps} door grab {arg}"], "No frame was saved for the search yet. Stand at a dear place; it takes seconds.")
        if fresh := [h for h in s["saved"] if h not in s["searched"]]:
            return step("search", [*(["{fps} stop {arg}"] if s["running"] else []), "{fps} search {arg}"], f"{len(fresh)} saved steps were not searched yet. With the game closed the card belongs to the search: hundreds of versions, "
                        "each checked on real frames. Nobody has to sit in front of it.")
        if s["winners"] and not s["bundled"]:
            return step("bundle", [*start, "{fps} door set {arg} thread=1 upload=1", "{fps} door bundle {arg}"], "All winners go in at once. Only if they lose together does it look for the one that spoils it.")
        if s["won"] and not s["proven"]:
            return step("prove", [*start, '{fps} door prove {arg} --name <name> --scene "<the place>"'], "Three runs a side in this start, everything against nothing. That number counts.")
    if s["wall"]:
        return step("wall", ["{fps} hunt {arg}", "{fps} profile {arg} --seconds 30"], s["wall"] + " How: references/write-your-own-fix.md.")
    if s["big"] and s["bold_tries"] < 3:
        return step("bold", ["{fps} search {arg} <hash> --show"] if s["door"] else ['{fps} lab try {arg} "<the same job, done another way>" --cure replace --flip <key> --step "<step>"'],
                    f"The first three attempts each aim at {ledger.BIG:.0%} of the frame or more. Open and that big: {'; '.join(s['big'])}. Throw the step out and do its job another way. If that fails, half of it.")
    if s["waiting"]:
        return step("queue", ["{fps} lab run {arg}"], f"{s['waiting']} ideas wait. They run one after the other in one start.")
    return step("open", ["{fps} quit-check {arg}"], (left[0] if left else "Look at the whole list.") + f" Anything worth less than {OWN_START:.0%} of the frame goes into a bundle and never gets a start of its own.")


def describe(d: dict, me: str, arg: str) -> str:
    L = [f"NEXT ({d['stage']}): {d['why']}", ""] + ["  " + x.replace("{fps}", me).replace("{arg}", f'"{arg}"') for x in d["do"]]
    if d["tell"]:
        L += ["", f"Say to the user: \"{d['tell']}\""]
    return "\n".join(L + ["", "Do this, then run `next` again. Not another thing first."])
