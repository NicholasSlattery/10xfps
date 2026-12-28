"""Finished patches that come with the skill, installed with one command: `fps install "<game>"`.

What the head of templates/ready/<name>.c says: game (the exe), build (its time stamp: every address belongs to one version), ini (the keys, all off),
best (the values that were measured), proof (what they gave, and what nobody looked at), recipe (shaders to be made on this PC, see recipes/)."""
from __future__ import annotations

import importlib
import re
import shutil
from pathlib import Path

from . import Fail, changes, home, patch, pe, win


def about(name: str) -> dict:
    head = (patch.TEMPLATES / "ready" / f"{name}.c").read_text("utf-8").split("*/", 1)[0]

    def said(key):
        return re.findall(rf"(?m)^(?:/\*| \*) {key}: (.+)$", head)
    return {"name": name, "game": said("game")[0], "build": next(iter(said("build")), ""), "recipe": next(iter(said("recipe")), ""), "proof": said("proof"),
            "best": dict(x.split("=", 1) for x in " ".join(said("best")).split())}


def fits(exe: str | None) -> list[dict]:
    return [about(n) for n, g in patch.ready().items() if exe and g == Path(exe).name.lower()]


def stamp(exe: Path) -> str:
    """The exe's time stamp, by which a patch knows its version of the game."""
    b = exe.open("rb").read(4096)
    at = int.from_bytes(b[60:64], "little")
    return f"{int.from_bytes(b[at + 8:at + 12], 'little'):x}"


def _originals(folder: Path, hashes: tuple) -> bool:
    """The game's own shaders, saved by the first start with the patch, or earlier by the lab. They stay on this PC."""
    folder.mkdir(parents=True, exist_ok=True)
    for h in hashes:
        to = folder / f"{h}.dxbc"
        if not to.is_file():
            found = next((p for base in ("gpu", "lab") for p in (home() / base).glob(f"*/shaders/cs-{h}.dxbc")), None)
            if found:
                shutil.copyfile(found, to)
    return all((folder / f"{h}.dxbc").is_file() and _hash(folder / f"{h}.dxbc") == h for h in hashes)


def _hash(p: Path) -> str:
    h = 14695981039346656037
    for b in p.read_bytes():
        h = (h ^ b) * 1099511628211 & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def install(scan: dict, name: str | None = None) -> dict:
    """Build it on this PC and put it into the game. With a recipe this takes two rounds: the first start of the game hands over its shaders."""
    patch.allowed(scan)
    there = fits(scan["exe"])
    a = next((x for x in there if name in (None, x["name"])), None)
    if not a:
        raise Fail(f"There is no finished patch for {scan['name']}" + (f" called {name}" if name and there else "") + ". There are: " + ", ".join(f"{k} ({v})" for k, v in patch.ready().items()))
    exe = Path(scan["exe"])
    if a["build"] and stamp(exe) != a["build"]:
        raise Fail(f"{a['name']} was written for another version of {scan['name']}, and would switch itself off in yours. Nothing was changed. An agent with this skill can bring it up to date: "
                   f"templates/ready/{a['name']}.c says what each part does.")
    if win.is_running(exe.name):
        raise Fail("Close the game first.")
    mine = [m for m in changes.history() if m["game"] == scan["name"] and not m["undone"] and m["name"] == a["name"]]
    for m in changes.history():
        if m["game"] == scan["name"] and not m["undone"] and m not in mine and any(f["path"].lower().endswith(".dll") for f in m.get("files", [])) and (m["name"] == "lab" or (home() / "patches" / m["name"] / "patch.c").is_file()):
            raise Fail(f"{m['name']} is in the game and changes its code as well. Two at once get in each other's way. Take it out first: fps undo {m['id']}")
    where = home() / "patches" / a["name"]
    if where.exists() and not (where / "made-by-install").is_file():
        raise Fail(f"{where} is work of your own with the same name. Move it first.")
    recipe = importlib.import_module(f"tenx.recipes.{a['recipe']}") if a["recipe"] else None
    code, a_key = None, recipe.KEY if recipe else ""
    if recipe and _originals(where / "originals", recipe.HASHES):
        code = recipe.make(where / "originals", where / "work")
        shutil.rmtree(where / "work", ignore_errors=True)
    new = where.with_name(a["name"] + ".new")  # built first: if anything goes wrong, what is installed stays installed
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    try:
        text, ini = patch.source(scan, a["name"])
        proxy = _place(scan, mine)
        patch.forward(new, proxy, pe.parse(exe)["bits"])
        (new / "patch.c").write_text(text, "utf-8")
        shutil.copyfile(patch.TEMPLATES / "tenx.h", new / "tenx.h")
        values = {k: v for k, v in a["best"].items() if code or not recipe or k != recipe.KEY}
        values.update({k: v for k, v in _chosen(exe.parent / f"{a['name']}.ini", mine).items() if k in a["best"] and k in values and (k != a_key or v != "0")})
        for k, v in values.items():
            ini = re.sub(rf"(?m)^{k}=.*$", f"{k}={v}", ini)
        if recipe:
            patch.write_shaders(new, [(recipe.KEY, h, code[h] if code else None) for h in recipe.HASHES])
            ini += "" if code else f"[shaders]\nsave={patch.plain(where / 'originals')}\n"
        patch.write_ini(new / f"{a['name']}.ini", ini)
        built = patch.build(new.name, a["name"])
        patch.let_live(Path(built["dll"]), 4)
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    for m in mine:
        changes.undo(m["id"])
    for p in where.iterdir() if where.is_dir() else ():
        if p.is_file():
            p.unlink()
    where.mkdir(exist_ok=True)
    for p in new.iterdir():
        shutil.move(str(p), where / p.name)
    new.rmdir()
    (where / "made-by-install").write_text(built["build"], "utf-8")
    m = changes.apply(scan, a["name"], [str(where / Path(built["dll"]).name), str(where / f"{a['name']}.ini")], [], leaves=[f"{a['name']}.log"])
    try:
        patch.let_live(exe.parent / Path(built["dll"]).name, 3)
    except Fail as e:
        changes.undo(m["id"], force=True)
        raise Fail(f"{e} Everything was taken out of the game again.") from e
    return {**a, "id": m["id"], "values": values, "folder": str(where), "log": str(exe.parent / f"{a['name']}.log"), "missing": recipe.KEY if recipe and not code else ""}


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
