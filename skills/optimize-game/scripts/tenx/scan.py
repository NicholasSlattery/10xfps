"""Read a game folder and say what it is: engine, graphics API, upscalers, physics, anti-cheat, leftovers."""
from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

from . import caps, pe

NOT_MAIN = re.compile(r"crash|unins|setup|install|redist|vc_?redist|dxsetup|launcher|report|helper|easyanticheat|"
                      r"battleye|beservice|dotnet|directx|cleanup|updater|elevate|testapp|editor|benchmark|"
                      r"server|unitycrash|prereq|touchup|activation|diagnos|compiler|console", re.I)
APIS = {"d3d12": b"d3d12.dll", "d3d11": b"d3d11.dll", "d3d10": b"d3d10.dll", "d3d9": b"d3d9.dll",
        "d3d8": b"d3d8.dll", "ddraw": b"ddraw.dll", "vulkan": b"vulkan-1.dll", "opengl": b"opengl32.dll"}
# name -> any of these file patterns (matched against the relative path, forward slashes, lower case)
ENGINES = [
    ("unity", ["*unityplayer.dll", "*_data/globalgamemanagers", "*_data/maindata", "*_data/data.unity3d"]),
    ("unreal", ["*-win64-shipping.exe", "*-win32-shipping.exe", "*-wingdk-shipping.exe", "engine/binaries/*",
                "*/content/paks/*.pak"]),
    ("unreal3", ["*/cookedpc/*", "*cookedpcconsole*", "engine/config/baseengine.ini"]),
    ("source2", ["*engine2.dll"]),
    ("source", ["bin/engine.dll", "*/gameinfo.txt"]),
    ("creation", ["data/*.ba2", "data/*.bsa"]),
    ("re-engine", ["re_chunk_000.pak"]),
    ("redengine", ["archive/pc/content/*", "content/content0/bundles/*"]),
    ("fromsoft", ["*regulation.bin", "*data0.bhd", "*dvdbnd0.bhd5"]),
    ("4a", ["content.vfx", "content.vfs0", "*content.upk9", "patch.vfs0"]),
    ("rage", ["*x64a.rpf", "common.rpf"]),
    ("cryengine", ["*crysystem.dll", "*crygame*.dll", "engine/engine.pak"]),
    ("frostbite", ["data/layout.toc", "data/win32/*.cat"]),
    ("id-tech", ["base/*.resources", "base/pak0*.pk4", "*/pak0.pk3", "id1/pak0.pak"]),
    ("cathode", ["data/alienconfigs/*"]),
    ("godot", ["*.pck"]),
    ("gamemaker", ["data.win"]),
    ("rpgmaker", ["www/js/rpg_core.js", "js/rmmz_core.js", "*rgss*.dll"]),
    ("renpy", ["renpy/*"]),
    ("electron", ["resources/app.asar", "resources/app/package.json"]),
    ("air", ["meta-inf/air/*"]),
    ("love2d", ["love.dll", "*lua51.dll+*physfs*"]),
    ("fna-xna", ["fna.dll", "*microsoft.xna.framework*.dll", "monogame.framework.dll"]),
    ("tt-games", ["game.dat+lego*.exe"]),
]
ANTICHEAT = {
    "Easy Anti-Cheat": ["*easyanticheat*", "*start_protected_game.exe"],
    "BattlEye": ["*battleye/*", "*beclient*.dll", "*_be.exe"],
    "Vanguard": ["*vgk.sys", "*vanguard/*"],
    "EA AntiCheat": ["*eaanticheat*"],
    "nProtect GameGuard": ["*gameguard*", "*gamemon*.des"],
    "XIGNCODE": ["*xigncode*", "*x3.xem"],
    "PunkBuster": ["*pbsvc*.exe", "*pb/pbcl.dll"],
    "HoYo anti-cheat": ["*mhyprot*", "*hoyokprotect*"],
    "NetEase anti-cheat": ["*neacclient*", "*nep2.dll", "*neac*.sys"],
    "Anti-Cheat Expert": ["*anticheatexpert*", "*ace-base*.sys"],
    "Ricochet": ["*randgrid.sys"],
}
# Protected online games whose files do not always give it away (Steam appids)
ONLINE = {"730": "VAC", "440": "VAC", "570": "VAC", "2767030": "NetEase anti-cheat", "1938090": "Ricochet",
          "359550": "BattlEye", "578080": "BattlEye + in-house", "1085660": "BattlEye", "1172470": "Easy Anti-Cheat",
          "252490": "Easy Anti-Cheat", "271590": "BattlEye (GTA Online)", "553850": "nProtect GameGuard"}
