"""Finished patches that come with the skill, installed with one command: `fps install "<game>"`.

What the head of templates/ready/<name>.c says: game (the exe), build (its time stamp: the version the addresses belong to, places.py finds them again in others), ini (the keys, all off),
best (the values that were measured), keeps (how close the picture stays, a level of ledger.LEVELS; visual without it), door (no code of its own: templates/door, for calls that come from this DLL of the game), part (key | side | what it gave alone | what it does), proof (what all of it gave, and what nobody looked at),
recipe (shaders to be made on this PC, see recipes/)."""
from __future__ import annotations

import importlib
import re
import shutil
import struct
import zipfile
from pathlib import Path

from . import Fail, changes, door, home, patch, pe, places, win


def about(name: str) -> dict:
    head = (patch.TEMPLATES / "ready" / f"{name}.c").read_text("utf-8").split("*/", 1)[0]

    def said(key):
        return re.findall(rf"(?m)^(?:/\*| \*) {key}: (.+)$", head)
    return {"name": name, "game": said("game")[0], "build": next(iter(said("build")), ""), "recipe": next(iter(said("recipe")), ""), "door": next(iter(said("door")), ""), "keeps": next(iter(said("keeps")), "visual"), "proof": said("proof"),
            "parts": [dict(zip(("key", "side", "alone", "what"), (y.strip() for y in x.split("|", 3)))) for x in said("part")],
            "best": dict(x.split("=", 1) for x in " ".join(said("best")).split())}


def fits(exe: str | None) -> list[dict]:
    return [about(n) for n, g in patch.ready().items() if exe and g == Path(exe).name.lower()]


def version(a: dict, exe: str | None) -> str:
    """same: the version it was measured on. moved: another one, and every place was found in it. changed: some of the code is not the same any more."""
    try:
        if not exe or not a["build"]:
            return ""
        if places.stamp(Path(exe)) == a["build"]:
            return "same"
        t = places.table(_code(a))
        return "moved" if t and not places.find(Path(exe), t)[1] else "changed"
    except (OSError, struct.error, IndexError, ValueError, MemoryError):
        return ""


def _code(a: dict) -> Path:
    return patch.TEMPLATES / "ready" / f"{a['name']}.c"


def _refuse(scan: dict, a: dict) -> Fail:
    return Fail(f"{a['name']} does not fit your version of {scan['name']}: code it changes was itself changed by an update of the game, or the exe is packed. Nothing was changed. "
                f"An agent with this skill can bring it up to date: templates/ready/{a['name']}.c says what each part does.")


def _originals(folder: Path, roles: dict[str, int]) -> bool:
    """The game's own shaders, saved by the first start with the patch, or earlier by the lab. They stay on this PC.
    Enough of them: one for each step."""
    folder.mkdir(parents=True, exist_ok=True)
    for h in roles:
        to = folder / f"{h}.dxbc"
        if not to.is_file():
            found = next((p for base in ("gpu", "lab", "door") for x in ("dxbc", "dxil") for p in (home() / base).glob(f"*/shaders/cs-{h}.{x}")), None)
            if (mine := folder / f"cs-{h}.dxbc").is_file():  # as the door names them
                found = mine
            if found:
                shutil.copyfile(found, to)
        if to.is_file() and _hash(to) != h:
            to.unlink()
    return {n for h, n in roles.items() if (folder / f"{h}.dxbc").is_file()} == set(roles.values())


