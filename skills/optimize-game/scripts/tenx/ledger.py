"""The books of one optimization: the goal, what every step of a frame costs, what was tried on each, and whether it is allowed to stop.

An agent stops when a result looks reasonable. So the question "may I stop?" is answered here, from the files, and not by the agent."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import Fail, bench, home
from .lab import CURES

TOP = 5  # this many of the most expensive steps must be dealt with
CAREFUL = ("machine", "driver", "launch options")  # with anti-cheat this is all there is, and all of it is to be gone through
SMALL = 0.02  # a step under 2% of the frame is not worth a rung
STATUS = 600  # seconds between two status lines to the user
TRADE = re.compile(r"dlss_?g|sl\.dlss_g|frame_?gen|fsr3?_?fg|xess?_?fg|libxess_fg|lossless|lsfg|dlssg_to", re.I)


def path(game: str) -> Path:
    return bench.runs_dir(game) / "ledger" / "book.json"


def read(game: str) -> dict:
    p = path(game)
    return {"game": game, "goal": None, "prices": {}, "tries": [], "launches": 0, **(json.loads(p.read_text("utf-8")) if p.is_file() else {})}


def write(b: dict) -> None:
    p = path(b["game"])
    p.parent.mkdir(exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(b, indent=1), "utf-8")
    os.replace(tmp, p)


def touch(game: str) -> None:
    """This game is being worked on now."""
    b = read(game)
    if b["goal"]:
        b["touched"] = time.time()
        write(b)


# --- the goal --------------------------------------------------------------------------------------------------------

def set_goal(game: str, times: str, complaint: str | None, hz: int | None, careful: bool, wanted: float | None = None) -> dict:
    b = read(game)
    old = b["goal"] or {}
    b["goal"] = {"times": times, "complaint": complaint or old.get("complaint"), "fps": wanted or old.get("asked") or hz or 60, "asked": wanted or old.get("asked"), "careful": careful,
                 "since": old.get("since") or time.time()}
    b.setdefault("said", time.time())
    b["touched"] = time.time()
    b.pop("stopped", None)
    write(b)
    return b["goal"]


def need_goal(game: str, arg: str) -> dict:
    """The gate: no measuring and no changing before there is something to beat."""
    b = read(game)
    if not b["goal"]:
        raise Fail(f"No goal yet for {game}, so nothing is measured or changed. First: fps goal \"{arg}\" --complaint \"<what the user said>\"\n"
                   "Read the brief it prints and work from it. A run without a goal ends at the first number that looks reasonable.")
    return b


# --- the price list --------------------------------------------------------------------------------------------------

def price_cpu(game: str, profile: dict, label: str, fps: float) -> None:
    ms = 1000 / fps
    steps = [{"step": n, "ms": round(s * ms, 3)} for n, s in profile["costs"] if ("!" in n or "+" in n) and s * ms >= 0.02]
    b = read(game)
    b["prices"]["cpu"] = {"from": f"profile {label}", "fps": fps, "frame_ms": round(ms, 2), "at": time.time(), "steps": steps[:40]}
    write(b)


def price_gpu(game: str, r: dict, source: str, drawn_at: str = "") -> None:
    side = r["sides"][0]
    steps = [{"step": s["step"], "ms": s["ms"][0], "queue": s["queue"]} for s in r["steps"] if s["ms"][0] >= 0.02]
    b = read(game)
    b["prices"]["gpu"] = {"from": source, "fps": side["fps"], "frame_ms": round(1000 / side["fps"], 2) if side["fps"] else 0, "at": time.time(), "steps": steps[:60], "drawn_at": drawn_at}
    write(b)


def launched(game: str, seconds: int) -> None:
    b = read(game)
    b["launches"] += 1
    b["start_seconds"], b["touched"] = seconds, time.time()
    write(b)


def benchmark(game: str, r: dict) -> None:
    b = read(game)
    b["benchmark"] = r
    write(b)


def price_by_hand(game: str, which: str, fps: float, steps: list[str], source: str) -> None:
    """For games whose graphics the timer cannot read: numbers from RenderDoc, PIX, Nsight, or from switching passes off in the lab."""
    out = []
    for x in steps:
        name, _, ms = x.rpartition("=")
        try:
            out.append({"step": name.strip(), "ms": float(ms)})
        except ValueError as e:
            raise Fail(f"{x!r}: write \"name of the step=2.4\" (milliseconds).") from e
    if len(out) < 2 or not source:
        raise Fail("Give at least two steps, and --source: which tool they come from.")
    b = read(game)
    b["prices"][which] = {"from": source, "fps": fps, "frame_ms": round(1000 / fps, 2), "at": time.time(), "steps": sorted(out, key=lambda s: -s["ms"])}
    write(b)


def limits(game: str) -> set[str]:
    """What held the newest recording back."""
    runs = [(p.stat().st_mtime, json.loads(p.read_text("utf-8"))) for p in bench.runs_dir(game).glob("*.json") if not p.name.startswith("profile-")]
    runs = [r for _, r in sorted(runs, key=lambda x: x[0]) if r.get("runs")]
    return {r.get("limit") for r in runs[-1]["runs"]} - {None} if runs else set()


def dear(b: dict) -> list[dict]:
    """The steps that matter, most expensive first: of the side that is the limit, or of both when that is not clear."""
    lim, out = limits(b["game"]), []
    want = ["gpu"] if lim == {"gpu"} else ["cpu"] if lim == {"cpu"} else ["gpu", "cpu"]
    want = [w for w in want if w in b["prices"]] or list(b["prices"])
    for w in want:
        p = b["prices"][w]
        out += [{**s, "side": w} for s in p["steps"] if s["ms"] >= SMALL * (p["frame_ms"] or 1)]
    return sorted(out, key=lambda s: -s["ms"])[:TOP]


def price_text(b: dict) -> str:
    if not b["prices"]:
        return "No prices yet. The processor: --profile <label> --fps <fps>. The graphics card: --gpu, with the lab in the running game."
    L, top = [], {(s["side"], s["step"]) for s in dear(b)}
    for which, p in b["prices"].items():
        L.append(f"{which.upper()}: {p['frame_ms']} ms per frame at {p['fps']:g} fps ({p['from']}, {(time.time() - p['at']) / 60:.0f} min ago)" + (f", drawn at {p['drawn_at']}" if p.get("drawn_at") else ""))
        for s in p["steps"][:20]:
            here = (which, s["step"]) in top
            L.append(f" {'>' if here else ' '} {s['ms']:6.2f} ms  {s['step'][:100]}" + (f"   [{closed(b, s['step'])[1]}]" if here else ""))
    return "\n".join(L + ["Steps on different queues and threads run side by side: do not add them up. > are the ones quit-check asks about. "
                          "For each: must it be done every frame, at this size, here, this way?"])


# --- what was tried --------------------------------------------------------------------------------------------------

def match(b: dict, step: str) -> str:
    if step.lower().startswith("hitch"):  # those have a moment, not a price
        return step
    names = [s["step"] for p in b["prices"].values() for s in p["steps"]]
    hit = [n for n in names if n == step] or [n for n in names if step.lower() in n.lower()]
    if len(set(hit)) != 1:
        raise Fail(f"{len(set(hit))} steps of the price list match {step!r}." + (" One of: " + "; ".join(dict.fromkeys(hit or names[:12])) if names else " There is no price list yet: `fps price`."))
    return hit[0]


def _proof(game: str, proof: str) -> dict:
    """A result that was measured, looked up again here. Words are not a proof."""
    from . import lab
    kind, _, rest = proof.partition(":")
    if kind == "lab":
        t = next((t for t in lab.state(game)["tries"] if str(t["id"]) == rest), None)
        if not t:
            raise Fail(f"The lab has no try {rest}.")
        if t["verdict"] in ("too short", "too noisy", "never run"):
            raise Fail(f"Try {rest} says {t['verdict']!r}: that is no answer. Do it again, longer or at a calmer spot.")
        return {"result": t["verdict"], "gain": t["gain"], "free": t["free"], "note": t["what"]}
    if kind == "none" and read(game)["goal"]["careful"] and len(rest) > 15:  # nothing to change there, and why
        return {"result": "nothing to do", "gain": 0.0, "free": False, "note": rest}
    if kind == "bench" and ":" in rest:
        before, after = rest.split(":", 1)
        r = bench.compare(game, before, after)
        if r["rows"][0]["verdict"] in ("not enough runs", "not comparable"):
            raise Fail(f"{before} against {after}: {r['rows'][0]['verdict']}.")
        best = next((x for x in r["rows"] if x["verdict"] == "better"), r["rows"][0])
        return {"result": {"better": "faster", "worse": "slower"}.get(best["verdict"], "nothing"), "gain": round(best["change"], 4), "free": False, "note": f"{best['metric']}, {before} -> {after}", "bench": True, "trade": bool(bench.read(game, after).get("trade"))}
    raise Fail("--proof is lab:<number of the try> or bench:<label before>:<label after>.")


def tried(game: str, step: str, cure: str, proof: str, why_not: str = "", what: str = "") -> dict:
    b = read(game)
    p = _proof(game, proof)
    if not p["free"] and cure not in CURES and not b["goal"]["careful"]:
        raise Fail("--cure is one of: " + "; ".join(f"{k} ({v})" for k, v in CURES.items()))
    t = {"step": step if b["goal"]["careful"] else match(b, step), "cure": cure or ("free" if p["free"] else ""), **p, "proof": proof, "what": what or (next((x["what"] for x in reversed(b["tries"]) if x["cure"] == cure and step.lower() in x["step"].lower()), "") if p.get("bench") else "") or p["note"], "why_not": why_not, "at": time.time()}
    if any(x["step"] == t["step"] and x["proof"] == proof for x in b["tries"]):
        raise Fail("That result is in the books already.")
    b["tries"].append(t)
    write(b)
    return t


def closed(b: dict, step: str) -> tuple[bool, str]:
    """Is this step dealt with? (yes or no, why)"""
    mine = [t for t in b["tries"] if t["step"] == step]
    free = [t for t in mine if t["free"]]
    cures = [t for t in mine if not t["free"]]
    won = [t for t in cures if t["result"] == "faster" and not any(x.get("bench") and x["at"] > t["at"] and x["result"] != "faster" for x in cures)]  # 3 runs overrule the lab
    if won:
        return True, f"{'faster, but as a trade' if won[-1].get('trade') else 'cured'}: {won[-1]['what']} ({won[-1]['gain']:+.0%})"
    if any(t["result"] == "nothing" for t in free):
        return True, "even for free it would give nothing"
    kinds = {t["cure"] for t in cures}
    if len(kinds) >= 2:
        return True, f"{len(kinds)} different cures measured, none helped: {', '.join(sorted(kinds))}"
    if free and any(t["why_not"] for t in mine):
        return True, f"worth {free[-1]['gain']:+.0%} at most, not cured because: {next(t['why_not'] for t in mine if t['why_not'])}"
    if kinds:
        return False, f"one cure failed ({', '.join(kinds)}). Try another kind"
    if free:
        return False, f"worth up to {free[-1]['gain']:+.0%}. No cure tried yet"
    return False, "nothing tried yet"


# --- may I stop? -----------------------------------------------------------------------------------------------------

def best(game: str) -> tuple[float, str]:
    """The highest average fps with 3 runs or more, and its label."""
    out = (0.0, "")
    for p in bench.runs_dir(game).glob("*.json"):
        if p.name.startswith("profile-"):
            continue
        r = json.loads(p.read_text("utf-8"))
        runs = r.get("runs") or []
        if len(runs) >= bench.MIN_RUNS and not r.get("trade"):
            out = max(out, (round(sum(x["avg_fps"] for x in runs) / len(runs), 1), r["label"]))
    return out


def _hitches(b: dict, label: str) -> str | None:
    """Hitches that return at the same spot in the best result: a target reached with those in it is not reached."""
    found = bench.repeated(bench.read(b["game"], label)["runs"]) if label else []
    if found and not any(closed(b, t["step"])[0] for t in b["tries"] if t["step"].lower().startswith("hitch")):
        return (f"Same-spot hitches are still there, at {', '.join(str(h['at']) for h in found[:4])} s: `fps profile` over one, name the function, cure it. "
                "In the books as --step \"hitch at ... s\".")
    return None


def quit_check(game: str, timer: bool, rungs: tuple = (), final: bool = True) -> dict:
    """The gate in front of the final report. `rungs`: for games with anti-cheat, what is to be gone through instead of the steps."""
    from . import lab
    b, no, yes = read(game), [], []
    if not b["goal"]:
        return {"ok": False, "open": ["There is no goal: `fps goal`."], "done": []}
    fps, label = best(game)
    target = b["goal"]["fps"]
    if b.get("stopped"):
        return {"ok": True, "open": [], "done": [f"The user said to stop: \"{b['stopped']}\""], "fps": fps, "target": target}
    if hitch := _hitches(b, label):
        no.append(hitch)
    shown = bench.read(game, label) if label else {}
    if shown.get("built_in") and not (b.get("benchmark") or {}).get("ok"):
        no.append("The best number comes from the game's built-in benchmark, " + ("which does not work like the real game: measure in the user's own spot." if b.get("benchmark") else
                                                                                 "and nobody checked that it is like the real game: `fps bench same`."))
    if final and (lab.folder(game) / "state.json").is_file() and lab.active(game):
        no.append("The lab is still in the game. What won belongs in a patch of its own: `fps lab keep`, `fps lab off`, `fps apply`, and one look that it does the same.")
    if fps >= 0.97 * target:
        yes.append(f"Target reached: {fps:g} of {target:g} fps ({label}).")
        return {"ok": not no, "open": no, "done": yes, "fps": fps, "target": target}
    if not fps:
        no.append("Nothing was measured with 3 runs yet: `fps bench run`.")
    if b["goal"]["careful"]:
        for r in rungs:
            t = [x for x in b["tries"] if r.lower() in x["step"].lower()]
            (yes if t else no).append(f"{r}: " + (f"{t[-1]['result']} ({t[-1]['gain']:+.0%})" if t else "not tried or not measured"))
        return {"ok": not no, "open": no, "done": yes, "fps": fps, "target": target}
    wins = [t["at"] for t in b["tries"] if t["result"] == "faster" and t.get("bench")]
    lim = limits(game)
    for which, how in (("cpu", "`fps profile` while the bad spot plays, then `fps price --profile <label> --fps <fps>`"),
                       ("gpu", "`fps price --gpu` with the lab in the game" if timer else "`fps price --gpu-steps \"<step>=<ms>\" ...` from RenderDoc, PIX or Nsight, or by switching steps off")):
        p = b["prices"].get(which)
        if not p:
            if which == "gpu" and not timer and lim == {"cpu"}:
                continue
            no.append(f"No {which.upper()} price list. \"{which.upper()}-bound\" is not a finding, it is where to look. {how}")
        elif wins and p["at"] < max(wins):
            no.append(f"The {which.upper()} price list is older than the last win. After a win the order changes: make it again.")
    for t in b["tries"]:
        if t["result"] == "faster" and not t["free"] and not t.get("bench") and not any(x.get("bench") and x["step"] == t["step"] and x["at"] > t["at"] for x in b["tries"]):
            no.append(f"\"{t['what']}\" won {t['gain']:+.0%} in the lab, but that is not proven: `fps lab prove`, then `fps tried ... --proof bench:<name>-off:<name>-on`.")
    for s in dear(b):
        ok, why = closed(b, s["step"])
        (yes if ok else no).append(f"{s['ms']:.2f} ms  {s['side'].upper()}  {s['step'][:90]}: {why}")
    return {"ok": not no, "open": no, "done": yes, "fps": fps, "target": target}


def quit_text(r: dict) -> str:
    L = ["MAY STOP." if r["ok"] else "NOT YET. " + (f"{r['fps']:g} of {r['target']:g} fps. " if r.get("target") else "") + "Still open:"]
    L += [f"  [ ] {x}" for x in r["open"]] + [f"  [x] {x}" for x in r["done"]]
    if r["open"] and any(" ms  " in x for x in r["open"]):
        L += ["", "Kinds of cure, for each step:"] + [f"  {k:<12} {v}" for k, v in CURES.items()]
    if r["open"]:
        L.append("Only the user can end it earlier: --user-said-stop \"<their words>\".")
    return "\n".join(L)


def stop(game: str, words: str) -> None:
    b = need_goal(game, game)
    b["stopped"] = words
    write(b)


def lock(game: str, arg: str, kind: str, user_asked: str | None, timer: bool, rungs: tuple = ()) -> None:
    """Settings that lower the picture, and generated frames, wait until the real work is done. Or until the user asks for them."""
    if user_asked:
        return
    if not quit_check(game, timer, rungs, final=False)["ok"]:
        raise Fail(f"That is {kind}, and it is locked: the expensive steps are not dealt with yet. `fps quit-check \"{arg}\"` lists them. "
                   "If the user asked for exactly this: --user-asked \"<their words>\".")


def looks_like_trade(names: list[str]) -> str | None:
    return next((n for n in names if TRADE.search(n)), None)


# --- telling the user ------------------------------------------------------------------------------------------------

def status(game: str, suspect: str = "", next_: str = "") -> str:
    """One line for the user, from the books."""
    b = need_goal(game, game)
    b["suspect"], b["next"] = suspect or b.get("suspect", ""), next_ or b.get("next", "")
    b["said"] = b["touched"] = time.time()
    write(b)
    fps, _ = best(game)
    target, now = b["goal"]["fps"], f"{fps:g} fps now" if fps else "nothing measured yet"
    gap = f", {1000 / fps - 1000 / target:.1f} ms per frame to find" if fps and fps < target else ""
    d = [s for s in dear(b) if not closed(b, s["step"])[0]] if b["prices"] else []
    who = b["suspect"] or (f"{d[0]['step'][:60]} ({d[0]['ms']:.1f} ms)" if d else "not known yet")
    return (f"{(time.time() - b['goal']['since']) / 60:.0f} min, {b['launches']} game starts, {len(b['tries'])} ideas measured. {now}, goal {target:g}{gap}. Suspect: {who}."
            + (f" Next: {b['next']}." if b["next"] else ""))


def due() -> str | None:
    """Is it time to tell the user something?"""
    newest = None
    for p in (home() / "runs").glob("*/ledger/book.json"):
        try:
            b = json.loads(p.read_text("utf-8"))
        except ValueError:
            continue
        if b.get("goal") and not b.get("stopped") and (newest is None or b.get("touched", 0) > newest.get("touched", 0)):
            newest = b
    now = time.time()
    if newest and now - newest.get("touched", 0) < 1800 and now - newest.get("said", 0) > STATUS:
        return (f"STATUS DUE: the user has heard nothing for {(now - newest['said']) / 60:.0f} minutes. Run `fps status \"{newest['game']}\" --suspect \"...\" --next \"...\"` "
                "and send them that line, now.")
    return None


# --- the report ------------------------------------------------------------------------------------------------------

def report(game: str, changes: list[dict]) -> str:
    b = read(game)
    fps, _ = best(game)
    L = [f"# {game}", "", f"**{fps:g} real fps, goal {b['goal']['fps']:g}.** " + ("Reached." if fps >= 0.97 * b["goal"]["fps"] else f"Not reached: {1000 / fps - 1000 / b['goal']['fps']:.1f} ms per frame are missing." if fps else "Nothing was measured.")]
    proven = [t for t in b["tries"] if t.get("bench") and t["result"] == "faster" and not t.get("trade")]
    explored = [t for t in b["tries"] if not t.get("bench") and t["result"] == "faster" and not t["free"] and not any(x.get("bench") and x["step"] == t["step"] and x["cure"] == t["cure"] for x in b["tries"])]
    L += ["", "## Proven (3 runs a side)"] + ([f"- {t['what']}: {t['gain']:+.0%} ({t['step'][:80]})" for t in proven] or ["- none"])
    L += ["", "## Seen inside one run only, not proven"] + ([f"- {t['what']}: {t['gain']:+.0%}" for t in explored] or ["- none"])
    trades = [f"- {m['name']}: {m['trade']} (installed)" for m in changes if m.get("trade") and not m["undone"]]
    trades += [f"- {t['what']}: {t['gain']:+.0%}, proven" for t in b["tries"] if t.get("trade") and t["result"] == "faster"]
    L += ["", "## Trades: the picture is lower, or frames are generated"] + (trades or ["- none"])
    L += ["", "## Where the time goes now"]
    for which, p in b["prices"].items():
        L += [f"- {which.upper()} ({p['from']}, at {p['fps']:g} fps): " + "; ".join(f"{s['step'][:60]} {s['ms']:.1f} ms" for s in p["steps"][:5])]
    L += ["", "## Tried, and did nothing"] + ([f"- {t['what']} ({t['cure']} on {t['step'][:60]}): {t['result']}" for t in b["tries"] if t["result"] != "faster"] or ["- nothing on the list"])
    L += ["", "## Installed now"] + ([f"- {m['name']}: undo with `fps undo {m['id']}`" for m in changes if not m["undone"]] or ["- nothing"])
    if b.get("stopped"):
        L += ["", f"Stopped because the user said: \"{b['stopped']}\""]
    return "\n".join(L)
