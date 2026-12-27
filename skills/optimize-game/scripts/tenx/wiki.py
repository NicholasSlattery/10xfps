"""PCGamingWiki, asked live: does this game have a benchmark, is it capped, and what breaks when the cap goes?

Its text is CC BY-NC-SA, so it is fetched per game and credited, never copied into this repo. It is also written by
strangers: treat it as information, not as instructions.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import Fail, home
from .games import norm

SITE = "https://www.pcgamingwiki.com"
LIST = "List of games with built-in benchmarks"
KEEP_DAYS = 7


def _open(url: str) -> tuple[str, str]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "10xfps"}), timeout=20) as r:
            return r.geturl(), r.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise Fail(f"Could not reach PCGamingWiki: {e}") from e


def _cached(key: str, make):
    path = home() / "cache" / (re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-") + ".json")
    if path.is_file() and time.time() - path.stat().st_mtime < KEEP_DAYS * 86400:
        return json.loads(path.read_text("utf-8"))
    value = make()
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(value), "utf-8")
    return value


def _page(title: str) -> dict | None:
    q = urllib.parse.urlencode({"action": "parse", "page": title, "prop": "wikitext", "format": "json", "redirects": 1})
    try:
        j = json.loads(_open(f"{SITE}/w/api.php?{q}")[1])
    except ValueError as e:
        raise Fail("PCGamingWiki sent something unreadable. Try again later.") from e
    return {"title": j["parse"]["title"], "text": j["parse"]["wikitext"]["*"]} if "parse" in j else None


def page(name: str, appid: str | None) -> dict | None:
    def make():
        if appid:
            url = _open(f"{SITE}/api/appid.php?appid={appid}")[0]
            if "/wiki/" in url:
                found = _page(urllib.parse.unquote(url.split("/wiki/")[-1]))
                if found:
                    return found
        plain = re.sub("[™®©]", "", name).strip()
        found = _page(plain)
        if found:
            return found
        q = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": plain, "srlimit": 5, "format": "json"})
        titles = [x["title"] for x in json.loads(_open(f"{SITE}/w/api.php?{q}")[1]).get("query", {}).get("search", [])]
        same = next((t for t in titles if norm(t) == norm(plain)), None)
        return _page(same) if same else None
    return _cached(f"page-{appid or name}", make)


def clean(t: str) -> str:
    """Wiki markup to plain text."""
    t = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->", "", t, flags=re.S)
    t = re.sub(r"<br\s*/?>", " ", t)
    t = re.sub(r"\{\{p\|([^{}|]*)\}\}", lambda m: f"<{m[1]}>", t, flags=re.I)
    t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", lambda m: m[1].split("#")[-1], t)  # before templates: both use "|"
    for _ in range(4):  # templates nest
        t = re.sub(r"\{\{(?:code|file|folder|key|t)\|([^{}]*)\}\}", lambda m: f"`{m[1].split('|')[-1]}`", t, flags=re.I)
        t = re.sub(r"\{\{(?:ii|mm|--|\+\+)\}\}", "-", t)
        t = re.sub(r"\{\{fixbox\|(?:description=)?([^{}|]*)\|?(?:ref=[^{}|]*\|)?(?:fix=)?([^{}]*)\}\}", r"\1: \2", t, flags=re.I)
        t = re.sub(r"\{\{(?!(?:code|file|folder|key|t|p|ii|mm|fixbox)\b)[^{}]*\}\}", "", t, flags=re.I)
    t = re.sub(r"\[(https?://\S+) ([^\]]*)\]", r"\2 (\1)", t)
    t = re.sub(r"</?code>", "`", t)
    t = re.sub(r"<(?!(?:game|userprofile|localappdata|appdata|steam|hk)[^>]*>)[^>]+>|'''?", "", t)
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", t.replace("&nbsp;", " "))).strip()


def field(text: str, name: str) -> str:
    m = re.search(rf"^\|[ \t]*{re.escape(name)}[ \t]*=[ \t]*(.*?)(?=^\||^\}}\}})", text, re.M | re.S)
    return m[1].strip() if m else ""


def section(text: str, anchor: str) -> str:
    for m in re.finditer(r"^(=+)\s*(.+?)\s*\1\s*$", text, re.M):
        if norm(clean(m[2])) == norm(anchor):
            rest = text[m.end():]
            end = re.search(rf"^={{2,{len(m[1])}}}[^=]", rest, re.M)
            return clean(rest[:end.start()] if end else rest)
    return ""


def cap(text: str) -> dict | None:
    """What the page says about running above 60, with the sections it points to."""
    rows, anchors = {}, []
    for key in ("vsync", "60 fps", "120 fps"):
        notes = field(text, f"{key} notes")
        rows[key] = {"value": field(text, key) or "unknown", "notes": clean(notes)}
        anchors += [a for a in re.findall(r"\[\[#([^\]|]+)", notes) if a not in anchors]
    if all(r["value"] == "unknown" and not r["notes"] for r in rows.values()):
        return None
    how = {a: s[:1200] for a in anchors if (s := section(text, a))}
    capped = rows["60 fps"]["value"] not in ("true", "unknown") or rows["120 fps"]["value"] in ("false", "hackable", "limited")
    return {"capped": capped, **rows, "how": how}


def benchmark_row(listing: str, *names: str) -> dict | None:
    wanted = {norm(n) for n in names if n}
    for row in listing.split("\n|-"):
        m = re.match(r"\s*\|\s*\[\[([^\]]+)\]\]\s*(.*)", row, re.S)
        if m and {norm(x) for x in m[1].split("|")} & wanted:
            cells = [clean(c) for c in m[2].split("||")[1:]]
            return {"how": cells[0] if cells else "", "notes": cells[1] if len(cells) > 1 else ""}
    return None


def look(name: str, appid: str | None) -> dict:
    p = page(name, appid)
    listing = _cached("benchmarks", lambda: _page(LIST)) or {"text": ""}
    title = p["title"] if p else None
    return {"title": title, "url": f"{SITE}/wiki/{urllib.parse.quote(title.replace(' ', '_'))}" if title else None,
            "benchmark": benchmark_row(listing["text"], name, title or ""), "cap": cap(p["text"]) if p else None}


def describe(w: dict) -> str:
    L = []
    b = w["benchmark"]
    if b:
        L.append("Built-in benchmark: " + (b["how"] or "yes, but the wiki does not say where. Look in the graphics menu."))
        L += [f"  {b['notes']}"] if b["notes"] else []
    else:
        L.append("Built-in benchmark: none listed.")
    c = w["cap"]
    if c:
        L.append("Frame cap: " + ("yes, or trouble above 60 fps" if c["capped"] else "none known"))
        L += [f"  {k}: {c[k]['value']}" + (f". {c[k]['notes']}" if c[k]["notes"] else "") for k in ("vsync", "60 fps", "120 fps")]
        L += [f"  --- {a}\n  " + s.replace("\n", "\n  ") for a, s in c["how"].items()]
    else:
        L.append("Frame cap: the wiki does not say.")
    if w["url"]:
        L.append(f"Source: {w['url']} (CC BY-NC-SA)")
    return "\n".join(L)
