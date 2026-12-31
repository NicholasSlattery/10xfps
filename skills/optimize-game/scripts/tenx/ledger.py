"""The books of one optimization: the goal, what every step of a frame costs, what was tried on each, and whether it is allowed to stop.

An agent stops when a result looks reasonable. So the question "may I stop?" is answered here, from the files, and not by the agent."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import Fail, bench, changes, home
from .lab import BOLD, CURES, _plain

TOP = 5  # this many of the most expensive steps must be dealt with
DARING = 3  # and this many of them with a real replacement, not only with a trim
GONE = 0.5  # a step is cured when this much of its cost is gone. Less is a gain, not a cure
FIRST = 900  # seconds from the goal to the first idea in the running game
CAREFUL = ("machine", "driver", "launch options")  # with anti-cheat this is all there is, and all of it is to be gone through
SMALL = 0.02  # a step under 2% of the frame is not worth a rung
BIG = 0.15  # of the frame: a first attempt aims at least this high
LEVELS = {"exact": "byte for byte the same on replayed frames", "near": "no stored value more than one step off on replayed frames, nothing that adds up over time, and the picture check passes standing still and in motion",
          "visual": "nobody sees a difference, standing still and in motion", "trade": "disclosed differences too, once the rest is done"}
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

def set_goal(game: str, times: str, complaint: str | None, hz: int | None, careful: bool, wanted: float | None = None, **chosen) -> dict:
    """`chosen`: what the user picked before the work: start, chose (their words), quality, target (another machine)."""
    b = read(game)
    old = b["goal"] or {}
    b["goal"] = {"times": times, "complaint": complaint or old.get("complaint"), "fps": wanted or old.get("asked") or hz or 60, "asked": wanted or old.get("asked"), "careful": careful,
                 "since": old.get("since") or time.time(), **{k: chosen.get(k) or old.get(k) for k in ("start", "chose", "quality", "target", "fidelity", "limited")}}
    b.setdefault("said", time.time())
    b["touched"] = time.time()
    b.pop("stopped", None)
    write(b)
    return b["goal"]


def factor(b: dict) -> float:
    m = re.match(r"\s*(\d+(?:\.\d+)?)", (b["goal"] or {}).get("times") or "")
    return max(1.1, float(m[1])) if m else 10.0


def fidelity(game: str) -> str:
    return (read(game)["goal"] or {}).get("fidelity") or ""


def permits(game: str, level: str) -> bool:
    """May something of this level go in? The user's choice is a ceiling. Nothing chosen: everything but a trade, and that has a lock of its own."""
    order, mine = list(LEVELS), fidelity(game)
    return not mine or order.index(level) <= order.index(mine)


def results(game: str) -> list[dict]:
    """Everything recorded with 3 runs or more, oldest first."""
    out = []
    for p in bench.runs_dir(game).glob("*.json"):
        if p.name.startswith("profile-"):
            continue
        r = json.loads(p.read_text("utf-8"))
        runs = r.get("runs") or []
        if len(runs) >= bench.MIN_RUNS:
            out.append({"label": r["label"], "scene": r.get("scene"), "fps": round(sum(x["avg_fps"] for x in runs) / len(runs), 1), "trade": bool(r.get("trade")),
                        "built_in": bool(r.get("built_in")), "on": r.get("on", ""), "installed": r.get("installed"), "order": (runs[0].get("at", ""), r["label"] != "baseline", p.stat().st_mtime)})
    since = time.strftime("%Y-%m-%d %H:%M", time.localtime((read(game)["goal"] or {}).get("since", 0)))
    there = _target(read(game)).get("id", "")
    out = [r for r in out if r["on"] == there] or [r for r in out if not r["on"]]  # as soon as the machine it is for has numbers, only those count
    return sorted([r for r in out if r["order"][0] >= since] or out, key=lambda r: r["order"])  # numbers from before this goal belong to another story


def _target(b: dict) -> dict:
    return (b["goal"] or {}).get("target") or {}


def progress(b: dict) -> dict:
    """How far it is: the best number, how many times faster that is in one and the same spot, and what the whole goal would be."""
    every = [r for r in results(b["game"]) if not r["trade"]]
    fps, label = best(b["game"])
    out = {"fps": fps, "label": label, "times": 1.0, "from": fps, "to": fps, "factor": factor(b), "dream": round(every[0]["fps"] * factor(b)) if every else 0,
           "elsewhere": bool(_target(b)) and not any(r["on"] for r in every), "same_spot": bool(every) and next(r["scene"] for r in every if r["label"] == label) == every[0]["scene"]}
    first: dict = {}
    for r in every:  # only the same spot can be compared
        a = first.setdefault(r["scene"], r["fps"])
        if a and r["fps"] / a > out["times"]:
            out.update(times=round(r["fps"] / a, 2), **{"from": a, "to": r["fps"]})
    return out


def was_there(b: dict) -> dict | None:
    """The user's number was already on the screen before anything was done? Then reaching it is no result."""
    every = [r for r in results(b["game"]) if not r["trade"]]
    first = every[0] if every else None
    plain = first is not None and not [x for x in first["installed"] or [] if x not in ("lab", "door")]
    return first if plain and first["fps"] >= 0.97 * b["goal"]["fps"] else None