UPSCALERS = {"nvngx_dlss.dll": "DLSS", "nvngx_dlssg.dll": "DLSS frame generation", "nvngx_dlssd.dll": "DLSS ray reconstruction",
             "libxess.dll": "XeSS", "libxess_fg.dll": "XeSS frame generation"}
PROXIES = ("dxgi.dll", "d3d8.dll", "d3d9.dll", "d3d10.dll", "d3d11.dll", "d3d12.dll", "dinput8.dll", "version.dll",
           "winmm.dll", "xinput1_3.dll", "ddraw.dll", "opengl32.dll", "winhttp.dll", "dsound.dll")
MAX_FILES = 200_000


class Files(dict):
    """{lower-case relative path: size}. `at` gives the real path back (case matters on Linux)."""

    def __init__(self, root: Path):
        super().__init__()
        self.root, self.real = root, {}

    def at(self, name: str) -> Path:
        return self.root / self.real.get(name, name)


def listing(root: Path) -> tuple[Files, bool]:
    """Every file in the folder, and whether the walk was cut short."""
    files = Files(root)
    for d, subs, names in os.walk(root):
        subs[:] = [s for s in subs if s not in (".git", "__pycache__")]
        for n in names:
            p = os.path.join(d, n)
            try:
                rel = os.path.relpath(p, root).replace("\\", "/")
                files[rel.lower()] = os.path.getsize(p)
                files.real[rel.lower()] = rel
            except OSError:
                continue
        if len(files) >= MAX_FILES:
            return files, True
    return files, False


def _hit(files, pattern: str) -> bool:
    return all(any(fnmatch.fnmatchcase(f, part) for f in files) for part in pattern.split("+"))


def main_exe(root: Path, files: Files, hint: str | None = None) -> Path | None:
    if hint:
        return Path(hint)
    exes = [(f, s) for f, s in files.items() if f.endswith(".exe") and s > 0]
    shipping = [e for e in exes if "-shipping.exe" in e[0]]
    good = shipping or [e for e in exes if not NOT_MAIN.search(e[0])] or [
        e for e in exes if not re.search(r"redist|unins|crash|setup|support/", e[0])]
    folder = re.sub(r"[^a-z0-9]", "", root.name.lower())

    def rank(e):
        stem = re.sub(r"[^a-z0-9]", "", Path(e[0]).stem)
        unity = f"{Path(e[0]).with_suffix('').as_posix()}_data/" in unity_dirs
        return (unity, bool(stem) and (stem in folder or folder in stem), e[1])
    unity_dirs = {f[:f.index("_data/") + 6] for f in files if "_data/" in f}
    return files.at(max(good, key=rank)[0]) if good else None