def _hash(p: Path) -> str:
    h = 14695981039346656037
    for b in p.read_bytes():
        h = (h ^ b) * 1099511628211 & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def install(scan: dict, name: str | None = None) -> dict:
    """Build it on this PC and put it into the game. With a recipe this takes two rounds, unless it can read the game's files: the first start of the game hands over its shaders."""
    patch.allowed(scan)
    there = fits(scan["exe"])
    a = next((x for x in there if name in (None, x["name"])), None)
    if not a:
        raise Fail(f"There is no finished patch for {scan['name']}" + (f" called {name}" if name and there else "") + ". There are: " + ", ".join(f"{k} ({v})" for k, v in patch.ready().items()))
    exe = Path(scan["exe"])
    fit = version(a, scan["exe"])
    if a["build"] and fit not in ("same", "moved"):
        raise _refuse(scan, a)
    if win.is_running(exe.name):
        raise Fail("Close the game first.")
    mine = [m for m in changes.history() if m["game"] == scan["name"] and not m["undone"] and m["name"] == a["name"]]
    for m in changes.history():
        if m["game"] == scan["name"] and not m["undone"] and m not in mine and any(f["path"].lower().endswith(".dll") for f in m.get("files", [])) and (m["name"] == "lab" or (home() / "patches" / m["name"] / "patch.c").is_file()):
            raise Fail(f"{m['name']} is in the game and changes its code as well. Two at once get in each other's way. Take it out first: fps undo {m['id']}")
    where = home() / "patches" / a["name"]
    if where.exists() and not (where / "made-by-install").is_file():
        raise Fail(f"{where} is work of your own with the same name. Move it first.")
    if a["door"]:
        door.free(scan, a["name"])
    recipe, code = _shaders(a, exe)
    new = where.with_name(a["name"] + ".new")  # built first: if anything goes wrong, what is installed stays installed
    shutil.rmtree(new, ignore_errors=True)
    try:
        built, values = _build(scan, a, new, mine, recipe, code, where / "originals")
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    for m in mine:
        changes.undo(m["id"])
    for p in where.iterdir() if where.is_dir() else ():
        if p.is_file():
            p.unlink()
    shutil.rmtree(where / "parts", ignore_errors=True)
    where.mkdir(exist_ok=True)
    for p in new.iterdir():
        shutil.move(str(p), where / p.name)
    new.rmdir()
    (where / "made-by-install").write_text(built["build"], "utf-8")
    dlls = [Path(x).name for x in built.get("dlls", [built["dll"]])]
    m = changes.apply(scan, a["name"], [*(str(where / x) for x in dlls), str(where / f"{a['name']}.ini")], [], leaves=[f"{a['name']}.log"])
    try:
        for x in dlls:
            patch.let_live(exe.parent / x, 3)
    except Fail as e:
        changes.undo(m["id"], force=True)
        raise Fail(f"{e} Everything was taken out of the game again.") from e
    return {**a, "id": m["id"], "values": values, "folder": str(where), "log": str(exe.parent / f"{a['name']}.log"), "missing": ", ".join(_keys(recipe)) if not code else "", "now": hasattr(recipe, "from_game"), "version": fit, "unseen": len(set(recipe.HASHES) - set(code)) if isinstance(code, dict) else 0}


def _keys(recipe) -> tuple:
    """The keys that do nothing without the recipe's shaders."""
    return getattr(recipe, "KEYS", (recipe.KEY,)) if recipe else ()


def _shaders(a: dict, exe: Path) -> tuple:
    """The recipe, and what it makes from the game's own shaders if they are on this PC already."""
    recipe, where = importlib.import_module(f"tenx.recipes.{a['recipe']}") if a["recipe"] else None, home() / "patches" / a["name"]
    if hasattr(recipe, "from_game"):
        return recipe, recipe.from_game(exe) or None
    if not recipe or not _originals(where / "originals", recipe.ROLES):
        return recipe, None
    try:
        return recipe, recipe.make(where / "originals", where / "work")
    finally:
        shutil.rmtree(where / "work", ignore_errors=True)


def _build(scan: dict, a: dict, new: Path, mine: list[dict], recipe, code: dict | None, save: Path | None) -> tuple[dict, dict]:
    exe, keys = Path(scan["exe"]), _keys(recipe)
    new.mkdir(parents=True)
    if a["door"]:
        return _door(scan, a, new, mine, recipe, code, save)
    text, ini = patch.source(scan, a["name"])
    if t := places.table(_code(a)):
        text, lost = places.move(text, exe, t)
        if lost:
            raise _refuse(scan, a)
    patch.forward(new, _place(scan, mine), pe.parse(exe)["bits"])
    (new / "patch.c").write_text(text, "utf-8")
    shutil.copyfile(patch.TEMPLATES / "tenx.h", new / "tenx.h")
    values = {k: v for k, v in a["best"].items() if code or k not in keys}
    values.update({k: v for k, v in _chosen(exe.parent / f"{a['name']}.ini", mine).items() if k in values and (k not in keys or v != "0" or hasattr(recipe, "from_game"))})
    for k, v in values.items():
        ini = re.sub(rf"(?m)^{k}=.*$", f"{k}={v}", ini)
    if hasattr(recipe, "from_game"):
        if code:
            recipe.write(new, code)
    elif recipe and (code or save):
        there = [(recipe.KEY, h, (code or {}).get(h)) for h in recipe.HASHES if save or h in code]
        patch.write_shaders(new, there, recipe.ROLES)
        ini += f"[shaders]\nsave={patch.plain(save)}\n" if any(not b for *_, b in there) else ""  # those of other settings are saved when the game shows them
    patch.write_ini(new / f"{a['name']}.ini", ini)
    built = patch.build(new.name, a["name"])
    patch.let_live(Path(built["dll"]), 4)
    return built, values