def progress_text(b: dict) -> str:
    """Both numbers, always: the whole goal, and the screen as the milestone on the way."""
    r, screen = progress(b), b["goal"]["fps"]
    name = "the user's number" if b["goal"].get("asked") else "milestone, the screen's own"
    if not r["fps"]:
        return f"Nothing measured yet. Goal {r['factor']:g}x; {name}: {screen:g} fps"
    L = f"{r['fps']:g} fps now, {r['times']:.2f}x of {r['factor']:g}x" + (f" ({r['from']:g} -> {r['to']:g} in the same spot)" if r["times"] > 1 else "") + f". {r['factor']:g}x would be {r['dream']:g} fps; {name}: {screen:g} fps"
    if b["goal"].get("limited"):
        L += f". With the machine held at {b['goal']['limited']}"
    if r["elsewhere"]:
        L += f". MEASURED ON THIS PC, not on the {_target(b)['name']} it is for"
    return L + (", reached" if r["fps"] >= 0.97 * screen else f", {1000 / r['fps'] - 1000 / screen:.1f} ms per frame away")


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
    threads = [dict(map(tuple, t["self"])) for t in profile.get("threads", [])]

    def wall(name, total):  # four milliseconds spread over eight threads hold a frame up for half a one
        return max([t[name] for t in threads if name in t], default=total / max(1, len(threads)))
    steps = [{"step": n, "ms": round(s * ms, 3), "wall": round(min(s, wall(n, s)) * ms, 3)} for n, s in profile["costs"] if ("!" in n or "+" in n) and s * ms >= 0.02]
    b = read(game)
    b["prices"]["cpu"] = {"from": f"profile {label}", "fps": fps, "frame_ms": round(ms, 2), "at": time.time(), "steps": steps[:40]}
    write(b)


def price_gpu(game: str, r: dict, source: str, drawn_at: str = "", drawn_by: str = "") -> None:
    side = r["sides"][0]
    steps = [{"step": s["step"], "ms": s["ms"][0], "queue": s["queue"]} for s in r["steps"] if s["ms"][0] >= 0.02]
    b = read(game)
    if drawn_by == "d3d11":  # its steps also hold the moments in which the card waits, so they do not say how busy it is
        side = {**side, "graphics_ms": 0}
    b["prices"]["gpu"] = {"from": source, "api": drawn_by, "fps": side["fps"], "frame_ms": round(1000 / side["fps"], 2) if side["fps"] else 0, "at": time.time(), "steps": steps[:60], "drawn_at": drawn_at,
                          "busy": round(side["graphics_ms"] * side["fps"] / 1000, 2) if side.get("graphics_ms") and side["fps"] else None}
    write(b)


def walls(game: str, w: dict) -> None:
    """What the frame gains without each step, from the door's sweep: a free test of every step at once. And what is left without all of them: the wall."""
    b, base = read(game), w["base"]
    if not b["goal"]:
        return
    if e := w["groups"].get("everything"):
        b["walls"] = {"at": time.time(), "base": round(base, 3), "left": round(e["left"], 3)}
    have = {s["step"] for s in b["prices"].get("gpu", {}).get("steps", [])}
    for name, g in w["groups"].items():
        kind, _, x = name.partition("-")
        step = f"compute {x}" if kind == "compute" else f"draw @{x}"
        if step not in have:
            continue
        found = "faster" if g["sure"] and g["ms"] > 0 else "nothing" if abs(g["ms"]) + 2 * g["error"] < 0.015 * base else ""
        if found:
            b["tries"].append({"step": step, "cure": "free", "result": found, "gain": round(g["ms"] / max(g["left"], 0.01), 4), "free": True, "note": "left out by the door", "what": "left out by the door", "proof": f"door:{int(w['at'])}",
                               "own": round(g["ms"] / max(g["left"], 0.01), 4), "why_not": "", "at": time.time()})
    write(b)


def wall(b: dict) -> str | None:
    """The side that no graphics step can get the goal past, and nobody attacked it yet? A wall is a place to work at, never a reason to stop."""
    w = b.get("walls")
    if not w or w["left"] <= 1000 / b["goal"]["fps"] and w["left"] <= 0.5 * w["base"]:
        return None
    cpu = {s["step"] for s in b["prices"].get("cpu", {}).get("steps", [])}
    if any(not t["free"] and t["result"] != "nothing to do" and (t["step"] in cpu or t["step"].startswith("hunt")) for t in b["tries"]):
        return None
    return (f"THE WALL, and nobody attacked it: with every graphics step left out a frame still takes {w['left']:.1f} ms ({1000 / w['left']:.0f} fps). That is the engine's own code. Go at its largest part: `fps hunt`, the dearest function of the CPU price list, "
            "the thread everybody waits for. Split it, move it, replace it. \"Out of reach\" is not a finding before that was measured.")


def hunted(game: str, leads: list[dict], profiled: bool) -> None:
    b = read(game)
    if not profiled and not b["goal"]["careful"]:  # files alone say little: does not count as looked
        return
    b["hunt"] = {"at": time.time(), "leads": leads}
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


