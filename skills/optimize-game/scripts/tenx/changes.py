"""Every file change goes through here, so every file change can be undone."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

from . import Fail, home

LOADS_CODE = {".dll", ".asi", ".exe", ".so"}
KEEP = {".dll", ".exe", ".asi", ".ini", ".cfg", ".xml", ".json", ".config", ".txt", ".toml", ".lua"}


def sha(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def _dir() -> Path:
    d = home() / "changes"
    d.mkdir(exist_ok=True)
    return d


def _save(m: dict) -> None:
    path = _dir() / m["id"] / "manifest.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, indent=1), "utf-8")
    os.replace(tmp, path)


def history() -> list[dict]:
    return [json.loads(p.read_text("utf-8")) for p in sorted(_dir().glob("*/manifest.json"))]


def _new(game: str, name: str, kind: str) -> dict:
    slug = re.sub(r"[^a-z0-9]+", "-", f"{game}-{name}".lower()).strip("-")[:60]
    base = f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}"
    cid, n = base, 1
    while (_dir() / cid).exists():
        n += 1
        cid = f"{base}-{n}"
    (_dir() / cid / "files").mkdir(parents=True)
    return {"id": cid, "game": game, "name": name, "kind": kind, "at": time.strftime("%Y-%m-%d %H:%M"),
            "undone": False, "files": []}


def edit_ini(text: str, section: str, key: str, value: str) -> str:
    """Set one key, touching nothing else. Unreal and Source inis repeat keys and sections, so no configparser."""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    start = 0 if not section else next(
        (i + 1 for i, l in enumerate(lines) if l.strip().lower() == f"[{section.lower()}]"), None)
    if start is None:
        return nl.join(lines + ([""] if lines else []) + [f"[{section}]", f"{key}={value}", ""])
    end = next((i for i in range(start, len(lines)) if lines[i].strip().startswith("[")), len(lines))
    for i in range(start, end):
        m = re.match(r"(\s*)([^=;#]+?)(\s*=\s*)", lines[i])
        if m and m[2].lower() == key.lower():
            lines[i] = f"{m[1]}{m[2]}{m[3]}{value}"
            break
    else:
        while end > start and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, f"{key}={value}")
    return nl.join(lines) + nl


def _decode(raw: bytes) -> tuple[str, str]:
    for bom, enc in ((b"\xff\xfe", "utf-16"), (b"\xef\xbb\xbf", "utf-8-sig")):
        if raw.startswith(bom):
            return raw.decode(enc), enc
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def apply(scan: dict, name: str, puts: list[str], inis: list[str], dry: bool = False, no_anticheat: bool = False) -> dict:
    """puts: 'source=destination' (relative destinations start at the exe's folder). inis: 'file::section::key=value'."""
    base = Path(scan["exe"]).parent if scan.get("exe") else Path(scan["path"])
    plan: list[tuple[Path, bytes | Path]] = []
    for spec in puts:
        src, _, dst = spec.partition("=")
        source, target = Path(src).expanduser(), base / Path(dst or Path(src).name).expanduser()
        if not source.is_file():
            raise Fail(f"Not a file: {source}")
        with open(source, "rb") as f:
            program = f.read(4)[:2] == b"MZ" or {source.suffix.lower(), target.suffix.lower()} & LOADS_CODE
        if program and scan["anticheat"] and not no_anticheat:
            raise Fail(f"{scan['name']} uses {', '.join(scan['anticheat'])}. Putting {target.name} in its folder can get "
                       "the account banned, so this is refused. Use settings, driver options and official launch "
                       "options instead.")
        plan.append((target, source))
    texts: dict[Path, tuple[str, str]] = {}
    for spec in inis:
        parts = spec.split("::")
        if len(parts) != 3 or "=" not in parts[2]:
            raise Fail(f"Expected file::section::key=value, got {spec!r} (the section may be empty).")
        target = base / Path(os.path.expandvars(parts[0])).expanduser()
        if target not in texts:
            texts[target] = _decode(target.read_bytes()) if target.is_file() else ("", "utf-8")
        key, _, value = parts[2].partition("=")
        texts[target] = (edit_ini(texts[target][0], parts[1], key.strip(), value.strip()), texts[target][1])
    plan += [(t, text.encode(enc)) for t, (text, enc) in texts.items()]
    if not plan:
        raise Fail("Nothing to do: give at least one --put or --ini.")
    if dry:
        return {"dry_run": True, "files": [{"path": str(t), "exists": t.is_file()} for t, _ in plan]}

    m = _new(scan["name"], name, "apply")
    _save(m)
    try:
        for i, (target, content) in enumerate(plan):
            entry = {"path": str(target), "before": sha(target), "backup": None, "after": None}
            if entry["before"]:
                entry["backup"] = f"{i:03d}-{target.name}"
                shutil.copy2(target, _dir() / m["id"] / "files" / entry["backup"])
            m["files"].append(entry)
            _save(m)  # recorded before the write, so a crash here is still undoable
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".tenxtmp")
            if isinstance(content, Path):
                shutil.copyfile(content, tmp)
            else:
                tmp.write_bytes(content)
            entry["after"] = sha(tmp)
            _save(m)
            os.replace(tmp, target)
    except OSError as e:
        undo(m["id"], force=True)
        raise Fail(f"Could not finish ({e}). Everything already changed was put back. Is the game closed?") from e
    return m


