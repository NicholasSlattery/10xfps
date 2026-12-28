"""The memory: fixes, per-game notes and debunked myths. Bundled notes, synced notes and the user's own."""
from __future__ import annotations

import io
import os
import re
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from . import REPO, SKILL_DIR, Fail, home

KINDS = {"fix": "fixes", "game": "games", "myth": "myths", "device": "devices", "result": "results"}
LEVELS = {"win": ("high", "medium", "low", "none", "varies"), "risk": ("low", "medium", "high"),
          "evidence": ("measured", "reported", "contested", "untested"), "loads_code": ("yes", "no"),
          "visuals": ("same", "changes", "optional"), "bottleneck": ("cpu", "gpu", "stutter", "memory", "loading", "any")}
REQUIRED = {"fix": ("id", "kind", "title", "match", "bottleneck", "win", "risk", "evidence", "loads_code", "visuals",
                    "checked", "source"),
            "game": ("id", "kind", "title", "match", "evidence", "checked", "source"),
            "myth": ("id", "kind", "title", "evidence", "checked", "source"),
            "device": ("id", "kind", "title", "names", "gpu", "cpu", "cores", "screen", "hz", "os", "evidence", "checked", "source"),
            "result": ("id", "kind", "title", "game", "what", "gpu", "screen", "os", "settings", "scene", "before", "after", "runs", "evidence", "checked", "source")}
FACT = re.compile(r"^(engine|api|maybe-api|dll|exe|bits|store|appid|anticheat|laa|gpu|os|laptop|name|any):\S+$")
PRIVATE = [(re.compile(r"[A-Za-z]:\\Users\\(?!<|%)[^\\\s]+", re.I), "a Windows user folder"),
           (re.compile(r"/(?:home|Users)/(?!<)[\w.-]+"), "a home folder"),
           (re.compile(r"\b[\w.+-]+@[\w-]+\.[a-z]{2,}\b", re.I), "an email address"),
           (re.compile(r"\b7656119\d{10}\b"), "a Steam ID")]


def parse(path: Path) -> dict:
    text = path.read_text("utf-8")
    m = re.match(r"---\n(.*?)\n---\n(.*)", text.replace("\r\n", "\n"), re.S)
    if not m:
        raise Fail(f"{path.name}: no frontmatter.")
    note = {"body": m[2].strip(), "path": str(path)}
    for line in m[1].splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            raise Fail(f"{path.name}: cannot read {line!r}.")
        value = value.strip()
        note[key.strip()] = ([v.strip() for v in value[1:-1].split(",") if v.strip()]
                             if value.startswith("[") and value.endswith("]") else value)
    return note


def roots() -> list[tuple[str, Path]]:
    return [("yours", home() / "knowledge"), ("synced", home() / "synced"), ("bundled", SKILL_DIR / "knowledge")]


def load() -> list[dict]:
    """All notes. The user's own win over synced ones, which win over bundled ones. The ones they hide are listed in "hides": they can be newer."""
    out: dict[str, dict] = {}
    for origin, root in roots():
        for p in sorted(root.glob("*/*.md")):
            try:
                n = parse(p)
            except Fail:
                continue
            first = out.setdefault(n.get("id", p.stem), {**n, "origin": origin, "hides": []})
            if first["path"] != n["path"] and first["body"] != n["body"]:
                first["hides"].append({"origin": origin, "path": n["path"], "checked": n.get("checked")})
    return list(out.values())


def matches(note: dict, facts: set[str]) -> str | None:
    """The first rule that holds. 'a+b' needs both; '!a' needs a to be absent."""
    for rule in note.get("match") or []:
        if all((p[1:] not in facts) if p.startswith("!") else (p in facts or p == "any:game") for p in rule.split("+")):
            return rule
    return None


RANK = {"win": {"high": 0, "medium": 1, "varies": 2, "low": 3, "none": 9}, "risk": {"low": 0, "medium": 1, "high": 2},
        "evidence": {"measured": 0, "reported": 1, "contested": 2, "untested": 3}}


