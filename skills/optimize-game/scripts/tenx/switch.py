"""The switches of a finished patch: which keys it has, what they do, on or off now, and what they give while somebody plays.

A patch built since 0.14 reads its ini again once a second, so a key can be changed while the game runs. Keys that only count from the start of the
game are named in the ini (`[start] keys=...`), and the patch leaves those alone until then."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import Fail, changes, home, lab, patch, win

TURN, SETTLE = 8.0, 2.0  # seconds: a turn of the comparison, and how much of it is thrown away
LIVE = "reads its keys again"  # what such a patch says in its log


def installed(game: str) -> list[dict]:
    """Patches of ours in this game that have keys: name, ini, dll, log."""
    out = []
    for m in changes.history():
        if m["game"] == game and not m["undone"] and m["name"] != "lab":
            for f in m.get("files", []):
                p = Path(f["path"])
                if p.suffix.lower() == ".ini" and p.is_file() and "[patches]" in p.read_text("utf-8-sig", "replace"):
                    out.append({"name": m["name"], "id": m["id"], "ini": str(p), "log": str(p.with_suffix(".log")), "keys": keys(p)})
    return out


def keys(ini: Path) -> list[dict]:
    """Every key with its value and the comment above it."""
    text = ini.read_text("utf-8-sig", "replace")
    late = (m[1].split() if (m := re.search(r"(?ms)^\[start\].*?^keys=([^\r\n]*)", text)) else [])
    out, said, on = [], [], False
    for line in text.splitlines():
        x = line.strip()
        if x.startswith("["):
            on, said = x.lower() == "[patches]", []
        elif on and x.startswith(";"):
            said.append(x.lstrip("; "))
        elif on and (m := re.fullmatch(r"(\w+)\s*=\s*(\S*)", x)):
            said = said[1:] if not out and len(said) > 1 else said  # the first line of the file is about the whole patch
            out.append({"key": m[1], "value": m[2], "what": " ".join(said), "start": m[1] in late})
            said = []
    return out


def write(ini: Path, values: dict[str, str]) -> None:
    """In one go: the patch may be reading it."""
    raw = ini.read_bytes()
    text = raw.decode("mbcs" if os.name == "nt" else "utf-8", "replace")
    have = {k["key"] for k in keys(ini)}
    for k, v in values.items():
        if k not in have:
            raise Fail(f"{ini.name} has no key {k!r}. There are: {', '.join(sorted(have))}")
        if not re.fullmatch(r"-?\d+(\.\d+)?", str(v)):
            raise Fail(f"{k}={v}: a number, 0 = off.")
        text = re.sub(rf"(?m)^{k}\s*=[^\r\n]*", f"{k}={v}", text)
    tmp = ini.with_name(ini.name + ".tenxtmp")
    tmp.write_bytes(text.encode("mbcs" if os.name == "nt" else "utf-8", "replace"))
    for _ in range(40):
        try:
            os.replace(tmp, ini)
            return
        except PermissionError:
            time.sleep(0.05)
    tmp.unlink(missing_ok=True)
    raise Fail(f"{ini} cannot be written. Is the game's folder read-only?")


def live(p: dict) -> bool:
    log = Path(p["log"])
    return log.is_file() and LIVE in log.read_text("utf-8", "replace")


def set_keys(game: str, exe: str, values: dict[str, str]) -> dict:
    """On or off, by the user's wish. Says honestly from when on it counts."""
    heal()
    there = installed(game)
    p = next((p for p in there if set(values) <= {k["key"] for k in p["keys"]}), None)
    if not p:
        raise Fail(f"No finished patch in {game} has {', '.join(values)}.")
    write(Path(p["ini"]), values)
    running = win.is_running(exe)
    late = [k["key"] for k in p["keys"] if k["key"] in values and k["start"]]
    return {"patch": p["name"], "values": values, "now": running and live(p) and not late, "needs_restart": running and (bool(late) or not live(p))}


# --- on against off while somebody plays -----------------------------------------------------------------------------

def _mark() -> Path:
    return home() / "sessions" / "turns.json"


