"""Find installed games across launchers."""
from __future__ import annotations

import difflib
import json
import os
import re
import sys
from pathlib import Path

from . import Fail

NOT_GAMES = {"228980", "250820", "1070560", "1391110", "1493710", "1628350", "2180100"}  # redistributables, runtimes


def _vdf_values(text: str, key: str) -> list[str]:
    return [m.replace("\\\\", "\\") for m in re.findall(rf'"{key}"\s+"((?:[^"\\]|\\.)*)"', text, re.I)]


def _reg(root: str, path: str, name: str | None = None):
    """A value, or the list of subkey names when name is None. None when missing or not on Windows."""
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(getattr(winreg, root), path) as k:
            if name is not None:
                return winreg.QueryValueEx(k, name)[0]
            return [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return None


def steam_roots() -> list[Path]:
    found = [_reg("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"),
             _reg("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")]
    if sys.platform != "win32":
        found += [Path.home() / ".steam/steam", Path.home() / ".local/share/Steam",
                  Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
    roots: dict[str, Path] = {}
    for r in filter(None, found):
        vdf = Path(r) / "steamapps/libraryfolders.vdf"
        libs = [str(r)]
        if vdf.is_file():
            libs += _vdf_values(vdf.read_text("utf-8", "replace"), "path")
        for lib in libs:
            p = Path(lib).resolve()
            if (p / "steamapps").is_dir():
                roots[os.path.normcase(str(p))] = p
    return list(roots.values())


def installed() -> list[dict]:
    out = []
    for lib in steam_roots():
        for acf in sorted((lib / "steamapps").glob("appmanifest_*.acf")):
            t = acf.read_text("utf-8", "replace")
            appid, name, folder = (next(iter(_vdf_values(t, k)), "") for k in ("appid", "name", "installdir"))
            path = lib / "steamapps/common" / folder
            if folder and appid not in NOT_GAMES and path.is_dir():
                out.append({"name": name, "path": str(path), "store": "steam", "appid": appid})
    manifests = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Epic/EpicGamesLauncher/Data/Manifests"
    for item in manifests.glob("*.item") if manifests.is_dir() else ():
        try:
            j = json.loads(item.read_text("utf-8", "replace"))
        except ValueError:
            continue
        if Path(j.get("InstallLocation") or "?").is_dir():
            out.append({"name": j.get("DisplayName", ""), "path": j["InstallLocation"], "store": "epic", "appid": None,
                        "epic_id": ":".join(j.get(k) or "" for k in ("CatalogNamespace", "CatalogItemId", "AppName")).strip(":")})
    uninstall = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"  # newer Epic launchers write only this
    seen = {os.path.normcase(g["path"]) for g in out}
    for sub in _reg("HKEY_CURRENT_USER", uninstall) or []:
        if sub.startswith("EpicGames-"):
            name, path = (_reg("HKEY_CURRENT_USER", rf"{uninstall}\{sub}", k) for k in ("DisplayName", "InstallLocation"))
            if name and path and Path(path).is_dir() and os.path.normcase(path) not in seen:
                out.append({"name": name, "path": path, "store": "epic", "appid": None,
                            "epic_id": _reg("HKEY_CURRENT_USER", rf"{uninstall}\{sub}", "EpicAppId")})
    for base, store, name_key, path_key in (
            (r"SOFTWARE\WOW6432Node\GOG.com\Games", "gog", "gameName", "path"),
            (r"SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs", "ubisoft", None, "InstallDir")):
        for sub in _reg("HKEY_LOCAL_MACHINE", base) or []:
            path = _reg("HKEY_LOCAL_MACHINE", rf"{base}\{sub}", path_key)
            if path and Path(path).is_dir():
                name = _reg("HKEY_LOCAL_MACHINE", rf"{base}\{sub}", name_key) if name_key else None
                out.append({"name": name or Path(path).name, "path": str(Path(path)), "store": store, "appid": None})
                if store == "ubisoft":
                    out[-1]["ubisoft_id"] = sub  # appid is reserved for Steam
    for drive in "CDEFGH" if sys.platform == "win32" else "":
        root = Path(f"{drive}:/XboxGames")
        try:
            subs = [d for d in root.iterdir() if (d / "Content").is_dir()] if root.is_dir() else []
        except OSError:
            subs = []
        out += [{"name": d.name, "path": str(d / "Content"), "store": "xbox", "appid": None} for d in subs]
    return sorted(out, key=lambda g: g["name"].lower())


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"[™®©']", "", s).lower()).strip()


def score(query: str, name: str) -> float:
    q, n = norm(query), norm(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    words = n.split()
    if q.replace(" ", "") == "".join(w if w.isdigit() else w[0] for w in words) and len(words) > 1:
        return 0.95  # acronyms: gta5, btd6, bl2
    if set(q.split()) <= set(words):
        return 0.9 - 0.01 * (len(words) - len(q.split()))
    return difflib.SequenceMatcher(None, q, n).ratio() * 0.8


def find(query: str) -> dict:
    """A game by name, or by folder/exe path."""
    p = Path(query).expanduser()
    if p.exists():
        p = p.resolve()
        folder = p if p.is_dir() else p.parent
        for g in installed():
            root = Path(g["path"]).resolve()
            if folder == root or root in folder.parents:
                return {**g, "exe": str(p) if p.is_file() else None}
        return {"name": folder.name, "path": str(folder), "store": "folder", "appid": None,
                "exe": str(p) if p.is_file() else None}
    ranked = sorted(((score(query, g["name"]), g) for g in installed()), key=lambda x: -x[0])
    if not ranked or ranked[0][0] < 0.6:
        near = ", ".join(g["name"] for _, g in ranked[:3])
        raise Fail(f"No installed game matches {query!r}." + (f" Closest: {near}." if near else "")
                   + " Pass the game's folder instead, or run `fps games`.")
    if len(ranked) > 1 and ranked[0][0] < 1 and ranked[0][0] - ranked[1][0] < 0.005:
        raise Fail(f"{query!r} matches both {ranked[0][1]['name']!r} and {ranked[1][1]['name']!r}. Be more specific.")
    return ranked[0][1]