def sides(b: dict) -> list[str]:
    """Which half of the machine to work on. Not clear from the newest recording? Then the graphics timer may know. Else both."""
    lim, gpu = limits(b["game"]), b["prices"].get("gpu") or {}
    want = ["gpu"] if lim == {"gpu"} else ["cpu"] if lim == {"cpu"} else ["gpu"] if (gpu.get("busy") or 0) >= 0.9 else ["gpu", "cpu"]
    return [w for w in want if w in b["prices"]] or [w for w in ("gpu", "cpu") if w in b["prices"]]


def _cost(s: dict) -> float:
    return s.get("wall", s["ms"])


def dear(b: dict) -> list[dict]:
    """The steps that matter, most expensive first. Processor and graphics card work side by side, so their milliseconds are never put in one order:
    when both count, each side brings its own dearest three, in turns."""
    by = []
    for w in sides(b):
        p = b["prices"][w]
        by.append(sorted(({**s, "side": w} for s in p["steps"] if _cost(s) >= SMALL * (p["frame_ms"] or 1)), key=lambda s: -_cost(s)))
    if len(by) < 2:
        return by[0][:TOP] if by else []
    return [x[i] for i in range(3) for x in by if i < len(x)]


def price_text(b: dict) -> str:
    if not b["prices"]:
        return "No prices yet. The processor: --profile <label> --fps <fps>. The graphics card: --gpu, with the lab in the running game."
    L, top = [], {(s["side"], s["step"]) for s in dear(b)}
    for which, p in b["prices"].items():
        L.append(f"{which.upper()}: {p['frame_ms']} ms per frame at {p['fps']:g} fps ({p['from']}, {(time.time() - p['at']) / 60:.0f} min ago)" + (f", drawn at {p['drawn_at']}" if p.get("drawn_at") else "")
                 + (". First number: on the thread where it costs most; in brackets: all threads together" if any("wall" in s for s in p["steps"]) else ""))
        if p.get("api") == "d3d11":
            L.append("   Direct3D 11: a step after which the card waited for the processor looks dearer than it is. Leaving it out (`fps lab try --free --skip`) says what it is worth.")
        for s in sorted(p["steps"], key=lambda s: -_cost(s))[:20]:
            here = (which, s["step"]) in top
            L.append(f" {'>' if here else ' '} {_cost(s):6.2f} ms" + (f" ({s['ms']:.2f})" if "wall" in s else "") + f"  {s['step'][:100]}" + (f"   [{closed(b, s['step'])[1]}]" if here else ""))
    return "\n".join(L + ["Steps on different queues and threads run side by side: do not add them up. > are the ones quit-check asks about. "
                          "For each: must it be done every frame, at this size, here, this way? And: who does this ten times faster, and how?",
                          "This list shows what each step costs, not what is broken. One wrong library, one lock or one thread that does everything can hide behind all of it: `fps hunt`."])


# --- what was tried --------------------------------------------------------------------------------------------------

def match(b: dict, step: str) -> str:
    if step.lower().startswith("hitch"):  # those have a moment, not a price
        return step
    if step.lower().startswith("hunt"):  # a lead of `fps hunt`, or one of the agent's own
        said = step.partition(":")[2].strip().lower()
        ids = [x["id"] for x in (b.get("hunt") or {}).get("leads", []) if said and said in x["id"].lower()]
        if not said:
            raise Fail("Which one? --step \"hunt: <name of the lead>\". `fps hunt` lists them.")
        return "hunt: " + (ids[0] if len(ids) == 1 else said)
    names = [s["step"] for p in b["prices"].values() for s in p["steps"]]
    hit = [n for n in names if n == step] or [n for n in names if step.lower() in n.lower()]
    if len(set(hit)) != 1:
        raise Fail(f"{len(set(hit))} steps of the price list match {step!r}." + (" One of: " + "; ".join(dict.fromkeys(hit or names[:12])) if names else " There is no price list yet: `fps price`."))
    return hit[0]


def _proof(game: str, proof: str, hunt: bool = False) -> dict:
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
    if kind == "none" and (len(rest) > 15 if read(game)["goal"]["careful"] else hunt):  # nothing to change there, and why
        if len(rest) < 40 and hunt:
            raise Fail("none:<what you looked at, and what you saw there>. One real sentence: it goes into the report as \"dropped without a test\".")
        return {"result": "nothing to do", "gain": 0.0, "free": False, "note": rest}
    if kind == "bench" and ":" in rest:
        before, after = rest.split(":", 1)
        r = bench.compare(game, before, after)
        if r["rows"][0]["verdict"] in ("not enough runs", "not comparable"):
            raise Fail(f"{before} against {after}: {r['rows'][0]['verdict']}.")
        best = next((x for x in r["rows"] if x["verdict"] == "better"), r["rows"][0])
        data = bench.read(game, after)
        samples = data["runs"]
        refs = samples[0].get("replays", [])
        if not all(s.get("replays", []) == refs for s in samples):
            raise Fail("Mixed replay evidence under one benchmark label.")
        if refs:
            regression = next((x for x in r["rows"] if x["verdict"] == "worse"), None)
            if regression:
                best = regression
            elif any(x["step"].lower().startswith("hitch") for x in refs):
                best = next((x for x in r["rows"][1:] if x["verdict"] == "better"), r["rows"][-1])
        return {"result": {"better": "faster", "worse": "slower"}.get(best["verdict"], "nothing"), "gain": round(best["change"], 4), "free": False, "note": f"{best['metric']}, {before} -> {after}", "bench": True, "trade": bool(data.get("trade")),
                "metric": best["metric"], "replays": refs, "fidelity": samples[0].get("fidelity", "unclassified"),
                "parts": samples[0].get("parts") or {}, "lab": bool({"lab", "door"} & set(bench.read(game, after).get("installed") or [])), "together": len(set(bench.read(game, after).get("installed") or []) - set(bench.read(game, before).get("installed") or []))}
    raise Fail("--proof is lab:<number of the try> or bench:<label before>:<label after>.")


