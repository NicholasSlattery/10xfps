"""Test local replacements against recorded calls before measuring them in the lab."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import Fail, SKILL_DIR, bench, lab, ledger, patch, replay, storage

ORIGINAL = '''"""Implement the recorded contract. Recreate all initial state on every call."""
def run(data):
    # Return (return_bytes, written_bytes, ordered_effect_bytes).
    raise NotImplementedError("Supply the offline original or a validated reference")

def edges():
    raise NotImplementedError("Yield valid boundary inputs as bytes")

def random_case(rng):
    raise NotImplementedError("Use the seeded rng to produce one valid input as bytes")
'''
FAST = '''# Use the same implementation as the lab key. For a native library:
# from replay import native
# run = native("candidate.dll", (4, 16, 0))
def run(data):
    raise NotImplementedError("Implement the candidate")
'''


def directory(game, project):
    if not re.fullmatch("[a-z][a-z0-9_]{0,47}", project):
        raise Fail("Use a short lower-case identifier for the rewrite.")
    return lab.folder(game) / "rewrites" / project


def digest(path):
    h = hashlib.sha256()
    try:
        with path.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    except OSError as exc:
        raise Fail(f"Cannot verify {path}: {exc}") from exc
    return h.hexdigest()


def fingerprint(d):
    """Invalidate evidence on edits to the corpus, adapters, native code or lab inputs."""
    root = d.parents[1]
    files = [p for p in d.rglob("*") if p != d / "report.json" and "__pycache__" not in p.parts]
    files += [*patch.build_inputs(root), *(root / "replace").glob("*.cso")]
    rows = [(str(p.relative_to(root)), digest(p)) for p in sorted(files) if p.is_file()]
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def new(scan, project, step, target, contract):
    patch.allowed(scan)
    game = scan["name"]
    step = ledger.match(ledger.need_goal(game, game), step)
    if not re.fullmatch(r"(?:[a-zA-Z_]\w*=-?\d+(?:\.\d+)?|shader:[0-9a-f]{16})", target) or (
            "=" in target and not float(target.partition("=")[2])):
        raise Fail("Name the lab key and its enabled value (sort=1), or shader:<16 hex digits>.")
    if not contract.strip():
        raise Fail("Describe input, return, writes and side effects with --contract.")
    d = directory(game, project)
    if d.exists():
        raise Fail(f"{d} exists already. Use another name or run it.")
    storage.room(replay.LIMIT)
    meta = dict(game=game, step=step, target=target, contract=contract, exe=digest(Path(scan["exe"])))
    d.mkdir(parents=True)
    (d / "project.json").write_text(json.dumps(meta, indent=2), "utf-8")
    (d / "calls.bin").touch()
    path = json.dumps(str((d / "calls.bin").resolve()), ensure_ascii=False)
    header = (SKILL_DIR / "templates/capture.h").read_text("utf-8")
    (d / "capture.h").write_text(f"#define TENX_CAPTURE L{path}\n" + header, "utf-8")
    (d / "original.py").write_text(ORIGINAL, "utf-8")
    (d / "fast.py").write_text(FAST, "utf-8")
    return dict(folder=str(d), **meta)


def worker(d, name, path, a, b, timeout):
    try:
        p = subprocess.run([sys.executable, "-I", "-B", str(Path(replay.__file__).resolve()), name, str(path), str(a), str(b)],
                           cwd=d, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Fail(f"{name} timed out after {timeout}s.") from None
    if p.returncode:
        raise Fail(f"{name} stopped ({p.returncode}): {p.stderr[-500:].decode('utf-8', 'replace')}")
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise Fail(f"{name} wrote to stdout or returned no result.") from None


def read(path):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        raise Fail(f"Missing or invalid {path}. Use rewrite new, then rewrite run.") from None


def project_info(scan, d):
    meta = read(d / "project.json")
    if meta["game"] != scan["name"] or digest(Path(scan["exe"])) != meta["exe"]:
        raise Fail("Different game or executable. Make a new project and capture fresh calls.")
    return meta


def run(scan, project, candidates, seed=1, count=128, repeats=5, timeout=30):
    patch.allowed(scan)
    d = directory(scan["name"], project)
    meta = project_info(scan, d)
    if not 1 <= count <= 10000 or not 3 <= repeats <= 51 or not 1 <= timeout <= 600:
        raise Fail("Use 1..10000 generated cases, 3..51 rounds and a 1..600 second timeout.")
    if not candidates or len(set(candidates)) != len(candidates) or any(
            not re.fullmatch("[a-z][a-z0-9_]{0,47}", n) or n in ("original", "replay") or not (d / (n + ".py")).is_file()
            for n in candidates):
        raise Fail("Give distinct local adapter names without .py, e.g. --candidate fast --candidate simd.")
    storage.room(replay.LIMIT)
    report = d / "report.json"
    report.unlink(missing_ok=True)
    stamp = fingerprint(d)
    rows = []
    with tempfile.TemporaryDirectory(dir=d.parent) as tmp:
        corpus = Path(tmp).resolve() / "cases.bin"
        counts = worker(d, "original", corpus, seed, count, timeout)
        checksum = digest(corpus)
        for name in candidates:
            try:
                result = worker(d, name, corpus, counts["captured"], repeats, timeout)
                rows.append(dict(name=name, matched=True, **result))
            except Fail as exc:
                rows.append(dict(name=name, matched=False, reason=str(exc)))
            if not corpus.is_file() or checksum != digest(corpus):
                raise Fail("The replay inputs changed during the test. Discarded.")
    if stamp != fingerprint(d):
        raise Fail("The project or lab changed during replay. Run it again.")
    out = dict(**meta, seed=seed, counts=counts, fingerprint=stamp, corpus=checksum, candidates=rows)
    report.write_text(json.dumps(out, indent=2), "utf-8")
    return out


def describe(r):
    lines = [f"{r['step']} ({r['target']}) · {r['counts']} · seed {r['seed']}",
             "Offline replay including adapter cost. Exact covers only the tested bytes and cases. No FPS claim."]
    for row in sorted(r["candidates"], key=lambda x: -x.get("speedup", 0)):
        if not row["matched"]:
            lines.append(f"{row['name']} REJECTED: {row['reason']}")
            continue
        a, b = row["median_ns"]
        lines.append(f"{row['name']} EXACT on replay. Median {a:.0f} -> {b:.0f} ns/call ({row['speedup']:.2f}x). "
                     + ("Faster offline. Test in the lab." if row["faster"] else "No clear offline win."))
    return "\n".join(lines)


def evidence(scan, names, targets):
    """One replay per enabled change. The adapter author still owns the mapping to the real code."""
    patch.allowed(scan)
    out = []
    for name in names:
        project, _, candidate = name.partition("/")
        d = directory(scan["name"], project)
        meta = project_info(scan, d)
        r = read(d / "report.json")
        if any(r[k] != v for k, v in meta.items()) or r["fingerprint"] != fingerprint(d):
            raise Fail("Stale replay evidence. Run rewrite run again after editing the code or inputs.")
        if not any(x["name"] == candidate and x["matched"] for x in r["candidates"]):
            raise Fail(f"No matching replay for {name}. Use --exact project/candidate after a successful run.")
        out.append(dict(name=name, step=r["step"], target=r["target"], counts=r["counts"],
                        fingerprint=r["fingerprint"], corpus=r["corpus"], seed=r["seed"]))
    if not out or sorted(x["target"] for x in out) != sorted(targets):
        raise Fail("Exact mode needs a passing --exact project/candidate for each enabled key or shader and its tested value.")
    return sorted(out, key=lambda x: x["target"])


def enabled(items):
    targets = []
    for item in items:
        if m := re.fullmatch(r"p (\w+) 0 (\S+)", item):
            targets.append(f"{m[1]}={m[2]}")
        elif item.startswith("r "):
            targets.append("shader:" + item[2:])
        else:
            raise Fail("Exact replay covers flips from zero and shader replacements only.")
    return targets


def for_keep(scan, values, shaders, proof):
    game = scan["name"]
    if not re.fullmatch(r"[\w-]+", proof):
        raise Fail("Use --verified-by NAME from lab prove for the complete set of exact rewrites.")
    before, after = proof + "-off", proof + "-on"
    data = bench.read(game, after)
    result = ledger._proof(game, f"bench:{before}:{after}")
    if result["trade"] or result["result"] != "faster":
        raise Fail("Exact retention needs a measured win without a measured regression.")
    samples = data["runs"]
    refs = samples[0].get("replays", [])
    if not refs or not all(x.get("replays") == refs and x.get("whole") for x in samples):
        raise Fail("Prove the whole set with --everything and --exact first.")
    try:
        targets = [f"{k}={v}" for k, v in (values or lab.state(game)["set"]).items() if float(v)]
    except ValueError:
        raise Fail("Use numeric lab key values.") from None
    if shaders:
        targets += enabled(lab.wishes(lab.folder(game), shaders=shaders)[0])
    if evidence(scan, [x["name"] for x in refs], targets) != refs:
        raise Fail("The replay changed since the in-game proof.")
    return refs


def receipt(game, built, refs):
    path = lab.folder(game) / "rewrites" / (built["name"] + ".json")
    files = {str(Path(built[k]).resolve()): digest(Path(built[k])) for k in ("dll", "ini")}
    path.write_text(json.dumps(dict(files=files, refs=refs), indent=2), "utf-8")


def check_install(scan, name, puts):
    if not re.fullmatch("[a-z][a-z0-9_-]{1,30}", name) or len(puts) != 2 or any("=" in p for p in puts):
        raise Fail("Exact mode installs only the DLL and INI from lab keep --verified-by.")
    receipt = read(lab.folder(scan["name"]) / "rewrites" / (name + ".json"))
    if any(not Path(p).is_file() for p in puts) or {str(Path(p).resolve()): digest(Path(p)) for p in puts} != receipt["files"]:
        raise Fail("Use the unchanged files from the verified build.")
    refs = receipt["refs"]
    if evidence(scan, [x["name"] for x in refs], [x["target"] for x in refs]) != refs:
        raise Fail("The replay changed since the build.")
