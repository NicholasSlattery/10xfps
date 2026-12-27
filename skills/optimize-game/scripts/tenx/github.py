"""GitHub: judge a repo before trusting it, download with checksums, and watch for new fixes."""
from __future__ import annotations

import base64
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

from . import Fail, home, storage

UA = {"User-Agent": "10xfps"}
_token: str | None = None


def token() -> str:
    global _token
    if _token is None:
        _token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
        if not _token and shutil.which("gh"):
            r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
            _token = r.stdout.strip() if r.returncode == 0 else ""
    return _token


def api(path: str, missing_ok: bool = False):
    headers = {**UA, "Accept": "application/vnd.github+json"}
    if token():
        headers["Authorization"] = f"Bearer {token()}"
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/{path}", headers=headers), timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404 and missing_ok:
            return None
        if e.code in (403, 429):
            raise Fail("GitHub's rate limit was hit. Sign in with `gh auth login` or set GITHUB_TOKEN.") from e
        raise Fail(f"GitHub answered {e.code} for {path}.") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise Fail(f"Could not reach GitHub: {e}") from e


def download(url: str, dest: Path, sha256: str | None) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp, h = dest.with_name(dest.name + ".part"), hashlib.sha256()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r, open(tmp, "wb") as f:
            storage.room(int(r.headers.get("Content-Length") or 0))
            while block := r.read(1 << 20):
                h.update(block)
                f.write(block)
    except (OSError, Fail) as e:
        tmp.unlink(missing_ok=True)
        raise e if isinstance(e, Fail) else Fail(f"Download failed: {url}: {e}") from e
    if sha256 and h.hexdigest() != sha256.lower():
        tmp.unlink()
        raise Fail(f"Checksum mismatch for {dest.name}: expected {sha256}, got {h.hexdigest()}. The file was deleted.")
    os.replace(tmp, dest)
    return h.hexdigest()


def slug(repo: str) -> str:
    m = re.search(r"(?:github\.com/)?([\w.-]+/[\w.-]+?)(?:\.git)?/?(?:$|[#?]|/(?:releases|tree|blob))", repo)
    if not m:
        raise Fail(f"Not a GitHub repo: {repo}")
    return m[1]


def _days(iso: str) -> float:
    return (time.time() - time.mktime(time.strptime(iso[:10], "%Y-%m-%d"))) / 86400


OFFSITE = re.compile(r"https?://[^\s)\"'>]*(?:mediafire|mega\.nz|dropbox|gofile|anonfiles|t\.me/|bit\.ly|tinyurl|"
                     r"sites\.google|\.vercel\.app|\.netlify\.app)[^\s)\"'>]*", re.I)
RISKY_TEXT = re.compile(r"(disable|turn off|pause)[^.\n]{0,40}(antivirus|defender|real-?time protection)|"
                        r"archive password|password\s*[:=]\s*\S+|\b(irm|iwr)\b[^\n]*\|\s*iex", re.I)
SOURCE = re.compile(r"\.(c|cc|cpp|cs|rs|go|py|ps1|js|ts|java|kt|lua|h|hpp|sln|slnx|csproj|vcxproj|zig)$|^(src|source|"
                    r"cmakelists\.txt|cargo\.toml|package\.json|meson\.build|makefile)$", re.I)


def judge(r: dict) -> dict:
    """Pure scoring, so it can be tested. Points against and for; the total decides."""
    bad, good = [], []

    def against(points, why):
        bad.append((points, why))

    def in_favour(points, why):
        good.append((points, why))
    stars = r["stars"]
    if r["owner_days"] < 180:
        against(2, f"owner account is {r['owner_days']:.0f} days old")
    elif r["owner_days"] > 3 * 365:
        in_favour(2, f"owner account is {r['owner_days'] / 365:.0f} years old")
    if r["repo_days"] < 45:
        against(1, f"repo is {r['repo_days']:.0f} days old")
    if stars >= 30 and r["watchers"] <= 1:
        against(2, f"{stars} stars but {r['watchers']} watchers")
    if stars >= 30 and r["has_assets"] and r["downloads"] < stars / 2:
        against(3, f"{stars} stars but only {r['downloads']} downloads: stars look bought")
    if stars >= 30 and r["owner_followers"] == 0:
        against(1, "owner has no followers")
    if not r["has_source"]:
        against(3, "no source code, only a README")
    if r["offsite"]:
        against(3, "README sends you off GitHub to download: " + r["offsite"][:80])
    if r["risky_text"]:
        against(3, "README says: " + r["risky_text"][:80])
    if r["clones"] >= 3:
        against(3, f"owner has {r['clones']} near-identical repos ({r['clone_word']})")
    if r["contributors"] >= 3:
        in_favour(1, f"{r['contributors']}+ contributors")
    if r["issues_closed"] >= 10:
        in_favour(2, f"{r['issues_closed']} closed issues: real users")
    if r["downloads"] >= 5000:
        in_favour(1, f"{r['downloads']:,} downloads")
    if r["archived"]:
        against(1, "archived: no more updates")
    total = sum(p for p, _ in bad) - sum(p for p, _ in good)
    young = r["owner_days"] < 180  # download counts can be faked too, so a new account never counts as established
    verdict = "suspicious" if total >= 4 else "unproven" if total >= 1 or young or not good else "established"
    return {"repo": r["repo"], "verdict": verdict, "score": total, "against": [w for _, w in bad],
            "for": [w for _, w in good], "stars": stars}


