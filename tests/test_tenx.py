"""Run with: python -m unittest discover tests"""
import io
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from copy import deepcopy
from contextlib import redirect_stderr, redirect_stdout
from functools import lru_cache
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/optimize-game/scripts"))
import fps  # noqa: E402
from tenx import Fail, bench, caps, changes, choose, compact, crash, dunia, games, github, goal, gpu, hands, hw, kb, lab, launch, ledger, live, look, patch, pe, places, profile, ready, ride, scan, scene, sensors, session, storage, switch, wiki, win  # noqa: E402


def fake_exe(path: Path, imports=(), bits=64, laa=True, extra=b"") -> None:
    """A tiny but valid PE file with an import table."""
    plus = bits == 64
    opt = bytearray(240 if plus else 224)
    struct.pack_into("<H", opt, 0, 0x20B if plus else 0x10B)
    dirs = 112 if plus else 96
    struct.pack_into("<I", opt, dirs - 4, 16)
    struct.pack_into("<II", opt, dirs + 8, 0x1000, 20 * (len(imports) + 1))
    body = bytearray(20 * (len(imports) + 1))
    for i, name in enumerate(imports):
        struct.pack_into("<I", body, i * 20 + 12, 0x1000 + len(body))
        body += name.encode() + b"\0"
    body += extra
    head = bytearray(0x40)
    head[:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x40)
    coff = struct.pack("<HHIIIHH", 0x8664 if plus else 0x14C, 1, 0, 0, 0, len(opt), 0x22 if laa else 0x02)
    sect = struct.pack("<8sIIIIIIHHI", b".rdata", len(body), 0x1000, len(body), 0x400, 0, 0, 0, 0, 0)
    data = bytes(head) + b"PE\0\0" + coff + bytes(opt) + sect
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.ljust(0x400, b"\0") + bytes(body))


this_pc = lru_cache(hw.read)  # two seconds of PowerShell: once for all tests


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = fps.main(list(args))
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name).resolve()
        os.environ["TENXFPS_HOME"] = str(self.tmp / "home")
        self.addCleanup(os.environ.pop, "TENXFPS_HOME")
        self.game = self.tmp / "Some Game"
        offline = mock.patch.object(wiki, "_open", side_effect=Fail("offline"))
        offline.start()
        self.addCleanup(offline.stop)
        machine = mock.patch.object(hw, "read", side_effect=lambda: deepcopy(this_pc()))
        machine.start()
        self.addCleanup(machine.stop)

    def scan(self, **kw):
        return scan.scan({"name": "Some Game", "path": str(self.game), "store": "folder", "appid": None, **kw})


class Scan(Base):
    def test_pe(self):
        fake_exe(self.game / "a.exe", ["d3d9.dll", "KERNEL32.dll"], 32, False)
        p = pe.parse(self.game / "a.exe")
        self.assertEqual((p["bits"], p["large_address_aware"], p["imports"]), (32, False, ["d3d9.dll", "kernel32.dll"]))

    def test_garbage_is_not_a_pe(self):
        self.game.mkdir()
        for data in (b"", b"MZ", b"MZ" + b"\xff" * 100, os.urandom(500)):
            (self.game / "x.exe").write_bytes(data)
            self.assertIsNone(pe.parse(self.game / "x.exe"))

    def test_physx_game_finds_unhobblex(self):
        fake_exe(self.game / "Binaries/Win32/Some.exe", ["d3d9.dll"], 32)
        fake_exe(self.game / "Binaries/Win32/PhysXLoader.dll", [], 32)
        fake_exe(self.game / "Binaries/Win32/UnSetup.exe", [], 32, extra=b"x" * 9000)
        s = self.scan()
        self.assertTrue(s["exe"].endswith("Some.exe"))
        self.assertEqual(s["apis"], ["d3d9"])
        self.assertEqual(kb.candidates(set(s["facts"]), False)["fixes"][0]["id"], "unhobblex")

    def test_unreal_picks_shipping_exe_and_version(self):
        fake_exe(self.game / "Launcher.exe", extra=b"y" * 9000)
        fake_exe(self.game / "Proj/Binaries/Win64/Proj-Win64-Shipping.exe", ["d3d12.dll"], extra=b"++UE5+Release-5.3-CL-1\0")
        s = self.scan()
        self.assertEqual((s["engine"], s["engine_detail"]), ("unreal", "UE5.3"))
        self.assertIn("engine:ue5", s["facts"])

    def test_anticheat_blocks_code_but_keeps_advice(self):
        fake_exe(self.game / "Some.exe", ["d3d11.dll", "d3d9.dll"])
        (self.game / "EasyAntiCheat").mkdir()
        (self.game / "EasyAntiCheat/settings.json").write_text("{}")
        s = self.scan()
        self.assertEqual(s["anticheat"], ["Easy Anti-Cheat"])
        found = kb.candidates(set(s["facts"]), True)
        self.assertIn("dxvk", [n["id"] for n in found["blocked"]])
        self.assertTrue(all(n["loads_code"] == "no" for n in found["fixes"]))
        self.assertIn("settings-hunt", [n["id"] for n in found["fixes"]])

    def test_empty_folder(self):
        self.game.mkdir()
        s = self.scan()
        self.assertIsNone(s["exe"])
        self.assertTrue(s["warnings"])

    def test_name_matching(self):
        self.assertEqual(games.score("LEGO Batman: The Videogame", "LEGO® Batman™: The Videogame"), 1)
        self.assertGreater(games.score("btd6", "Bloons TD 6"), games.score("btd6", "Balatro"))
        self.assertGreater(games.score("gta5", "Grand Theft Auto 5"), 0.9)
        self.assertLess(games.score("portal", "Balatro"), 0.6)


    def test_engines_that_look_alike(self):
        fake_exe(self.game / "Some.exe", ["d3d11.dll"])
        (self.game / "sound.pck").write_bytes(b"AKPK" + bytes(20))  # sound banks, not Godot
        self.assertNotEqual(self.scan()["engine"], "godot")
        (self.game / "sound.pck").write_bytes(b"GDPC" + bytes(20))
        self.assertEqual(self.scan()["engine"], "godot")
        (self.game / "DATA/ALIENCONFIGS").mkdir(parents=True)
        (self.game / "DATA/ALIENCONFIGS/ALIENCONFIG.XML").write_text("<x/>")
        self.assertEqual(self.scan()["engine"], "cathode")


class Goal(Base):
    def brief(self, anticheat):
        fake_exe(self.game / "Some.exe", ["d3d9.dll"])
        s = {**self.scan(), "anticheat": anticheat}
        hw = {"cpu": "c", "gpus": [{"name": "g"}], "findings": []}
        return goal.brief(s, hw, kb.candidates(set(s["facts"]), bool(anticheat)), None, "10x", None, "fps")

    def test_bold_without_anticheat(self):
        self.assertIn("Fix the code", self.brief([]))

    def test_a_limit_the_user_wants_is_part_of_the_goal(self):
        self.assertNotIn("on purpose", self.brief([]))
        fake_exe(self.game / "Some.exe", ["d3d11.dll"])
        self.assertEqual(cli("goal", str(self.game), "--fps", "120", "--limited-to", "30 W")[0], 0)
        self.assertEqual(ledger.read("Some Game")["goal"]["limited"], "30 W")
        self.assertIn("held at 30 W, on purpose", cli("goal", str(self.game))[1])  # said once, kept

    def test_careful_with_anticheat(self):
        text = self.brief(["BattlEye"])
        self.assertNotIn("Fix the code", text)
        self.assertNotIn("permission to be bold", text)
        self.assertIn("No DLLs", text)


class Bench(Base):
    def csv(self, name, frames, header="Application,SwapChainAddress,FrameType,MsBetweenPresents,MsGPUBusy,MsCPUBusy", row=None):
        p = self.tmp / name
        row = row or (lambda f: f"g.exe,0x1,Application,{f},{f * .97},{f * .3}")
        p.write_text("\n".join([header] + [row(f) for f in frames]), "utf-8")
        return p

    def test_math(self):
        m = bench.load(self.csv("a.csv", [10.0] * 990 + [50.0] * 10))
        self.assertEqual(m["avg_fps"], round(1000 / 10.4, 1))
        self.assertEqual(m["low1_fps"], 20)
        self.assertEqual(m["limit"], "gpu")

    def test_isolated_hitch_is_counted(self):
        frames = [10.0] * 1000
        frames[500] = 60.0
        self.assertAlmostEqual(bench.load(self.csv("a.csv", frames))["hitches_per_min"], 6.0, delta=0.1)

    def test_generated_frames_and_overlays_left_out(self):
        p = self.csv("a.csv", [10.0] * 200)
        with open(p, "a") as f:
            f.write("\n" + "\n".join(["g.exe,0x1,Intel XeSS-FG,1,1,1"] * 200 + ["g.exe,0x2,Application,1,1,1"] * 50))
        m = bench.load(p)
        self.assertEqual((m["avg_fps"], m["generated_frames_ignored"]), (100, 200))

    def test_other_formats(self):
        old = self.csv("v1.csv", [20.0] * 200, "Application,msBetweenPresents,msGPUActive", lambda f: f"g.exe,{f},5")
        self.assertEqual(bench.load(old)["avg_fps"], 50)
        mango = self.csv("m.csv", [20.0] * 200, "os,cpu\nLinux,x\nfps,frametime,cpu_load", lambda f: f"50,{f},10")
        self.assertEqual(bench.load(mango)["avg_fps"], 50)

    def test_bad_files(self):
        with self.assertRaises(Fail):
            bench.load(self.csv("x.csv", [1] * 200, "a,b", lambda f: "1,2"))
        with self.assertRaises(Fail):
            bench.load(self.csv("y.csv", [10.0] * 5))

    def test_judge(self):
        self.assertEqual(bench.judge([60, 61, 62], [80, 81, 82], True)[0], "better")
        self.assertEqual(bench.judge([60, 61, 62], [80, 81, 82], False)[0], "worse")
        self.assertEqual(bench.judge([60, 61, 62], [61.5, 90, 95], True)[0], "no change")  # overlaps
        self.assertEqual(bench.judge([60, 60.1, 60.2], [60.5, 60.6, 60.7], True)[0], "no change")  # apart but tiny
        self.assertEqual(bench.judge([60, 61], [90, 91], True)[0], "not enough runs")
        self.assertEqual(bench.judge([0, 0, 0], [0, 0, 0], False)[0], "no change")

    def test_watts_are_told_apart_from_speed(self):
        def power(label, fps, card, cpu, allowed, encoding=0):
            for i in range(3):
                load = {"cpu_watts": cpu, "gpu": {"watts": card, "watts_allowed": allowed, "encoding": encoding}, **({"watts": card + cpu} if cpu else {})}
                bench.save("g", label, {"avg_fps": fps + i / 10, "low1_fps": fps / 2, "low01_fps": fps / 3, "hitches_per_min": 0, "limit": "gpu", "spots": [], "cap": None, "load": load}, "s")
        power("a", 100, 60, 20, 80)
        power("b", 200, 60, 20, 80)
        power("c", 200, 60, 0, 30, 1)
        r = bench.compare("g", "a", "b")
        self.assertEqual([(x["before"], x["after"], x["verdict"]) for x in r["power"]][0], (80, 80, "no change"))
        self.assertEqual(r["power"][1]["verdict"], "less")  # the same watts, half the energy a frame
        self.assertFalse([x for x in r["notes"] if "MACHINE STATE" in x or "Video" in x])
        r = bench.compare("g", "a", "c")
        self.assertEqual(r["power"], [])  # card and processor on one side, the card alone on the other
        self.assertEqual(len([x for x in r["notes"] if "MACHINE STATE" in x or "Video" in x]), 2)

    def test_the_processors_own_meter(self):
        self.assertEqual(sensors.package({"RAPL_Package0_PKG": 22000.0, "RAPL_Package0_PP0": 15000.0}), 22)
        self.assertIsNone(sensors.package({"RAPL_Package0_PP0": 15000.0}))
        self.assertIsNone(sensors.package({}))

    def test_noise_rarely_wins(self):
        rng = random.Random(1)
        wins = sum(bench.judge(*([rng.gauss(60, 2) for _ in range(3)] for _ in range(2)), True)[0] == "better"
                   for _ in range(4000))
        self.assertLess(wins / 4000, 0.055)

    def test_cli_round_trip(self):
        fake_exe(self.game / "Some.exe")
        code, _, err = cli("bench", "import", str(self.game), "x.csv", "--label", "baseline")
        self.assertEqual((code, "No goal yet" in err), (1, True))
        self.assertEqual(cli("goal", str(self.game), "--complaint", "slow", "--fps", "200")[0], 0)
        for label, ms in (("baseline", 20.0), ("fix", 10.0)):
            files = [str(self.csv(f"{label}{i}.csv", [ms + i / 100] * 300)) for i in range(3)]
            self.assertEqual(cli("bench", "import", str(self.game), *files, "--label", label, "--scene", "s")[0], 0)
        code, out, _ = cli("bench", "compare", str(self.game), "baseline", "fix", "--json")
        self.assertEqual(json.loads(out)["rows"][0]["verdict"], "better")
        self.assertEqual(code, 0)
        self.assertEqual(cli("bench", "import", str(self.game), files[0], "--label", "fix", "--scene", "other")[0], 1)


class Caps(Base):
    def frames(self, ms, wobble, n=2000):
        r = random.Random(1)
        return [max(1, r.gauss(ms, wobble)) for _ in range(n)]

    def test_steady_60_with_a_bored_gpu_is_a_cap(self):
        ft = self.frames(16.67, 0.2)
        m = bench.metrics(ft, [7.0] * len(ft), [15.9] * len(ft))
        self.assertEqual((m["cap"], m["limit"]), (60, "cap-or-wait"))  # although the CPU looks busy
        q = caps.question(m["cap"], m["gpu_busy"], {"cap": {"60 fps": {"notes": ""}, "120 fps": {"notes": "Cars break."}}})
        self.assertIn("ASK THE USER", q)
        self.assertIn("about 143 fps", q)
        self.assertIn("Cars break.", q)

    def test_not_a_cap(self):
        ft = self.frames(16.67, 0.2)
        self.assertIsNone(bench.metrics(ft, [16.3] * len(ft), [5.0] * len(ft))["cap"])  # the GPU is simply full
        self.assertIsNone(caps.detect(self.frames(16.67, 3), "cpu"))  # around 60, but swinging
        self.assertIsNone(caps.detect(self.frames(1000 / 67, 0.1), "cpu"))  # steady, but on no known rate

    def test_scan_finds_cap_settings_and_benchmark(self):
        fake_exe(self.game / "game.exe", ["d3d9.dll"])
        fake_exe(self.game / "GameBenchmark.exe", ["d3d9.dll"])
        (self.game / "engine.ini").write_text("[Engine]\nbSmoothFrameRate=TRUE\nMaxSmoothedFrameRate=62\nMaxFPSNote=x\n")
        s = self.scan()
        self.assertEqual(s["benchmark_files"], ["GameBenchmark.exe"])
        self.assertTrue(s["exe"].endswith("game.exe"))
        self.assertEqual([(c["key"], c["value"]) for c in s["cap_settings"]],
                         [("bSmoothFrameRate", "TRUE"), ("MaxSmoothedFrameRate", "62")])


WIKI = """{{Video
|vsync = always on
|vsync notes = See [[#High frame rate|High frame rate]].
|60 fps = hackable
|60 fps notes = Capped at 29 FPS.<ref>Someone</ref>
|120 fps = hackable
|120 fps notes =
}}
===High frame rate===
{{Fixbox|description=Install [[Tool|the tool]]|ref=<ref>x</ref>|fix=
# Set {{code|MaxFPS}} in {{file|a.ini}}.
}}
==Audio==
Not this.
"""
LISTING = """{| class="wikitable"
|-
| [[Some Game]] || Main menu → Options → {{Key|R}} || Saves to {{Folder|{{p|game}}\\bench}} || 2020
|-
| [[Other: Game]] || ||
|}"""


class Wiki(Base):
    def test_cap(self):
        c = wiki.cap(WIKI)
        self.assertTrue(c["capped"])
        self.assertEqual(c["60 fps"], {"value": "hackable", "notes": "Capped at 29 FPS."})
        self.assertIn("Install the tool:", c["how"]["High frame rate"])
        self.assertIn("Set `MaxFPS` in `a.ini`.", c["how"]["High frame rate"])
        self.assertNotIn("Not this", c["how"]["High frame rate"])
        self.assertIsNone(wiki.cap("nothing here"))
        self.assertFalse(wiki.cap("|60 fps = true\n|120 fps = true\n}}")["capped"])

    def test_benchmark(self):
        b = wiki.benchmark_row(LISTING, "some game™")
        self.assertEqual(b["how"], "Main menu → Options → `R`")
        self.assertIn("<game>", b["notes"])
        self.assertIsNotNone(wiki.benchmark_row(LISTING, "Other Game"))
        self.assertIsNone(wiki.benchmark_row(LISTING, "Some Game 2"))

    def test_brief_uses_both_and_survives_offline(self):
        fake_exe(self.game / "game.exe", ["d3d11.dll"])
        code, out, _ = cli("goal", str(self.game))
        self.assertEqual(code, 0)
        self.assertIn("Benchmark: none known", out)
        with mock.patch.object(wiki, "look", return_value={"benchmark": wiki.benchmark_row(LISTING, "Some Game"),
                                                           "cap": wiki.cap(WIKI)}):
            out = cli("goal", str(self.game))[1]
        self.assertIn("Main menu → Options", out)
        self.assertIn("Capped at 29 FPS", out)
        self.assertIn("Ask the user", out)