def _own_gain(b: dict, step: str, cure: str, p: dict, proof: str) -> float:
    """What this cure gave on this step. A proof of five changes at once belongs to all five together, and to none of them alone."""
    from . import lab
    if step in (p.get("parts") or {}):  # the replay measured this shader alone
        return p["parts"][step]
    others = [t["step"] for t in b["tries"] if t["proof"] == proof and t["step"] != step]
    if not p.get("bench") or p["result"] != "faster" or (p["together"] < 2 and not others):
        return p["gain"]
    alone = [t for t in lab.tries(b["game"]) if t.get("step") == step and t.get("cure") == cure and not t["free"] and t["verdict"] == "faster"]
    if not alone:
        raise Fail(f"That proof covers {p['together']} changes at once" + (f" and is in the books for {others[0][:60]}" if others else "") + f". It does not say what this one gave on {step[:60]!r}. "
                   f"Flip it alone first: `fps lab try ... --step \"{step[:60]}\" --cure {cure}`, about ten seconds. Then this again.")
    return alone[-1]["gain"]


def tried(game: str, step: str, cure: str, proof: str, why_not: str = "", what: str = "") -> dict:
    b = read(game)
    hunt = step.lower().startswith("hunt")
    p = _proof(game, proof, hunt)
    if not p["free"] and cure not in CURES and not b["goal"]["careful"] and p["result"] != "nothing to do":
        raise Fail("--cure is one of: " + "; ".join(f"{k} ({v})" for k, v in CURES.items()))
    name = step if b["goal"]["careful"] else match(b, step)
    if p.get("replays") and not any(x["step"] == name for x in p["replays"]):
        raise Fail("This replay belongs to a different step.")
    if p.get("bench") and b["goal"].get("fidelity") in ("exact", "near") and cure in ("rewrite", "replace", "parallel"):
        if not p.get("replays"):
            raise Fail("That needs replayed frames as evidence: `fps door prove`, or `fps lab prove` with --exact project/candidate.")
        if not permits(game, p["fidelity"]):
            raise Fail(f"The user allows {b['goal']['fidelity']}, and this proof is {p['fidelity']}.")
    if any(x["step"] == name and x["proof"] == proof for x in b["tries"]):
        raise Fail("That result is in the books already.")
    side, price = next(((w, s) for w, l in b["prices"].items() for s in l["steps"] if s["step"] == name), ("", None))
    t = {"step": name, "cure": cure or ("free" if p["free"] else ""), **p, "proof": proof, "own": p["gain"] if b["goal"]["careful"] or hunt else _own_gain(b, name, cure, p, proof),
         "what": what or (next((x["what"] for x in reversed(b["tries"]) if x["cure"] == cure and x["step"] == name), "") if p.get("bench") else "") or p["note"], "why_not": why_not, "at": time.time()}
    if price:
        t.update(step_ms=_cost(price), frame_ms=b["prices"][side]["frame_ms"])
    b["tries"].append(t)
    write(b)
    return t


def _own(b: dict, t: dict) -> float | None:
    """The gain of this change alone. In books from before 0.8 one joint proof was written down for every step: that says nothing about any of them."""
    if "own" in t:
        return t["own"]
    return None if any(x["proof"] == t["proof"] and x["step"] != t["step"] for x in b["tries"]) else t["gain"]


def _gone(b: dict, step: str, won: list[dict]) -> float:
    """How much of the step's cost the cures took away: from a newer price list if there is one, else from their gain."""
    before = [t["step_ms"] for t in b["tries"] if t["step"] == step and t.get("step_ms")]
    list_ = next((p for p in b["prices"].values() if any(s["step"] == step for s in p["steps"])), None)
    now = next(_cost(s) for s in list_["steps"] if s["step"] == step) if list_ else None
    if not before and not now:
        return 1.0  # a hitch: gone is gone
    if before and list_ and list_["at"] > max(t["at"] for t in won):
        return 1 - now / max(before)
    # A change in hitches or lows cannot be converted to average frame milliseconds.
    best_of = {t["cure"]: t for t in won if _own(b, t) is not None and t.get("metric", "Average fps") == "Average fps" and _own(b, t) > -1}
    return sum((t.get("frame_ms") or list_["frame_ms"]) * (1 - 1 / (1 + _own(b, t))) for t in best_of.values()) / max(before or [now])


def _whole(b: dict, free: list[dict]) -> list[dict]:
    """The free tests that left out the whole step. Without its terrain the main picture still has its trees: that says nothing about the step."""
    from . import lab
    log, out = {f"lab:{t['id']}": t for t in lab.tries(b["game"])}, []
    for t in free:
        x = log.get(t["proof"], {})
        items = x.get("flipped") or []
        gpu = any(s["step"] == t["step"] for s in b["prices"].get("gpu", {}).get("steps", []))
        if not items or x.get("whole") or not gpu or any(i.startswith("s ") and _plain(i[2:]) in _plain(t["step"]) for i in items):
            out.append(t)
    return out


