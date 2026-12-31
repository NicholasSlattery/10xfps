"""The search: hundreds of rewrites of a game's own shader, tried on frames that were saved from real play, with the game closed. First every place on its own, all in one go. Then everything that won,
at once. Only when that breaks: halves. What wins goes to use/<hash>.cso, and into found/<hash>.json as a list of edits (dxil.py) that rebuilds it from any user's own copy."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

from . import Fail, dxil, patch, recipes

ROUNDS, SURE = 12, 60
WORTH = 0.995  # a change has to take this much off to stay
MODES = ("exact", "near")


def _tool() -> Path:
    from . import home
    where = home() / "door" / "tools"
    where.mkdir(parents=True, exist_ok=True)
    src = patch.TEMPLATES / "replay12.cpp"
    exe = where / f"replay12-{patch.fingerprint(src)}.exe"
    if not exe.is_file():
        for x in where.glob("replay12-*.exe"):
            x.unlink(missing_ok=True)
        (where / "replay12.cpp").write_text(src.read_text("utf-8"), "utf-8")
        patch.cl(where, "replay12.cpp", exe.name, 64, dll=False, libs=("d3d12.lib", "dxgi.lib", "dxguid.lib"), more=("/EHsc", "/std:c++17"))
    return exe


def replay(grabs: list[Path], shaders: list[Path], rounds: int = ROUNDS) -> dict:
    """Every shader on every saved frame. whole: does the first one, the game's own, give the game's own bits again?"""
    exe, rows, whole = _tool(), [{"ms": 0.0, "each": [], "differ": 0, "most": 0, "more": 0, "late": 0} for _ in shaders], []
    for g in grabs:
        r = subprocess.run([str(exe), str(g), str(rounds), *map(str, shaders)], capture_output=True, text=True, errors="replace", timeout=900, stdin=subprocess.DEVNULL)
        lines = [x.split() for x in r.stdout.splitlines()]
        got = [x for x in lines if x[:1] == ["S"]]
        if r.returncode or len(got) != len(shaders):
            raise Fail(f"The replay of {g.name} stopped: {(r.stderr or r.stdout).strip()[-300:] or hex(r.returncode & 0xffffffff)}")
        whole.append(next(int(x[1]) for x in lines if x[0] == "G"))
        for row, x in zip(rows, got):
            row["ms"] += float(x[2])
            row["each"].append(float(x[2]))
            row["differ"] += int(x[5])
            row["most"] = max(row["most"], int(x[6]))
            row["more"] += int(x[7])
            row["late"] += int(x[8])
    return {"rows": rows, "whole": whole}


def right(row: dict, mode: str) -> bool:
    """exact: every bit. near: no value more than one storage step off, not even after 24 runs on its own output."""
    return row["differ"] == 0 and row["late"] == 0 if mode == "exact" else row["more"] == 0 and row["late"] == 0


def original(where: Path, h: str) -> Path:
    for x in (f"cs-{h}.dxbc", f"cs-{h}.dxil"):
        if (where / "shaders" / x).is_file():
            return where / "shaders" / x
    raise Fail(f"The game's own shader {h} was not saved. It is written when the game builds it: start the game once with the door in it.")


def saved(where: Path) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    for p in sorted((where / "grab").glob("*.bin"), key=lambda p: -p.stat().st_size):
        out.setdefault(p.stem.split("-")[0], []).append(p)
    return out


class Work:
    """One shader: its text, its frames, and how a version of it is judged."""

    def __init__(self, where: Path, h: str, mode: str, make: recipes.Assembler):
        self.h, self.mode, self.make = h, mode, make
        self.cso, self.grabs = original(where, h), saved(where).get(h, [])
        if not self.grabs:
            raise Fail(f"No saved frame for {h}: fps door grab")
        self.text = recipes.text_of(self.cso)
        self.n = self.tried = 0

    def build(self, t: str) -> Path | None:
        self.n += 1
        name = f"{self.h}-{self.n}"
        try:
            self.make.build(name, t, self.text, self.cso)
        except Fail:
            return None  # the order of things did not allow it, says Microsoft's validator
        return self.make.work / f"{name}.cso"

    def judge(self, files: list[Path], rounds: int) -> list[dict]:
        """The first is the best so far. Every row gets `gain` against it."""
        r = replay(self.grabs, [self.cso, *files], rounds)
        self.whole = r["whole"]
        rows = r["rows"][1:]
        for x in rows:
            x["gain"] = 1 - x["ms"] / rows[0]["ms"]
            x["ok"] = right(x, self.mode) and all(a <= 1.015 * b for a, b in zip(x["each"], rows[0]["each"]))
        self.base = r["rows"][0]
        return rows


def one(where: Path, h: str, mode: str = "exact", least: float = 5,  # cost, see dxil.Line: one texture read is 6
        tell=lambda s: None, start: list | None = None, own: dict | None = None, text: str = "") -> dict:
    """Search one shader. Needs its original in shaders/ and at least one saved frame in grab/. start, own: edits of a recipe to go on from. text: a version changed by hand."""
    if mode not in MODES:
        raise Fail("The search keeps the picture: exact or near.")
    make = recipes.Assembler(where / "work")
    w = Work(where, h, mode, make)
    edits: list = []
    now = dxil.named(w.text)
    best = w.build(now)
    if not best:
        raise Fail(f"{h} cannot be put together again, not even unchanged.")
    first = w.judge([best], ROUNDS)[0]
    if not all(x == 0 for x in w.whole):
        tell(f"  {h}: the untouched shader gives {sum(w.whole)} words other than the game did. The saved frame is not whole, so only the timing and the comparison with the untouched one count.")
    if not first["ok"]:
        raise Fail(f"{h} gives other bits when it is put together again, so nothing about it can be proved here.")
    if start or text:
        t = text or dxil.edited(w.text, start, own)
        f = w.build(t)
        if not f:
            raise Fail(f"The changed text of {h} was refused by Microsoft's validator.")
        a = w.judge([best, f], SURE)[1]
        w.tried += 1
        tell(f"  {h}: your version: {a['gain']:+.1%}, {a['differ']} words differ, by {a['most']} storage steps at most" + ("" if a["ok"] else f". Not {mode}"))
        if not right(a, mode):
            raise Fail(f"{h}: that version does not keep the values ({a['more']} words more than one step off).")
        if a["gain"] > -0.003:
            now, best = t, f
            edits += start or [["by hand"]]
    plain = None
    # the whole-shader rewrites
    for e in (["unroll"], *([["powers"]] if mode == "near" else [])):
        t, n = {"unroll": dxil.unroll, "powers": dxil.powers}[e[0]](now) if e not in edits else (now, 0)
        f = w.build(t) if n else None
        if f:
            a = w.judge([best, f], SURE)[1]
            w.tried += 1
            tell(f"  {h}: {e[0]} ({n}): {a['gain']:+.1%}" + ("" if a["ok"] else ", wrong values"))
            if a["ok"] and a["gain"] > (-0.003 if e == ["unroll"] else 0.003):  # flat code opens places for gates even when it gives nothing by itself
                plain = (now, best, list(edits)) if a["gain"] < 0.003 else None
                now, best = t, f
                edits.append(e)
    seen: set = set()
    while True:
        places = [g for g in dxil.Shader(now).gates(least) if repr(dxil.edit_of(g)) not in seen][:48]
        if not places:
            break
        s, new = dxil.Shader(now), []
        for g in places:
            seen.add(repr(dxil.edit_of(g)))
            t = s.gate(g)
            f = w.build(t) if t else None
            if f:
                new.append((g, f))
        w.tried += len(new)
        good = []
        for i in range(0, len(new), 12):
            part = new[i:i + 12]
            for (g, _), a in zip(part, w.judge([best, *(f for _, f in part)], ROUNDS)[1:]):
                if a["ok"] and a["gain"] > 0.002:
                    good.append((a["gain"], g))
        good.sort(key=lambda x: -x[0])
        tell(f"  {h}: {len(new)} places tried, {len(good)} look good")
        if kept := _bundle(w, now, best, [g for _, g in good], tell):
            now, best, more = kept
            edits += more
    if plain and edits[-1] == ["unroll"]:  # it opened nothing
        now, best, edits = plain
    end = w.judge([w.cso, best], 2 * SURE)
    gain, same = end[1]["gain"], end[1]["differ"] == 0
    r = {"hash": h, "mode": mode, "edits": edits, "gain": gain, "ms": [end[0]["ms"] / len(w.grabs), end[1]["ms"] / len(w.grabs)], "same": same, "most_steps": end[1]["most"], "frames": len(w.grabs),
         "whole": all(x == 0 for x in w.whole), "tried": w.tried, "at": time.strftime("%Y-%m-%d %H:%M")}
    for x in ("use", "found"):
        (where / x).mkdir(exist_ok=True)
    (where / "found" / f"{h}.json").write_text(json.dumps(r, indent=1), "utf-8")
    if edits and end[1]["ok"] and gain > 1 - WORTH:
        tmp = where / "use" / f"{h}.tmp"
        tmp.write_bytes(best.read_bytes())
        os.replace(tmp, where / "use" / f"{h}.cso")
    for x in make.work.glob(f"{h}-*"):
        x.unlink(missing_ok=True)
    return r


def _together(w: Work, now: str, places: list[dict]) -> tuple:
    """(text, file, edits) with all these places changed, as far as they go together."""
    t, used = now, []
    for g in places:
        s = dxil.Shader(t)
        same = next((x for x in s.gates(0) if dxil.edit_of(x) == dxil.edit_of(g)), None)  # its block may have another name after the ones before it
        u = s.gate(same) if same else None
        if u:
            t = u
            used.append(dxil.edit_of(g))
    return t, w.build(t) if used else None, used


def _bundle(w: Work, now: str, best_file: Path, places: list[dict], tell) -> tuple | None:
    """All winners at once, and the best one alone beside them: they can stand in each other's way. All together no better than the one? The better half, and so on."""
    alone, best = _together(w, now, places[:1]) if len(places) > 1 else None, (0.0, None)
    while places:
        all_ = _together(w, now, places)
        tries = [x for x in (all_, alone) if x and x[1]]
        if tries:
            rows = w.judge([best_file, *(x[1] for x in tries)], SURE)[1:]
            w.tried += len(tries)
            tell("".join(f"  {w.h}: {len(x[2])} at once: {a['gain']:+.1%}" + ("" if a["ok"] else ", not usable") + "\n" for x, a in zip(tries, rows)).rstrip())
            best = max([best, *((a["gain"], x) for x, a in zip(tries, rows) if a["ok"] and a["gain"] > 1 - WORTH)], key=lambda x: x[0])
            if best[1] is all_:
                break
        alone, places = None, places[: len(places) // 2]
    return best[1]


def run(where: Path, wanted: list[str], mode: str = "exact", tell=lambda s: None) -> list[dict]:
    """Every shader with a saved frame, the dearest first; one that cannot be done does not stop the others."""
    have, out = saved(where), []
    steps = json.loads((where / "steps.json").read_text("utf-8"))["steps"] if (where / "steps.json").is_file() else []
    price = {s["step"].split()[1]: s["ms"] for s in steps if s["step"].startswith("compute")}
    todo = [h.lower() for h in wanted] or sorted(have, key=lambda h: -price.get(h, 0))
    if not todo:
        raise Fail("No saved frames yet. With the game running and the door in it: fps door grab")
    for h in todo:
        if not re.fullmatch(r"[0-9a-f]{16}", h):
            raise Fail(f"{h}: a shader is named by the 16 digits that `fps door steps` shows.")
        try:
            r = one(where, h, mode, tell=tell)
        except Fail as e:
            r = {"hash": h, "why": str(e).splitlines()[0]}
        if h in price:
            r["price"] = price[h]
        out.append(r)
    return out


def describe(rows: list[dict]) -> str:
    L, saved_ms = [], 0.0
    for r in rows:
        if "why" in r:
            L.append(f"{r['hash']}  not done: {r['why']}")
            continue
        ms = r.get("price", 0) * r["gain"]
        saved_ms += ms if r["edits"] else 0
        L.append(f"{r['hash']}  {r['ms'][0]:.3f} -> {r['ms'][1]:.3f} ms ({-r['gain']:+.1%})" + (f", about {ms:.2f} ms of the frame" if ms else "") + f". {len(r['edits'])} edits kept of {r['tried']} tried on {r['frames']} saved frames, "
                 + ("every bit the same" if r["same"] else f"at most {r['most_steps']} storage step off") + ("." if r["whole"] else ". The saved frame was not whole."))
    return "\n".join(L + ([f"\nTogether about {saved_ms:.2f} ms a frame. All at once in the running game: fps door bundle"] if saved_ms else []))
