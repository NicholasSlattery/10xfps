"""Recipes: changed versions of a game's shaders, made on the user's own PC from the user's own copy of the game. Only our own lines are in here.
A changed shader is a changed copy of the game's code, so it is never shipped and never leaves that PC.

A recipe is a module with KEY (its key in the patch's ini), HASHES (the game's shaders it knows), ROLES
(which step of the frame each one is, in order; the same step at other settings has the same number) and make(folder of originals, work folder), which
makes those that are there. A set is only used while the game uses every step of it.

Do the shaders lie readable in the game's files? Then nobody has to start the game first: KEYS (all keys that need them), from_game(exe) -> what was made
(nothing = this version does not have them) and write(folder of the patch, what was made). Direct3D 11: alien_shaders.py."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .. import Fail, patch, shader

WRONG = "One of the game's shaders is not what this recipe was written for. The game was updated? Nothing was built."


def one(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise Fail(WRONG)
    return text.replace(old, new)


def find(pattern: str, text: str) -> re.Match:
    m = re.search(pattern, text)
    if not m:
        raise Fail(WRONG)
    return m


def text_of(cso: Path) -> str:
    return shader._run([shader._tool("dxc"), "-dumpbin", str(cso)]).replace("\r", "")


def bindings(ir: str) -> list[str]:
    """Type, format, size, number and register of everything the shader is given. Names are left out: a stripped shader has none."""
    return sorted(" ".join(x) for x in re.findall(r"(?m)^; .*?\b(cbuffer|sampler|texture|UAV) +(\S+) +(\S+) +(\S+) +(\S+) +(\d+|unbounded)\s*$", ir))


class Assembler:
    """Changed text -> a shader Direct3D accepts, checked by Microsoft's validator."""

    def __init__(self, work: Path):
        work.mkdir(parents=True, exist_ok=True)
        (work / "dxil-asm.cpp").write_text((patch.TEMPLATES / "dxil-asm.cpp").read_text("utf-8"), "utf-8")
        self.work, self.sdk = work, Path(shader._tool("dxc")).parent
        self.exe = patch.cl(work, "dxil-asm.cpp", "dxil-asm.exe", 64, dll=False, libs=())

    def build(self, name: str, ir: str, original: str, cso: Path | None = None) -> bytes:
        """original: the text of the game's own shader. cso: its file, when the layout inside it has to go along."""
        src, out = self.work / f"{name}.ll", self.work / f"{name}.cso"
        src.write_text(ir, "utf-8")
        out.unlink(missing_ok=True)
        r = subprocess.run([str(self.exe), str(self.sdk), str(src), str(out), *([str(cso)] if cso else [])], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
        if r.returncode or not out.is_file():
            raise Fail(f"The changed shader {name} was refused by Microsoft's validator:\n{r.stderr[-1500:]}")
        if bindings(text_of(out)) != bindings(original):
            raise Fail(f"The changed shader {name} does not use the same textures as the game's. Nothing was built.")
        return out.read_bytes()