def closed(b: dict, step: str) -> tuple[bool, str]:
    """Is this step dealt with? (yes or no, why)"""
    mine = [t for t in b["tries"] if t["step"] == step]
    free = [t for t in mine if t["free"]]
    cures = [t for t in mine if not t["free"]]
    won = [t for t in cures if t["result"] == "faster" and not any((x.get("bench") or (not t.get("bench") and x["cure"] == t["cure"])) and x["at"] > t["at"] and x["result"] != "faster" for x in cures)]
    # 3 runs overrule the lab, and a second look in the lab the first
    if step.startswith("hunt"):
        if not mine:
            return False, "nobody looked yet"
        return True, f"{mine[-1]['result']}: {mine[-1]['what'][:100]} ({mine[-1]['gain']:+.0%})" if mine[-1]["result"] != "nothing to do" else f"dropped without a test: {mine[-1]['note'][:100]}"
    helped = ""
    if won:
        gone = _gone(b, step, won)
        text = won[-1]["what"] + (f" ({g:+.1%} alone)" if (g := _own(b, won[-1])) is not None else " (only proven together with others)")
        if gone >= GONE:
            return True, f"{'faster, but as a trade' if won[-1].get('trade') else 'cured'}: {text}"
        helped = f"{text} helped, but about {max(0, 1 - gone):.0%} of its cost is still there"
    whole = _whole(b, free)
    if any(t["result"] == "nothing" for t in whole):
        return True, "leaving it out gives nothing now. Look again when something else got faster"
    most = max((t["gain"] for t in whole), default=None)
    kinds = {t["cure"] for t in cures}
    daring = step in [s["step"] for s in dear(b)[:DARING]] and not (most is not None and most < 0.03)
    verified = any(t["cure"] == "rewrite" and t.get("replays") for t in cures)
    if daring and len(kinds) >= 1 and not kinds & set(BOLD) and not verified:
        return False, (helped + ". " if helped else f"{len(kinds)} trimmed, nothing gained ({', '.join(sorted(kinds))}). ") + "One of the three dearest steps, and nobody tried to replace it whole: --cure " + " or ".join(BOLD) + " or a replay-verified rewrite"
    if len(kinds) >= 2:
        return True, (helped + f", and these were all measured: {', '.join(sorted(kinds))}") if helped else f"{len(kinds)} different cures measured, none helped: {', '.join(sorted(kinds))}"
    if not daring and free and any(t["why_not"] for t in mine):
        return True, f"worth {free[-1]['gain']:+.0%} at most, not cured because: {next(t['why_not'] for t in mine if t['why_not'])}"
    if helped:
        return False, helped + ". Try another kind"
    if kinds:
        return False, f"one cure failed ({', '.join(kinds)}). Try another kind"
    if free and not whole:
        return False, f"only parts of it were left out so far ({max(t['gain'] for t in free):+.0%}). The whole step: --skip its name, or --whole if your key does that"
    if free:
        return False, f"worth up to {free[-1]['gain']:+.0%}. No cure tried yet"
    return False, "nothing tried yet"


# --- may I stop? -----------------------------------------------------------------------------------------------------

def best(game: str) -> tuple[float, str]:
    """The highest average fps with 3 runs or more, and its label."""
    return max(((r["fps"], r["label"]) for r in results(game) if not r["trade"]), default=(0.0, ""))


def winner(b: dict) -> str | None:
    """Won in the lab, and does the user have it? A patch that was built and never ran is worth nothing to them. Returns what is missing."""
    wins = [t for t in b["tries"] if t.get("lab") and t.get("bench") and t["result"] == "faster" and not t.get("trade")]
    if not wins:
        return None
    mine = [m for m in changes.history() if m["game"] == b["game"] and not m["undone"] and m["name"] not in ("lab", "door") and any(f["path"].lower().endswith(".dll") for f in m.get("files", []))
            and m.get("leaves") and m.get("t", 0) / 1e9 > max(t["at"] for t in wins)]
    if not mine:
        return "What won in the lab is not in the user's game yet: `fps lab keep` or `fps door keep`, close the game, take the lab or the door out, `fps apply`, then one start."
    return _ran(mine[-1])


def _ran(m: dict) -> str | None:
    """Did the game run with this patch once, with all of it in use?"""
    logs = [p for base, patterns, _ in m["leaves"] for x in patterns for p in Path(base).glob(x) if p.stat().st_mtime > m["t"] / 1e9]
    if not logs:
        return f"{m['name']} is installed, but the game has not run with it once. Start it, look, and read its log: only then does the user have it."
    texts = [p.read_text("utf-8", "replace") for p in logs]
    if any("loaded: thread 1" in t and "active: helper thread" not in t for t in texts):
        return f"{m['name']} runs, but its log never says `active`: the helper thread did not start. Play until the game draws its world. Still not? Then that part does nothing here."
    if any("NOT active" in t for t in texts):
        return f"{m['name']} runs, but its log says NOT active for a part of it. Fix that, or take the part out."
    calls = [x.rsplit(":", 1)[1].strip() for t in texts for x in t.splitlines() if x.startswith("used so far:")]
    if calls and calls[-1] != "none":
        return (f"{m['name']} runs, but these keys are on and nothing has asked for them yet: {calls[-1]}. Play until the place where they count. Still so? Then that code is not wired up in the finished patch, "
                "and the user does not have what you measured.")
    return None


