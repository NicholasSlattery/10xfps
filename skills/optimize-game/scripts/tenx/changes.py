"""Every file change goes through here, so every file change can be undone."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

from . import Fail, home, storage

LOADS_CODE = {".dll", ".asi", ".exe", ".so"}
JUNK = {".log", ".csv", ".dxvk-cache", ".dmp"}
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


def _files(m: dict) -> Path:
    return _dir() / m["id"] / "files"


def _order(m: dict) -> tuple:
    return m["id"][:15], m.get("t", 0)


def history() -> list[dict]:
    """Oldest first."""
    return sorted((json.loads(p.read_text("utf-8")) for p in _dir().glob("*/manifest.json")), key=_order)


def _new(game: str, name: str, kind: str) -> dict:
    slug = re.sub(r"[^a-z0-9]+", "-", f"{game}-{name}".lower()).strip("-")[:60]
    base = f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}"
    cid, n = base, 1
    while (_dir() / cid).exists():
        n += 1
        cid = f"{base}-{n}"
    (_dir() / cid / "files").mkdir(parents=True)
    return {"id": cid, "game": game, "name": name, "kind": kind, "at": time.strftime("%Y-%m-%d %H:%M"), "t": time.time_ns(),
            "undone": False, "files": []}


def edit_ini(text: str, section: str, key: str, value: str) -> str:
    """Set one key, touching nothing else. Unreal and Source inis repeat keys and sections, so no configparser."""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    if not section and any(l.strip() for l in lines) and not any(re.match(r"\s*(\[|[^\s=]+\s*=)", l) for l in lines):
        at = next((i for i, l in enumerate(lines) if l.split(None, 1)[:1] and l.split(None, 1)[0].lower() == key.lower()), None)
        if at is None:  # "key value" files without an equals sign, such as 4A's user.cfg (Metro)
            lines.append(f"{key} {value}")
        else:
            lines[at] = f"{lines[at].split(None, 1)[0]} {value}"
        return nl.join(lines) + nl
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


def edit_xml(text: str, tag: str, key: str, value: str) -> str:
    """Change one existing setting on a unique XML element without reformatting the profile."""
    from xml.etree import ElementTree as ET
    if not all(re.fullmatch(r"[A-Za-z_][\w.-]*", name) for name in (tag, key)) or "<!DOCTYPE" in text:
        raise Fail("XML settings need a simple element and attribute name, and no DTD.")
    try:
        root = ET.fromstring(text)
        elements = list(root.iter(tag))
        if len(elements) != 1 or key not in elements[0].attrib:
            raise Fail(f"Expected exactly one <{tag}> with an existing {key} attribute.")
        # Match complete quoted attributes so comments, similar names and
        # attribute-like strings inside values cannot silently redirect an edit.
        start = rf"""<{re.escape(tag)}(?=\s)(?:\s+[\w:.-]+\s*=\s*(?:"[^"]*"|'[^']*'))*?"""
        pattern = start + rf"""\s+{re.escape(key)}\s*=\s*(["'])(.*?)\1"""
        matches = list(re.finditer(pattern, text, re.S))
        if len(matches) != 1 or not re.fullmatch(r"[-+.\w ]+", value):
            raise Fail(f"Ambiguous XML or unsupported value for {tag}.{key}.")
        a, b = matches[0].span(2)
        changed = text[:a] + value + text[b:]
        elements[0].set(key, value)
        if ET.tostring(root) != ET.tostring(ET.fromstring(changed)):
            raise Fail(f"Could not isolate {tag}.{key} in the XML profile.")
        return changed
    except ET.ParseError as e:
        raise Fail(f"Invalid XML settings: {e}") from e


def _decode(raw: bytes) -> tuple[str, str]:
    for bom, enc in ((b"\xff\xfe", "utf-16"), (b"\xef\xbb\xbf", "utf-8-sig")):
        if raw.startswith(bom):
            return raw.decode(enc), enc
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def apply(scan: dict, name: str, puts: list[str], inis: list[str], dry: bool = False, no_anticheat: bool = False,
          leaves: list[str] | None = None, trade: str = "") -> dict:
    """puts: 'source=destination' (relative destinations start at the exe's folder). inis: 'file::section::key=value'.
    leaves: patterns of logs and caches the fix will write next to the exe, so undo can take those along. trade: what the picture loses, if it does."""
    for x in leaves or []:
        if Path(x).suffix.lower() not in JUNK or re.search(r"[\\/]|^\*\.", x) and x != "*.dxvk-cache":
            raise Fail(f"--leaves {x!r}: give a plain file pattern such as 'Game_d3d9.log' or '*_d3d9.log' ({', '.join(sorted(JUNK))}).")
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
        edit = edit_xml if target.suffix.lower() == ".xml" else edit_ini
        texts[target] = (edit(texts[target][0], parts[1], key.strip(), value.strip()), texts[target][1])
    plan += [(t, text.encode(enc)) for t, (text, enc) in texts.items()]
    if not plan:
        raise Fail("Nothing to do: give at least one --put or --ini.")
    if len({str(t).lower() for t, _ in plan}) < len(plan):
        raise Fail("The same file is changed twice in one go. Do it in two steps, so each can be undone.")
    if dry:
        return {"dry_run": True, "files": [{"path": str(t), "exists": t.is_file()} for t, _ in plan]}

    storage.room(sum(t.stat().st_size for t, _ in plan if t.is_file()))
    m = _new(scan["name"], name, "apply")
    m["trade"] = trade
    m["made"] = sorted({str(d) for t, _ in plan for d in t.parents if not d.exists()})
    m["leaves"] = [[str(base), leaves, [p.name for x in leaves for p in base.glob(x)]]] if leaves else []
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
    rows = {}
    for d, dirs, names in os.walk(root):
        for f in names:
            p = Path(d) / f
            s = p.stat()
            rows[str(p.relative_to(root))] = [s.st_size, s.st_mtime_ns, None]
    copy = [r for r, (n, _, _) in rows.items() if Path(r).suffix.lower() in KEEP and n < 64 << 20]
    storage.room(sum(rows[r][0] for r in copy))
    m = _new(scan["name"], name, "snapshot")
    m.update(root=str(root), listing=rows, sealed=False,
             dirs=[str((Path(d) / x).relative_to(root)) for d, dirs, _ in os.walk(root) for x in dirs])
    try:
        for n, rel in enumerate(copy):
            rows[rel][2] = f"{n:05d}-{Path(rel).name}"
            shutil.copy2(root / rel, _files(m) / rows[rel][2])
        _save(m)
    except OSError as e:
        shutil.rmtree(_dir() / m["id"], ignore_errors=True)
        raise Fail(f"Could not copy the game's files ({e}). Nothing was changed.") from e
    return m


def seal(cid: str) -> dict:
    """After the installer: note exactly what it did, and drop the copies of everything it did not touch."""
    m = _find(cid)
    if m["kind"] != "snapshot" or m["undone"] or m["sealed"]:
        raise Fail(f"{m['id']} is not a snapshot waiting for its installer.")
    root, d = Path(m["root"]), diff(m)
    m["result"] = d
    m["after"] = {r: sha(root / r) for r in d["added"] + d["changed"]}
    m["listing"] = {r: m["listing"][r] for r in d["changed"] + d["removed"]}
    m["before"] = {r: sha(_files(m) / row[2]) for r, row in m["listing"].items() if row[2]}
    m["sealed"] = True
    _save(m)
    used = {row[2] for row in m["listing"].values()}
    for f in _files(m).iterdir():
        if f.name not in used:
            f.unlink()
    m["no_copy"] = [r for r, row in m["listing"].items() if not row[2]]
    return m


def record(game: str, name: str, kind: str, **more) -> dict:
    m = {**_new(game, name, kind), **more}
    _save(m)
    return m


update = _save


def manual(game: str, what: str, was: str, now: str, trade: str = "") -> dict:
    """A setting changed by hand, in a menu or a driver panel. Undo cannot press the button, but it can say what to press."""
    m = _new(game, what, "manual")
    m.update(was=was, now=now, trade=trade)
    _save(m)
    return m


def diff(m: dict) -> dict:
    if m.get("sealed"):
        return m["result"]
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


def _find(cid: str) -> dict:
    every = history()
    found = [m for m in every if m["id"] == cid] or [m for m in every if cid in m["id"]]
    if len(found) != 1:
        raise Fail(f"{len(found)} changes match {cid!r}. Run `fps changes`.")
    return found[0]


def _put_back(backup: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file():
        target.chmod(0o666)  # some guides tell people to make their ini read-only
    tmp = target.with_name(target.name + ".tenxtmp")
    shutil.copy2(backup, tmp)
    os.replace(tmp, target)


def _delete(target: Path) -> None:
    if target.is_file():
        target.chmod(0o666)
        target.unlink()


def _prune(folders: list[Path]) -> None:
    for d in sorted(set(folders), key=lambda p: -len(p.parts)):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()


def undo(cid: str, force: bool = False) -> dict:
    m = _find(cid)
    if m["undone"]:
        raise Fail(f"{m['id']} is already undone.")
    left: list[str] = []
    if m["kind"] == "manual":
        left = [f"by hand: set {m['name']} back to {m['was']} (it was changed to {m['now']})"]
        steps = []
    elif m["kind"] == "compact":
        from .compact import unpack
        stuck = unpack(m["packed"])
        if stuck:
            raise Fail(f"{len(stuck)} files are still compressed, for example {stuck[0]}. Close the game and run the same undo again.")
        steps = []
        m["unpacked"] = len(m.pop("packed"))
    elif m["kind"] == "snapshot":
        steps, left = _snapshot_steps(m, force)
    else:
        steps = [(Path(e["path"]), e["backup"], e["before"], e["after"]) for e in reversed(m["files"])]
    # A game that was uninstalled needs nothing put back. Its folder was there when the change was made.
    gone = [s for s in steps if not (Path(m["root"]) if m["kind"] == "snapshot" else s[0].parent).is_dir()]
    left += [f"{s[0]} (its folder is gone, nothing to put back)" for s in gone]
    steps = [s for s in steps if s not in gone]
    # Look at everything before touching anything.
    for path, backup, before, after in steps:
        if backup and (not before or sha(_files(m) / backup) != before):
            raise Fail(f"The backup of {path} is missing or damaged. Nothing was touched. Let the game's launcher verify its files.")
        own_ini = not backup and before is None and path.suffix.lower() == ".ini"  # we brought it and the user or the lab edited it: a copy is kept below
        if after is not False and sha(path) not in (after, before) and not force and not own_ini:
            newer = [x["id"] for x in history() if not x["undone"] and _order(x) > _order(m) and str(path) in _paths(x)]
            raise Fail(f"{path} changed again after this. " + (f"Undo {newer[-1]} first." if newer else
                       "A game update? Nothing was touched. Check it, then use --force."))
    done, overwritten = [], False
    try:
        for path, backup, before, after in steps:
            now = sha(path)
            if now != before:
                if after is not False and now not in (after, None):  # --force: keep what is thrown out, for a week
                    shutil.copy2(path, _files(m) / f"replaced-{len(done):03d}-{path.name}")
                    overwritten = True
                _put_back(_files(m) / backup, path) if backup else _delete(path)
            path.with_name(path.name + ".tenxtmp").unlink(missing_ok=True)
            done.append(str(path))
        for folder, patterns, had in m.get("leaves", []):
            for p in [p for x in patterns for p in Path(folder).glob(x)]:
                if p.name not in had and p.is_file():
                    _delete(p)
                    done.append(str(p))
        _prune([Path(d) for d in m.get("made", [])])
        if m["kind"] == "snapshot":
            root = Path(m["root"])
            _prune([d for p in done for d in Path(p).parents if d.is_relative_to(root) and d != root
                    and str(d.relative_to(root)) not in m.get("dirs", [])] if "dirs" in m else [])
    except OSError as e:
        raise Fail(f"Stopped halfway: {e}. The backups are kept. Close the game and its launcher, then run the same undo again.") from e
    m["undone"] = True
    m.pop("listing", None)
    m.pop("dirs", None)
    _save(m)
    if not overwritten:  # everything is back and checked, so the copies have done their work
        shutil.rmtree(_files(m), ignore_errors=True)
    return {"id": m["id"], "restored": done + ([f"{m['unpacked']} files unpacked"] if "unpacked" in m else []), "left": left}


def _paths(m: dict) -> set[str]:
    return ({e["path"] for e in m["files"]} | {str(Path(m["root"]) / r) for r in m.get("after", {})})


def _snapshot_steps(m: dict, force: bool) -> tuple[list, list[str]]:
    """(path, backup, hash before, hash after); after=False means unknown, because the snapshot was never sealed."""
    root, d, left, steps = Path(m["root"]), diff(m), [], []
    sealed = m.get("sealed")
    if not sealed and not force and time.time_ns() - m.get("t", 0) > 86400 * 10**9:
        raise Fail("This snapshot is over a day old and `fps snapshot --done` was never run, so a game update cannot be told "
                   "from the installer's work. Nothing was touched. See `fps changes <id>`, then use --force.")
    for rel in d["changed"] + d["removed"]:
        backup = m["listing"][rel][2]
        if backup:
            steps.append((root / rel, backup, m["before"][rel] if sealed else sha(_files(m) / backup), m["after"].get(rel) if sealed else False))
        else:
            left.append(f"{rel} (too big or not code, no copy kept: verify the game's files in its launcher)")
    for rel in d["added"]:
        if sealed or Path(rel).suffix.lower() in LOADS_CODE:
            steps.append((root / rel, None, None, m["after"][rel] if sealed else False))
        else:  # without a seal it could be a save or a screenshot
            left.append(f"{rel} (new file, left in place)")
    return steps, left


def undo_all(game: str | None = None) -> dict:
    """Newest first, so stacked changes come off in the right order. One that fails does not stop the others."""
    out = {"undone": [], "left": [], "failed": []}
    for m in reversed(history()):
        if m["undone"] or (game and m["game"] != game):
            continue
        try:
            r = undo(m["id"])
            out["undone"].append(m["id"])
            out["left"] += r["left"]
        except Fail as e:
            out["failed"].append(f"{m['id']}: {e}")
    return out