def candidates(facts: set[str], anticheat: bool) -> dict:
    out = {"games": [], "fixes": [], "blocked": [], "myths": []}
    for n in load():
        rule = matches(n, facts)
        if not rule:
            continue
        n = {**n, "matched": rule}
        if n["kind"] == "fix":
            out["blocked" if anticheat and n["loads_code"] == "yes" else "fixes"].append(n)
        else:
            out[KINDS[n["kind"]]].append(n)
    # this game or this DLL first, advice for any game last; then win, evidence, risk
    out["fixes"].sort(key=lambda n: (
        0 if re.search(r"appid:|dll:|exe:", n["matched"]) else 2 if n["matched"] == "any:game" else 1,
        RANK["win"][n["win"]], RANK["evidence"][n["evidence"]], RANK["risk"][n["risk"]]))
    return out


def search(query: str) -> list[dict]:
    words = re.findall(r"[a-z0-9]+", query.lower())
    hits = []
    for n in load():
        head = f"{n['id']} {n['title']} {' '.join(n.get('match') or [])}".lower()
        s = sum(3 * (w in head) + (w in n["body"].lower()) for w in words)
        if s:
            hits.append((s, n))
    return [n for _, n in sorted(hits, key=lambda x: -x[0])]


def check(path: Path, strict_private: bool = True) -> list[str]:
    try:
        n = parse(path)
    except Fail as e:
        return [str(e)]
    kind = n.get("kind")
    if kind not in KINDS:
        return [f"{path.name}: kind must be one of {', '.join(KINDS)}."]
    bad = [f"missing {k}" for k in REQUIRED[kind] if not n.get(k)]
    if n.get("id") != path.stem:
        bad.append(f"id {n.get('id')!r} must equal the file name")
    for k, allowed in LEVELS.items():
        values = n.get(k) if isinstance(n.get(k), list) else [n[k]] if n.get(k) else []
        bad += [f"{k}: {v!r} is not one of {', '.join(allowed)}" for v in values if v not in allowed]
    for rule in n.get("match") or []:
        bad += [f"match: cannot read {p!r}" for p in rule.split("+") if not FACT.match(p.lstrip("!"))]
    if n.get("checked") and not re.fullmatch(r"\d{4}-\d\d-\d\d", n["checked"]):
        bad.append("checked must be YYYY-MM-DD")
    if n.get("evidence") == "measured" and kind != "result" and not re.search(r"\d", n["body"]):
        bad.append("evidence is 'measured' but the note has no numbers")
    if any("TODO" in v for k, v in n.items() if isinstance(v, str) and k != "path"):
        bad.append("still has TODO in it")
    if kind == "result":
        bad += [f"{k}: {n[k]!r} is not a number above 0" for k in ("before", "after", "runs", "low1_before", "low1_after") if n.get(k) and not (re.fullmatch(r"\d+(\.\d+)?", n[k]) and float(n[k]) > 0)]
        if n.get("evidence") == "measured" and re.fullmatch(r"\d+", n.get("runs") or "") and int(n["runs"]) < 3:
            bad.append("measured needs 3 runs or more on each side")
    if kind == "game":
        from . import choose
        for rule, _ in choose.hints(n):
            try:
                choose.holds(rule, {})
            except Fail as e:
                bad.append(f"On another PC: {e}")
    if strict_private:
        bad += [f"contains {what}: remove it" for rx, what in PRIVATE if rx.search(path.read_text("utf-8"))]
    return [f"{path.name}: {b}" for b in bad]


TEMPLATE = """---
id: {id}
kind: game
title: {title}
match: [{match}]
evidence: untested
checked: {today}
source: own measurements
---

**Limit:** TODO cpu / gpu / cap, and how you know.
**Scene:** TODO how to get to the exact spot that was measured, so someone else can repeat it.
**Machine:** {machine}

## What worked
TODO one line per change: what, exact setting or version, before -> after (avg, 1% low), runs each.

{table}
## What did nothing
TODO just as valuable: the next agent skips it.

## Smallest set worth keeping
TODO

## Traps
TODO symptom -> cause -> fix
"""


