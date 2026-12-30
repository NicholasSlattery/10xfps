"""Far Cry 6: below its lowest setting. The Dunia engine looks into data_final/pc/patch.fat and patch.dat before its own archives, and the game ships without
them. So one more pair of files changes what "Low" means, and taking the pair out again is the whole undo: no file of the game is touched, no code is loaded.

The changed settings file is made on the user's PC from their own copy of the game. Only our numbers are in here. Everything in CUTS takes something
away from the picture: this is a lower setting than the menu has, never the engine running faster.

An archive: "2TAF", then version, flags, two unknowns and the count, then 20 bytes for each file, sorted by the hash of its name. .dat holds the contents."""
from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

from . import Fail, changes, home, win

GAME = "farcry6.exe"
NAME = "far-cry-6-below-low"
CONFIG = r"engine\settings\pc\defaultrenderconfig.xml"
TRADE = "far objects lose parts, small things and grass disappear, and shadows, water, fog and clouds get coarser"
CHANGED = "Its settings file is not what this was written for. The game was updated? Nothing was changed."
# Measured on 1.8.0. Left out: switches called Disable... do nothing in the released game, and turning shadows off that way, or EnvironmentMapLOD=4, crashed it.
CUTS = {
    "Geometry": {"KillLodScale": "4", "LodScale": "8", "ClustersLodScale": "2", "GrassClustersLodScale": "4", "MinZoomFactor": "1.0", "ClusterObjectMinSize": "0.06",
                 "GraphicObjectMinSize": "0.06", "LocalLightShadowClusterObjectMinSize": "1", "LocalLightShadowGraphicObjectMinSize": "1"},
    "Vegetation": {"TreeKillDistanceScale": "4", "TreeLeavesClusterLODScale": "0.25"},
    "Terrain": {"VirtualTextureLODBias": "3", "VirtualTextureRenderingFrameJobBudget": "3"},
    "Water": {"WaterBufferScale": "0.25", "VolumetricWaterScale": "0.25", "OceanRealReflection": "0", "WaterReflectionQuality": "0", "ReflectionTextureSizeX": "64",
              "ReflectionTextureSizeY": "64", "NumWaterReflectionPlanes": "0", "WaterRefraction": "0"},
    "Environment": {"LightMaxDistanceScale": "2", "RainNumSplashesPerSecond": "0", "ReflectionsMode": "0"},
    "Shadow": {"CascadedShadowMapSize": "512", "MinProjectedRatio": "0.15", "SunShadowRange1": "14", "SunShadowRange2": "14", "SunShadowNightRange": "14",
               "ClusterObjectMinSizeShadowScale": "8", "GraphicObjectMinSizeShadowScale": "8", "TreeMinSizeShadowScale": "8", "LongRangeShadowMinWSSize": "1000"},
    "VolumetricFog": {"VolumetricFogCellCountZ": "32"},
    "VolumetricClouds": {"VolumetricCloudsPrimaryStepCount": "16", "VolumetricCloudsSecondaryStepCount": "1", "VolumetricCloudsShadowTextureSize": "128"},
    "Post": {"PostFXLevel": "0", "ArtisticPost": "0", "GameDepthOfField": "0", "CinematicDepthOfField": "0", "ParticleBuffer": "1", "ParticleQuadResBuffer": "1"},
}


# --- the archive -------------------------------------------------------------------------------------------------------

def _table() -> list[int]:
    out = []
    for c in range(256):
        for _ in range(8):
            c = c >> 1 ^ (0xD800000000000000 if c & 1 else 0)
        out.append(c)
    return out


_CRC = _table()


def key(name: str) -> int:
    """What the archive calls a file: CRC-64 of its path, small letters, backslashes."""
    c = 0
    for b in name.lower().replace("/", "\\").encode():
        c = _CRC[(c ^ b) & 255] ^ c >> 8
    return c


def table(fat: bytes) -> dict[int, tuple[int, int, int, int]]:
    """name -> where in the .dat, packed size (0 = not packed), size, how it is packed (0 not, 2 LZ4)"""
    if fat[:4] != b"2TAF" or len(fat) < 24 or struct.unpack_from("<I", fat, 4)[0] != 11:
        raise Fail("This is no Dunia archive of version 11.")
    n = struct.unpack_from("<I", fat, 20)[0]
    if len(fat) < 24 + 20 * n:
        raise Fail("The archive's list is cut off.")
    out = {}
    for i in range(n):
        hi, lo, size, at, packed = struct.unpack_from("<5I", fat, 24 + 20 * i)
        out[hi << 32 | lo] = ((at << 3 | packed >> 29) << 4, packed & 0x1FFFFFFF, size >> 2, size & 3)
    return out