def _finished(b: dict) -> dict:
    """The user chose what others made already. Then the work is done when that is in, ran once, and is whole."""
    from . import patch
    no, yes, goal = [], [f"The user chose what is there already: \"{b['goal'].get('chose')}\""], b["goal"]
    if _target(b):
        there = [r for r in results(b["game"]) if r["on"]]
        (yes if there else no).append(f"Measured on the {_target(b)['name']}: {', '.join(r['label'] for r in there)}." if there else
                                      f"Nobody has seen it run on the {_target(b)['name']}: `fps pack`, the user copies it over and starts the game there once, then `fps bench import --on {_target(b)['id']}`.")
        return {"ok": not no, "open": no, "done": yes}
    now = [m for m in changes.history() if m["game"] == b["game"] and not m["undone"] and m["name"] != "lab"]
    ours = [m for m in now if m["name"] in patch.ready()]
    if not ours and not any(m.get("t", 0) / 1e9 > goal["since"] for m in now):
        no.append("Nothing of it is in the game yet: `fps install` for a finished patch, `fps apply` for a known fix.")
    for m in ours:
        ini = home() / "patches" / m["name"] / f"{m['name']}.ini"
        if missing := _ran(m):
            no.append(missing)
        elif ini.is_file() and re.search(r"(?m)^save=", ini.read_text("utf-8-sig", "replace")):
            no.append(f"One part of {m['name']} is still missing. The game ran once, so now: `fps install` again.")
    pair = [r["label"] for r in results(b["game"])]
    yes.append(f"Measured on this PC: {', '.join(pair)}." if len(pair) > 1 else "Not measured on this PC. So tell the user the number from the other machine as what it is: from another machine.")
    return {"ok": not no, "open": no, "done": yes}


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
    r = progress(b)
    fps, label, target = r["fps"], r["label"], b["goal"]["fps"]
    out = {"fps": fps, "target": target, "progress": progress_text(b)}
    if b.get("stopped"):
        return {"ok": True, "open": [], "done": [f"The user said to stop: \"{b['stopped']}\""] + ([f"STILL MISSING, tell the user: {w}"] if (w := winner(b)) else []), **out}
    if b["goal"].get("start") == "finished":
        return {**_finished(b), **out}
    if r["elsewhere"]:
        no.append(f"Nothing was measured on the {_target(b)['name']} yet, and that is what it is for: `fps pack`, let the user run it there, then `fps bench import --on {_target(b)['id']}`.")
    if hitch := _hitches(b, label):
        no.append(hitch)
    shown = bench.read(game, label) if label else {}
    if shown.get("built_in") and not (b.get("benchmark") or {}).get("ok"):
        no.append("The best number comes from the game's built-in benchmark, " + ("which does not work like the real game: measure in the user's own spot." if b.get("benchmark") else
                                                                                 "and nobody checked that it is like the real game: `fps bench same`."))
    if final and (lab.folder(game) / "state.json").is_file() and lab.active(game):
        no.append("The lab is still in the game. What won belongs in a patch of its own: `fps lab keep`, `fps lab off`, `fps apply`, and one look that it does the same.")
    elif final and any(m["game"] == game and m["name"] == "door" and not m["undone"] for m in changes.history()):
        no.append("The door is still in the game, with all of its recording. What won belongs in a build of its own: `fps door keep`, `fps door out`, `fps apply`, then one start.")
    elif final and (w := winner(b)):
        no.append(w)
    full, there = fps >= 0.97 * target, was_there(b)
    if there:
        yes.append(f"The {target:g} fps were there before anything was done ({there['label']}: {there['fps']:g} fps). That is no result. Tell the user, and ask what they want instead: a higher number, a better picture, or the same "
                   "on less power (`fps goal ... --limited-to \"30 W\"`, references/delusional-goals.md: shrink the machine). Until then the goal is the factor.")
    if r["times"] >= r["factor"] or (full and not there and (b["goal"].get("asked") or b["goal"]["careful"])):
        if not r["same_spot"]:
            no.append("The best number was measured in another spot than the first one. Record the first spot again with what is installed now: an easier place is not a win.")
        yes.append(f"Target reached: {fps:g} fps ({label}).")
        return {"ok": not no, "open": no, "done": yes, **out}
    if full and not there:
        yes.append(f"MILESTONE: {fps:g} fps fills the screen ({target:g} Hz). Tell the user now, they may say that is enough. Nobody said so? The goal is still {r['factor']:g}x: headroom for the worst places, heat and noise.")
    if not fps:
        no.append("Nothing was measured with 3 runs yet: `fps bench run`.")
    if b["goal"]["careful"]:
        for x in rungs:
            t = [y for y in b["tries"] if x.lower() in y["step"].lower()]
            (yes if t else no).append(f"{x}: " + (f"{t[-1]['result']} ({t[-1]['gain']:+.0%})" if t else "not tried or not measured"))
        return {"ok": not no, "open": no, "done": yes, **out}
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
    if w := wall(b):
        no.append(w)
    if not b.get("hunt"):
        no.append("Nobody looked for the ONE broken thing yet: `fps hunt`. Trimming steps gives percents. A library that runs on one core, a lock, a wait: that is where the 10x cases came from.")
    for x in (b.get("hunt") or {}).get("leads", []):
        if x["strong"]:
            ok, why = closed(b, "hunt: " + x["id"])
            (yes if ok else no).append(f"hunt: {x['id']}: {why}" + ("" if ok else f". {x['what']}"))
    if waiting := lab.waiting(game):
        no.append(f"{len(waiting)} ideas wait in the queue, the most promising: \"{waiting[0]['what']}\". `fps lab run` tests them, `fps lab drop` needs a reason.")
    for t in b["tries"]:
        if t["result"] == "faster" and not t["free"] and not t.get("bench") and not any(x["step"] == t["step"] and x["at"] > t["at"] and (x.get("bench") or (x["cure"] == t["cure"] and not x["free"] and x["result"] != "faster")) for x in b["tries"]):  # proven, or measured again and gone
            no.append(f"\"{t['what']}\" won {t['gain']:+.0%} in the lab, but that is not proven: `fps lab prove`, then `fps tried ... --proof bench:<name>-off:<name>-on`.")
    for s in dear(b):
        ok, why = closed(b, s["step"])
        (yes if ok else no).append(f"{_cost(s):.2f} ms  {s['side'].upper()}  {s['step'][:90]}: {why}")
    return {"ok": not no, "open": no, "done": yes, **out}