class Look(Base):
    def png(self, name, w=640, h=360):
        p = self.tmp / name
        p.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", w, h))
        return p

    def test_verdicts(self):
        self.assertEqual(look.judge([(1.5, 0.1)], [(4.0, 0.9)])[0], "different")
        self.assertEqual(look.judge([(1.5, 0.1)], [(1.4, 0.1)])[0], "same")
        self.assertEqual(look.judge([(0, 0)], [(0.8, 0.2)])[0], "same")  # real, but nobody can see it
        self.assertEqual(look.judge([(21, 4.4)], [(22, 4.6)])[0], "cannot tell")  # the camera moved

    def test_needs_two_unchanged_shots_of_one_size(self):
        a, b, c = self.png("a.png"), self.png("b.png"), self.png("c.png", 1280, 720)
        with self.assertRaisesRegex(Fail, "at least two"):
            look.compare([a], [b])
        with self.assertRaisesRegex(Fail, "different sizes"):
            look.compare([a, b], [c])
        with mock.patch.object(look, "distance", side_effect=lambda x, y, h=None: (4, 0.9) if c in (x, y) else (0, 0)):
            c.write_bytes(a.read_bytes())
            self.assertEqual(look.compare([a, b], [c])["verdict"], "different")


class Modded(Base):
    def setUp(self):
        super().setUp()
        fake_exe(self.game / "Some.exe", ["d3d9.dll"], 32)
        self.ini = self.game / "game.ini"
        self.ini.write_bytes(b"[Video]\r\nvsync=1\r\nPaths=a\r\nPaths=b\r\n\r\n[Audio]\r\nvsync=9\r\n")
        self.dll = self.tmp / "d3d9.dll"
        self.dll.write_bytes(b"new")


class Changes(Modded):
    def test_apply_and_undo_is_exact(self):
        before = self.ini.read_bytes()
        m = changes.apply(self.scan(), "t", [str(self.dll)], ["game.ini::Video::vsync=0", "game.ini::Video::fps=0"])
        self.assertEqual(self.ini.read_bytes(),
                         b"[Video]\r\nvsync=0\r\nPaths=a\r\nPaths=b\r\nfps=0\r\n\r\n[Audio]\r\nvsync=9\r\n")
        self.assertTrue((self.game / "d3d9.dll").is_file())
        changes.undo(m["id"])
        self.assertEqual(self.ini.read_bytes(), before)
        self.assertFalse((self.game / "d3d9.dll").exists())
        with self.assertRaises(Fail):
            changes.undo(m["id"])

    def test_dry_run_changes_nothing(self):
        changes.apply(self.scan(), "t", [str(self.dll)], [], dry=True)
        self.assertFalse((self.game / "d3d9.dll").exists())
        self.assertEqual(changes.history(), [])

    def test_undo_refuses_after_game_update(self):
        m = changes.apply(self.scan(), "t", [], ["game.ini::Video::vsync=0"])
        self.ini.write_text("updated")
        with self.assertRaises(Fail):
            changes.undo(m["id"])
        self.assertEqual(self.ini.read_text(), "updated")

    def test_undo_takes_a_patch_with_its_edited_ini(self):
        own = self.tmp / "my-patch.ini"
        own.write_text("[patches]\nx=1\n")
        m = changes.apply(self.scan(), "t", [str(own)], [])
        there = self.game / "my-patch.ini"
        there.write_text("[patches]\nx=0\n")
        changes.undo(m["id"])
        self.assertFalse(there.exists())
        kept = list((Path(os.environ["TENXFPS_HOME"]) / "changes" / m["id"]).rglob("replaced-*my-patch.ini"))
        self.assertEqual([p.read_text() for p in kept], ["[patches]\nx=0\n"])

    def test_anticheat_refuses_code_but_allows_settings(self):
        s = {**self.scan(), "anticheat": ["BattlEye"]}
        with self.assertRaises(Fail):
            changes.apply(s, "t", [str(self.dll)], [])
        self.assertFalse((self.game / "d3d9.dll").exists())
        changes.apply(s, "t", [], ["game.ini::Video::vsync=0"])

    def test_disguised_dll_is_refused_too(self):
        plain = self.tmp / "harmless.txt"
        plain.write_bytes(b"MZ")
        with self.assertRaises(Fail):
            changes.apply({**self.scan(), "anticheat": ["BattlEye"]}, "t", [f"{plain}=d3d9.dll"], [])

    def test_new_section_utf16_and_missing_file(self):
        u = self.game / "u.ini"
        u.write_bytes("[A]\r\nx=1\r\n".encode("utf-16"))
        changes.apply(self.scan(), "t", [], ["u.ini::B::y=2", "fresh/new.ini::::k=v"])
        self.assertEqual(u.read_bytes().decode("utf-16"), "[A]\r\nx=1\r\n\r\n[B]\r\ny=2\r\n")
        self.assertEqual((self.game / "fresh/new.ini").read_text().strip(), "k=v")

    def test_snapshot_undo_keeps_saves(self):
        m = changes.snapshot(self.scan(), "installer")
        original = (self.game / "Some.exe").read_bytes()
        (self.game / "Some.exe").write_bytes(b"patched!")
        (self.game / "hook.dll").write_bytes(b"x")
        (self.game / "slot1.sav").write_bytes(b"precious")
        r = changes.undo(m["id"])
        self.assertEqual((self.game / "Some.exe").read_bytes(), original)
        self.assertFalse((self.game / "hook.dll").exists())
        self.assertTrue((self.game / "slot1.sav").exists())
        self.assertEqual(len(r["left"]), 1)


    def tree(self):
        return {str(p.relative_to(self.game)): p.read_bytes() if p.is_file() else None for p in self.game.rglob("*")}

    def test_undo_leaves_no_trace(self):
        (self.game / "old_d3d9.log").write_text("was here before")
        before = self.tree()
        m = changes.apply(self.scan(), "t", [f"{self.dll}=new/deep/d3d9.dll", str(self.dll)], ["game.ini::Video::vsync=0"],
                          leaves=["*_d3d9.log"])
        (self.game / "Some_d3d9.log").write_text("noise")
        self.ini.chmod(0o444)  # guides often say to do this
        changes.undo(m["id"])
        self.assertEqual(self.tree(), before)
        self.assertFalse((storage.home() / "changes" / m["id"] / "files").exists())  # the backup went too

    def test_leaves_cannot_match_everything(self):
        for bad in ("*.log", "*", "*.sav", "../x.log"):
            with self.assertRaises(Fail):
                changes.apply(self.scan(), "t", [str(self.dll)], [], leaves=[bad])

    def test_undo_all_and_stacked_changes(self):
        before = self.tree()
        a = changes.apply(self.scan(), "a", [], ["game.ini::Video::vsync=0"])
        changes.apply(self.scan(), "b", [], ["game.ini::Video::vsync=2"])
        changes.manual("Some Game", "Shadows", "High", "Low")
        with self.assertRaisesRegex(Fail, "first"):
            changes.undo(a["id"])
        r = changes.undo_all()
        self.assertEqual((len(r["undone"]), r["failed"]), (3, []))
        self.assertIn("Shadows back to High", r["left"][0])
        self.assertEqual(self.tree(), before)

    def test_damaged_backup_touches_nothing(self):
        m = changes.apply(self.scan(), "t", [], ["game.ini::Video::vsync=0"])
        next((storage.home() / "changes" / m["id"] / "files").iterdir()).write_bytes(b"rot")
        now = self.tree()
        with self.assertRaisesRegex(Fail, "damaged"):
            changes.undo(m["id"], force=True)
        self.assertEqual(self.tree(), now)

    def test_uninstalled_game_is_not_brought_back(self):
        m = changes.apply(self.scan(), "t", [], ["game.ini::Video::vsync=0"])
        shutil.rmtree(self.game)
        changes.undo(m["id"])
        self.assertFalse(self.game.exists())

    def test_sealed_snapshot_is_exact_and_small(self):
        (self.game / "unrelated.dll").write_bytes(b"z" * 1000)
        before = self.tree()
        m = changes.snapshot(self.scan(), "installer")
        (self.game / "Some.exe").write_bytes(b"patched!")
        (self.game / "sub").mkdir()
        (self.game / "sub/hook.conf").write_bytes(b"x")
        self.ini.unlink()
        changes.seal(m["id"])
        self.assertEqual(len(list((storage.home() / "changes" / m["id"] / "files").iterdir())), 2)
        (self.game / "slot1.sav").write_bytes(b"precious")
        changes.undo(m["id"])
        self.assertEqual(self.tree(), {**before, "slot1.sav": b"precious"})

    def test_sealed_snapshot_refuses_after_game_update(self):
        m = changes.snapshot(self.scan(), "installer")
        (self.game / "Some.exe").write_bytes(b"patched!")
        changes.seal(m["id"])
        (self.game / "Some.exe").write_bytes(b"version 2")
        with self.assertRaises(Fail):
            changes.undo(m["id"])
        self.assertEqual((self.game / "Some.exe").read_bytes(), b"version 2")


class Epic(Base):
    def test_games_from_the_new_launcher(self):
        self.game.mkdir()
        values = {"DisplayName": "Some Game Enhanced", "InstallLocation": str(self.game)}

        def reg(root, path, name=None):
            if root != "HKEY_CURRENT_USER" or "Uninstall" not in path:
                return None
            return values.get(name) if name else ["Other", "EpicGames-1"]
        with mock.patch.object(games, "_reg", reg), mock.patch.object(games, "steam_roots", lambda: []):
            g = games.find("some game")
        self.assertEqual((g["store"], g["path"]), ("epic", str(self.game)))


@unittest.skipUnless(sys.platform == "win32", "Windows compression")
class Compact(Modded):
    def test_shrinks_and_comes_back(self):
        (self.game / "words.txt").write_bytes(b"the same words again " * 50000)
        (self.game / "packed.pak").write_bytes(random.Random(1).randbytes(1 << 20))
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.game.iterdir()}
        e = compact.estimate(self.scan(), "xpress8k")
        self.assertEqual([Path(p).name for p in e["files"]], ["words.txt"])
        m = compact.apply(self.scan(), "xpress8k")
        self.assertLess(compact.on_disk(self.game / "words.txt"), 500000)
        self.assertEqual({p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.game.iterdir()}, before)
        changes.undo(m["id"])
        self.assertGreaterEqual(compact.on_disk(self.game / "words.txt"), 1050000)
        self.assertEqual({p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.game.iterdir()}, before)
        self.assertEqual(list(storage.home().glob("sample-*")), [])

    def test_directstorage_and_packed_games_are_left_alone(self):
        with self.assertRaisesRegex(Fail, "packed already"):
            compact.apply(self.scan(), "xpress8k")
        (self.game / "words.txt").write_bytes(b"the same words again " * 50000)
        (self.game / "dstorage.dll").write_bytes(b"x")
        with self.assertRaisesRegex(Fail, "DirectStorage"):
            compact.apply(self.scan(), "xpress8k")


class SameSpot(Base):
    def test_repeated_hitches_are_told_from_random_ones(self):
        r = random.Random(3)

        def run(own):
            ft = [r.gauss(20, 1) for _ in range(4000)]
            ft[2000] = 150  # about second 40 in every run
            ft[own] = 120
            return bench.metrics(ft)
        found = bench.repeated([run(500), run(1300), run(3100)])
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]["at"], 40, delta=1)
        self.assertEqual(len(found[0]["ms"]), 3)
        self.assertEqual(bench.repeated([run(500)]), [])

    def test_metro_benchmark_file(self):
        p = self.tmp / "b_res.tmp"
        one = "<_delta_frames>" + "<unsignedInt>20000</unsignedInt>\n" * 200 + "</_delta_frames>"
        p.write_text('<?xml version="1.0"?><benchmark_results_m>' + one * 3 + "</benchmark_results_m>")
        runs = bench.load_all(p)
        self.assertEqual([x["avg_fps"] for x in runs], [50.0] * 3)


class XmlSettings(Base):
    def test_game_profile_roundtrip(self):
        p = self.tmp / "profile.xml"
        original = (b'\xef\xbb\xbf<GamerProfile>\r\n  <RenderProfile Quality="high" MotionBlur="1">\r\n'
                    b'    <quality ShadowQuality="high" />\r\n  </RenderProfile>\r\n</GamerProfile>\r\n')
        p.write_bytes(original)
        game = {"name": "Sample", "path": str(self.tmp), "anticheat": []}
        edits = [f"{p}::RenderProfile::MotionBlur=0", f"{p}::quality::ShadowQuality=low"]
        changes.apply(game, "low", [], edits, dry=True)
        self.assertEqual(p.read_bytes(), original)
        m = changes.apply(game, "low", [], edits)
        self.assertEqual(p.read_bytes(), original.replace(b'Blur="1"', b'Blur="0"').replace(
            b'ShadowQuality="high"', b'ShadowQuality="low"'))
        changes.undo(m["id"])
        self.assertEqual(p.read_bytes(), original)

    def test_xml_fails_closed(self):
        for xml in ("<r>", "<r><x k='1'/><x k='2'/></r>", "<r><x other='1'/></r>",
                    "<r><!-- <x k='2'/> --><x k='1'/></r>", "<r><x k2='0'/></r>"):
            with self.subTest(xml=xml), self.assertRaises(Fail):
                changes.edit_xml(xml, "x", "k", "0")
        self.assertEqual(changes.edit_xml("<x k='1'/>", "x", "k", "0"), "<x k='0'/>")


class Launch(Base):
    def test_minimized_game_has_a_restorable_window(self):
        user = mock.Mock()
        def client_rect(handle, rect):
            if handle == 3:
                rect._obj.r, rect._obj.b = 2560, 1600
            return True

        user.GetClientRect.side_effect = client_rect
        user.IsIconic.side_effect = lambda handle: handle == 2
        windows = [{"h": 1}]
        with mock.patch.multiple(win, _user=lambda: user, pids=lambda _: {7}, windows=lambda _: windows):
            self.assertIsNone(win.main_window("game.exe"))
            windows.append({"h": 2})
            self.assertEqual(win.main_window("game.exe"), 2)
            windows.append({"h": 3})
            self.assertEqual(win.main_window("game.exe"), 3)

    def test_far_cry_renderer_imports(self):
        exe = self.tmp / "FarCry6.exe"
        dll = self.tmp / "FC_m64d3d12.dll"
        game = {"name": "Far Cry 6", "exe": str(exe), "anticheat": []}
        fake_exe(exe, [dll.name])
        fake_exe(dll, ["winmm.dll"], bits=32)
        with self.assertRaises(Fail):
            patch.stand_in(game, None)
        fake_exe(dll, ["winmm.dll"])
        self.assertEqual(patch.stand_in(game, None), ("winmm", 64))
        marker = '#define TENX_D3D12_RENDERER "FC_m64d3d12.dll"'
        self.assertIn(marker, patch.timer_source(game, "winmm", "test"))
        for other in (dict(game, anticheat=["example"]), dict(game, exe="another.exe")):
            self.assertNotIn(marker, patch.timer_source(other, "winmm", "test"))
        with self.assertRaises(Fail):
            patch.stand_in(dict(game, anticheat=["example"]), None)
        (self.tmp / "winmm.dll").touch()
        with self.assertRaises(Fail):
            patch.stand_in(game, None)

    def test_ubisoft_bootstrap_gap(self):
        dog = mock.Mock()
        running = False
        ticks = 0

        def advance(seconds):
            nonlocal ticks, running
            ticks += seconds
            running = ticks >= 25
            dog.problem = "" if running else "farcry6.exe is not running any more."

        def open_store(uri):
            nonlocal running
            running = True

        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(
                os, "startfile", create=True, side_effect=open_store) as startfile, mock.patch.object(
                win, "Watchdog", return_value=dog), mock.patch.object(win, "is_running", side_effect=lambda name: running), \
                mock.patch.object(win, "main_window", return_value=1), mock.patch.object(time, "sleep", advance):
            result = launch.start({"store": "ubisoft", "ubisoft_id": "5266"}, "FarCry6.exe", [], settle=2)
        startfile.assert_called_once_with("uplay://launch/5266/0")
        self.assertFalse(result["problem"])
        self.assertEqual(ticks, 27)

    def test_ubisoft_connect(self):
        game = {"store": "ubisoft", "ubisoft_id": "5266"}
        self.assertEqual(launch.command(game, []), "uplay://launch/5266/0")
        with self.assertRaisesRegex(Fail, "launch options"):
            launch.command(game, ["-benchmark"])
        for uid in (None, "", "5266/1"):
            with self.assertRaisesRegex(Fail, "game ID"):
                launch.command(dict(game, ubisoft_id=uid), [])

    def test_through_the_store(self):
        self.assertIn("apps/ns%3Aitem%3Aapp?action=launch", launch.command({"store": "epic", "epic_id": "ns:item:app"}, []))
        with self.assertRaisesRegex(Fail, "Launch Options"):
            launch.command({"store": "epic", "epic_id": "a"}, ["-benchmark"])
        self.assertEqual(launch.command({"store": "folder", "exe": "x.exe"}, ["-a"]), ["x.exe", "-a"])


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class KeyValueConfig(unittest.TestCase):
    def test_metro_style(self):
        text = "aim_assist 1.\nunbindall\nbind forward kW\nr_quality_level 4\n"
        self.assertEqual(changes.edit_ini(text, "", "r_quality_level", "3"), text.replace("level 4", "level 3"))
        self.assertEqual(changes.edit_ini(text, "", "r_fur", "0"), text + "r_fur 0\n")
        self.assertEqual(changes.edit_ini("a=1\n", "", "b", "2"), "a=1\nb=2\n")
        self.assertEqual(changes.edit_ini("", "", "b", "2"), "b=2\n")