def vet(repo: str) -> dict:
    repo = slug(repo)
    r = api(f"repos/{repo}", missing_ok=True)
    if not r:
        raise Fail(f"{repo} does not exist (removed for abuse, renamed or misspelled).")
    repo = r["full_name"]
    owner = api(f"users/{r['owner']['login']}")
    names = [c["name"] for c in api(f"repos/{repo}/contents", missing_ok=True) or []]
    readme = api(f"repos/{repo}/readme", missing_ok=True) or {}
    text = base64.b64decode(readme.get("content") or "").decode("utf-8", "replace")
    releases = api(f"repos/{repo}/releases?per_page=100") or []
    assets = [a for rel in releases for a in rel["assets"]]
    people = api(f"repos/{repo}/contributors?per_page=10", missing_ok=True) or []
    q = urllib.parse.quote(f"repo:{repo} is:issue is:closed")
    siblings = api(f"users/{owner['login']}/repos?per_page=100") or []
    words = Counter(w for s in siblings for w in {"-".join(s["name"].lower().split("-")[-2:])} if "-" in w)
    word, count = words.most_common(1)[0] if words else ("", 0)
    off, risky = OFFSITE.search(text), RISKY_TEXT.search(text)
    return judge({
        "repo": repo, "stars": r["stargazers_count"], "watchers": r["subscribers_count"], "archived": r["archived"],
        "repo_days": _days(r["created_at"]), "owner_days": _days(owner["created_at"]),
        "owner_followers": owner["followers"], "has_assets": bool(assets),
        "downloads": sum(a["download_count"] for a in assets), "has_source": any(SOURCE.search(n) for n in names)
        or (r.get("language") is not None and r["size"] > 50), "offsite": off[0] if off else "",
        "risky_text": risky[0] if risky else "", "clones": count, "clone_word": word,
        "contributors": sum(p.get("type") == "User" for p in people),
        "issues_closed": (api(f"search/issues?q={q}&per_page=1") or {}).get("total_count", 0)})


def get(repo: str, pattern: str, accept_unproven: bool = False, keep: bool = False) -> dict:
    v = vet(repo)
    if v["verdict"] == "suspicious":
        raise Fail(f"{v['repo']} fails the trust check and will not be downloaded: " + "; ".join(v["against"]))
    if v["verdict"] == "unproven" and not accept_unproven:
        raise Fail(f"{v['repo']} is unproven: {'; '.join(v['against']) or 'nothing speaks for it yet'}. Tell the user, and "
                   "pass --accept-unproven only if they say yes.")
    rel = api(f"repos/{v['repo']}/releases/latest", missing_ok=True) or next(
        iter(api(f"repos/{v['repo']}/releases?per_page=1")), None)
    if not rel:
        raise Fail(f"{v['repo']} has no releases.")
    hits = [a for a in rel["assets"] if fnmatch.fnmatch(a["name"].lower(), pattern.lower())]
    if len(hits) != 1:
        raise Fail(f"{len(hits)} files match {pattern!r}. Choose one: " + ", ".join(a["name"] for a in rel["assets"]))
    a = hits[0]
    folder = home() / ("tools" if keep else "downloads") / v["repo"].replace("/", "_") / re.sub(r"[^\w.-]", "_", rel["tag_name"])
    digest = (a.get("digest") or "").removeprefix("sha256:") or None
    got = download(a["browser_download_url"], folder / a["name"], digest)
    extracted = extract(folder / a["name"])
    if extracted:
        (folder / a["name"]).unlink()  # one copy is enough
    return {"vet": v, "version": rel["tag_name"], "file": None if extracted else str(folder / a["name"]), "sha256": got,
            "checked_against_github": bool(digest), "extracted": extracted}


def extract(path: Path) -> str | None:
    out = path.with_name(path.name + ".files")
    if out.exists():
        shutil.rmtree(out)
    if zipfile.is_zipfile(path) and path.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                z.extractall(out)
        except NotImplementedError:  # Deflate64 and friends: the file is fine, Python cannot open it
            shutil.rmtree(out, ignore_errors=True)
            return None
    elif path.name.endswith((".tar.gz", ".tgz", ".tar.xz")):
        with tarfile.open(path) as t:
            t.extractall(out, filter="data")
    else:
        return None
    return str(out)


DISCOVER = ["stutter fix game", "game performance fix mod", "cpu bottleneck game patch", "shader compilation stutter",
            "engine performance fix game", "physx multithreaded"]


def radar(fixes: list[dict], discover: bool, days: int = 90) -> dict:
    out = {"updates": [], "new": [], "hidden": 0}
    known = {m.lower() for f in fixes for m in re.findall(r"[\w.-]+/[\w.-]+", f.get("repo", "") + " " + f["body"])}
    fixes = [f for f in fixes if f["kind"] == "fix"]
    for f in fixes:
        if not f.get("repo"):
            continue
        rel = api(f"repos/{f['repo']}/releases/latest", missing_ok=True)
        if rel and rel["tag_name"] != f.get("seen_version"):
            out["updates"].append({"id": f["id"], "repo": f["repo"], "seen": f.get("seen_version"),
                                   "latest": rel["tag_name"], "date": rel["published_at"][:10],
                                   "notes": (rel.get("body") or "")[:400]})
    if discover:
        since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
        found = {}
        for q in DISCOVER:
            res = api("search/repositories?" + urllib.parse.urlencode(
                {"q": f"{q} created:>{since} stars:>=10", "sort": "stars", "per_page": 10}))
            found |= {r["full_name"]: r for r in res["items"] if r["full_name"].lower() not in known}
            time.sleep(2 if token() else 6)  # search has its own small rate limit
        for name, r in sorted(found.items(), key=lambda x: -x[1]["stargazers_count"]):
            v = vet(name)
            if v["verdict"] == "suspicious":
                out["hidden"] += 1
            else:
                out["new"].append({**v, "about": (r["description"] or "")[:140]})
            time.sleep(2 if token() else 6)
    return out