def quit_text(r: dict) -> str:
    L = [("MAY STOP. " if r["ok"] else "NOT YET. ") + (r["progress"] + "." if r.get("progress") else "")] + (["Still open:"] if r["open"] else [])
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
    if fidelity(game) in ("exact", "near", "visual"):
        raise Fail("The user's fidelity choice excludes trades. Only change it if the user asks.")
    if user_asked:
        return
    if (read(game)["goal"] or {}).get("start") == "finished" or not quit_check(game, timer, rungs, final=False)["ok"]:  # taking over a patch was no work on this game
        raise Fail(f"That is {kind}, and it is locked: the expensive steps are not dealt with yet. `fps quit-check \"{arg}\"` lists them. "
                   "If the user asked for exactly this: --user-asked \"<their words>\".")


def as_chosen(game: str) -> None:
    """Bringing the game to the picture quality the user chose is no trade and no win, as long as nothing was measured yet: then both sides have it."""
    g = read(game)["goal"] or {}
    if g.get("quality") in (None, "as it is"):
        raise Fail("The user chose no quality to set. First: fps goal ... --quality <what they said>.")
    since = time.strftime("%Y-%m-%d %H:%M", time.localtime(g["since"]))
    if read(game)["tries"] or any(x.get("at", "") >= since for p in bench.runs_dir(game).glob("*.json") if not p.name.startswith("profile-") for x in json.loads(p.read_text("utf-8")).get("runs", [])):
        raise Fail("Something was measured already, so this setting would be on one side only. Now it is a trade: --trade \"<what gets worse>\".")


def looks_like_trade(names: list[str]) -> str | None:
    return next((n for n in names if TRADE.search(n)), None)


# --- telling the user ------------------------------------------------------------------------------------------------

def status(game: str, suspect: str = "", next_: str = "") -> str:
    """One line for the user, from the books."""
    from . import lab
    b = need_goal(game, game)
    b["suspect"], b["next"] = suspect or b.get("suspect", ""), next_ or b.get("next", "")
    b["said"] = b["touched"] = time.time()
    write(b)
    d = [s for s in dear(b) if not closed(b, s["step"])[0]] if b["prices"] else []
    who = b["suspect"] or (f"{d[0]['step'][:60]} ({_cost(d[0]):.1f} ms)" if d else "not known yet")
    waiting = len(lab.waiting(game))
    seen = len([t for t in lab.tries(game) if t["verdict"] in ("faster", "slower", "nothing") and t.get("at", "") >= time.strftime("%Y-%m-%d %H:%M", time.localtime(b["goal"]["since"])) and not any(x["proof"] == f"lab:{t['id']}" for x in b["tries"])])
    return (f"{(time.time() - b['goal']['since']) / 60:.0f} min, {b['launches']} game starts, {len(b['tries']) + seen} ideas measured{f' ({seen} of them not in the books: `fps tried`)' if seen else ''}{f', {waiting} waiting' if waiting else ''}. {progress_text(b)}. Suspect: {who}."
            + (f" Next: {b['next']}." if b["next"] else ""))