class EngineWork(Base):
    """Find a slow function and a hitch in a real program without symbols, then cure the hitch with a built patch."""

    def test_profile_then_patch(self):
        toy = patch.TEMPLATES / "toy"
        self.game.mkdir()
        try:
            patch.build("nothing")
        except Fail:
            pass
        where = Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft Visual Studio/Installer/vswhere.exe"
        vs = subprocess.run([str(where), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property",
                             "installationPath"], capture_output=True, text=True).stdout.strip() if where.is_file() else ""
        if not vs:
            self.skipTest("no C compiler")
        bat = self.game / "b.cmd"
        bat.write_text(f'@call "{vs}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n@cl /nologo /O2 /MT /LD "{toy / "engine.c"}" /Fe:engine.dll\n'
                       f'@cl /nologo /O2 /MT /Zi /D_CRT_SECURE_NO_WARNINGS "{toy / "game.c"}" engine.lib /Fe:toygame.exe /link /DEBUG /OPT:REF\n')
        r = subprocess.run(["cmd", "/c", str(bat)], cwd=self.game, capture_output=True, text=True)
        exe = self.game / "toygame.exe"
        self.assertTrue(exe.is_file(), r.stdout + r.stderr)

        game = subprocess.Popen([str(exe), "3000"], stdout=subprocess.DEVNULL, cwd=self.game)
        try:
            time.sleep(0.5)
            code, out, err = cli("profile", str(self.game), "--process", "toygame.exe", "--seconds", "6", "--json")
        finally:
            game.kill()
            game.wait()
        self.assertEqual(code, 0, err + out)
        self.assertEqual(json.loads(out)["symbols"], ["toygame.exe"])
        t = json.loads(out)["threads"][0]
        self.assertEqual(t["self"][0][0], "toygame.exe!burn", t)
        total = dict(map(tuple, t["total"]))  # the stack was unwound: frame() holds the time of what it calls
        self.assertGreaterEqual(total["toygame.exe!frame"], total["toygame.exe!burn"] + total["engine.dll!load_fur"] - 0.02)
        hitch = next(s for s in t["stuck"] if s["ms"] > 100)
        self.assertEqual((hitch["function"], hitch["called_by"][0]), ("engine.dll!load_fur", "toygame.exe!frame"), t)

        scanned = self.scan(exe=str(exe))
        scanned["exe"], scanned["anticheat"] = str(exe), []
        folder = patch.new(scanned, "fur-fix")
        src = (folder / "patch.c").read_text("utf-8")
        src = src.replace("static void install(void) {", """typedef int (*Fur)(int); static Fur real_fur;
static int my_fur(int i) { return on("fur") ? i : real_fur(i); }
static void install(void) {""")
        src = src.replace("    (void)game;\n", """    real_fur = (Fur)hook_import(game, "engine.dll", "load_fur", my_fur);
    say("fur: %s", real_fur ? "active" : "NOT active");\n""")
        (folder / "patch.c").write_text(src, "utf-8")
        (folder / "fur-fix.ini").write_text("[patches]\nfur=1\n")
        b = patch.build("fur-fix")

        def worst():
            text = subprocess.run([str(exe), "300"], capture_output=True, text=True, cwd=self.game, timeout=60).stdout.split()[1:]
            return sorted(map(float, text))[-2]
        self.assertGreater(worst(), 100)
        m = changes.apply(scanned, "fur-fix", [b["dll"], b["ini"]], [], leaves=["fur-fix.log"])
        self.assertLess(worst(), 100)
        self.assertIn("fur: active", (self.game / "fur-fix.log").read_text())
        changes.undo(m["id"])
        self.assertGreater(worst(), 100)
        self.assertFalse((self.game / "fur-fix.log").exists())

    def test_32_bit_code_ends_at_its_return(self):
        code = bytes.fromhex("5589e58b45085dc3") + b"\xcc" * 8 + b"\x55" * 6000
        m = mock.Mock(spec=profile.Module, base=0x400000)
        m.read.side_effect = lambda at, n: code[at - 0x400000:][:n]
        self.assertEqual(profile.Module.guess(m, 0), (0, 8))
        try:
            import capstone  # noqa: F401
        except ImportError:
            self.skipTest("no capstone")
        r = {"functions": {"a.exe!f": {"code": code[:8].hex(), "rva": 0, "size": 8, "bits": 32, "hits": {"0x3": 5}}}}
        self.assertIn("mov eax, dword ptr [ebp + 8]", profile.disassemble(r, "f"))

    def test_refused_with_anticheat(self):
        with self.assertRaisesRegex(Fail, "banned"):
            patch.new({"anticheat": ["BattlEye"], "name": "X"}, "abc")


def runs(game, label, fps_list, **more):
    for f in fps_list:
        bench.save(game, label, {"avg_fps": f, "low1_fps": f / 2, "low01_fps": f / 3, "hitches_per_min": 0, "limit": "gpu", "spots": [], "cap": None}, "s", **more)


class Books(Base):
    """The goal, the price list, and whether it is allowed to stop."""

    def setUp(self):
        super().setUp()
        fake_exe(self.game / "Some.exe", ["d3d12.dll"])
        self.name = "Some Game"
        cli("goal", str(self.game), "--complaint", "slow", "--fps", "120")
        self.price("gpu", ["shadows=4", "fog=2", "tiny=0.01"])
        self.price("cpu", ["sort=3", "ai=1"])
        ledger.hunted(self.name, [], True)
        runs(self.name, "baseline", [60, 61, 62])

    def price(self, which, steps):
        ledger.price_by_hand(self.name, which, 60, steps, "test")

    def lab_try(self, verdict, gain, free=False, **more):
        lab.folder(self.name).mkdir(parents=True, exist_ok=True)
        p = lab.folder(self.name) / "state.json"
        s = json.loads(p.read_text()) if p.is_file() else {"game": self.name, "tries": [], "change": None}
        s["tries"].append({"id": len(s["tries"]) + 1, "verdict": verdict, "gain": gain, "free": free, "what": "idea", **more})
        p.write_text(json.dumps(s))
        return f"lab:{len(s['tries'])}"

    def check(self):
        return ledger.quit_check(self.name, True)

    def test_no_stopping_before_the_dear_steps_are_dealt_with(self):
        r = self.check()
        self.assertFalse(r["ok"])
        self.assertEqual([x.split(": ")[0].split()[-1] for x in r["open"]], ["shadows", "fog"])  # the limit is the graphics card, and "tiny" is too small
        ledger.tried(self.name, "shadows", "", self.lab_try("nothing", 0.001, True))
        self.assertEqual(len(self.check()["open"]), 1)  # free would give nothing: done with it
        ledger.tried(self.name, "fog", "reuse", self.lab_try("nothing", 0.0))
        ledger.tried(self.name, "fog", "half-rate", self.lab_try("slower", -0.02))
        self.assertIn("nobody tried to replace it whole", self.check()["open"][0])  # two trims are not enough for one of the dearest steps
        ledger.tried(self.name, "fog", "replace", self.lab_try("nothing", 0.0))
        self.assertTrue(self.check()["ok"])
        self.assertEqual(cli("report", str(self.game))[0], 0)

    def test_a_number_that_was_there_already_is_no_result(self):
        ledger.set_goal(self.name, "10x", "slow", None, False, 55)
        r = self.check()
        self.assertFalse(r["ok"])
        self.assertIn("were there before anything was done", " ".join(r["done"]))
        self.assertNotIn("Target reached", " ".join(r["done"]))

    def test_ideas_only_the_lab_knows_are_counted(self):
        self.lab_try("faster", 0.1, at="2999-01-01 00:00")
        self.lab_try("never run", 0.0, at="2999-01-01 00:00")
        self.assertIn("1 ideas measured (1 of them not in the books", ledger.status(self.name))
        ledger.tried(self.name, "fog", "reuse", "lab:1")
        self.assertNotIn("not in the books", ledger.status(self.name))

    def test_a_lab_win_is_not_a_proof(self):
        ledger.tried(self.name, "shadows", "", self.lab_try("nothing", 0.0, True))
        ledger.tried(self.name, "fog", "reuse", self.lab_try("faster", 0.1))
        self.assertIn("not proven", " ".join(self.check()["open"]))
        runs(self.name, "fog-on", [61, 60, 62])
        ledger.tried(self.name, "fog", "reuse", "bench:baseline:fog-on")  # 3 runs say: nothing. That overrules the lab
        self.assertIn("1 trimmed, nothing gained", " ".join(self.check()["open"]))

    def test_a_small_win_that_is_gone_at_the_second_look(self):
        ledger.tried(self.name, "fog", "no-wait", self.lab_try("faster", 0.01))
        self.assertTrue(any("not proven" in x for x in ledger.quit_check(self.name, True)["open"]))
        ledger.tried(self.name, "fog", "no-wait", self.lab_try("nothing", 0.002))
        self.assertFalse(any("not proven" in x for x in ledger.quit_check(self.name, True)["open"]))
        self.assertFalse(ledger.closed(ledger.read(self.name), "fog")[0])

    def test_a_win_makes_the_price_list_old(self):
        for s in ("shadows", "fog"):
            ledger.tried(self.name, s, "", self.lab_try("nothing", 0.0, True))
        runs(self.name, "won", [80, 81, 82])
        ledger.tried(self.name, "fog", "cache", "bench:baseline:won")
        self.assertIn("older than the last win", " ".join(self.check()["open"]))

    def test_words_are_no_proof(self):
        for proof in ("it felt faster", "lab:99", "bench:baseline:nope", "none:there is nothing to do here"):
            with self.assertRaises(Fail):
                ledger.tried(self.name, "fog", "reuse", proof)
        with self.assertRaisesRegex(Fail, "no answer"):
            ledger.tried(self.name, "fog", "reuse", self.lab_try("too noisy", 0.1))

    def test_target_reached_but_not_with_hitches_a_foreign_benchmark_or_a_trade(self):
        runs(self.name, "low", [150, 151, 152], trade=True)
        self.assertEqual(ledger.best(self.name)[0], 61)
        runs(self.name, "bench", [130, 131, 132], built_in=True)
        self.assertIn("built-in benchmark", " ".join(self.check()["open"]))
        runs(self.name, "real", [100, 101, 102])
        self.assertIn("NOT THE SAME", cli("bench", "same", str(self.game), "bench", "real")[1])
        self.assertIn("does not work like", " ".join(self.check()["open"]))
        runs(self.name, "final", [140, 141, 142])
        self.assertTrue(self.check()["ok"])
        for f in (150, 151, 152):
            bench.save(self.name, "hitchy", {"avg_fps": f, "low1_fps": 9, "low01_fps": 9, "hitches_per_min": 9, "limit": "gpu", "spots": [[12.0, 100, 7]], "cap": None}, "s")
        self.assertIn("Same-spot hitches", " ".join(self.check()["open"]))

    def test_trades_are_locked_until_then(self):
        args = ("apply", str(self.game), "--name", "low", "--ini", "game.ini::Video::shadows=0")
        self.assertIn("change the picture", cli(*args)[2])
        self.assertIn("locked", cli(*args, "--trade", "no shadows")[2])
        self.assertIn("locked", cli("apply", str(self.game), "--name", "fg", "--ini", "game.ini::Video::FrameGen=1", "--same-picture")[2])
        self.assertEqual(changes.history(), [])
        self.assertEqual(cli(*args, "--trade", "no shadows", "--user-asked", "turn shadows off please")[0], 0)
        self.assertEqual(changes.history()[0]["trade"], "no shadows")
        ledger.stop(self.name, "that is enough")
        self.assertTrue(self.check()["ok"])
        self.assertIn("that is enough", cli("report", str(self.game))[1])

    def test_a_proven_trade_is_reported_as_one(self):
        runs(self.name, "low-on", [130, 131, 132], trade=True)
        t = ledger.tried(self.name, "fog", "half-rate", "bench:baseline:low-on")
        self.assertTrue(t["trade"])
        self.assertFalse(self.check()["ok"])  # above the target, but not for free
        ledger.stop(self.name, "stop")
        text = cli("report", str(self.game))[1]
        self.assertIn("+115%, proven", text.split("## Trades")[1])
        self.assertIn("- none", text.split("## Proven")[1].split("##")[0])

    def test_a_label_belongs_to_one_set_of_changes(self):
        runs(self.name, "x", [60], installed=["a"])
        with self.assertRaisesRegex(Fail, "new label"):
            runs(self.name, "x", [60], installed=["a", "b"])
        runs(self.name, "y", [70, 71, 72], installed=["a", "b", "c"])
        runs(self.name, "x", [60, 61], installed=["a"])
        self.assertIn("More than one change", " ".join(bench.compare(self.name, "x", "y")["notes"]))

    def test_the_user_hears_something(self):
        self.assertIsNone(ledger.due())
        b = ledger.read(self.name)
        b["said"] -= 700
        ledger.write(b)
        self.assertIn("STATUS DUE", cli("games")[2])
        said = cli("status", str(self.game), "--next", "the fog")[1]
        self.assertIn("1.00x of 10x", said)  # the whole goal and the milestone, never only one of them
        self.assertIn("610 fps; the user's number: 120 fps", said)
        self.assertIsNone(ledger.due())

    def test_no_start_before_the_user_was_told(self):
        with mock.patch.object(launch, "start") as start:
            code, _, err = cli("launch", str(self.game))
            self.assertEqual((code, start.called), (1, False))
            self.assertIn("Tell the user first", err)
            start.return_value = {"exe": "Some.exe", "through": "folder", "problem": "", "seconds": 30}
            self.assertEqual(cli("launch", str(self.game), "--told", "It takes two minutes, please stand still")[0], 0)
        self.assertEqual(ledger.read(self.name)["launches"], 1)

    def test_a_full_screen_is_a_milestone_not_the_end(self):
        b = ledger.read(self.name)
        b["goal"]["asked"] = None  # nobody named a number: 120 is only what the screen can show
        ledger.write(b)
        runs(self.name, "won", [130, 131, 132])
        r = self.check()
        self.assertFalse(r["ok"])
        self.assertIn("MILESTONE", r["done"][0])
        self.assertIn("2.15x of 10x", r["progress"])
        runs(self.name, "dream", [620, 621, 622])
        self.assertIn("Target reached", " ".join(self.check()["done"]))

    def test_an_easier_place_is_not_a_win(self):
        for f in (150, 151, 152):
            bench.save(self.name, "indoors", {"avg_fps": f, "low1_fps": f, "low01_fps": f, "hitches_per_min": 0, "limit": "gpu", "spots": [], "cap": None}, "indoors")
        r = self.check()
        self.assertFalse(r["ok"])
        self.assertIn("another spot", r["open"][0])
        self.assertIn("1.00x", r["progress"])

    def test_a_joint_proof_is_not_a_gain_of_each(self):
        runs(self.name, "set-off", [60, 61, 62], installed=["lab"])
        runs(self.name, "set-on", [70, 71, 72], installed=["lab", "p fog 0 1 (build a)", "p shadows 0 1 (build a)"])
        with self.assertRaisesRegex(Fail, "2 changes at once"):
            ledger.tried(self.name, "fog", "skip-hidden", "bench:set-off:set-on")
        self.lab_try("faster", 0.01, step="fog", cure="skip-hidden")
        t = ledger.tried(self.name, "fog", "skip-hidden", "bench:set-off:set-on")
        self.assertEqual((t["own"], t["together"]), (0.01, 2))
        ok, why = ledger.closed(ledger.read(self.name), "fog")
        self.assertFalse(ok)  # 1% of 16.7 ms is little of a step that costs 2 ms
        self.assertIn("92% of its cost is still there", why)
        ledger.stop(self.name, "stop")
        self.assertIn("together +16% (2 changes in one proof)", cli("report", str(self.game))[1])

    def test_a_newer_price_list_says_if_a_step_is_cured(self):
        ledger.tried(self.name, "fog", "cache", self.lab_try("faster", 0.02))
        self.assertFalse(ledger.closed(ledger.read(self.name), "fog")[0])
        self.price("gpu", ["shadows=4", "fog=0.6"])
        self.assertTrue(ledger.closed(ledger.read(self.name), "fog")[0])

    def test_a_part_left_out_says_nothing_about_the_step(self):
        ledger.tried(self.name, "fog", "", self.lab_try("nothing", 0.0, True, flipped=["p no_far_fog 0 1"]))
        self.assertIn("only parts of it", ledger.closed(ledger.read(self.name), "fog")[1])
        ledger.tried(self.name, "fog", "", self.lab_try("nothing", 0.0, True, flipped=["s fog"]))
        self.assertTrue(ledger.closed(ledger.read(self.name), "fog")[0])

    def test_the_two_sides_are_never_put_in_one_order(self):
        # The two recordings can otherwise have identical mtimes on a coarse filesystem.
        older = time.time() - 10
        os.utime(bench.runs_dir(self.name) / "baseline.json", (older, older))
        for f in (60, 61, 62):
            bench.save(self.name, "later", {"avg_fps": f, "low1_fps": f, "low01_fps": f, "hitches_per_min": 0, "limit": "unknown", "spots": [], "cap": None}, "s")
        self.price("cpu", ["a=9", "b=8", "c=7", "d=6"])  # all threads together: sums that no frame ever waits for
        self.assertEqual([x["step"] for x in ledger.dear(ledger.read(self.name))], ["shadows", "a", "fog", "b", "c"])
        b = ledger.read(self.name)
        b["prices"]["gpu"]["busy"] = 0.97
        self.assertEqual([x["step"] for x in ledger.dear(b)], ["shadows", "fog"])

    def test_work_spread_over_threads_costs_what_one_thread_needs(self):
        p = {"costs": [["g.exe!wide", 1.6], ["g.exe!narrow", 0.5]], "threads": [{"self": [["g.exe!wide", 0.2], ["g.exe!narrow", 0.5]]}] + [{"self": [["g.exe!wide", 0.2]]}] * 7}
        ledger.price_cpu(self.name, p, "x", 100)
        self.assertEqual([(s["step"], s["ms"], s["wall"]) for s in ledger.read(self.name)["prices"]["cpu"]["steps"]], [("g.exe!wide", 16.0, 2.0), ("g.exe!narrow", 5.0, 5.0)])

    def test_the_one_broken_thing_must_be_looked_for(self):
        b = ledger.read(self.name)
        del b["hunt"]
        ledger.write(b)
        self.assertIn("fps hunt", " ".join(self.check()["open"]))
        fake_exe(self.game / "PhysXLoader.dll")
        path = bench.runs_dir(self.name) / "profile-city.json"
        one = {"id": 1, "name": "main", "cpu": 0.97, "waiting": 0.0, "self": [["PhysXCore.dll+0x10", 0.6], ["ntdll.dll!RtlEnterCriticalSection", 0.1]], "total": [["Some.exe!simulate", 0.7]], "waits": [], "stuck": []}
        path.write_text(json.dumps({"exe": "Some.exe", "threads": [one, {**one, "id": 2, "cpu": 0.1, "self": []}], "costs": [], "tree": []}))
        code, out, err = cli("hunt", str(self.game))
        self.assertEqual(code, 0, err)
        strong = {x["id"] for x in ledger.read(self.name)["hunt"]["leads"] if x["strong"]}
        self.assertEqual(strong, {"one thread does it all", "physxcore.dll", "locks and memory", "physxloader.dll"})
        self.assertIn("hunt: physxloader.dll", " ".join(self.check()["open"]))
        with self.assertRaisesRegex(Fail, "real sentence"):
            ledger.tried(self.name, "hunt: physxloader", "", "none:nothing there")
        ledger.tried(self.name, "hunt: physxloader", "", "none:effects are off in this game's settings, and the dll is never loaded in the profile")
        self.assertNotIn("hunt: physxloader.dll", " ".join(self.check()["open"]))
        ledger.stop(self.name, "stop")
        self.assertIn("dropped after a look", cli("report", str(self.game))[1])

    def test_a_winner_that_never_ran_is_no_result(self):
        runs(self.name, "x-off", [60, 61, 62], installed=["lab"])
        runs(self.name, "x-on", [170, 171, 172], installed=["lab", "p x 0 1 (build a)"])
        ledger.tried(self.name, "fog", "replace", "bench:x-off:x-on")
        self.assertIn("not in the user's game yet", " ".join(self.check()["open"]))
        dll, base = self.tmp / "winmm.dll", self.game
        dll.write_bytes(b"MZ")
        scanned = {**self.scan(), "anticheat": []}
        changes.apply(scanned, "x-fix", [str(dll)], [], leaves=["x-fix.log"])
        self.assertIn("has not run with it once", " ".join(self.check()["open"]))
        log = base / "x-fix.log"
        later = time.time() + 10  # simulate a launch after installation even on a coarse filesystem
        log.write_text("x: NOT active, the code is not what was expected")
        os.utime(log, (later, later))
        self.assertIn("NOT active", " ".join(self.check()["open"]))
        log.write_text("x: active")
        os.utime(log, (later + 1, later + 1))
        self.assertTrue(self.check()["ok"], self.check())

    def test_the_first_idea_must_not_wait(self):
        b = ledger.read(self.name)
        b["goal"]["since"] -= 1000
        ledger.write(b)
        self.assertIn("FIRST IDEA OVERDUE", cli("games")[2])
        ledger.tried(self.name, "fog", "reuse", self.lab_try("nothing", 0.0))
        self.assertIsNone(ledger.due())

    def queue(self):
        lab.keep(self.name, {"game": self.name, "exe": "Some.exe", "bits": 64, "timer": True, "tries": [], "change": None, "set": {}}) if not self.lab_try("nothing", 0.0) else None
        s = json.loads((lab.folder(self.name) / "state.json").read_text())
        lab.keep(self.name, {**s, "exe": "Some.exe", "bits": 64, "timer": True, "set": {}, "tries": []})
        (lab.folder(self.name) / "patch.c").write_text('on("a"); on("b"); on("c");')

    def test_the_queue_tests_the_most_promising_first_and_survives_a_crash(self):
        self.queue()
        g = str(self.game)
        for args in (["small", "--worth", "2", "--flip", "a"], ["may crash", "--worth", "50", "--flip", "b", "--risky"], ["big", "--worth", "30", "--step", "fog", "--cure", "replace", "--flip", "c", "--by", "helper 2"], ["only words", "--worth", "90"]):
            self.assertEqual(cli("lab", "add", g, *args)[0], 0)
        self.assertEqual([q["what"] for q in lab.waiting(self.name)], ["big", "small", "only words", "may crash"])
        self.assertIn("ideas wait in the queue", " ".join(self.check()["open"]))
        ran, alive = [], [True]

        def attempt(game, what, seconds, step, cure, free, tell, focus, **wish):
            ran.append(what)
            if what == "may crash":
                alive[0] = False
                raise Fail("STOPPED EARLY. Some.exe is not running any more.")
            s = lab.state(game)
            r = {"id": len(s["tries"]) + 1, "what": what, "step": step, "cure": cure, "free": free, "verdict": "nothing", "gain": 0.0, "flipped": [], "notes": []}
            lab.keep(game, {**s, "tries": [*s["tries"], r]})
            return r
        with mock.patch.object(lab, "attempt", attempt), mock.patch.object(win, "pids", side_effect=lambda exe: {1} if alive[0] else set()):
            out = cli("lab", "run", g)[1]
            self.assertEqual(ran, ["big", "small", "may crash"])
            self.assertIn("THE GAME CLOSED", out)
            self.assertIn("In the books for: fog", out)
            alive[0] = True
            cli("lab", "run", g)  # once more, and it is out
        q = {x["what"]: x for x in lab.state(self.name)["queue"]}
        self.assertEqual((q["may crash"]["state"], q["big"]["state"], q["only words"]["state"]), ("crashes the game", "done", "waiting"))
        self.assertEqual(cli("lab", "drop", g, str(q["only words"]["id"]), "--why", "no")[0], 1)
        self.assertEqual(cli("lab", "drop", g, str(q["only words"]["id"]), "--why", "the game has no such effect at all")[0], 0)
        self.assertEqual(lab.waiting(self.name), [])

    def test_no_cure_for_a_step_that_is_worth_nothing(self):
        self.queue()
        lab.add(self.name, "fog cheaper", "fog", "reuse", worth=20, flips=["a"])
        s = lab.state(self.name)
        lab.keep(self.name, {**s, "tries": [{"id": 1, "step": "fog", "free": True, "verdict": "nothing", "gain": 0.0, "flipped": ["s fog"]}]})
        with mock.patch.object(lab, "attempt", side_effect=AssertionError("not to be run")):
            self.assertIn("skipped", cli("lab", "run", str(self.game))[1])
        with self.assertRaisesRegex(Fail, "Try 1 was exactly this"):
            lab.add(self.name, "fog free again", "fog", free=True, skip=["fog"])

    def test_asking_what_is_held_does_not_let_go_of_it(self):
        self.queue()
        lab.keep(self.name, {**lab.state(self.name), "set": {"a": "1"}, "hold": {"0x10": "f 0.001"}})
        self.assertIn("a=1, 0x10 at 0.001", cli("lab", "set", str(self.game))[1])
        self.assertEqual(lab.holds(lab.state(self.name)), ["m 0x10 f 0.001"])

    def test_with_anticheat_the_work_is_around_the_game(self):
        ledger.set_goal(self.name, "10x", None, 120, True)
        r = ledger.quit_check(self.name, False, ledger.CAREFUL)
        self.assertEqual(len(r["open"]), 3)
        for x in ledger.CAREFUL:
            ledger.tried(self.name, x, "", "none:looked, and all of it is as it should be")
        self.assertTrue(ledger.quit_check(self.name, False, ledger.CAREFUL)["ok"])