def heal() -> str:
    """A comparison that was cut off (power, crash) must not leave the user's patch switched off."""
    m = _mark()
    if not m.is_file():
        return ""
    was = json.loads(m.read_text("utf-8"))
    if Path(was["ini"]).is_file():
        write(Path(was["ini"]), was["values"])
    m.unlink()
    return was["ini"]


def beats(rows: list[list[str]], a: float, b: float) -> tuple[int, float]:
    """Frames and milliseconds between two moments of the lab's clock, from its heartbeats."""
    h = [(float(x[1]), int(x[2])) for x in rows if x[0] == "H" and a <= float(x[1]) <= b]
    return (h[-1][1] - h[0][1], h[-1][0] - h[0][0]) if len(h) > 1 else (0, 0.0)


def turns(game: str, seconds: float = 160, tell=lambda s: None, stop=None) -> dict:
    """What does the installed patch give in the user's own play? Off on on off, a few seconds each, while they play on. The recorder counts the frames.
    Turns in which the game was not in front, or a menu was open, do not count, together with their neighbour."""
    s, where = lab.state(game), lab.folder(game)
    lab.connect(s, where)
    heal()
    p = next(iter(installed(game)), None)
    if not p:
        raise Fail(f"No finished patch with keys is in {game}.")
    if not live(p):
        raise Fail(f"{p['name']} was built before 0.14 and reads its keys only when the game starts. Install it again (`fps install`), then this works.")
    mine = {k["key"]: k["value"] for k in p["keys"] if not k["start"] and float(k["value"] or 0)}
    if not mine:
        raise Fail("Every key that can be changed while the game runs is off, so there is nothing to compare.")
    from . import hands
    ini, got, count = Path(p["ini"]), [], max(6, round(seconds / TURN / 2) * 2)
    m = _mark()
    m.parent.mkdir(parents=True, exist_ok=True)
    m.write_text(json.dumps({"ini": str(ini), "values": mine}), "utf-8")
    try:
        for i in range(count):
            side = (i + 1) // 2 % 2
            tell(f"Turn {i + 1} of {count}: {'on' if side else 'off'}")
            write(ini, mine if side else {k: "0" for k in mine})
            begun, good, arrow, end = win.clock_ms(), True, 0, time.time() + TURN
            while time.time() < end:
                if stop and stop.is_set():
                    raise Fail("Stopped. The patch is as it was.")
                if not win.is_running(s["exe"]):
                    raise Fail("The game closed. The patch is as it was.")
                good &= win.in_front(s["exe"])
                arrow += hands.cursor_shown()
                time.sleep(0.25)
            n, ms = beats(lab.lines(where), begun + SETTLE * 1000, win.clock_ms())
            got.append({"side": side, "frames": n, "ms": ms, "good": good and n > 0, "arrow": arrow > 8})
    finally:
        heal()
    return {"patch": p["name"], "keys": mine, **weigh(got)}


def weigh(got: list[dict]) -> dict:
    always = sum(t["arrow"] for t in got) > 0.8 * len(got)  # then it is this game's way, and no menu
    blocks, left_out = [], 0
    for a, b in zip(got[::2], got[1::2]):
        if all(t["good"] and (always or not t["arrow"]) for t in (a, b)):
            blocks += [(t["side"], t["frames"], t["ms"], 0.0) for t in (a, b)]
        else:
            left_out += 1
    if len(blocks) < 6:
        raise Fail(f"Only {len(blocks) // 2} pairs of turns count; in the others the game was behind another window or in a menu. Play on, and do it again.")
    return {"left_out": left_out, "sides": lab.judge(blocks, 2)}


def describe(r: dict) -> str:
    a, b = r["sides"]
    return "\n".join([f"{r['patch']} in your own play, {a['rounds']} pairs of turns" + (f" ({r['left_out']} left out: menu, or another window)" if r["left_out"] else "") + ":",
                      f"  off {a['fps']} fps, on {b['fps']} fps: {b['gain']:+.1%} (give or take {2 * b['error']:.1%})  {b['verdict'].upper()}",
                      "Everything is switched on again. This is one play session, not the proof: that is 3 runs a side of the same way (`fps scene`)."])
