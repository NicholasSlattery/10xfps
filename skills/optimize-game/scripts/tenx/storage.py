"""Stay small. Things that can be fetched or made again go by themselves; things that cannot stay until asked."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from . import Fail, home

DAYS = 7
LIMIT = 500 << 20  # downloads, caches and recordings together
SPARE = 2 << 30  # never fill the last 2 GB of a drive
FOLDERS = ("bin", "cache", "changes", "door", "downloads", "gpu", "looks", "packs", "runs", "sessions", "synced", "tools")
MINE = ("knowledge", "lab", "patches", "scenes")  # written by the user or their agent: these stay until asked for
WHAT = {"downloads": "downloaded fixes (can be fetched again)", "packs": "patches packed for another machine (can be made again)", "recordings": "raw recordings (the results are kept)",
        "pictures": "screenshots and heatmaps", "cache": "PCGamingWiki pages and other things looked up", "old builds": "earlier builds of patches", "old backups": "backups of changes already undone",
        "backups": "backups that make undo work", "tools": "tools you still use", "programs": "PresentMon and Butteraugli",
        "scenes": "your own benchmarks, with copies of the game's saves", "sessions": "recordings of real play", "old sessions": "recordings of real play, all but the newest five of a game",
        "results": "benchmark results and profiles", "patches": "engine patches you wrote", "lab": "the lab, including private replay captures, adapters and reports", "notes": "your notes and the shared ones", "saved frames": "graphics steps saved from the game for the search (record again)", "door": "the search's results: faster shaders made from your own games, prices, walls"}


def size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum((Path(d) / f).stat().st_size for d, _, names in os.walk(path) for f in names)


def human(n: float) -> str:
    for unit in ("bytes", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def room(need: int, where: Path | None = None) -> None:
    where = where or home()
    while not where.exists():
        where = where.parent
    free = shutil.disk_usage(where).free
    if free - need < SPARE:
        raise Fail(f"This needs {human(need)} and the drive has {human(free)} free; {human(SPARE)} always stays free. "
                   "Nothing was written. `fps clean` may help.")


def disposable() -> list[tuple[str, Path]]:
    """Everything that may be deleted without asking. Never a backup of a change that is still in place."""
    from .changes import history
    h = home()
    out = [("downloads", p) for p in h.glob("downloads/*/*")] + [("downloads", p) for p in h.glob("downloads/*") if p.is_file()]
    out += [("recordings", p) for p in h.glob("runs/*/raw/*")]
    out += [("recordings", p) for x in ("gpu/*/gpu-steps.txt", "gpu/*/shaders", "lab/*/gpu-steps.txt", "lab/*/shaders") for p in h.glob(x)]
    out += [("old builds", p) for x in ("lab/*/patch-*.dll", "lab/selftest-*") for p in h.glob(x)]
    out += [("pictures", p) for p in h.glob("looks/*")] + [("cache", p) for p in h.glob("cache/*")]
    out += [("packs", p) for p in h.glob("packs/*")]
    out += [("pictures", p) for p in h.glob("scenes/*/*-lost*.png")]
    out += [("old builds", p) for x in ("door/*/build", "door/*/work", "door/selftest-*") for p in h.glob(x)]
    out += [("saved frames", p) for p in h.glob("door/*/grab")]  # use, found and shaders stay: hours of search, and small
    for game in h.glob("sessions/*"):
        out += [("old sessions", p) for p in sorted((p for p in game.glob("*") if p.is_dir()), reverse=True)[5:]]
    return out + [("old backups", d) for m in history() if m["undone"] and (d := h / "changes" / m["id"] / "files").is_dir()]


def _delete(path: Path) -> int:
    n = size(path)
    try:
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    except OSError:
        return 0  # in use: next time
    for parent in path.parents:  # do not leave empty folders either
        if parent == home() or parent.name in FOLDERS or any(parent.iterdir()):
            break
        parent.rmdir()
    return n


def tidy() -> int:
    """After every command: drop what is older than a week, then the oldest above the limit. Today's files stay."""
    now, freed, left = time.time(), 0, []
    for _, p in disposable():
        age = now - p.stat().st_mtime
        if age > DAYS * 86400:
            freed += _delete(p)
        else:
            left.append((age, size(p), p))
    total = sum(s for _, s, _ in left)
    for age, s, p in sorted(left, key=lambda x: -x[0]):
        if total <= LIMIT or age < 86400:
            break
        got = _delete(p)
        freed, total = freed + got, total - got
    return freed


def report() -> dict:
    h = home()
    loose: dict[str, int] = {}
    for group, p in disposable():
        loose[group] = loose.get(group, 0) + size(p)
    ours, theirs, saved = (sum(size(p) for g, p in disposable() if h / x in p.parents) for x in ("lab", "scenes", "door"))
    keep = {"backups": size(h / "changes") - loose.get("old backups", 0), "tools": size(h / "tools"), "programs": size(h / "bin"),
            "patches": size(h / "patches"), "lab": size(h / "lab") - ours, "door": size(h / "door") - saved, "scenes": size(h / "scenes") - theirs, "sessions": size(h / "sessions") - loose.get("old sessions", 0),
            "results": sum(size(p) for p in h.glob("runs/*/*") if p.name != "raw"), "notes": size(h / "knowledge") + size(h / "synced")}
    return {"folder": str(h), "total": size(h), "can_go": loose, "kept": keep}


def clean() -> int:
    return sum(_delete(p) for _, p in disposable())


def remove(notes_too: bool) -> dict:
    """Uninstall. Refuses while a game still depends on a backup in here."""
    from .changes import history
    active = [m["id"] for m in history() if not m["undone"]]
    if active:
        raise Fail(f"{len(active)} changes are still in place, and their backups are in here: {', '.join(active)}. "
                   "Run `fps undo --all` first.")
    h, before = home(), size(home())
    for name in FOLDERS + (MINE if notes_too else ()):  # by name: the folder could hold other things
        shutil.rmtree(h / name, ignore_errors=True)
    left = sorted(p.name for p in h.iterdir())
    if not left:
        h.rmdir()
    return {"freed": before - (size(h) if left else 0), "left": left, "folder": str(h)}