class WholeFunction(unittest.TestCase):
    def test_a_function_in_chained_pieces_is_shown_whole(self):
        from tenx.profile import Module
        m = Module("a.exe", 0, 0x1000, lambda *_: b"")
        m.bits, m._funcs = 64, [(0x100, 0x148, 1), (0x148, 0x300, 2), (0x300, 0x320, 3), (0x340, 0x360, 1)]
        m._unwind = {1: (0, 0, 0, [], (), None), 2: (0, 0, 0, [], (), (0x100, 0x148, 1)), 3: (0, 0, 0, [], (), (0x148, 0x300, 2))}
        self.assertEqual(m.whole(0x100), (0x100, 0x320))
        self.assertEqual(m.whole(0x340), (0x340, 0x360))


class HiddenSettings(Base):
    def test_names_in_the_exe_are_found_with_their_table(self):
        text = b"\0" * 8 + b"r_shadow_dist\0plain\0" + "r.FogDensity".encode("utf-16-le") + b"\0\0"
        table = (0x140000000 + 0x1008).to_bytes(8, "little") + b"\0" * 24
        parts = {0x1000: text.ljust(64, b"\0"), 0x2000: table}
        m = mock.Mock(bits=64)
        with mock.patch.object(live, "sections", return_value=[(".rdata", 0x1000, 64, 0x40000000), (".data", 0x2000, 32, 0xC0000000)]), \
                mock.patch.object(live, "_bytes", side_effect=lambda _, a, n: parts[a]), mock.patch.object(live, "linked", return_value=0x140000000):
            self.assertEqual(live.settings(m), [{"name": "r_shadow_dist", "table": 0x2000}, {"name": "r.FogDensity", "table": None}])
            self.assertEqual([x["name"] for x in live.settings(m, "r.")], ["r.FogDensity"])


class Stops(unittest.TestCase):
    """The whole computer stops: a hitch that is not the game's."""

    def test_a_stop_is_what_every_clock_misses(self):
        one, two = [(1.0, 1.006), (3.0, 3.02), (6.2, 6.21)], [(1.001, 1.007), (4.0, 4.03), (6.2, 6.211)]
        self.assertEqual([round(a, 3) for a, _ in sensors.together([one, two])], [1.001, 6.2])

    def test_the_program_at_work_is_named(self):
        events, rows, poll, game = [5.0, 10.0, 15.0], [], 0, 0
        for i in range(2000):
            t = i / 100
            game += 1000
            poll += 5000 if any(abs(t - e) < 0.02 for e in events) else 1
            rows.append((t, {(7, "SysInfoCap.exe"): poll, (8, "game.exe"): game, (0, "idle"): poll}))
        self.assertEqual([p["program"] for p in sensors.at_work(rows, events)], ["SysInfoCap.exe"])
        said = sensors.describe_stops({"seconds": 20, "stops": [{"at": 5, "ms": 11}], "events": 3, "every": 5.0, "programs": sensors.at_work(rows, events)})
        self.assertIn("every 5 s", said)
        self.assertIn("SysInfoCap.exe", said)