def due() -> str | None:
    """Is it time to tell the user something?"""
    newest = None
    nagged = home() / "cache" / "reminded"
    if nagged.is_file() and time.time() - nagged.stat().st_mtime < STATUS:
        return None  # once is a reminder, after every command it is noise that gets filtered out
    for p in (home() / "runs").glob("*/ledger/book.json"):
        try:
            b = json.loads(p.read_text("utf-8"))
        except ValueError:
            continue
        if b.get("goal") and not b.get("stopped") and (newest is None or b.get("touched", 0) > newest.get("touched", 0)):
            newest = b
    now, text = time.time(), ""
    if (newest and not newest["goal"].get("careful") and not newest["tries"] and FIRST < now - newest["goal"]["since"] < 14400 and now - newest.get("touched", 0) < 1800
            and now - newest.get("said", 0) <= STATUS):
        text = (f"FIRST IDEA OVERDUE: {(now - newest['goal']['since']) / 60:.0f} minutes since the goal, and nothing was tried in the running game. Stop preparing. The crudest test you have, now: "
                "`fps lab try` with --skip, --mem or --code.")
    if text:
        return _said_it(nagged, text)
    if newest and now - newest.get("touched", 0) < 1800 and now - newest.get("said", 0) > STATUS:
        text = (f"STATUS DUE: no status line for {(now - newest['said']) / 60:.0f} minutes. Run `fps status \"{newest['game']}\" --suspect \"...\" --next \"...\"` "
                "and send them that line, now. Said something to them just now? Run it all the same: it notes the time.")
        return _said_it(nagged, text)
    return None


def _said_it(mark: Path, text: str) -> str:
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(text, "utf-8")
    return text


# --- the report ------------------------------------------------------------------------------------------------------

def report(game: str, changes: list[dict]) -> str:
    b = read(game)
    r = progress(b)
    L = [f"# {game}", "", f"**{progress_text(b)}.**"]
    if b["goal"] and (b["goal"].get("quality") or _target(b)):
        L += ["", f"Picture quality the user plays at: {b['goal'].get('quality') or 'not asked'}, the same on both sides." + (f" Optimized for: {_target(b)['name']}." if _target(b) else "")]
    if (w := winner(b)):
        L += ["", f"**The user does not have the result yet.** {w}"]
    groups: dict = {}
    for t in b["tries"]:
        if t.get("bench") and t["result"] == "faster" and not t.get("trade"):
            groups.setdefault(t["proof"], []).append(t)
    explored = [t for t in b["tries"] if not t.get("bench") and t["result"] == "faster" and not t["free"] and not any(x.get("bench") and x["step"] == t["step"] and x["cure"] == t["cure"] for x in b["tries"])]
    L += ["", "## Proven (3 runs a side)"]
    for g in groups.values():
        metric = g[0].get("metric", "Average fps")
        if metric != "Average fps":
            L.append(f"- {metric} for {g[0]['proof']}")
        if len(g) == 1 and g[0].get("together", 1) < 2:
            L.append(f"- {g[0]['what']}: {g[0]['gain']:+.0%} ({g[0]['step'][:80]})")
        else:  # one proof for several changes: the sum is proven, the parts were only seen in the lab
            L += [f"- together {g[0]['gain']:+.0%} ({g[0].get('together') or len(g)} changes in one proof). Alone, seen in the lab:"] + [f"  - {t['what']}: " + (f"{x:+.1%}" if (x := _own(b, t)) is not None else "not known") + f" ({t['step'][:80]})" for t in g]
    L += [] if groups else ["- none"]
    if groups:
        L += ["", "## Output checks"]
        for proof, group in groups.items():
            t = group[0]
            if t.get("replays"):
                for x in t["replays"]:
                    L.append(f"- {proof} · {x['name']} · " + (f"at most {n} step{'s' if n > 1 else ''} off" if (n := x.get("steps_off")) else "exact") + f" on {sum(x['counts'].values())} replay cases for {x['target']}. Only the recorded fields were checked.")
            else:
                L.append(f"- {proof} · {t.get('fidelity', 'unclassified')}. No byte comparison recorded.")
    L += ["", "## Seen inside one run only, not proven"] + ([f"- {t['what']}: {t['gain']:+.0%}" for t in explored] or ["- none"])
    trades = [f"- {m['name']}: {m['trade']} (installed)" for m in changes if m.get("trade") and not m["undone"]]
    trades += [f"- {t['what']}: {t['gain']:+.0%}, proven" for t in b["tries"] if t.get("trade") and t["result"] == "faster"]
    L += ["", "## Trades: the picture is lower, or frames are generated"] + (trades or ["- none"])
    L += ["", "## Where the time goes now"]
    for which, p in b["prices"].items():
        L += [f"- {which.upper()} ({p['from']}, at {p['fps']:g} fps): " + "; ".join(f"{s['step'][:60]} {_cost(s):.1f} ms" for s in sorted(p["steps"], key=lambda s: -_cost(s))[:5])]
    L += ["", "## Tried, and did nothing"] + ([f"- {t['what']} ({t['cure']} on {t['step'][:60]}): {t['result']}" for t in b["tries"] if t["result"] not in ("faster", "nothing to do")] or ["- nothing on the list"])
    if leads := [t for t in b["tries"] if t["step"].startswith("hunt") and t["result"] == "nothing to do"]:
        L += ["", "## Suspects dropped after a look, without a test"] + [f"- {t['step'][6:]}: {t['note']}" for t in leads]
    L += ["", "## Installed now"] + ([f"- {m['name']}: undo with `fps undo {m['id']}`" for m in changes if not m["undone"]] or ["- nothing"])
    if b.get("stopped"):
        L += ["", f"Stopped because the user said: \"{b['stopped']}\""]
    return "\n".join(L)