def snapshot(scan: dict, name: str) -> dict:
    """Before running someone else's installer: remember the folder, keep copies of small code and config files."""
    root = Path(scan["path"])
    m = _new(scan["name"], name, "snapshot")
    m["root"], m["listing"] = str(root), {}
    n = 0
    for d, _, names in os.walk(root):
        for f in names:
            p = Path(d) / f
            s = p.stat()
            row = [s.st_size, s.st_mtime_ns, None]
            if p.suffix.lower() in KEEP and s.st_size < 64 << 20:
                row[2] = f"{n:05d}-{p.name}"
                shutil.copy2(p, _dir() / m["id"] / "files" / row[2])
                n += 1
            m["listing"][str(p.relative_to(root))] = row
    _save(m)
    return m


def diff(m: dict) -> dict:
    root, seen = Path(m["root"]), set()
    out = {"added": [], "changed": [], "removed": []}
    for d, _, names in os.walk(root):
        for f in names:
            p = Path(d) / f
            rel, s = str(p.relative_to(root)), p.stat()
            seen.add(rel)
            old = m["listing"].get(rel)
            if old is None:
                out["added"].append(rel)
            elif old[:2] != [s.st_size, s.st_mtime_ns]:
                out["changed"].append(rel)
    out["removed"] = [r for r in m["listing"] if r not in seen]
    return out


def undo(cid: str, force: bool = False) -> dict:
    found = [m for m in history() if m["id"] == cid] or [m for m in history() if cid in m["id"]]
    if len(found) != 1:
        raise Fail(f"{len(found)} changes match {cid!r}. Run `fps changes`.")
    m = found[0]
    if m["undone"]:
        raise Fail(f"{m['id']} is already undone.")
    store, done, left = _dir() / m["id"] / "files", [], []
    if m["kind"] == "snapshot":
        root, d = Path(m["root"]), diff(m)
        for rel in d["changed"] + d["removed"]:
            backup = m["listing"][rel][2]
            if backup:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(store / backup, root / rel)
                done.append(rel)
            else:
                left.append(f"{rel} (no copy kept: verify the game's files in its launcher)")
        for rel in d["added"]:  # could be saves or screenshots, so only code is removed
            if Path(rel).suffix.lower() in LOADS_CODE:
                (root / rel).unlink()
                done.append(rel)
            else:
                left.append(f"{rel} (new file, left in place)")
    else:
        for e in m["files"]:
            now = sha(Path(e["path"]))
            if now not in (e["after"], e["before"]) and not force:
                raise Fail(f"{e['path']} changed since (a game update?). Nothing was touched. Check it, then use --force.")
        for e in reversed(m["files"]):
            p = Path(e["path"])
            if e["backup"]:
                shutil.copy2(store / e["backup"], p)
            elif p.is_file():
                p.unlink()
            p.with_name(p.name + ".tenxtmp").unlink(missing_ok=True)
            done.append(str(p))
    m["undone"] = True
    _save(m)
    return {"id": m["id"], "restored": done, "left": left}