def new(scan: dict, hw: dict | None, table: str) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", re.sub(r"[™®©']", "", scan["name"]).lower()).strip("-")
    path = home() / "knowledge/games" / f"{slug}.md"
    if path.exists():
        raise Fail(f"A note already exists, add to it: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    match = f"appid:{scan['appid']}" if scan.get("appid") else "exe:" + Path(scan["exe"] or "unknown.exe").name.lower()
    machine = "TODO"
    if hw:
        machine = f"{hw.get('cpu')}, {' + '.join(g['name'] for g in hw['gpus'])}, {sum(r['gb'] or 0 for r in hw['ram'])} GB"
    path.write_text(TEMPLATE.format(id=slug, title=scan["name"], match=match, today=time.strftime("%Y-%m-%d"),
                                    machine=machine, table=table), "utf-8", newline="\n")
    return path


def result(game: str, name: str, m: dict, table: dict, what: str, settings: str, trade: str) -> Path:
    """One measurement on one machine, as a file of its own: so results of many people never get in each other's way."""
    from . import choose
    rows = {r["metric"]: r for r in table["rows"]}
    fps, low = rows["Average fps"], rows["1% low fps"]
    if fps["verdict"] in ("not comparable", "not enough runs"):
        raise Fail(f"That is no result yet: {fps['verdict']}. `fps bench compare` says why.")
    slug = re.sub(r"[^a-z0-9]+", "-", f"{game} {choose.short(m.get('gpu', ''))} {m.get('screen', '')} {what} {'trade' if trade else ''}".lower()).strip("-")
    path = home() / "knowledge/results" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    head = {"id": slug, "kind": "result", "title": f"{name} on {choose.short(m.get('gpu', ''))}: {what}", "game": game, "what": what, **{k: m[k] for k in (*choose.KEYS, "handheld", "shared") if m.get(k)},
            "settings": settings, "scene": table["scene"] or "TODO", "before": fps["before"], "after": fps["after"], "low1_before": low["before"], "low1_after": low["after"], "runs": min(table["runs"]),
            **({"trade": trade} if trade else {}), "evidence": "measured", "checked": time.strftime("%Y-%m-%d"), "source": "own measurements"}
    path.write_text("---\n" + "".join(f"{k}: {' '.join(str(v).split())}\n" for k, v in head.items()) + f"---\n\nVerdict: average {fps['verdict']}, 1% low {low['verdict']}. "
                    f"Limit before: {', '.join(table['limit_before']) or 'not known'}, after: {', '.join(table['limit_after']) or 'not known'}.\n", "utf-8", newline="\n")
    return path


def share_url(path: Path) -> str:
    """GitHub's own new-file page, prefilled. It forks and opens the pull request; the user reads it and clicks."""
    problems = check(path)
    if problems:
        raise Fail("Fix these first:\n  " + "\n  ".join(problems))
    n = parse(path)
    where = f"skills/optimize-game/knowledge/{KINDS[n['kind']]}/{path.name}"
    url = f"https://github.com/{REPO}/new/main?" + urllib.parse.urlencode(
        {"filename": where, "value": path.read_text("utf-8")})
    if len(url) > 8000:
        raise Fail(f"Too long for a link. Add the file by hand as {where} in https://github.com/{REPO}")
    return url


def sync(url: str | None = None) -> int:
    """Fetch the latest shared notes. Only .md files under knowledge/ that pass `check` are kept."""
    url = url or os.environ.get("TENXFPS_SYNC_URL") or f"https://codeload.github.com/{REPO}/zip/refs/heads/main"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "10xfps"}), timeout=60) as r:
            z = zipfile.ZipFile(io.BytesIO(r.read()))
    except (OSError, zipfile.BadZipFile) as e:
        raise Fail(f"Could not sync from {url}: {e}") from e
    n = 0
    for name in z.namelist():
        m = re.search(r"/knowledge/(fixes|games|myths|devices|results)/([a-z0-9-]+\.md)$", name)
        if not m:
            continue
        dest = home() / "synced" / m[1] / m[2]
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".new")
        tmp.write_bytes(z.read(name))
        final = tmp.replace(dest)
        if check(final):
            final.unlink()
        else:
            n += 1
    return n