def scan(game: dict) -> dict:
    root = Path(game["path"])
    files, truncated = listing(root)
    exe = main_exe(root, files, game.get("exe"))
    info = (pe.parse(exe) if exe else None) or {}
    exedir = exe.parent if exe else root
    out = {"name": game["name"], "store": game["store"], "appid": game.get("appid"), "path": str(root),
           "exe": str(exe) if exe else None, "bits": info.get("bits"),
           "large_address_aware": info.get("large_address_aware"), "size_gb": round(sum(files.values()) / 1e9, 1),
           "warnings": []}
    if truncated:
        out["warnings"].append(f"Very large folder: only the first {MAX_FILES:,} files were read.")
    if not exe:
        out["warnings"].append("No game executable found. The game may not be fully installed.")

    out["engine"], out["engine_detail"] = _engine(files, exe)

    binaries = [exe] if exe else []
    near = [f for f in files if f.endswith(".dll") and files.at(f).parent == exedir]
    core = [f for f in near if re.search(r"unityplayer|engine|render|d3d|gfx|rhi|game", f) and Path(f).name not in PROXIES]
    binaries += [files.at(f) for f in sorted(core, key=lambda f: -files[f])[:12]]
    linked, mentioned = set(), set()
    for b in binaries:
        imps = (pe.parse(b) or {}).get("imports", [])
        linked |= {a for a, dll in APIS.items() if dll.decode() in imps}
        linked |= {"d3d9"} if any(i.startswith("d3dx9") for i in imps) else set()
        linked |= {"d3d11"} if any(i.startswith("d3dx11") for i in imps) else set()
        mentioned |= pe.mentions(b, APIS)
    out["apis"] = [a for a in APIS if a in linked]
    out["apis_possible"] = [a for a in APIS if a in mentioned and a not in linked]

    out["upscalers"], out["physx"] = {}, {}
    for f in files:
        n = Path(f).name
        label = UPSCALERS.get(n) or ("FSR" if re.match(r"(amd_fidelityfx|ffx_fsr)", n) and n.endswith(".dll") else None)
        if label and f"{label} ({n})" not in out["upscalers"]:
            out["upscalers"][f"{label} ({n})"] = (pe.parse(files.at(f)) or {}).get("version") or "unknown"
        if re.match(r"physx.*\.dll$", n) and n not in out["physx"]:
            out["physx"][n] = (pe.parse(files.at(f)) or {}).get("version") or "unknown"

    out["anticheat"] = sorted(k for k, pats in ANTICHEAT.items() if any(_hit(files, p) for p in pats))
    known = ONLINE.get(str(game.get("appid")))
    if known and not out["anticheat"]:
        out["anticheat"] = [known]
    out["injected"] = sorted(Path(f).name for f in near if Path(f).name in PROXIES)
    if out["bits"] == 32 and out["large_address_aware"] is False:
        out["warnings"].append("32-bit and not large-address-aware: limited to 2 GB of memory, a classic cause of "
                               "stutter and crashes with mods or high-resolution textures.")
    if out["injected"]:
        out["warnings"].append("Already has " + ", ".join(out["injected"]) + " next to the exe: a wrapper or mod may "
                               "be installed. Identify it before adding another.")
    out["symbols"] = [Path(out["exe"]).stem + ".pdb"] if out["exe"] and Path(out["exe"]).with_suffix(".pdb").is_file() else []
    out["benchmark_files"] = sorted(files.real[f] for f in files if f.endswith((".exe", ".bat"))
                                    and "benchmark" in Path(f).name)[:5]
    out["cap_settings"], out["resolution"] = caps.settings(game["name"], root, files)
    out["links"] = {"pcgamingwiki": f"https://www.pcgamingwiki.com/api/appid.php?appid={game['appid']}"
                    if game.get("appid") else "https://www.pcgamingwiki.com/w/index.php?search="
                    + re.sub(r"\W+", "+", game["name"])}
    out["facts"] = sorted(facts(out, files))
    return out


def _begins(path: Path, with_: bytes) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(len(with_)) == with_
    except OSError:
        return False


def _engine(files: Files, exe: Path | None) -> tuple[str | None, str]:
    for name, patterns in ENGINES:
        if not any(_hit(files, p) for p in patterns):
            continue
        if name == "godot" and not any(_begins(files.at(f), b"GDPC") for f in files if f.endswith(".pck")):
            continue  # sound banks of Wwise have the same ending
        detail = ""
        if name == "unity":
            player = next((f for f in files if f.endswith("unityplayer.dll")), None)
            version = (pe.parse(files.at(player)) or {}).get("version") if player else None
            backend = "IL2CPP" if any(f.endswith("gameassembly.dll") for f in files) else "Mono"
            detail = f"{'.'.join((version or '?').split('.')[:3])}, {backend}"
        elif name == "unreal" and exe:
            tag = pe.find_text(exe, b"++UE") or ""
            m = re.search(r"\+\+UE(\d)\S*?-(\d+\.\d+)", tag)
            detail = f"UE{m[2]}" if m else ""
        return name, detail
    if exe and pe.mentions(exe, {"love": b"love.graphics"}):
        return "love2d", ""
    return None, ""


def facts(s: dict, files) -> set[str]:
    """The tokens knowledge-base notes match on."""
    f = {f"engine:{s['engine']}", f"bits:{s['bits']}", f"store:{s['store']}", f"appid:{s['appid']}"}
    if s["engine"] == "unreal" and s["engine_detail"].startswith("UE"):
        f.add(f"engine:ue{s['engine_detail'][2]}")
    if s["engine"] == "unity":
        f.add("engine:unity-" + ("il2cpp" if "IL2CPP" in s["engine_detail"] else "mono"))
    f |= {f"api:{a}" for a in s["apis"]} | {f"maybe-api:{a}" for a in s["apis_possible"]}
    f |= {f"dll:{Path(x).name}" for x in files if x.endswith(".dll")}
    f |= {f"exe:{Path(x).name}" for x in files if x.endswith(".exe")}
    f.add("anticheat:yes" if s["anticheat"] else "anticheat:none")
    f.add(f"laa:{'yes' if s['large_address_aware'] else 'no'}")
    return {x for x in f if not x.endswith(":None")}