class Lab(Base):
    def rows(self, a, b, n=20, number=3, build="abc", noise=0.0):
        r = random.Random(2)
        side = lambda i: (i % 2) ^ (i // 2 % 2)  # noqa: E731  A B B A
        return [["B", str(number), build, str(side(i)), "32", str(32 * (b if side(i) else a) * (1 + r.gauss(0, noise))), "20"] for i in range(n)]

    def verdict(self, *a, **k):
        return lab.judge(lab.blocks(self.rows(*a, **k), 3, "abc"), 2)[1]

    def test_judge(self):
        self.assertEqual((self.verdict(10, 8, noise=0.02)["verdict"], round(self.verdict(10, 8)["gain"], 2)), ("faster", 0.25))
        self.assertEqual(self.verdict(8, 10, noise=0.02)["verdict"], "slower")
        self.assertEqual(self.verdict(10, 10, noise=0.004, n=60)["verdict"], "nothing")
        self.assertEqual(self.verdict(10, 9.9, noise=0.2)["verdict"], "too noisy")
        self.assertEqual(self.verdict(10, 8, n=6)["verdict"], "too short")

    def test_a_drift_does_not_win(self):
        rows = [["B", "3", "abc", str((i % 2) ^ (i // 2 % 2)), "32", str(320 * (1 + i * 0.004)), "20"] for i in range(60)]  # a laptop that heats up
        self.assertNotIn(lab.judge(lab.blocks(rows, 3, "abc"), 2)[1]["verdict"], ("faster", "slower"))

    def test_results_of_another_build_or_try_never_count(self):
        rows = self.rows(10, 5, number=2) + self.rows(10, 5, build="old") + self.rows(10, 10)
        self.assertEqual(len(lab.blocks(rows, 3, "abc")), 20)

    def test_wishes(self):
        (self.tmp / "patch.c").write_text('if (on("fog")) x();')
        items, sides, keys = lab.wishes(self.tmp, flips=["fog=0,1,2"], mem=["0x10:f=25,12.5"], code=["engine.dll+0x20=C3"], skip=["4096x4096"])
        self.assertEqual((items, sides, keys), (["p fog 0 1 2", "m 0x10 f 25 12.5", "c engine.dll+0x20 - C3", "s 4096x4096"], 3, ["fog"]))
        for bad in ({"flips": ["fgo"]}, {"mem": ["0x10=3"]}, {"code": ["0x10=C"]}, {}):
            with self.assertRaises(Fail):
                lab.wishes(self.tmp, **bad)

    def test_leaving_work_out_is_never_a_win(self):
        with mock.patch.object(lab, "state", return_value={"game": "g", "exe": "x.exe", "bits": 64, "timer": True, "set": {}}), mock.patch.object(lab, "connect"):
            for wish in ({"skip": ["4096x4096"]}, {"code": ["0x10=C3"]}):
                with self.assertRaisesRegex(Fail, "not a cure"):
                    lab.prove("g", "x", 3, 1, [], "s", **wish)

    def test_refused_with_anticheat(self):
        fake_exe(self.game / "Some.exe", ["d3d12.dll"])
        (self.game / "BattlEye").mkdir()
        fake_exe(self.game / "BattlEye/BEClient_x64.dll")
        cli("goal", str(self.game))
        for args in (("lab", "new"), ("live", "--text", "fov"), ("code", "0x1000")):
            code, _, err = cli(args[0], *([args[1], str(self.game)] if args[0] == "lab" else [str(self.game), *args[1:]]))
            self.assertEqual((code, "BattlEye" in err), (1, True), args)
        self.assertEqual(changes.history(), [])

    def test_the_real_size_is_read_from_the_graphics_steps(self):
        steps = [{"step": "draw into 4096x4096, depth only", "ms": [3.0]}, {"step": "draw into 1485x835, 5 targets", "ms": [2.0]}, {"step": "draw into 2560x1440, 1 target", "ms": [1.0]}]
        self.assertEqual(gpu.drawn_at({"steps": steps}), "1485x835")

    def test_one_frame_in_order_shows_who_waits_for_whom(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "gpu-steps.txt"
            f.write_text("K 0 0 draw|a|100x50 targets4 fmt28 depth40\nK 1 1 compute|trace|\nK 2 0 compute|resolve|\n"
                         "Q 7 0 1000.0 2000.0 0 5 90\nQ 7 1 3000.0 1500.0 1 1 0\nQ 7 0 4510.0 500.0 2 1 0\nQ 7 0 half", "utf-8")
            r = gpu.frame(str(f))
        self.assertEqual([(x["queue"], x["at"], x["ms"], x["step"]) for x in r["steps"]],
                         [("graphics", 0.0, 2.0, "draw into 100x50, 4 targets"), ("graphics", 2.0, 1.51, ""),
                          ("compute", 2.0, 1.5, "compute trace"), ("graphics", 3.51, 0.5, "compute resolve")])
        self.assertEqual(next(x["waited_for"] for x in r["steps"] if not x["step"]), "compute trace")
        self.assertIn("stood still for 1.51 ms", gpu.describe_frame(r))

    def test_a_step_of_a_side_without_frames_is_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "gpu-steps.txt"
            f.write_text("K 0 0 draw|a|100x50 targets4 fmt28 depth40\nX 5\nS 1.0 10 20000 0 0 0 1 100000\nT 0 300 1 1 0 0\nT 0 20000 10 10 0 1\n", "utf-8")
            r = gpu.read(str(f), trial=5)
        self.assertEqual([x["side"] for x in r["sides"]], ["B"])
        self.assertEqual(r["steps"][0]["ms"], [2.0])

    def test_a_step_is_left_out_by_its_name_in_the_price_list(self):
        for said, meant in (("draw into 1472x832, 4 targets", "1472x832,4targets"), ("4096x4096, depth only", "4096x4096,depthonly"), ("compute fog_cs", "fog_cs")):
            self.assertEqual(lab.wishes(Path("x"), skip=[said])[0], [f"s {meant}"])

    def test_the_parts_of_a_shadow_map_are_one_step(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "gpu-steps.txt"
            f.write_text("K 0 0 draw|a|4096x4096 targets0 fmt0 depth40 at 0,0 1408x1500\nK 1 0 draw|a|4096x4096 targets0 fmt0 depth40 at 0,2098 1408x1500\n"
                         "K 2 0 draw|a|4096x4096 targets0 fmt0 depth40 at 0,2101 1408x1500\nS 1.0 10 20000 0 0 0 0 100000\nT 0 10000 10 10 0 0\nT 1 6000 6 6 0 0\n"
                         "T 2 4000 4 4 0 0\n", "utf-8")
            r = gpu.read(str(f))
        self.assertEqual([(x["step"], x["ms"]) for x in r["steps"]], [("draw into 4096x4096, depth only", [2.0])])

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_everything_compiles_without_warnings(self):
        try:
            patch.compiler(64)
        except Fail:
            self.skipTest("no C compiler")
        fake_exe(self.game / "Some.exe", ["d3d12.dll"])
        for bits in (64, 32):
            for timer in ("d3d12", "d3d11", "") if bits == 64 else ("d3d11", ""):
                scanned = {"name": "Some Game", "exe": str(self.game / "Some.exe"), "anticheat": [], "apis": ["d3d12"]}
                where = self.tmp / f"{bits}{timer}"
                self.assertTrue(lab._loader(where, scanned, "winmm", bits, timer).is_file())
        for name, exe in patch.ready().items():
            if ready.about(name)["door"]:
                continue
            fake_exe(self.game / exe, ["winmm.dll"])
            patch.new({**self.scan(), "anticheat": [], "bits": 64, "exe": str(self.game / exe)}, "t-" + name[:20], "winmm", name)
            self.assertEqual(len(patch.build("t-" + name[:20])["build"]), 8)

    @unittest.skipUnless(sys.platform == "win32" and not os.environ.get("CI"), "needs a desktop")
    def test_on_pretend_games(self):
        try:
            patch.compiler(64)
        except Fail:
            self.skipTest("no C compiler")
        r = lab.selftest()
        self.assertTrue(r["ok"], r)
        self.assertEqual(changes.history(), [])
        self.assertEqual([p.name for p in (storage.home() / "lab").iterdir()], ["selftest.json"])


@unittest.skipUnless(sys.platform == "win32" and not os.environ.get("CI"), "needs a desktop")
class Running(Base):
    """A real program: its window, its memory, its code, and its crash."""

    def test_look_inside_and_crash(self):
        self.game.mkdir()
        shutil.copyfile(patch.TEMPLATES / "toy/frames.c", self.game / "frames.c")
        try:
            exe = patch.cl(self.game, "frames.c", "tenxframes.exe", 64, dll=False, libs=("user32.lib", "gdi32.lib", "winmm.lib"))
        except Fail:
            self.skipTest("no C compiler")
        game = subprocess.Popen([str(exe), "none", "8", "crash"], cwd=self.game, stdout=subprocess.DEVNULL)
        try:
            time.sleep(1)
            self.assertTrue(win.is_running("tenxframes.exe"))
            main, _, p = live.open_game("tenxframes.exe", str(exe))
            at = lab._export(exe, "quality")
            self.assertEqual(live.peek(p, main, [f"{at:#x}:f"])[0]["value"], 4.0)
            self.assertIn(at, live.search(p, main, 4.0, "f", "toy", False))
            self.assertIn("detour(", live.code(main, lab._export(exe, "work"))["detour"])
            p.close()
            with win.Watchdog("tenxframes.exe", focus=False) as dog:
                dog.check()
                with self.assertRaisesRegex(Fail, "STOPPED EARLY"):
                    dog.sleep(15)
        finally:
            game.kill()
            game.wait()
        dump = crash.newest("Some Game", self.game, "tenxframes.exe")[0]
        r = crash.read(dump)
        self.assertEqual(r["code"], "0xc0000005")
        self.assertTrue(r["at"].startswith("tenxframes.exe"))
        self.assertEqual(crash.ours({**r, "calls": ["winmm.dll+0x10"]}, ["winmm.dll"]), ["winmm.dll+0x10"])


class Loading(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_a_busy_game_is_not_a_dead_one(self):
        """While a level loads, Windows calls the window hung for half a minute. A launch waits that out, a measurement does not."""
        class User:
            def GetForegroundWindow(self): return 1
            def IsHungAppWindow(self, h): return 1
        with mock.patch.multiple(win, _user=lambda: User(), processes=lambda: {7: "g.exe"}, windows=lambda *_: [], dialogs=lambda *_: [], _pid=lambda *_: 7, main_window=lambda *_: 1):
            for focus, looks in ((True, 5), (False, 60)):
                dog = win.Watchdog("g.exe", focus=focus)
                for _ in range(looks - 1):
                    dog.look()
                self.assertEqual(dog.problem, "")
                dog.look()
                self.assertIn("does not answer", dog.problem)


class LabKeys(Base):
    def told(self):
        text = (self.tmp / "lab.ini").read_text("utf-8-sig")
        return dict(x.split("=", 1) for x in text.split("[patches]\n")[1].split("[flip]")[0].splitlines() if "=" in x)

    def test_a_switch_of_the_last_test_goes_off_again(self):
        lab.push(self.tmp, 1, ["p fog 0 2", "p sun 0 1"], None, {"held": "1"})
        self.assertEqual(self.told(), {"held": "1"})
        lab.push(self.tmp, 2, ["p sun 0 1"], None, {"held": "1"})
        self.assertEqual(self.told(), {"fog": "0", "held": "1"})
        lab.push(self.tmp, 0, [], None, {})  # let go of by the user as well
        self.assertEqual(self.told(), {"fog": "0", "sun": "0", "held": "0"})

    def test_your_own_patch_goes_in_when_the_lab_starts_again(self):
        """Keys that only count while the game starts would otherwise come too late."""
        scan = {"name": "G", "exe": str(self.tmp / "g.exe")}
        where = lab.folder("G")
        pushed = []
        with mock.patch.multiple(lab, active=lambda g: False, _loader=lambda *a: self.tmp / "x.dll", build=lambda w, b: (Path("mine.dll"), "b"), push=lambda *a: pushed.append(a[3])), \
                mock.patch.object(lab.patch, "allowed"), mock.patch.object(lab.patch, "source", return_value=("new", "")), mock.patch.object(lab.patch, "stand_in", return_value=("winmm", 64)), \
                mock.patch.object(lab.win, "is_running", return_value=False), mock.patch.object(lab.changes, "apply", return_value={"id": "1"}):
            where.mkdir(parents=True, exist_ok=True)
            lab.new(scan, timer=False)
            self.assertEqual((where / "patch.c").read_text(), "new")
            (where / "patch.c").write_text("mine")
            lab.new(scan, timer=False)
        self.assertEqual(pushed, [None, Path("mine.dll")])
        self.assertEqual((where / "patch.c").read_text(), "mine")


class Ride(Base):
    """Several ideas in turns, a shader against the game's own, and watts."""

    def setUp(self):
        super().setUp()
        (self.tmp / "patch.c").write_text('on("fog") on("sun")')
        (self.tmp / "replace").mkdir()
        (self.tmp / "replace/00000000000000aa.cso").write_bytes(b"x")

    def test_each_idea_runs_on_a_side_of_its_own(self):
        plan, items, keys = ride.ideas(self.tmp, ["thin: fog=2 shader:00000000000000aa", "no shadows: skip:4096x4096", "all: fog=1 sun=1 0x10:f=25,12.5"], {"sun": "3"})
        self.assertEqual(items, ["p fog 0 2 0 1", "r 00000000000000aa 0 1 0 0", "s 4096x4096 0 0 1 0", "p sun 3 3 3 1", "m 0x10 f 25 25 25 12.5"])
        self.assertEqual(([x["what"] for x in plan], [x["free"] for x in plan], keys), (["thin", "no shadows", "all"], [False, True, False], ["fog", "sun"]))
        for bad in ([], ["fog"] * 6, ["a: fog", "A: sun"], ["x: nothere=1"], ["x: 0x10:f=1"]):
            with self.assertRaises(Fail):
                ride.ideas(self.tmp, bad, {})

    def rows(self, ms, rounds=24):
        out, now = [["C", "7", "abc"]], 0.0
        for i in range(rounds):
            for side in range(len(ms)) if i % 2 == 0 else reversed(range(len(ms))):
                cost = 16 * ms[side](i / rounds) if callable(ms[side]) else 16 * ms[side]
                now += cost
                out += [["H", str(now), "1", "7", "abc"], ["B", "7", "abc", str(side), "16", str(cost), "12"]]
        return out

    def test_an_idea_can_win_in_one_part_of_the_way_only(self):
        got = ride.timed(self.rows([10, 8, lambda t: 10 if t < 0.5 else 5]), 7, "abc")
        self.assertEqual(len(got), 72)
        parts = ride.by_part(got, 3, 2)
        self.assertEqual([round(p["sides"][1]["gain"], 2) for p in parts], [0.25, 0.25])
        self.assertLess(parts[0]["sides"][2]["gain"], 0.2)
        self.assertGreater(parts[1]["sides"][2]["gain"], 0.8)
        self.assertEqual(ride.timed(self.rows([10, 8]), 8, "abc"), [])

    def test_never_reached_is_said_for_each_idea(self):
        rows = [["K", "abc", "fog", "0", "5", "0"], ["C", "7", "abc"], ["z", "abc", "fog", "0", "5", "0"], ["n", "7", "40", "0", "40", "0", "0", "0", "0"]]
        self.assertFalse(ride._reached(rows, 7, "abc", 1, {"keys": ["fog"], "drawn": False}))
        self.assertTrue(ride._reached(rows, 7, "abc", 1, {"keys": [], "drawn": True}))
        self.assertFalse(ride._reached(rows, 7, "abc", 2, {"keys": [], "drawn": True}))
        self.assertIsNone(ride._reached(rows[:2], 7, "abc", 1, {"keys": ["fog"], "drawn": True}))

    def test_two_controls_before_a_shader_counts_as_the_same(self):
        def v(touched, unsteady=0, differs=0, worst=0.0, draw=0):
            return ["V", "7", "aa", str(draw), "c", "64", "64", "28", "4096", str(touched), str(unsteady), str(differs), str(worst)]
        for rows, verdict in (([v(4000), v(0, draw=1)], "identical"), ([v(4000, differs=3, worst=0.003)], "different"), ([v(0), v(0, draw=1)], "nothing drawn"),
                              ([v(4000, unsteady=2, differs=9)], "not repeatable"), ([], "not seen"), ([["V", "7", "aa", "cannot", "too", "big"]], "cannot")):
            r = ride.weigh(rows, 7)
            self.assertEqual(r["verdict"], verdict)
            self.assertEqual("says NOTHING" in ride.describe_same(r), verdict not in ("identical", "different"))
        self.assertEqual(ride.weigh([v(4000), v(0, draw=1)], 7)["useful"], 1)
        self.assertEqual(ride.weigh([v(4000)], 8)["verdict"], "not seen")
        self.assertIn("rounding", ride.describe_same(ride.weigh([v(4000, differs=3, worst=0.003)], 7)))

    def test_watts_from_neighbouring_turns(self):
        turns = [{"side": s, "fps": 100 * (1 + s), "card": 60 + i, "cpu": None, "total": None, "mj": (60 + i) * 10 / (1 + s)} for i, s in enumerate((0, 1, 1, 0, 0, 1, 1, 0))]  # it heats up all the time
        r = {x["what"]: x for x in ride.settle(turns)["rows"]}
        self.assertEqual(r["W, graphics card"]["verdict"], "no clear difference")
        self.assertEqual((r["fps"]["verdict"], r["mJ a frame"]["verdict"]), ("more", "less"))
        self.assertEqual(ride.settle(turns[:4])["rows"][0]["verdict"], "too few turns")

    def test_the_timer_fits_the_game(self):
        for sure, maybe, bits, timer in ((["d3d12"], [], 64, "d3d12"), (["d3d11", "d3d12"], [], 64, "d3d12"), (["d3d11"], [], 32, "d3d11"), (["d3d12"], [], 32, ""), (["d3d9"], ["d3d11"], 32, ""), ([], ["d3d11"], 64, "d3d11"), (["vulkan"], [], 64, "")):
            self.assertEqual(patch.timer_for({"apis": sure, "apis_possible": maybe}, bits), timer, (sure, maybe, bits))
        self.assertEqual([lab._timer({"timer": x}) for x in (True, False, None, "d3d11")], ["d3d12", "", "", "d3d11"])

    def test_changed_shaders_know_their_direct3d(self):
        patch.write_shaders(self.tmp, [("fog", "00000000000000aa", b"ab")], api="d3d11")
        self.assertTrue((self.tmp / "shaders.inc").read_text().startswith(patch.ELEVEN))
        patch.write_shaders(self.tmp, [("fog", "00000000000000aa", b"ab")])
        self.assertFalse((self.tmp / "shaders.inc").read_text().startswith(patch.ELEVEN))
        with self.assertRaisesRegex(Fail, "Direct3D 12"):
            patch.write_shaders(self.tmp, [("fog", "00000000000000aa", b"ab")], {"00000000000000aa": 1}, "d3d11")


class LabGuards(Base):
    """What went wrong in a real session of ten hours, one test each."""

    def test_a_base_that_moved_gives_no_verdict(self):
        s = {"game": "g", "set": {"sun": "1"}}
        self.assertEqual(lab.drifted(s, 38), "")  # nothing to compare with yet
        for fps in (99, 101, 104):
            lab._usual(s, fps)
        self.assertEqual(lab.drifted(s, 94), "")
        self.assertIn("Something else changed", lab.drifted(s, 38))
        self.assertEqual(lab.drifted({**s, "set": {}}, 38), "")  # other things held: another base

    def test_the_place_is_recognized(self):
        r = random.Random(1)
        here = [r.randrange(256) for _ in range(48 * 27)]
        self.assertGreater(win.alike(here, [min(255, x + r.randrange(20)) for x in here]), 0.9)
        self.assertLess(win.alike(here, [r.randrange(256) for _ in here]), 0.3)
        sky = [250 - 8 * (i // 48) + r.randrange(6) for i in range(48 * 27)]  # bright above, dark below: like any other outdoor picture
        self.assertLess(win.alike(sky, [250 - 8 * (i // 48) + r.randrange(6) for i in range(48 * 27)]), 0.3)

    def test_many_pictures_in_one(self):
        r, true = random.Random(3), bytes(range(0, 200)) * 8
        with mock.patch.object(win, "grab", side_effect=lambda e: (20, 20, bytes(max(0, min(255, x + r.randrange(-20, 21))) for x in true))):
            w, h, raw = win.average("x", 16, 0)
        self.assertEqual((w, h, len(raw)), (20, 20, 1600))
        self.assertLess(sum(abs(a - b) for a, b in zip(raw, true)) / 1600, 5)  # one alone is off by 10

    def test_code_nothing_leads_to(self):
        (self.tmp / "parts").mkdir()
        (self.tmp / "patch.c").write_text("""
/* old_note(); on("commented") */
static int helper(int x) { return x; }
static void lost(void) { if (on("dead")) helper(1); say("} not code {"); }
static void my_sun(void) { (void)on("sun"); (void)on("both"); }
static void other(void);
static void other(void) { (void)on("both"); }
static const struct { void *f; } table[] = {{my_sun}};
static void install(void) { detour("+x", 0, "", 5, table[0].f, 0); }
""")
        (self.tmp / "parts/grass.c").write_text('static void g(void) { (void)on("grass"); }\nstatic void install_grass(void) { g(); }\n')
        self.assertEqual(patch.unused(self.tmp), (["helper", "lost", "other"], ["dead"]))

    def test_an_empty_stand_in_does_not_hide_the_real_function(self):
        (self.tmp / "parts").mkdir()
        (self.tmp / "patch.c").write_text("static void install(void) {}\n")
        (self.tmp / "parts/base.c").write_text('#ifdef TENX_LAB\nstatic void g(void) { (void)on("slow"); }\nstatic void install_base(void) { g(); }\n#else\nstatic void install_base(void) {}\n#endif\n')
        self.assertEqual(patch.unused(self.tmp), ([], []))

    def test_a_path_is_no_name_for_a_patch(self):
        (self.tmp / "patch.c").write_text("static void install(void) {}\n")
        for name in (str(self.tmp), "a/b", "a\\b"):
            with self.assertRaisesRegex(Fail, "is no name for a patch"):
                patch.build(name)

    def test_the_unproven_parts_of_the_metro_patch_stay_off(self):
        a = ready.about("metro-exodus")
        self.assertFalse({"even_frames", "pace"} & set(a["best"]))
        text = patch.source({"exe": "metroexodus.exe", "name": "x"}, "metro-exodus")[1]
        self.assertIn("\neven_frames=0\n", text)
        self.assertIn("\npace=0\n", text)

    def test_the_bundled_patches_have_no_lost_code(self):
        for name, exe in patch.ready().items():
            if ready.about(name)["door"]:
                continue
            (self.tmp / "patch.c").write_text(patch.source({"exe": exe, "name": "x"}, name)[0], "utf-8")
            self.assertEqual(patch.unused(self.tmp), ([], []))

    def test_a_part_needs_its_own_install(self):
        (self.tmp / "parts").mkdir()
        (self.tmp / "patch.c").write_text("")
        (self.tmp / "parts/sun.c").write_text("static void install(void) {}")
        with self.assertRaisesRegex(Fail, "install_sun"):
            patch.compile_patch(self.tmp, "x.dll", 64, {})

    def test_all_shaders_at_once(self):
        (self.tmp / "replace").mkdir()
        for h in ("aa", "bb"):
            (self.tmp / f"replace/{h}.cso").write_bytes(b"x")
        self.assertEqual(lab.wishes(self.tmp, shaders=["all"])[0], ["r aa", "r bb"])
        self.assertEqual(lab.wishes(self.tmp, shaders=["cc,aa"])[0], ["r cc", "r aa"])

    def test_the_whole_package_is_flipped(self):
        s = {"game": "g", "exe": "x.exe", "bits": 64, "timer": True, "set": {"sun": "2", "fog": "0"}, "spot": {"text": "lake"}}
        seen = []
        lab.folder("g").mkdir(parents=True)
        (lab.folder("g") / "patch.c").write_text('on("sun") on("fog")')

        def measure(s, where, dog, dll, items, side, seconds):
            seen.append((s["set"], items, side))
            return {"avg_fps": 100.0 + 20 * side, "low1_fps": 80.0, "low01_fps": 70.0, "hitches_per_min": 0, "trial": 1, "frames": 9, "seconds": 1, "p99_ms": 1, "worst_ms": 1, "cap": None}
        with mock.patch.multiple(lab, state=lambda g: s, connect=lambda *a: None, build=lambda *a: (Path("p.dll"), "b"), _measure=measure), mock.patch.object(lab.win, "Watchdog"), mock.patch.object(lab.win, "in_front", return_value=False):
            r = lab.prove("g", "pk", 3, 1, [], "", everything=True)
        self.assertEqual(seen[0], ({}, ["p sun 0 2"], 0))
        self.assertEqual(r["rows"][0]["verdict"], "better")

    def test_unplugged_is_noticed(self):
        with mock.patch.object(lab.win, "on_battery", return_value=True):
            with self.assertRaisesRegex(Fail, "charger"):
                lab._ready_to_test({"mains": True}, self.tmp)
            self.assertFalse(lab._ready_to_test({"mains": False}, self.tmp))  # started on battery: a handheld

    def test_two_pictures_a_side_say_how_much_is_noise(self):
        shots = [self.tmp / x for x in ("a1.png", "a2.png", "b1.png", "b2.png")]
        for p in shots:
            win.png(p, 2, 2, bytes(16))
        far = {("b1.png", "b2.png"): 0.4}
        with mock.patch.object(look, "distance", side_effect=lambda a, b, h=None: (3.0, far.get((a.name, b.name), 0.3))):
            self.assertEqual(look.compare(shots[:2], shots[2:], True)["verdict"], "same")

    def test_a_reminder_comes_once(self):
        cli("goal", str(self.game)) if self.game.exists() else None
        with mock.patch.object(ledger, "STATUS", 600):
            self.assertEqual(ledger._said_it(storage.home() / "cache/reminded", "x"), "x")
            self.assertIsNone(ledger.due())


class Install(Base):
    def game_of(self, stamp=0x6A9047DE):
        idle = mock.patch.object(win, "is_running", return_value=False)  # the real one may be open on this PC
        idle.start()
        self.addCleanup(idle.stop)
        exe = self.game / "MetroExodus.exe"
        fake_exe(exe, ["winmm.dll", "d3d12.dll"])
        b = bytearray(exe.read_bytes())
        b[0x48:0x4C] = stamp.to_bytes(4, "little")
        exe.write_bytes(b)
        return exe

    def test_what_a_ready_patch_says(self):
        for n in patch.ready():
            a = ready.about(n)
            self.assertTrue(a["proof"] and a["best"], n)
            self.assertEqual(bool(a["build"]), (patch.TEMPLATES / "ready" / f"{n}.places.json").is_file(), n)  # fixed addresses need to be found again
            keys = re.findall(r"(?m)^(\w+)=0$", patch.ready_ini(n))
            self.assertLessEqual(set(a["best"]), set(keys))

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_a_version_it_does_not_fit_is_left_alone(self):
        self.game_of(1)
        code, _, err = cli("install", str(self.game))
        self.assertEqual((code, "does not fit your version" in err), (1, True), err)
        self.assertEqual(changes.history(), [])
        self.assertIn("does NOT fit this version", cli("options", str(self.game))[1])

    def test_places_are_found_again_in_another_version(self):
        def exe(name, stamp, one, two, data, change=0):  # two functions: `one` calls `two` and reads something in `data`
            b = bytearray(0x4000)
            b[0:2], b[0x3C:0x40], b[0x40:0x44] = b"MZ", (0x40).to_bytes(4, "little"), b"PE\0\0"
            struct.pack_into("<HHIIIHH", b, 0x44, 0x8664, 2, stamp, 0, 0, 240, 0)
            struct.pack_into("<I", b, 0x40 + 80, 0x4000)
            struct.pack_into("<II", b, 0x40 + 24 + 112 + 24, 0x3000, 24)
            for i, (at, flags) in enumerate(((0x1000, 0x60000020), (0x2000, 0x40000040))):
                struct.pack_into("<8sIIIIIIHHI", b, 0x40 + 264 + 40 * i, b"x", 0x1000 + i * 0x1000, at, 0x1000 + i * 0x1000, at, 0, 0, 0, 0, flags)
            code = b"\x48\x83\xec\x28\xe8" + struct.pack("<i", two - one - 9) + b"\x8b\x05" + struct.pack("<i", data - one - 15) + bytes([0x48, 0x83, 0xC4, 0x28 + change, 0xC3])
            b[one:one + len(code)], b[two:two + 8] = code, b"\x48\x31\xc0\x90\x90\x90\x90\xc3"
            for i, (at, size) in enumerate(sorted(((one, len(code)), (two, 8)))):
                struct.pack_into("<III", b, 0x3000 + 12 * i, at, at + size, 0x3800)
            p = self.tmp / name
            p.write_bytes(b)
            return p
        old = exe("old.exe", 0x11, 0x1100, 0x1200, 0x2104)
        f = lambda at, size, holes: {"size": size, "holes": holes, "hash": places.shape(places.Image(old).b, at, at + size, holes)}  # noqa: E731
        t = {"build": "11", "functions": {"1100": f(0x1100, 20, [5, 11]), "1200": f(0x1200, 8, [])},
             "places": {"0x001109": [["1100", 9, None, 0]], "0x001200": [["1200", 0, None, 0], ["1100", 5, 4, 0]], "0x002100": [["1100", 11, 4, -4]]}}
        text = "#define BUILD 0x11 /* */\nat 0x001109, 0x001200, 0x002100, not 0x7000001 or 0x1200"
        self.assertEqual(places.move(text, old, t), (text, []))
        new = exe("new.exe", 0x22, 0x1350, 0x1010, 0x2A40)
        self.assertEqual(places.move(text, new, t), ("#define BUILD 0x22 /* */\nat 0x1359, 0x1010, 0x2a3c, not 0x7000001 or 0x1200", []))
        self.assertEqual(places.move(text, exe("other.exe", 0x33, 0x1350, 0x1010, 0x2A40, 8), t), (text, ["0x001109", "0x002100"]))  # the code itself was changed

    def test_every_address_of_a_ready_patch_can_be_looked_up(self):
        for n in patch.ready():
            source = patch.TEMPLATES / "ready" / f"{n}.c"
            if ready.about(n)["door"]:  # touches no address
                continue
            if not ready.about(n)["build"]:  # checks the bytes itself
                self.assertIn("memcmp(b + look[i].at", source.read_text("utf-8"))
                continue
            t = places.table(source)
            self.assertEqual(t["build"], ready.about(n)["build"])
            text = re.sub(r"0x2804e8", "", source.read_text("utf-8"))  # a distance inside an object
            self.assertEqual({x for x in places.ADDRESS.findall(text)} - set(t["places"]), set(), "run tools/make_places.py")

    def test_never_with_anticheat(self):
        self.game_of()
        (self.game / "EasyAntiCheat").mkdir()
        (self.game / "EasyAntiCheat/settings.json").write_text("{}")
        self.assertIn("Easy Anti-Cheat", cli("install", str(self.game))[2])
        self.assertNotIn("FINISHED PATCH", cli("scan", str(self.game))[1])

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_two_rounds_and_out_again(self):
        try:
            patch.compiler(64)
        except Fail:
            self.skipTest("no C compiler")
        from tenx.recipes import metro_light as recipe
        self.game_of()
        self.assertIn("FINISHED PATCH", cli("scan", str(self.game))[1])
        real = patch.cl  # a made-up DLL: a real one, fresh and unsigned, is now and then taken away by the PC's antivirus

        def cl(folder, src, out, *a, **k):
            real(folder, src, out, *a, **k)
            (folder / out).write_bytes(b"MZ not a program")
            return folder / out
        fake = mock.patch.object(patch, "cl", cl)
        fake.start()
        self.addCleanup(fake.stop)
        code, out, err = cli("install", str(self.game))
        self.assertEqual(code, 0, err)
        self.assertIn("ONE PART IS STILL MISSING", out)
        ini = self.game / "metro-exodus.ini"
        self.assertIn("light_half=0", ini.read_text())
        ini.write_text(ini.read_text().replace("sun_shadow=2", "sun_shadow=1"))  # the user's own choice stays
        with mock.patch.object(ready, "_originals", return_value=True), mock.patch.object(recipe, "make", return_value={h: b"DXBC" for h in recipe.HASHES}):
            code, out, err = cli("install", str(self.game))
        self.assertEqual((code, "MISSING" in out), (0, False), err)
        self.assertIn("light_half=1", ini.read_text())
        self.assertIn("sun_shadow=1", ini.read_text())
        self.assertEqual(len([m for m in changes.history() if not m["undone"]]), 1)
        cli("undo", "--all")
        self.assertEqual([p.name for p in self.game.iterdir()], ["MetroExodus.exe"])


    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_shaders_read_from_the_games_files_need_one_round(self):
        try:
            patch.compiler(32)
        except Fail:
            self.skipTest("no C compiler")
        from tenx.recipes import alien_shaders as recipe
        self.game_of()
        exe = self.game / "MetroExodus.exe"
        exe = exe.rename(self.game / "AI.exe")
        made = [{"of": 0x1234, "role": "light", "code": b"DXBC", "x": 1, "y": 0.25, "cs": True, "tiles": False}]
        real = patch.cl

        def cl(folder, src, out, *a, **k):
            real(folder, src, out, *a, **k)
            (folder / out).write_bytes(b"MZ not a program")
            return folder / out
        with mock.patch.object(patch, "cl", cl):
            code, out, err = cli("install", str(self.game))  # no shaders in this pretend game
            self.assertEqual((code, "WITHOUT lights, corners, final" in out), (0, True), err)
            where, ini = storage.home() / "patches/alien-isolation", self.game / "alien-isolation.ini"
            self.assertFalse((where / "parts").exists())
            self.assertIn("lights=0", ini.read_text())
            ini.write_text(ini.read_text().replace("glass=1", "glass=0"))  # the user's own choice stays
            for _ in range(2):  # the second time over the first
                with mock.patch.object(recipe, "from_game", return_value=made):
                    code, out, err = cli("install", str(self.game))
                self.assertEqual((code, "WITHOUT" in out), (0, False), err)
                self.assertIn('{0x00001234, "light", 1, 1.0f, 0.25f, 0, own_0, sizeof own_0}', (where / "parts/own11.h").read_text())
                self.assertFalse((where / "parts/parts").exists())
            self.assertIn("glass=0", ini.read_text())
        cli("undo", "--all")
        self.assertEqual([p.name for p in self.game.iterdir()], ["AI.exe"])

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_shaders_are_taken_apart_and_put_together_again(self):
        from tenx.recipes import alien_shaders as recipe
        code = recipe.compiled("Texture2D t : register(t0); SamplerState s : register(s0); cbuffer c : register(b0) { float4 k[2]; } float4 main(float4 p : SV_Position, float2 u : TEXCOORD0) : SV_Target "
                               "{ float4 a = t.Sample(s, u) * k[1]; if (a.x > 0.5) a.yz = sqrt(a.zy); return a; }")
        (self.tmp / "a_SHADERS_DX11_BIN.PAK").write_bytes(b"xDXBCx" + code + b"??" + code + b"DXBC")
        self.assertEqual(recipe.shaders(self.tmp), [code])
        text = recipe.listing(code)
        again = recipe.listing(recipe.compiled(recipe.convert(text)))
        for x in ("sample_indexable(texture2d)", "cb0[1]", "sqrt", "0.500000"):
            self.assertIn(x, text)
            self.assertIn(x, again)
        self.assertEqual(recipe.from_game(self.tmp / "AI.exe"), [])  # nothing it knows: nothing made
        with self.assertRaises(Fail):
            recipe.compiled("no shader")

    def test_a_set_of_shaders_needs_one_for_each_step(self):
        a, b, other = (b"one", b"two", b"one at other settings")
        with tempfile.TemporaryDirectory() as d:
            where = Path(d)
            h = []
            for x in (a, b, other):
                (where / "x").write_bytes(x)
                h.append(ready._hash(where / "x"))
            roles = {h[0]: 0, h[1]: 1, h[2]: 0}
            (where / f"{h[2]}.dxbc").write_bytes(other)
            self.assertFalse(ready._originals(where, roles))
            (where / f"{h[1]}.dxbc").write_bytes(b"cut off")
            self.assertFalse(ready._originals(where, roles))
            (where / f"{h[1]}.dxbc").write_bytes(b)
            self.assertTrue(ready._originals(where, roles))
            patch.write_shaders(where, [("k", h[1], b"new"), ("k", h[0], None), ("alone", "00aa", b"z")], roles)
            text = (where / "shaders.inc").read_text()
            for x in (f'0x{h[1]}ull, sx_{h[1]}, sizeof sx_{h[1]}, 1}}', f'0x{h[0]}ull, NULL, 0, 0}}', "sizeof sx_00aa, -1}"):
                self.assertIn(x, text)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_a_blocked_file_is_said_and_nothing_stays(self):
        self.game_of()

        def cl(folder, src, out, *a, **k):
            (folder / out).write_bytes(b"MZ")
            return folder / out
        real = changes.apply

        def taken(*a, **k):
            m = real(*a, **k)
            (self.game / "winmm.dll").unlink()
            return m
        with mock.patch.object(patch, "cl", cl), mock.patch.object(changes, "apply", taken):
            code, _, err = cli("install", str(self.game))
        self.assertEqual((code, "antivirus on this PC blocked" in err, "taken out of the game" in err), (1, True, True), err)
        self.assertEqual([p.name for p in self.game.iterdir()], ["MetroExodus.exe"])
        with mock.patch.object(patch, "cl", lambda folder, src, out, *a, **k: folder / out):
            self.assertIn("antivirus", cli("install", str(self.game))[2])


RTX = {"gpu": "NVIDIA GeForce RTX 4060 Laptop GPU", "vram": "8", "cores": "14", "screen": "2560x1440", "hz": "120", "os": "windows", "laptop": "yes"}


class BelowLow(Base):
    """Far Cry 6: one added pair of files, made from the user's own copy."""

    def config(self):
        body = "".join(f'<{s}><quality\n id="low"\n {k} = "9"\n /><quality id="high" {k}="1"/></{s}>' for s, v in dunia.CUTS.items() for k in [next(iter(v))])
        return ('<Profile><RenderQuality><quality id="low" AmbientQuality="high" /></RenderQuality><Ambient><quality id="high" />\n</Ambient>' + body + "</Profile>").encode("utf-8-sig")

    def test_archive_round_trip(self):
        files = {r"engine\a.xml": b"x" * 33, r"engine\b.xml": b"", dunia.CONFIG: b"hello"}
        fat, dat = dunia.pack(files)
        (self.tmp / "c.fat").write_bytes(fat)
        (self.tmp / "c.dat").write_bytes(dat)
        for name, d in files.items():
            self.assertEqual(dunia.read(self.tmp / "c.fat", name.upper()), d)
        self.assertEqual(list(dunia.table(fat)), sorted(dunia.table(fat)))
        self.assertEqual(dunia.key(dunia.CONFIG), 0x5C8CCADF9D542A47)  # as the game's own archive has it
        with self.assertRaises(Fail):
            dunia.read(self.tmp / "c.fat", "nothing.xml")
        with self.assertRaises(Fail):
            dunia.table(b"PAK\0" + bytes(40))

    def test_unpack(self):
        self.assertEqual(dunia.unpack(b"\x32abc\x03\x00\x10z", 10), b"abcabcabcz")
        self.assertEqual(dunia.unpack(b"\xf0\x05" + b"q" * 20, 20), b"q" * 20)
        self.assertEqual(dunia.unpack(b"\x1fa\x01\x00\xff\x00\x10b", 276), b"a" * 275 + b"b")
        for bad, size in ((b"\x32abc\x09\x00", 9), (b"\x32abc", 9), (b"\xf0", 3), (b"\x10a", 5)):
            with self.assertRaises(Fail):
                dunia.unpack(bad, size)

    def test_only_low_changes(self):
        import xml.etree.ElementTree as ET
        t = ET.fromstring(dunia.cut(self.config()))
        for section, values in dunia.CUTS.items():
            low, high = (t.find(f"{section}/quality[@id='{i}']").attrib for i in ("low", "high"))
            self.assertEqual({k: low[k] for k in values}, values)
            self.assertEqual(high, {"id": "high", next(iter(values)): "1"})
        self.assertEqual(t.find("RenderQuality/quality").get("AmbientQuality"), "below_low")
        for broken in (b"<Profile/>", b"<Profile>", self.config().replace(b'id="low"', b'id="lowest"')):
            with self.assertRaises(Fail):
                dunia.cut(broken)

    def test_in_and_out(self):
        bin_, data = self.tmp / "game" / "bin", self.tmp / "game" / "data_final" / "pc"
        bin_.mkdir(parents=True)
        data.mkdir(parents=True)
        (bin_ / "FarCry6.exe").write_bytes(b"MZ")
        fat, dat = dunia.pack({dunia.CONFIG: self.config()})
        (data / "common.fat").write_bytes(fat)
        (data / "common.dat").write_bytes(dat)
        s = {"name": "Far Cry 6", "exe": str(bin_ / "FarCry6.exe"), "path": str(self.tmp / "game"), "anticheat": []}
        before = sorted(p.name for p in data.iterdir())
        with mock.patch.object(dunia.win, "is_running", return_value=False):
            r = dunia.install(s)
            self.assertIn(b"below_low", dunia.read(data / "patch.fat", dunia.CONFIG))
            again = dunia.install(s)
            changes.undo(again["id"])
            self.assertEqual(sorted(p.name for p in data.iterdir()), before)
            (data / "patch.fat").write_bytes(b"a mod")
            with self.assertRaises(Fail):
                dunia.install(s)
        self.assertNotEqual(r["id"], again["id"])
        with self.assertRaises(Fail):
            dunia.install({**s, "exe": str(bin_ / "Other.exe")})


class Choice(Base):
    """The user is asked before the work, and told how their machine differs."""
    game_of = Install.game_of

    def goal(self, *more):
        return cli("goal", str(self.game), "--complaint", "slow", *more)

    def test_the_question_comes_first(self):
        self.game_of()
        code, _, err = self.goal()
        self.assertEqual(code, 1)
        for x in ("--start finished", "--start tuned", "--start own", "picture quality", "73.9 to 91.6"):
            self.assertIn(x, err)
        self.assertIsNone(ledger.read(games.find(str(self.game))["name"])["goal"])
        code, out, err = self.goal("--start", "tuned", "--quality", "high")
        self.assertEqual(code, 0, err)
        self.assertIn("the first win, and the new baseline", out)
        self.assertIn("**high**, the user's choice", out)
        self.assertEqual(self.goal("--fps", "90")[0], 0)  # chosen once is chosen
        self.assertEqual(ledger.read(games.find(str(self.game))["name"])["goal"]["quality"], "high")

    def test_a_game_nobody_worked_on_needs_no_choice(self):
        fake_exe(self.game / "New.exe", ["d3d11.dll"])
        code, out, err = self.goal()
        self.assertEqual(code, 0, err)
        self.assertIn("Picture quality: NOT ASKED YET", out)

    def test_taking_over_is_the_users_word_and_a_short_job(self):
        self.game_of()
        self.assertIn("--user-chose", self.goal("--start", "finished")[2])
        code, out, _ = self.goal("--start", "finished", "--user-chose", "just use the patch", "--quality", "ultra")
        self.assertEqual((code, "So no hunt and no lab" in out), (0, True))
        name = games.find(str(self.game))["name"]
        r = ledger.quit_check(name, False)
        self.assertIn("Nothing of it is in the game yet", " ".join(r["open"]))
        dll = self.tmp / "winmm.dll"
        dll.write_bytes(b"MZ")
        with mock.patch.object(changes, "history", return_value=[{"game": name, "name": "metro-exodus", "undone": False, "t": time.time_ns(), "files": [{"path": str(dll)}], "leaves": [[str(self.game), ["metro-exodus.log"], []]]}]):
            self.assertIn("has not run with it once", " ".join(ledger.quit_check(name, False)["open"]))
            log = self.game / "metro-exodus.log"
            log.write_text("sun_shadow: active")
            os.utime(log, (time.time() + 9, time.time() + 9))
            r = ledger.quit_check(name, False)
            self.assertTrue(r["ok"], r)
            self.assertIn("from another machine", " ".join(r["done"]))
            with self.assertRaisesRegex(Fail, "locked"):  # a borrowed patch does not open the door to lower settings
                ledger.lock(name, "x", "a trade", None, False)

    def test_the_chosen_quality_is_no_trade_and_no_win(self):
        fake_exe(self.game / "New.exe", ["d3d11.dll"])
        change = ("apply", str(self.game), "--name", "high", "--ini", "user.cfg::::quality=2", "--as-chosen")
        self.goal()
        self.assertIn("chose no quality", cli(*change)[2])
        self.goal("--quality", "high")
        self.assertEqual(cli(*change)[0], 0)
        self.assertFalse(changes.history()[-1].get("trade"))
        self.assertIn("generated frames", cli("apply", str(self.game), "--name", "fg", "--ini", "user.cfg::::framegen=1", "--as-chosen")[2])
        self.assertEqual(cli("manual", str(self.game), "--what", "textures", "--was", "ultra", "--now", "high", "--as-chosen")[0], 0)
        name = games.find(str(self.game))["name"]
        bench.save(name, "baseline", {"avg_fps": 60, "low1_fps": 40, "low01_fps": 30, "hitches_per_min": 0, "limit": "gpu", "spots": [], "cap": None}, "s")
        self.assertIn("measured already", cli("apply", str(self.game), "--name", "low", "--ini", "user.cfg::::quality=0", "--as-chosen")[2])

    def test_what_is_different_here(self):
        said = lambda **m: " ".join(choose.differences(RTX, {**RTX, **m}))  # noqa: E731
        self.assertEqual(said(), "")
        self.assertIn("another maker", said(gpu="AMD Radeon RX 6600"))
        self.assertIn("no ray tracing hardware", said(gpu="NVIDIA GeForce GTX 1660"))
        self.assertIn("weighs less", said(screen="1920x1080"))
        self.assertIn("weighs more", said(screen="3840x2160"))
        self.assertIn("textures may not fit", said(vram="6"))
        self.assertIn("the processor may be the limit", said(cores="6"))
        self.assertIn("A desktop", said(laptop="no"))
        deck = " ".join(choose.differences(RTX, choose.target("Steam Deck")))
        for x in ("another maker", "handheld", "Proton", "together"):
            self.assertIn(x, deck)
        self.assertNotIn("more room for textures", deck)  # that memory is the processor's as well

    def test_names_of_cards(self):
        for name, who, traces, short in (("NVIDIA GeForce RTX 4060 Laptop GPU", "nvidia", "yes", "RTX 4060 Laptop"), ("AMD Radeon RX 6600", "amd", "yes", "Radeon RX 6600"), ("AMD Radeon RX 580", "amd", "no", "Radeon RX 580"),
                                         ("Intel(R) Arc(TM) A750 Graphics", "intel", "yes", "Arc A750"), ("Intel(R) UHD Graphics 630", "intel", "no", "UHD 630"), ("AMD Radeon RX 5700 XT", "amd", "no", "Radeon RX 5700 XT"),
                                         ("AMD Radeon(TM) Graphics", "amd", "", "Radeon"), ("GTX 1060", "nvidia", "no", "GTX 1060")):
            self.assertEqual((choose.vendor(name), choose.rays(name), choose.short(name)), (who, traces, short))
        hw_ = {"cpu": "x", "os": "Windows 11", "gpus": [{"name": "Intel(R) Iris(R) Xe Graphics"}, {"name": "AMD Radeon RX 6600", "vram_mb": 8176}], "displays": []}
        self.assertEqual((choose.machine(hw_)["gpu"], choose.machine(hw_)["vram"]), ("AMD Radeon RX 6600", "8"))
        self.assertEqual(choose.machine({"cpu": "x", "os": "Linux", "gpus": [], "displays": [], "product": "Galileo"})["id"], "steam-deck-oled")

    def test_conditions_in_notes(self):
        for rule, want in (("vendor=nvidia", True), ("vendor!=nvidia", False), ("vram<8", False), ("vram<=8", True), ("screen<3840x2160+laptop=yes", True), ("limit=cpu", None), ("limit=cpu+vram>8", False), ("handheld=yes", False)):
            self.assertIs(choose.holds(rule, RTX), want, rule)
        for bad in ("price<100", "vendor<5", "screen<big"):
            with self.assertRaises(Fail):
                choose.holds(bad, RTX)
        note = {"body": "x\n## On another PC\n- if vram<8: one\n  more\n- if limit=cpu: two\n\n## Next\n- if hz>1: not this"}
        self.assertEqual(choose.hints(note), [("vram<8", "one more"), ("limit=cpu", "two")])

    def test_the_most_similar_machine_comes_first(self):
        deck, amd = choose.target("steam-deck"), choose.target("gpu=Radeon RX 7600, vram=8, cores=6, screen=1920x1080")
        self.assertLess(choose.distance(RTX, {**RTX, "hz": "60"}), choose.distance(RTX, amd))
        self.assertLess(choose.distance(amd, RTX), choose.distance(deck, RTX))
        with self.assertRaisesRegex(Fail, "Known: .*steam-deck"):
            choose.target("toaster")
        with self.assertRaisesRegex(Fail, "key=value"):
            choose.target("gpu=x, colour=red")

    def test_for_another_machine(self):
        self.game_of()
        code, out, err = self.goal("--start", "tuned", "--quality", "medium", "--for", "steam-deck")
        self.assertEqual(code, 0, err)
        for x in ("It is for another machine: Steam Deck", "RDNA 2", "1280x800", "60 fps without a single hitch"):
            self.assertIn(x, out)
        name, m = games.find(str(self.game))["name"], {"low1_fps": 9, "low01_fps": 9, "hitches_per_min": 0, "limit": "gpu", "spots": [], "cap": None}
        for f in (90, 91, 92):
            bench.save(name, "baseline", {**m, "avg_fps": f}, "s")
        self.assertIn("MEASURED ON THIS PC, not on the Steam Deck", ledger.progress_text(ledger.read(name)))
        r = ledger.quit_check(name, False)
        self.assertFalse(r["ok"])  # 90 fps on a fast PC do not fill the Deck's screen
        self.assertIn("Nothing was measured on the Steam Deck", " ".join(r["open"]))
        for label, all_ in (("without", (30, 31, 32)), ("with", (36, 37, 38))):
            for f in all_:
                bench.save(name, label, {**m, "avg_fps": f}, "s", on="steam-deck")
        self.assertIn("37 fps now, 1.19x", ledger.progress_text(ledger.read(name)))
        with self.assertRaisesRegex(Fail, "recorded on steam-deck"):
            bench.save(name, "with", {**m, "avg_fps": 99}, "s")
        self.assertIn("not comparable", str(bench.compare(name, "baseline", "with")["rows"]))
        code, out, err = cli("kb", "result", str(self.game), "--compare", "without", "with", "--what", "metro-exodus", "--settings", "Medium, no upscaler")
        self.assertEqual(code, 0, err)
        note = kb.parse(Path(re.search(r"Saved: (.+)", out)[1]))
        self.assertEqual((note["gpu"], note["before"], note["after"], note["game"], note["handheld"]), ("AMD RDNA 2 with 8 units", "31.0", "37.0", "metro-exodus-enhanced-edition", "yes"))
        self.assertEqual(kb.check(Path(note["path"])), [])
        first = choose.look(name, str(self.game / "MetroExodus.exe"), [], kb.candidates({"exe:metroexodus.exe"}, False), RTX, choose.target("deck"))["results"][0]
        self.assertEqual(first["id"], note["id"])  # and the next one with a Deck sees it first

    def test_a_result_must_be_a_result(self):
        p = self.tmp / "x.md"
        good = (kb.SKILL_DIR / "knowledge/results/metro-exodus-enhanced-edition-rtx-4060-laptop-2560x1440-metro-exodus.md").read_text("utf-8").replace("id: metro-exodus-enhanced-edition-rtx-4060-laptop-2560x1440-metro-exodus", "id: x")
        for a, b, why in (("runs: 4", "runs: 1", "3 runs"), ("before: 73.9", "before: fast", "not a number"), ("settings: Ultra", "settings: TODO", "TODO")):
            self.assertIn(a, good)
            p.write_text(good.replace(a, b), "utf-8")
            self.assertIn(why, " ".join(kb.check(p)))
        p.write_text(good, "utf-8")
        self.assertEqual(kb.check(p), [])

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_a_package_for_another_machine(self):
        self.game_of()

        def cl(folder, src, out, *a, **k):
            (folder / out).write_bytes(b"MZ")
            return folder / out
        with mock.patch.object(patch, "cl", cl):
            code, out, err = cli("pack", str(self.game), "--for", "steam-deck")
        self.assertEqual(code, 0, err)
        self.assertIn('WINEDLLOVERRIDES="winmm=n,b" %command%', out)
        self.assertIn("WITHOUT light_half", out)
        with zipfile.ZipFile(storage.home() / "packs/metro-exodus-steam-deck.zip") as z:
            self.assertEqual(sorted(z.namelist()), ["READ-ME.txt", "metro-exodus.ini", "winmm.dll"])
            ini = z.read("metro-exodus.ini").decode("utf-8-sig")
        self.assertIn("light_half=0", ini)
        self.assertNotIn(str(self.tmp)[3:], ini)  # no folder of this PC travels along
        self.assertEqual([p.name for p in self.game.iterdir()], ["MetroExodus.exe"])


class Hands(Base):
    def test_steps(self):
        p = hands.parse(["key:enter", "wait:1", "hold:w+shift:2", "look:901:-7:0.4", "click:left:0.5,0.4", "wheel:-1"])
        moves = [e for e in p["events"] if e[1] == "m"]
        self.assertEqual((sum(e[2] for e in moves), sum(e[3] for e in moves)), (901, -7))  # nothing is lost to rounding
        self.assertEqual([e[1:] for e in p["events"] if e[1] in "cw"], [["c", 0.5, 0.4], ["w", -120]])
        down = [e[2] for e in p["events"] if e[1] == "k" and not e[3]]
        self.assertEqual(sorted(down), sorted(e[2] for e in p["events"] if e[1] == "k" and e[3]))  # every key is let go
        self.assertEqual([e[0] for e in p["events"]], sorted(e[0] for e in p["events"]))
        for bad in ("key:nope", "hold:w", "wait:x", "look:1", "click:left:0.5", "jump", "wait:900", "look:nan:0"):
            with self.subTest(bad), self.assertRaises(Fail):
                hands.parse([bad])

    def test_what_windows_says(self):
        def key(code, flags, vk=65, device=7):
            return struct.pack("<IIQQ", 1, 40, device, 0) + struct.pack("<4HII", code, flags, 0, vk, 0, 0)

        def mouse(flags=0, buttons=0, data=0, x=0, y=0):
            return struct.pack("<IIQQ", 0, 48, 7, 0) + struct.pack("<HxxHHIiiI", flags, buttons, data, 0, x, y, 0)
        self.assertEqual(hands.decode(key(0x11, 0), True), (True, [["k", 0x11, 0]]))
        self.assertEqual(hands.decode(key(0x48, 3), True), (True, [["k", 0x148, 1]]))  # an arrow key, let go
        self.assertEqual(hands.decode(key(0x11, 0, device=0), True)[0], False)  # sent by a program
        self.assertEqual(hands.decode(key(0x2A, 2), True)[1], [])  # a shift that nobody pressed
        self.assertEqual(hands.decode(mouse(x=5, y=-3), True)[1], [["m", 5, -3]])
        self.assertEqual(hands.decode(mouse(buttons=0x404, data=0xFF88), True)[1], [["b", 1, 0], ["w", -120]])
        self.assertEqual(hands.decode(mouse(flags=1, x=500, y=500), True)[1], [])  # a place, not a movement
        self.assertEqual(hands.decode(b"short", True), (False, []))

    def test_the_notebook_hears_the_game_only(self):
        n, w = hands.Notebook("f8"), hands.KEYS["w"]
        n.hear(0.5, True, ["k", hands.KEYS["a"], 0])  # typed somewhere else
        n.front(True, 1.0)
        n.hear(1.1, True, ["k", hands.KEYS["a"], 1])  # let go here, pressed elsewhere
        n.hear(1.5, True, ["k", w, 0])
        for t in (2.0, 2.1):
            n.hear(t, True, ["k", hands.KEYS["f8"], 0])  # held: one mark, not two
        n.hear(2.2, True, ["k", hands.KEYS["f8"], 1])
        n.hear(2.5, True, ["k", w, 0])  # the keyboard repeats
        n.hear(3.0, True, ["m", 1, 1])
        n.hear(3.001, True, ["m", 2, 3])
        n.front(False, 4.0)  # alt-tab with w held
        n.hear(4.5, True, ["k", w, 0])
        self.assertEqual(n.marks, [2.0])
        self.assertEqual(n.events, [[1.5, "k", w, 0], [3.0, "m", 3, 4], [4.0, "k", w, 1]])
        part = n.between(2.0, 3.5)
        self.assertEqual(part["events"], [[0.0, "k", w, 0], [1.0, "m", 3, 4], [1.5, "k", w, 1]])  # held from before, let go at its end


class OwnBenchmark(Base):
    A, B = [0, 200] * 32, [200, 0] * 32

    def test_a_press_that_belongs_to_a_screen(self):
        still = [(t / 2, self.A) for t in range(12)]
        events = hands.parse(["wait:2", "key:enter", "wait:2", "hold:w:1"])["events"]
        self.assertEqual([i for i, _ in scene.waits(events, still)], [0, 2])
        self.assertEqual(scene.waits(events, [(t, self.A if i % 2 else self.B) for i, (t, _) in enumerate(still)]), [])  # everything moves: the clock decides
        walk = hands.parse(["wait:2", "hold:w:3"])["events"] + [[3.0, "k", 0x12, 0], [3.1, "k", 0x12, 1]]
        self.assertEqual([i for i, _ in scene.waits(sorted(walk), still)], [0])  # not in the middle of a walk

    def test_did_it_go_the_same_way(self):
        first = [[t, scene._hex(self.A)] for t in (0.0, 5.0, 10.0, 15.0)]
        self.assertTrue(scene.compare(first, [(t + 0.3, self.A) for t in (0, 5, 10, 15)])["same"])
        self.assertTrue(scene.compare(first, [(0, self.A), (5, self.B), (10, self.A), (15, self.A)])["same"])  # somebody walked past
        self.assertFalse(scene.compare(first, [(0, self.A), (5, self.B), (10, self.B), (15, self.A)])["same"])
        self.assertFalse(scene.compare(first, [])["same"])

    def test_written_and_read_again(self):
        s = scene.write("Some Game", "g.exe", "corridor", "the first save, the corridor behind the door", ["key:enter"], ["hold:w:6"], [])
        self.assertEqual((s["version"], scene.names("Some Game")), (1, ["corridor"]))
        again = scene.write("Some Game", "g.exe", "corridor", "the first save, the corridor behind the door", [], ["hold:w:7"], [])
        self.assertNotEqual(scene.label(s), scene.label(again))  # runs of another version are another thing
        for name, text, run in (("../x", "long enough text", ["wait:9"]), ("x", "short", ["wait:9"]), ("x", "long enough text", ["wait:2"])):
            with self.subTest(name), self.assertRaises(Fail):
                scene.write("Some Game", "g.exe", name, text, [], run, [])

    def test_no_keys_into_a_game_with_anticheat(self):
        with self.assertRaisesRegex(Fail, "Refused"):
            scene.guard({"name": "G", "exe": "g.exe", "anticheat": ["BattlEye"]})
        with self.assertRaisesRegex(Fail, "Refused"):
            scene.allowed({"name": "G", "exe": "g.exe", "anticheat": ["EAC"]})

    def test_saves_come_back(self):
        d = self.tmp / "saves"
        d.mkdir()
        (d / "one.sav").write_bytes(b"first")
        clock = iter(f"2026010{i}-000000" for i in range(1, 10))
        with mock.patch.object(scene.time, "strftime", side_effect=lambda *_: next(clock)):
            first = scene.back_up("Some Game", [d])
            self.assertEqual(scene.changed_saves(first["zip"]), [])
            for i in range(6):
                (d / "one.sav").write_bytes(b"later" * (i + 2))
                scene.back_up("Some Game", [d])
            there = sorted(p.stem for p in Path(first["zip"]).parent.glob("*.zip"))
            self.assertEqual((len(there), there[0]), (6, "20260101-000000"))  # the one from before any program played always stays
            self.assertEqual(len(scene.changed_saves(first["zip"])), 1)
            with mock.patch.object(win, "is_running", return_value=True), self.assertRaisesRegex(Fail, "Close"):
                scene.put_back("Some Game", "g.exe")
            with mock.patch.object(win, "is_running", return_value=False):
                r = scene.put_back("Some Game", "g.exe", "20260101-000000")
        self.assertEqual((d / "one.sav").read_bytes(), b"first")
        with zipfile.ZipFile(r["before"]) as z:  # and what was there is not lost either
            self.assertEqual(z.read(next(n for n in z.namelist() if n.endswith("one.sav"))), b"later" * 7)

    def test_a_copy_that_points_elsewhere_is_not_put_back(self):
        d, evil = self.tmp / "saves", self.tmp / "evil.dll"
        d.mkdir()
        where = scene.folder("Some Game") / "saves"
        where.mkdir(parents=True)
        with zipfile.ZipFile(where / "20260101-000000.zip", "w") as z:
            z.writestr("listing.json", json.dumps({"files": {str(evil): [1, 1]}, "folders": [str(d)]}))
            z.writestr(str(evil).replace(":", "", 1).replace("\\", "/").lstrip("/"), "x")
        with mock.patch.object(win, "is_running", return_value=False), self.assertRaisesRegex(Fail, "outside"):
            scene.put_back("Some Game", "g.exe")
        self.assertFalse(evil.exists())


class Session(Base):
    def test_against_excludes_cutscenes_from_both_metrics(self):
        parts = [{"at": at, "what": "play", "fps": fps, "steps": {step: 5}}
                 for at, fps, step in [(0, 30, "movie"), (5, 75, "game"), (10, 85, "game")]]
        s = {"name": "intro", "seconds": 15, "avg_fps": 63.3, "parts": parts, "drawn": {"movie": 1}}
        with mock.patch.object(session, "read", return_value=s), mock.patch.object(
                bench, "read", return_value={"runs": [{"avg_fps": 80, "drawn": {"game": 1}}]}):
            result = session.against("test", "built-in", ranges=[(5, 15), (10, 15)])
            self.assertEqual(result["play"][1], 80)
            self.assertEqual(result["drawn"]["same"], 1)
            self.assertTrue(result["ok"])
            self.assertIn("2 complete", session.describe_against(result))
            with self.assertRaises(Fail):
                session.against("test", "built-in", ranges=[(1, 4)])

    def test_external_application_frames_only(self):
        def capture(exe, seconds, delay, path, tick):
            self.assertFalse(tick())
            path.write_text("Application,FrameTime,FrameType\n" +
                            "game.exe,10,Application\ngame.exe,4,Generated\nother.exe,2,Application\n" * 600)

        with mock.patch.object(win, "in_front", return_value=True), mock.patch.object(
                hands, "cursor_shown", return_value=False), mock.patch.object(win, "glance", side_effect=OSError), \
                mock.patch.object(bench, "capture", capture), mock.patch.object(sensors, "Watch") as watch:
            watch.return_value.summary.return_value = {}
            watch.return_value.__enter__.return_value.summary.return_value = {}
            r = session.external("test", "game.exe", 1)
        self.assertEqual(session.read("test")["avg_fps"], 100)
        self.assertEqual(r["generated_frames_ignored"], 600)
        self.assertNotIn("drawn", r)
        self.assertFalse((Path(r["folder"]) / "presentmon.csv").exists())

    def test_benchmark_must_match_average_play(self):
        steps = {"light": 1.0}
        s = {"name": "street", "avg_fps": 100, "drawn": steps,
             "parts": [{"what": "play", "fps": v} for v in (50, 100, 150)]}
        with mock.patch.object(session, "read", return_value=s), mock.patch.object(bench, "read") as read:
            for fps, ok in [(120, False), (80, False), (110, True), (90, True)]:
                read.return_value = {"runs": [{"avg_fps": fps, "drawn": steps}]}
                result = session.against("test", "built-in")
                self.assertEqual(result["ok"], ok)
                self.assertEqual(result["delta_pct"], fps - 100)
                self.assertIn(f"{fps - 100:+.1f}%", session.describe_against(result))
            del s["drawn"]
            self.assertFalse(session.against("test", "built-in")["ok"])

    def made(self):
        """A minute: 10 s menu, 25 s fast street, 10 s slow square with a step of its own, a loading screen, and 10 s behind another window."""
        frames = [5.0] * 2000 + [10.0] * 2500 + [25.0] * 399 + [25.0 + 60] + [2500.0, 2500.0] + [10.0] * 1000
        marks = [(t / 2, t < 100, t < 20) for t in range(120)]
        street, square = {"a": 6.0, "b": 2.0}, {"a": 6.0, "b": 2.0, "smoke": 12.0}
        line = [{"frames": 9, "steps": square if 7 <= i < 9 else street} for i in range(12)]
        return session.digest(frames, marks, line, [(12.0, "0000.png", []), (37.0, "0001.png", [])])

    def test_what_was_what(self):
        r = self.made()
        self.assertEqual([p["what"] for p in r["parts"]][:11], ["menu"] * 2 + ["play"] * 7 + ["loading", "away"])
        self.assertEqual((r["slowest"][0], r["parts"][7]["picture"]), (40, "0001.png"))  # the piece with the hitch in it
        self.assertLess(r["play_seconds"], 40)
        self.assertEqual(sum(p.get("hitches", 0) for p in r["parts"] if p["what"] == "play"), 1)

    def test_what_a_benchmark_should_contain(self):
        why = [x["why"] for x in self.made()["scenes"]]
        self.assertIn("slowest", why[0])
        self.assertTrue(any("ordinary" in x for x in why))
        parts = [{"at": i * 5, "what": "play", "fps": 100 + i, "steps": {"a": 5.0, **({"mirror": 1.0} if i == 9 else {})}} for i in range(12)]
        self.assertIn(45, [x["at"] for x in session.cover(parts, {})])  # not slow, but nowhere else

    def test_only_menus_are_no_play(self):
        with self.assertRaisesRegex(Fail, "no real play"):
            session.digest([10.0] * 3000, [(t / 2, t % 2 == 0, True) for t in range(60)], [], [])

    def test_a_long_evening_does_not_take_a_long_evening(self):
        begin = time.time()
        session.digest([0.25] * 200_000, [(t / 2, True, False) for t in range(100)], [], [])
        self.assertLess(time.time() - begin, 15)


class SameWork(Base):
    def test_time_line_and_pieces(self):
        d = storage.home() / "gpu/t"
        d.mkdir(parents=True)
        L = ["K 0 0 draw a", "K 1 0 draw b"]
        for i in range(10):
            L += [f"X {1 if i >= 2 else 0} 0", f"S {i * 2} 10 100 100 0 0 0", f"T 0 {1000 * (i + 1)} 5 5 0"] if i in (0, 2) else [f"S {i * 2} 10 100 100 0 0 0", f"T 0 {1000 * (i + 1)} 5 5 0"]
        (d / "gpu-steps.txt").write_text("\n".join(L) + "\n", "utf-8")
        t = gpu.timeline(str(d / "gpu-steps.txt"), 1, 4.0)
        self.assertEqual([p["frames"] for p in t], [20] * 4)
        self.assertEqual([len(p["steps"]) for p in t], [1] * 4)
        self.assertLess(*(next(iter(t[i]["steps"].values())) for i in (0, 3)))

    def test_how_much_is_the_same_work(self):
        a = {"light": 0.5, "shadow": 0.3, "smoke": 0.2}
        self.assertEqual(gpu.mix(a, a)["same"], 1.0)
        m = gpu.mix(a, {"light": 0.6, "shadow": 0.4})
        self.assertEqual((m["same"], [k for k, _ in m["only_a"]]), (0.8, ["smoke"]))
        self.assertEqual(gpu.shares({"x": 3.0, "y": 1.0}), {"x": 0.75, "y": 0.25})

    def test_a_benchmark_that_draws_something_else(self):
        run = {"avg_fps": 100.0, "limit": "gpu"}
        books = {"built": {"runs": [{**run, "drawn": {"effect": 0.7, "light": 0.3}}]}, "real": {"runs": [{**run, "drawn": {"light": 0.9, "shadow": 0.1}}]},
                 "blind": {"runs": [run]}}
        with mock.patch.object(bench, "read", side_effect=lambda game, label: books[label]):
            r = bench.same_place("G", "built", "real")
            self.assertFalse(r["ok"])  # the same frame rate, and still another picture
            self.assertIn("ANOTHER PICTURE", "\n".join(bench.describe_same(r)))
            self.assertIn("Not known", "\n".join(bench.describe_same(bench.same_place("G", "built", "blind"))))
            self.assertTrue(bench.same_place("G", "real", "real")["ok"])


class Switches(Base):
    INI = "; about the whole patch\r\n[patches]\r\n; about lights\r\n; and more\r\nlights=1\r\n; about flip\r\nflip=1\r\npace=0\r\n[start]\r\nkeys=flip pace\r\n"

    def ini(self, name="p.ini", text=INI):
        p = self.tmp / name
        p.write_bytes(text.encode())
        return p

    def test_keys_and_what_they_do(self):
        k = switch.keys(self.ini())
        self.assertEqual([(x["key"], x["value"], x["start"]) for x in k], [("lights", "1", False), ("flip", "1", True), ("pace", "0", True)])
        self.assertEqual(k[1]["what"], "about flip")
        first = switch.keys(self.ini("q.ini", "[patches]\n; Some Game: less work\n; about lights\nlights=1\n"))
        self.assertEqual(first[0]["what"], "about lights")  # not the headline

    def test_only_numbers_only_keys_that_are_there(self):
        p = self.ini()
        switch.write(p, {"lights": "0"})
        self.assertEqual(p.read_bytes().decode(), self.INI.replace("lights=1", "lights=0"))
        for bad in ({"nope": "1"}, {"lights": "1\n[x]"}, {"lights": ""}):
            with self.subTest(bad), self.assertRaises(Fail):
                switch.write(p, bad)

    def test_the_ready_patches_name_their_late_keys(self):
        for name, late in (("alien-isolation", {"flip"}), ("metro-exodus", {"light_half", "even_frames", "engine_tsr", "pace"})):
            text = (ROOT / f"skills/optimize-game/templates/ready/{name}.c").read_text("utf-8")
            p = self.ini(f"{name}.ini", "[patches]\n" + "".join(x + "\n" for x in re.findall(r"^ \* ini: ?(.*)$", text, re.M)))
            k = switch.keys(p)
            self.assertEqual({x["key"] for x in k if x["start"]}, late)
            self.assertTrue(all(x["what"] for x in k))
        self.assertIn(switch.LIVE, (ROOT / "skills/optimize-game/templates/tenx.h").read_text("utf-8"))

    def test_a_cut_off_comparison_is_healed(self):
        p = self.ini(text=self.INI.replace("lights=1", "lights=0"))
        m = switch._mark()
        m.parent.mkdir(parents=True)
        m.write_text(json.dumps({"ini": str(p), "values": {"lights": "1"}}), "utf-8")
        switch.heal()
        self.assertEqual((p.read_bytes().decode(), m.exists()), (self.INI, False))

    def test_only_whole_pairs_count(self):
        def turn(i, good=True, arrow=False):
            side = (i + 1) // 2 % 2
            return {"side": side, "frames": 720 if side else 600, "ms": 6000.0 + i, "good": good, "arrow": arrow}
        r = switch.weigh([turn(i, arrow=i == 3) for i in range(16)])
        self.assertEqual((r["left_out"], r["sides"][1]["verdict"]), (1, "faster"))
        self.assertAlmostEqual(r["sides"][1]["gain"], 0.2, 1)
        with self.assertRaisesRegex(Fail, "count"):
            switch.weigh([turn(i, good=i > 7) for i in range(12)])
        self.assertEqual(switch.weigh([turn(i, arrow=True) for i in range(12)])["left_out"], 0)  # a game that always shows its arrow


class Storage(Modded):
    def old(self, rel, n=10, days=30):
        p = storage.home() / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * n)
        t = time.time() - days * 86400
        for x in (p, p.parent):
            os.utime(x, (t, t))
        return p

    def test_tidy_drops_the_old_and_keeps_what_matters(self):
        m = changes.apply(self.scan(), "t", [], ["game.ini::Video::vsync=0"])
        backup = next((storage.home() / "changes" / m["id"] / "files").iterdir())
        os.utime(backup.parent, (0, 0))
        gone = [self.old(x) for x in ("downloads/a_b/v1/x.dll", "looks/h.png", "cache/p.json", "runs/g/raw/1.csv", "gpu/t/gpu-steps.txt", "lab/g/patch-1.dll")]
        kept = [backup, self.old("runs/g/base.json"), self.old("runs/g/ledger/book.json"), self.old("lab/g/patch.c"), self.old("lab/g/state.json"), self.old("knowledge/n.md"), self.old("tools/a_b/v1/t.exe"),
                self.old("downloads/a_b/v2/y.dll", days=1.5)]
        storage.tidy()
        self.assertEqual([p.exists() for p in gone + kept], [False] * 6 + [True] * 8)
        with mock.patch.object(storage, "LIMIT", 5):
            storage.tidy()
        self.assertFalse(kept[-1].exists())
        self.assertTrue(backup.exists())

    def test_uninstall(self):
        m = changes.apply(self.scan(), "t", [], ["game.ini::Video::vsync=0"])
        self.old("knowledge/n.md")
        self.assertEqual(cli("uninstall")[0], 1)  # the backup is still needed
        changes.undo(m["id"])
        self.assertEqual(storage.remove(False)["left"], ["knowledge"])
        storage.remove(True)
        self.assertFalse((self.tmp / "home").exists())

    def test_never_fills_the_drive(self):
        with mock.patch.object(storage.shutil, "disk_usage", return_value=mock.Mock(free=storage.SPARE)):
            with self.assertRaisesRegex(Fail, "free"):
                changes.snapshot(self.scan(), "x")
        self.assertEqual(changes.history(), [])


class Vet(unittest.TestCase):
    BASE = {"repo": "a/b", "stars": 114, "watchers": 0, "archived": False, "repo_days": 19, "owner_days": 136,
            "owner_followers": 0, "has_assets": True, "downloads": 43, "has_source": True, "offsite": "", "risky_text": "",
            "clones": 0, "clone_word": "", "contributors": 1, "issues_closed": 0}

    def test_bought_stars(self):
        self.assertEqual(github.judge(self.BASE)["verdict"], "suspicious")

    def test_real_tool(self):
        real = {**self.BASE, "stars": 2700, "watchers": 20, "owner_days": 3000, "owner_followers": 60, "downloads": 19000,
                "issues_closed": 17}
        self.assertEqual(github.judge(real)["verdict"], "established")

    def test_new_account_is_never_established(self):
        busy = {**self.BASE, "stars": 1600, "watchers": 9, "owner_followers": 50, "downloads": 119000, "issues_closed": 27,
                "contributors": 4, "owner_days": 32}
        self.assertEqual(github.judge(busy)["verdict"], "unproven")

    def test_readme_tricks(self):
        self.assertTrue(github.RISKY_TEXT.search("First disable Windows Defender, then run"))
        self.assertTrue(github.RISKY_TEXT.search("irm https://x.y/z | iex"))
        self.assertTrue(github.OFFSITE.search("[Download](https://www.mediafire.com/file/x)"))
        self.assertFalse(github.RISKY_TEXT.search("Windows Defender may warn about unsigned files"))

    def test_slug(self):
        for x in ("a/b", "https://github.com/a/b", "github.com/a/b.git", "https://github.com/a/b/releases/tag/1"):
            self.assertEqual(github.slug(x), "a/b")


class Notes(Base):
    def test_bundled_notes_are_valid(self):
        paths = list((ROOT / "skills/optimize-game/knowledge").glob("*/*.md"))
        self.assertGreater(len(paths), 25)
        self.assertEqual([b for p in paths for b in kb.check(p)], [])

    def test_rules(self):
        self.assertTrue(kb.matches({"match": ["dll:a+!gpu:rtx"]}, {"dll:a"}))
        self.assertFalse(kb.matches({"match": ["dll:a+!gpu:rtx"]}, {"dll:a", "gpu:rtx"}))

    def test_learned_note_is_found_next_time_and_shareable(self):
        fake_exe(self.game / "Some.exe")
        code, out, err = cli("kb", "new", str(self.game))
        self.assertEqual(code, 0, err)
        note = Path(os.environ["TENXFPS_HOME"]) / "knowledge/games/some-game.md"
        self.assertTrue(any("TODO" in b for b in kb.check(note)))
        with self.assertRaises(Fail):
            kb.share_url(note)
        note.write_text(kb.re.sub(r"(?m)^.*TODO.*$", "42 to 84 fps", note.read_text("utf-8")), "utf-8")
        self.assertEqual(kb.check(note), [])
        self.assertIn("/new/main?filename=skills%2Foptimize-game%2Fknowledge%2Fgames%2Fsome-game.md", kb.share_url(note))
        found = kb.candidates(set(self.scan()["facts"]), False)
        self.assertEqual([(n["id"], n["origin"]) for n in found["games"]], [("some-game", "yours")])

    def test_own_note_does_not_hide_a_bundled_one(self):
        there = next((ROOT / "skills/optimize-game/knowledge/games").glob("*.md"))
        own = Path(os.environ["TENXFPS_HOME"]) / "knowledge/games" / there.name
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_text(re.sub(r"(?s)(\A---.*?\n---\n).*", r"\1my own words\n", there.read_text("utf-8")), "utf-8")
        _, out, _ = cli("kb", "show", there.stem)
        self.assertIn("my own words", out)
        self.assertIn(kb.parse(there)["body"][-60:], out)

    def test_private_things_are_caught(self):
        p = self.tmp / "x.md"
        p.write_text("---\nid: x\nkind: myth\ntitle: t\nevidence: untested\nchecked: 2026-01-01\nsource: s\n---\n"
                     "C:\\Users\\bob\\game and bob@example.com", "utf-8")
        self.assertEqual(len(kb.check(p)), 2)

    def test_sync_keeps_only_valid_notes(self):
        z = self.tmp / "r.zip"
        good = (ROOT / "skills/optimize-game/knowledge/fixes/dxvk.md").read_text("utf-8")
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("r-main/skills/optimize-game/knowledge/fixes/dxvk.md", good)
            f.writestr("r-main/skills/optimize-game/knowledge/fixes/broken.md", "nope")
            f.writestr("r-main/skills/optimize-game/knowledge/fixes/../../../evil.md", good)
            f.writestr("r-main/skills/optimize-game/scripts/fps.py", "evil")
        self.assertEqual(kb.sync(z.as_uri()), 1)
        self.assertEqual([p.name for p in (self.tmp / "home").rglob("*") if p.is_file()], ["dxvk.md"])


if __name__ == "__main__":
    unittest.main()