def unpack(s: bytes, size: int) -> bytes:
    """LZ4, one block."""
    out, i = bytearray(), 0

    def long(n: int) -> int:
        """15 means: more follows, until a byte below 255."""
        nonlocal i
        more = n == 15
        while more:
            n, more, i = n + s[i], s[i] == 255, i + 1
        return n
    try:
        while i < len(s):
            token, i = s[i], i + 1
            n = long(token >> 4)
            out += s[i:i + n]
            i += n
            if i >= len(s):
                break
            back, i = s[i] | s[i + 1] << 8, i + 2
            n = long(token & 15) + 4
            if not 0 < back <= len(out) or len(out) + n > size:
                raise Fail(CHANGED)
            for _ in range(n):
                out.append(out[-back])
    except IndexError:
        raise Fail(CHANGED) from None
    if len(out) != size:
        raise Fail(CHANGED)
    return bytes(out)


def read(fat: Path, name: str) -> bytes:
    e = table(fat.read_bytes()).get(key(name))
    if not e or e[3] not in (0, 2):
        raise Fail(CHANGED)
    at, packed, size, how = e
    with open(fat.with_suffix(".dat"), "rb") as f:
        f.seek(at)
        d = f.read(packed if how else size)
    return unpack(d, size) if how else d


def pack(files: dict[str, bytes]) -> tuple[bytes, bytes]:
    """-> .fat, .dat"""
    dat, rows = bytearray(), []
    for name, d in files.items():
        rows.append((key(name), len(dat) >> 4, len(d)))
        dat += d + bytes(-len(d) % 16)
    fat = struct.pack("<4s5I", b"2TAF", 11, 1, 0, 0, len(rows))
    for k, at, size in sorted(rows):
        fat += struct.pack("<5I", k >> 32, k & 0xFFFFFFFF, size << 2, at >> 3, (at & 7) << 29)
    return fat + bytes(8), bytes(dat)


# --- the settings ------------------------------------------------------------------------------------------------------

def _level(text: str, section: str, values: dict[str, str]) -> str:
    """Set values of the "low" level of a section. What else is in there stays."""
    s = re.findall(rf"<{section}>.*?</{section}>", text, re.S)
    tags = re.findall(r'<quality\s+id="low"[^>]*>', s[0]) if len(s) == 1 else []
    if len(tags) != 1:
        raise Fail(CHANGED)
    new = tags[0]
    for k, v in values.items():
        new, n = re.subn(rf'(\s{k}\s*=\s*)"[^"]*"', rf'\g<1>"{v}"', new)
        if not n:
            new = re.sub(r"\s*(/?>)$", rf' {k}="{v}"\1', new)
    return text.replace(s[0], s[0].replace(tags[0], new))


def cut(config: bytes) -> bytes:
    try:
        text = config.decode("utf-8-sig")
        ET.fromstring(text)
    except (UnicodeDecodeError, ET.ParseError):
        raise Fail(CHANGED) from None
    for section, values in CUTS.items():
        text = _level(text, section, values)
    # Low shares its ambient light with the higher levels, so it gets one of its own
    text, n = re.subn(r"(\s*</Ambient>)", r'\n        <quality id="below_low" SSAO="0" />\1', text)
    if n != 1:
        raise Fail(CHANGED)
    text = _level(text, "RenderQuality", {"AmbientQuality": "below_low"})
    ET.fromstring(text)
    return text.encode()


# --- into the game -----------------------------------------------------------------------------------------------------

def fits(exe: str | None) -> bool:
    return bool(exe) and Path(exe).name.lower() == GAME


def install(scan: dict) -> dict:
    if not fits(scan.get("exe")):
        raise Fail(f"This is only for Far Cry 6, not for {scan['name']}.")
    exe = Path(scan["exe"])
    if win.is_running(exe.name):
        raise Fail("Close the game first.")
    data = exe.parent.parent / "data_final" / "pc"
    if not (data / "common.fat").is_file():
        raise Fail(f"{data} has no common.fat. The game's file check in Ubisoft Connect puts it back.")
    mine = [m for m in changes.history() if m["game"] == scan["name"] and not m["undone"] and m["name"] == NAME]
    if not mine and any((data / f"patch.{x}").exists() for x in ("fat", "dat")):
        raise Fail(f"There is a patch.fat or patch.dat in {data} already, from a mod or an earlier test. Take that out first; two do not go together.")
    fat, dat = pack({CONFIG: cut(read(data / "common.fat", CONFIG))})
    where = home() / "patches" / NAME
    where.mkdir(parents=True, exist_ok=True)
    (where / "patch.fat").write_bytes(fat)
    (where / "patch.dat").write_bytes(dat)
    for m in mine:
        changes.undo(m["id"])
    m = changes.apply(scan, NAME, [f"{where / f'patch.{x}'}={data / f'patch.{x}'}" for x in ("fat", "dat")], [], trade=TRADE)
    return {"id": m["id"], "name": NAME, "trade": TRADE, "files": [f["path"] for f in m["files"]]}