def _door(scan: dict, a: dict, new: Path, mine: list[dict], recipe, code: dict | None, save: Path | None) -> tuple[dict, dict]:
    """A patch without code of its own: the door between the game and Direct3D 12, with this game's faster shaders in it."""
    door.fits(scan)
    if not (scan.get("toy") or door.tested()):
        raise Fail("This patch stands between the game and Direct3D. It has to prove itself on this PC first, about four minutes, a small window shows up: fps lab selftest --only door")
    code = code or {}
    lost = [h for h in recipe.HASHES if h not in code] if recipe and save else []
    dlls = door.build(new, a["name"], False, code, tuple(lost), a["door"])
    values = {k: v for k, v in a["best"].items() if code or k not in _keys(recipe)}
    values.update({k: v for k, v in _chosen(Path(scan["exe"]).parent / f"{a['name']}.ini", mine).items() if k in values and (k not in _keys(recipe) or v != "0")})
    ini = patch.ready_ini(a["name"])
    for k, v in values.items():
        ini = re.sub(rf"(?m)^{k}=.*$", f"{k}={v}", ini)
    if lost:
        save.mkdir(parents=True, exist_ok=True)
        ini += f"[door]\nsave={patch.plain(save)}\n"
    patch.write_ini(new / f"{a['name']}.ini", ini)
    for x in dlls:
        patch.let_live(x, 4)
    return {"dll": str(dlls[0]), "dlls": [str(x) for x in dlls], "ini": str(new / f"{a['name']}.ini"), "build": door.fingerprint()}, values


CARRY = """{game}: {name}, for {device}

NOBODY HAS TRIED THIS PATCH ON SUCH A MACHINE YET. It was measured on the PC named in the note. You are the first, so go step by step.

1. This was built for the version of the game on the PC it was made on (stamp {build}). If the game there is another version, the patch switches itself off and says so in {name}.log. Then get both to the same version, or copy the exe from there over here and build it again.
2. Copy {dll} and {name}.ini into the folder of {exe}.
3. {load}
4. Start the game and load a level. {name}.log, next to the exe, must say "active". No such file: the DLL was not loaded.
5. Measure with and without it, three times each, at the same spot. Without: every key in {name}.ini at 0.
   {measure}
   Back on the PC: fps bench import "{game}" <the three CSV files> --label without --scene "<the spot>" --on {id}
   and the same with --label with.

Out again: delete {dll} and {name}.ini{undo}.
{shaders}Never put it into a game with anti-cheat.
"""


def pack(scan: dict, device: dict, name: str | None = None) -> dict:
    """The finished patch as a zip for another machine: built here, carried there by hand."""
    patch.allowed(scan)
    a = next((x for x in fits(scan["exe"]) if name in (None, x["name"])), None)
    if not a:
        raise Fail(f"There is no finished patch for {scan['name']}.")
    if a["build"] and version(a, scan["exe"]) not in ("same", "moved"):
        raise _refuse(scan, a)
    mine = [m for m in changes.history() if m["game"] == scan["name"] and not m["undone"] and m["name"] == a["name"]]
    recipe, code = _shaders(a, Path(scan["exe"]))
    new, out = home() / "patches" / f"{a['name']}.pack", home() / "packs" / f"{a['name']}-{device['id']}.zip"
    shutil.rmtree(new, ignore_errors=True)
    out.parent.mkdir(exist_ok=True)
    try:
        built, values = _build(scan, a, new, mine, recipe, code, None)
        dll = Path(built["dll"]).name
        load = f'WINEDLLOVERRIDES="{Path(dll).stem}=n,b"'
        linux = device.get("os") == "linux"
        text = CARRY.format(game=scan["name"], name=a["name"], device=device["name"], build=places.stamp(Path(scan["exe"])), dll=dll, exe=Path(scan["exe"]).name, id=device["id"],
                            load=f"In Steam: Properties of the game, Launch options: {load} %command%\n   In Heroic (Epic, GOG): the game's settings, Advanced, environment variables: WINEDLLOVERRIDES with the value {Path(dll).stem}=n,b" if linux else "Nothing else to do: the game loads it by itself.",
                            measure=f'MangoHud writes the frame times. Launch options for that: MANGOHUD_CONFIG="output_folder=/home/deck,log_interval=0" {load} mangohud %command%\n   Left Shift+F2 starts and stops the recording. No keyboard? Add ,autostart_log=120,log_duration=60 after log_interval=0: it records one minute, two minutes after the start.'
                            if linux else "CapFrameX or PresentMon write the frame times.", undo=", and take the launch options away" if linux else "",
                            shaders="It holds shaders changed from your own copy of the game: for your own machines only, do not upload or share this file.\n" if code else "")
        out.unlink(missing_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for x in built.get("dlls", [built["dll"]]):
                z.write(x, Path(x).name)
            z.write(built["ini"], f"{a['name']}.ini")
            z.writestr("READ-ME.txt", text)
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return {"zip": str(out), "name": a["name"], "values": values, "text": text, "without": ", ".join(_keys(recipe)) if not code else ""}


def _chosen(ini: Path, mine: list[dict]) -> dict:
    """What the user set in the ini since the last round stays."""
    if not mine or not ini.is_file():
        return {}
    return dict(re.findall(r"(?m)^(\w+)=([-\d.]+)\s*$", ini.read_text("utf-8-sig", "replace")))


def _place(scan: dict, mine: list[dict]) -> str:
    """The DLL to stand in for: the one an earlier round took, or the first free one."""
    for m in mine:
        for f in m["files"]:
            if f["path"].lower().endswith(".dll"):
                return Path(f["path"]).stem.lower()
    return patch.stand_in(scan, None)[0]
