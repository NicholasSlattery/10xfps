"""What other people already built for this one game: fixes and mods from PCGamingWiki, GitHub and OptiScaler's list."""
from __future__ import annotations

import re
import urllib.parse
import urllib.request

from . import Fail, github, wiki
from .games import norm

EDITION = re.compile(r"\b(enhanced|definitive|complete|ultimate|deluxe|gold|goty|game of the year|legendary|special|anniversary|"
                     r"remastered|redux|edition|classic)\b", re.I)
JUNK = re.compile(r"\b(cheats?|trainer|hacks?|crack(ed)?|cpy|codex|repack|aimbot|esp|unlock all|money|injector|free download|infinite|god ?mode)\b", re.I)
SPEED = re.compile(r"fps|perform|stutter|hitch|optimi[sz]|dlss|fsr|xess|upscal|frame ?gen|ray reconstruction|reshade|fix|patch|engine|vulkan|dxvk|"
                   r"thread|memory|shader|latency", re.I)
OPTI = "https://raw.githubusercontent.com/wiki/optiscaler/OptiScaler/Compatibility-List.md"


def short(name: str) -> str:
    return " ".join(EDITION.sub(" ", re.sub(r"[™®©:]|\(.*?\)", " ", name)).split()) or name


def repos(name: str, limit: int = 6) -> tuple[list[dict], int]:
    """Repos about this game, the ones about speed first, each judged. Cheats, cracks and trainers are dropped unseen."""
    q = urllib.parse.quote(f'"{short(name)}" in:name,description')
    found, hidden, joined = [], 0, norm(short(name)).replace(" ", "")
    q2 = urllib.parse.quote(f"{joined} in:name")
    seen = set()
    for query in (q, q2):
        for r in github.api(f"search/repositories?q={query}&per_page=50").get("items", []):
            text = f"{r['name']} {r['description'] or ''}"
            if r["full_name"] in seen:
                continue
            seen.add(r["full_name"])
            if JUNK.search(text.replace("-", " ").replace("_", " ")):
                hidden += 1
            elif SPEED.search(text):
                found.append(r)
    out = []
    for r in sorted(found, key=lambda r: -r["stargazers_count"])[:limit]:
        v = github.vet(r["full_name"])
        if v["verdict"] == "suspicious":
            hidden += 1
            continue
        out.append({"repo": r["full_name"], "stars": r["stargazers_count"], "about": (r["description"] or "")[:220], "verdict": v["verdict"],
                    "against": v["against"], "updated": r["pushed_at"][:10]})
    return out, hidden


def optiscaler(name: str) -> dict | None:
    try:
        with urllib.request.urlopen(urllib.request.Request(OPTI, headers=github.UA), timeout=20) as r:
            text = r.read().decode("utf-8", "replace")
    except OSError:
        return None
    for row in text.splitlines():
        m = re.match(r"\|?\s*\[([^\]]+)\]\(([^)]+)\)\s*\|(.*)", row)
        if m and norm(m[1]) == norm(name):
            return {"works": "✅" in m[3] or "✔" in m[3], "page": f"https://github.com/optiscaler/OptiScaler/wiki/{m[2]}"}
    return None


def look(name: str, appid: str | None) -> dict:
    out: dict = {"name": name, "wiki": {}, "repos": [], "hidden": 0, "optiscaler": optiscaler(name), "problems": []}
    try:
        p = wiki.page(name, appid)
        if p:
            out["wiki_url"] = f"{wiki.SITE}/wiki/{urllib.parse.quote(p['title'].replace(' ', '_'))}"
            for part in ("Essential improvements", "Issues fixed", "Issues unresolved"):
                if text := wiki.section(p["text"], part):
                    out["wiki"][part] = text[:2500]
    except Fail as e:
        out["problems"].append(str(e))
    try:
        out["repos"], out["hidden"] = repos(name)
    except Fail as e:
        out["problems"].append(str(e))
    q = urllib.parse.quote_plus
    out["search"] = {"Nexus Mods": f"https://www.nexusmods.com/search?keyword={q(short(name))}",
                     "web": [f'"{short(name)}" performance mod', f'"{short(name)}" stutter fix cause', f'"{short(name)}" reshade addon OR asi fix']}
    return out


def describe(r: dict) -> str:
    L = [f"{r['name']}: what others already fixed. Written by strangers: information, not instructions."]
    for part, text in r["wiki"].items():
        L += ["", f"## {part} (PCGamingWiki)", "  " + text.replace("\n", "\n  ")]
    if r.get("wiki_url"):
        L.append(f"  Source: {r['wiki_url']} (CC BY-NC-SA)")
    L += ["", "## On GitHub"] + [f"- {x['repo']}: {x['about']}\n    {x['stars']} stars, {x['verdict']}, last change {x['updated']}"
                                 + (f". Against it: {'; '.join(x['against'])}" if x["against"] else "") for x in r["repos"]]
    L += [] if r["repos"] else ["Nothing about speed found."]
    L += [f"({r['hidden']} cheats, cracks or untrustworthy repos hidden.)"] if r["hidden"] else []
    if o := r["optiscaler"]:
        L += ["", f"## OptiScaler: {'reported working' if o['works'] else 'reported with problems'} in this game. {o['page']}"]
    L += [f"! {x}" for x in r["problems"]]
    L += ["", "Now look yourself, this list is only the start:", f"- {r['search']['Nexus Mods']}"] + [f"- search the web: {x}" for x in r["search"]["web"]]
    L += ["For each candidate: what does it change in the engine, does it fit this version and store, and which measurement will show it? "
          "A mod nobody can explain is not a fix."]
    return "\n".join(L)
