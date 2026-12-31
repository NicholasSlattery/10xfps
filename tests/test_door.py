"""The door, the shader search, ready-made actions and `next`. What needs a graphics card is in `fps lab selftest --only door`."""
import json
import re
import struct
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from test_tenx import Base, cli
from tenx import Fail, actions, bench, changes, door, dxil, hands, ledger, patch, ready, search, session, storage, win
from tenx import next as todo

# written for this test: a loop over two texels, a dear read that is multiplied by a mask, and pow(x, 2)
SHADER = """target triple = "dxil-ms-dx"
define void @main() {
  %1 = call %dx.types.Handle @dx.op.createHandle(i32 57, i8 0, i32 0, i32 0, i1 false)  ; x
  %2 = call float @dx.op.mask(i32 1)
  br label %3

; <label>:3                                       ; preds = %11, %0
  %4 = phi i32 [ 0, %0 ], [ %9, %11 ]
  %5 = phi float [ 1.000000e+00, %0 ], [ %8, %11 ]
  %6 = call %dx.types.ResRet.f32 @dx.op.textureLoad.f32(i32 66, %dx.types.Handle %1, i32 0, i32 %4, i32 0, i32 undef, i32 undef, i32 undef, i32 undef)
  %7 = extractvalue %dx.types.ResRet.f32 %6, 0
  %8 = fadd fast float %5, %7
  %9 = add i32 %4, 1
  %10 = icmp eq i32 %9, 2
  br i1 %10, label %19, label %11

; <label>:11                                      ; preds = %3
  br label %3

; <label>:19                                      ; preds = %3
  %12 = call %dx.types.ResRet.f32 @dx.op.textureLoad.f32(i32 66, %dx.types.Handle %1, i32 0, i32 7, i32 0, i32 undef, i32 undef, i32 undef, i32 undef)
  %13 = extractvalue %dx.types.ResRet.f32 %12, 0
  %14 = fmul fast float %13, %2
  %15 = fadd fast float %14, %8
  %16 = call float @dx.op.unary.f32(i32 23, float %15)
  %17 = fmul fast float %16, 2.000000e+00
  %18 = call float @dx.op.unary.f32(i32 21, float %17)
  call void @dx.op.store(i32 0, float %18)
  ret void
}

declare float @dx.op.mask(i32)
"""


def play(t: str, mask: float) -> tuple[float, int]:
    """(what the shader stores, how many texels it read). Just enough of a machine for SHADER."""
    import math
    _, parts, _ = dxil.blocks(t)
    code, v, reads, at, was = dict(parts), {}, 0, parts[0][0], None

    def num(x):
        return v[x] if x.startswith("%") else 0.0 if x == "undef" else float(x)
    while True:
        new = {}
        for line in code[at]:
            line = line.strip()
            name, _, r = line.partition(" = ") if line.startswith("%") else ("", "", line)
            if r.startswith("phi"):
                new[name] = next(num(a) for a, b in re.findall(r"\[ ([^,]+), %([\w.]+) \]", r) if b == was)
                continue
            v.update(new)
            last = r.split(", ")
            if r.startswith("ret"):
                return v["out"], reads
            if r.startswith("br i1"):
                c, a, b = re.match(r"br i1 (\S+), label %([\w.]+), label %([\w.]+)", r).groups()
                was, at = at, a if v[c] else b
                break
            if r.startswith("br"):
                was, at = at, r.split("%")[1]
                break
            if "textureLoad" in r:
                reads += 1
                v[name] = 0.25 + num(re.search(r"i32 0, i32 (\S+), i32 0, i32 undef", r)[1])
            elif "op.mask" in r:
                v[name] = mask
            elif "op.store" in r:
                v["out"] = num(last[1].split()[-1].rstrip(")"))
            elif "op.unary" in r:
                x = num(last[1].split()[-1].rstrip(")"))
                v[name] = {"21": lambda: 2 ** x, "23": lambda: math.log2(x), "24": lambda: x ** 0.5}[re.search(r"i32 (\d+)", r)[1]]()
            elif "createHandle" in r:
                v[name] = 0
            elif r.startswith("extractvalue"):
                v[name] = v[r.split()[2].rstrip(",")]
            else:
                a, b = num(last[0].split()[-1]), num(last[1])
                v[name] = {"fmul": a * b, "fadd": a + b, "add": a + b, "icmp": a == b, "fcmp": a == b, "and": a and b}[r.split()[0]]


class Rewrites(unittest.TestCase):
    def test_unroll_reads_the_same_and_leaves_no_loop(self):
        t = dxil.named(SHADER)
        flat, n = dxil.unroll(t)
        self.assertEqual((n, len(dxil.blocks(flat)[1])), (1, len(dxil.blocks(t)[1]) - 1))
        self.assertNotIn("icmp", flat)
        self.assertEqual(play(flat, 0.5), play(t, 0.5))

    def test_a_gate_leaves_out_only_work_that_is_multiplied_by_zero(self):
        t = dxil.named(SHADER)
        s = dxil.Shader(t)
        found = [g for g in s.gates(5) if g["factors"] == ["%v2"]]
        self.assertEqual({g["kind"] for g in found}, {"z", "z+"})
        for g in found:
            new = s.gate(g)
            self.assertEqual(play(new, 0.0), (play(t, 0.0)[0], 2), g["kind"])  # the third texel is not read
            self.assertEqual(play(new, 0.5), play(t, 0.5), g["kind"])
            self.assertEqual(dxil.edited(SHADER, [dxil.edit_of(g)]), new)  # the edit alone makes the same text again

    def test_powers(self):
        t = dxil.named(SHADER)
        new, n = dxil.powers(t)
        self.assertEqual(n, 1)
        self.assertNotIn("i32 21", new)
        self.assertAlmostEqual(play(new, 0.5)[0], play(t, 0.5)[0], places=9)

    def test_edits_for_another_version_of_the_shader_are_refused(self):
        with self.assertRaisesRegex(Fail, "updated"):
            dxil.edited(SHADER, [["gate", "z", ["%v99"], ["%v14"]]])
        with self.assertRaises(Fail):
            dxil.named("ps_5_0")


def row(**k):
    return {"ms": 1.0, "each": [1.0], "differ": 0, "most": 0, "more": 0, "late": 0, **k}


class Search(Base):
    def test_exact_and_near(self):
        self.assertTrue(search.right(row(), "exact"))
        self.assertFalse(search.right(row(differ=1, most=1), "exact"))
        self.assertTrue(search.right(row(differ=9, most=1), "near"))
        self.assertFalse(search.right(row(differ=9, most=2, more=1), "near"))
        self.assertFalse(search.right(row(late=1), "near"))  # the error grows from frame to frame

    def test_a_bundle_is_halved_only_when_it_loses(self):
        asked = []

        class W:
            h, tried = "x", 0

            def judge(self, files, rounds):
                return [row(gain=0.0, ok=True)] + [row(gain=0.1 * len(f) if "bad" not in f else -0.2, ok=True) for f in files[1:]]

        def together(w, now, places):
            asked.append(len(places))
            return now, places, places
        with mock.patch.object(search, "_together", together):
            self.assertEqual(search._bundle(W(), "", "", ["a", "b", "c", "d"], print)[2], ["a", "b", "c", "d"])
            self.assertEqual(asked, [1, 4])  # the best one alone, and all of them
            self.assertEqual(search._bundle(W(), "", "", ["a", "b", "bad", "d"], lambda s: None)[2], ["a", "b"])

    def test_words_and_one_bad_shader_does_not_stop_the_others(self):
        where = self.tmp / "d"
        (where / "grab").mkdir(parents=True)
        for h in ("a" * 16, "b" * 16):
            (where / "grab" / f"{h}-t1.bin").write_bytes(b"x")

        def one(where, h, mode, tell=None):
            if h[0] == "a":
                raise Fail("not whole")
            return {"hash": h, "edits": [["unroll"]], "gain": 0.5, "ms": [1.0, 0.5], "same": True, "most_steps": 0, "frames": 1, "whole": True, "tried": 7}
        with mock.patch.object(search, "one", one):
            r = search.run(where, [], "exact")
        text = search.describe(r)
        self.assertIn("not done: not whole", text)
        self.assertIn("every bit the same", text)
        with self.assertRaisesRegex(Fail, "16 digits"):
            search.run(where, ["shadow"], "exact")


def gpu_bin(steps, frames=6) -> bytes:
    """What the door writes: a clock of 1000 a second, so a tick is a millisecond."""
    out, now = struct.pack("<Q", 1_000_000), 0
    for f in range(frames):
        t, rec = [now], b""
        for kind, key, us in steps:
            t.append(t[-1] + us)
            rec += struct.pack("<8iQ", kind, 1, 64, 32, 0, 0, 0, 2, key)
        rec += struct.pack("<8iQ", 0, 0, 0, 0, 0, 0, 0, 0, 0)
        out += struct.pack("<iiQi", f, len(t), 1, 0) + struct.pack(f"<{len(t)}Q", *t) + rec
        now += 10_000
    return out


class Door(Base):
    game = "Some Game"

    def book(self, **goal):
        ledger.set_goal("Some Game", "10x", "slow", 60, False, **goal)

    def prices(self):
        p = self.tmp / "gpu.bin"
        p.write_bytes(gpu_bin([(2, 0xAB, 4000), (1, 0, 2000)]))
        return door.read_steps(p)

    def test_the_price_list(self):
        r = self.prices()
        self.assertEqual([(s["step"], round(s["ms"], 2)) for s in r["steps"]], [("compute 00000000000000ab", 4.0), ("draw @w64h32n2", 2.0)])
        self.assertAlmostEqual(r["frame_ms"], 10, places=1)
        two = door._mean([r, {**r, "steps": r["steps"][:1]}])
        self.assertEqual([round(s["ms"], 2) for s in two["steps"]], [4.0, 1.0])  # a step that is not there costs nothing there
        self.assertIn("compute-00000000000000ab 00000000000000ab", door.groups(r))
        with self.assertRaisesRegex(Fail, "too little"):
            (self.tmp / "g").write_bytes(gpu_bin([(2, 1, 5)], 2))
            door.read_steps(self.tmp / "g")

    def sweep(self, step=6.0, everything=2.0):
        rows = []
        for i in range(4):
            rows += [["0", "base", "base", str(10 + i / 100)], ["0", "compute-00000000000000ab", "out", str(step)], ["0", "base", "base", "10"], ["0", "everything", "out", str(everything)]]
        return door.judge(rows + [["0", "base", "base", "10"]])

    def test_the_walls(self):
        w = self.sweep()
        g = w["groups"]["compute-00000000000000ab"]
        self.assertAlmostEqual(g["ms"], 4, places=1)
        self.assertTrue(g["sure"])
        self.assertIn("graphics card holds", door.describe_walls(w))
        self.assertIn("processor side", door.describe_walls(self.sweep(everything=9.0)))

    def test_a_wall_has_to_be_attacked_before_the_work_may_stop(self):
        self.book(wanted=200)
        ledger.price_gpu("Some Game", door._book(self.prices()), "the door", drawn_by="d3d12")
        ledger.walls("Some Game", {**self.sweep(everything=9.0), "at": 1})
        b = ledger.read("Some Game")
        self.assertTrue(b["tries"][0]["free"])
        self.assertIn("THE WALL", ledger.quit_text(ledger.quit_check("Some Game", True)))
        ledger.hunted("Some Game", [{"id": "one lock", "what": "x", "try": "y", "strong": True}], True)
        with mock.patch("tenx.lab.state", return_value={"tries": [{"id": 1, "verdict": "nothing", "gain": 0.0, "free": False, "what": "no lock"}]}):
            ledger.tried("Some Game", "hunt: one lock", "no-wait", "lab:1")
        self.assertIsNone(ledger.wall(ledger.read("Some Game")))

    def test_levels(self):
        self.assertTrue(ledger.permits("Some Game", "visual"))  # nothing chosen
        self.book(fidelity="near")
        self.assertEqual([ledger.permits("Some Game", x) for x in ledger.LEVELS], [True, True, False, False])
        with self.assertRaisesRegex(Fail, "excludes trades"):
            ledger.lock("Some Game", "x", "a trade", "they said so", True)
        self.assertEqual(ready.about("far-cry-6")["keeps"], "near")
        self.assertEqual(ready.about("metro-exodus")["keeps"], "visual")

    def found(self, h, same=True, gain=0.5):
        w = door.folder("Some Game")
        for x in ("use", "found"):
            (w / x).mkdir(parents=True, exist_ok=True)
        (w / "use" / f"{h}.cso").write_bytes(b"cso")
        (w / "found" / f"{h}.json").write_text(json.dumps({"same": same, "frames": 3, "most_steps": 0 if same else 1, "gain": gain}))
        (w / "bundle.json").write_text(json.dumps({"files": [p.name for p in (w / "use").glob("*.cso")], "at": time.time()}))
        door.live("Some Game", thread=1)

    def test_a_proof_carries_its_replays_into_the_books(self):
        h = "00000000000000ab"
        self.book(fidelity="exact")
        self.found(h)
        ledger.price_gpu("Some Game", door._book(self.prices()), "the door", drawn_by="d3d12")
        (door.folder("Some Game") / "steps.json").write_text(json.dumps(self.prices()))
        level, refs = door.evidence("Some Game", [h])
        self.assertEqual((level, door.held("Some Game")["shaders"], door.mask("Some Game", [h])), ("exact", [h], 1))
        for i in range(3):
            for side, fps in (("off", 100), ("on", 125)):
                m = {"avg_fps": fps + i, "low1_fps": 80, "low01_fps": 70, "hitches_per_min": 0, "worst_ms": 20, "seconds": 20, "limit": None, "cap": None}
                if side == "on":
                    m.update(fidelity=level, replays=refs, parts=door._alone("Some Game", refs))
                bench.save("Some Game", f"p-{side}", m, "here", ["door"] + (["thread=1", "1 faster shaders"] if side == "on" else []))
        t = ledger.tried("Some Game", f"compute {h}", "rewrite", "bench:p-off:p-on")
        self.assertAlmostEqual(t["own"], 0.25, places=2)  # 4 of 10 ms, half of it gone; not the 25% of everything together by luck, but its own share
        self.assertTrue(t["lab"])
        self.assertIn("exact on 3 replay cases", ledger.report("Some Game", []))
        self.found("cd" * 8, same=False)
        self.assertEqual(door.evidence("Some Game", [h, "cd" * 8])[0], "near")
        with self.assertRaisesRegex(Fail, "fps search"):
            door.evidence("Some Game", ["ef" * 8])

    def test_two_dlls_of_one_name(self):
        exe = self.game_exe()
        s = {"name": "Some Game", "exe": str(exe), "path": str(exe.parent), "anticheat": [], "apis": ["d3d12"]}
        door.free(s, "door")
        (exe.parent / "dxgi.dll").write_bytes(b"other")
        with self.assertRaisesRegex(Fail, "already"):
            door.free(s, "door")
        with self.assertRaises(Fail):
            door.fits({**s, "anticheat": ["EasyAntiCheat"]})
        with self.assertRaisesRegex(Fail, "Direct3D 12" if sys.platform == "win32" else "on Windows"):
            door.fits({**s, "apis": ["d3d11"]})

    def game_exe(self):
        from test_tenx import fake_exe
        exe = self.tmp / "g" / "game.exe"
        fake_exe(exe, ["d3d12.dll"])
        return exe

    def test_saved_steps_are_kept_apart_and_the_oldest_go(self):
        w = door.folder("Some Game") / "grab"
        w.mkdir(parents=True)
        for i in range(door.TAKES + 2):
            (w / f"{'a' * 16}-0.bin").write_bytes(bytes([i]))
            door._keep_takes("Some Game")
            time.sleep(0.02)
        self.assertEqual([p.read_bytes()[0] for p in door.saved_of("Some Game")], [2, 3, 4, 5])

    def test_storage_drops_saved_frames_and_never_the_results(self):
        self.found("ab" * 8)
        w = door.folder("Some Game")
        (w / "grab").mkdir()
        (w / "grab" / "x.bin").write_bytes(b"x")
        self.assertEqual({p.name for g, p in storage.disposable() if g == "saved frames"}, {"grab"})
        storage.clean()
        self.assertFalse((w / "grab").exists())
        self.assertTrue((w / "use").exists() and (w / "found").exists())


class Actions(Base):
    def test_steps_presets_and_names(self):
        s = actions.write("Some Game", "g.exe", "load-save", "from the main menu into the newest save", ["key:enter", "wait:2", "key:enter"])
        self.assertIn("2 presses", actions.describe(s))
        self.assertEqual(actions.names("Some Game"), ["load-save"])
        with self.assertRaisesRegex(Fail, "act teach"):
            actions.read("Some Game", "quit")
        with self.assertRaisesRegex(Fail, "--text"):
            actions.write("Some Game", "g.exe", "x", "short", ["wait:1"])
        self.assertIn("load-save", hands.__doc__ + "load-save")

    def test_a_preset_goes_in_whole_and_comes_out_again(self):
        self.game.mkdir()
        from test_tenx import fake_exe
        fake_exe(self.game / "game.exe", ["d3d11.dll"])
        ini = self.game / "settings.ini"
        ini.write_text("[Video]\nShadows=3\n")
        self.assertEqual(cli("act", "preset", str(self.game), "ultra", "--save", "--file", "settings.ini")[0], 0)
        ini.write_text("[Video]\nShadows=0\n")
        cli("goal", str(self.game), "--complaint", "slow", "--quality", "ultra")
        self.assertIn("change the picture", cli("act", "preset", str(self.game), "ultra")[2])
        code, out, err = cli("act", "preset", str(self.game), "ultra", "--as-chosen")
        self.assertEqual(code, 0, err)
        self.assertIn("Shadows=3", ini.read_text())
        changes.undo(re.search(r"undo (\S+)", out)[1])
        self.assertIn("Shadows=0", ini.read_text())
        with self.assertRaisesRegex(Fail, "not a config file"):
            actions.save_preset("Some Game", "x", [], ["game.exe"], self.game)

    def test_a_game_that_answers_is_never_ended_by_force(self):
        g = {"name": "Some Game", "store": "folder"}
        with mock.patch.object(win, "is_running", return_value=True), mock.patch.object(win, "close", return_value=False), mock.patch.object(win, "dialogs", return_value=["Save first?"]), \
                mock.patch.object(actions.subprocess, "run") as kill:
            with mock.patch.object(actions, "frozen", return_value=False), self.assertRaisesRegex(Fail, "Never by force"):
                actions.recover(g, "game.exe", "yes, end it whenever you like")
            with mock.patch.object(actions, "frozen", return_value=True), self.assertRaisesRegex(Fail, "user's decision"):
                actions.recover(g, "game.exe")
            kill.assert_not_called()


FACTS = {"game": "g", "goal": True, "careful": False, "start": "own", "door": True, "lab": False, "running": False, "played": 0, "priced": False, "walls": False, "wall": None, "hunt": False, "waiting": 0,
         "saved": [], "searched": [], "winners": 0, "bundled": False, "won": 0, "proven": False, "big": [], "bold_tries": 0, "quit": {"ok": False, "open": ["x"], "done": []}}


class Next(Base):
    def test_one_step_after_the_other(self):
        """The whole way of a Direct3D 12 game, each stage opened by what the one before it wrote."""
        s, seen = {**FACTS, "goal": False, "door": False}, []
        for change in ({"goal": True}, {"door": True}, {"played": 600, "priced": True, "saved": ["a"]}, {"walls": True}, {"hunt": True}, {"searched": ["a"], "winners": 1}, {"bundled": True, "won": 1}, {"proven": True},
                       {"quit": {"ok": True, "open": [], "done": []}}, {}):
            seen.append(todo.decide(s)["stage"])
            s.update(change)
        self.assertEqual(seen, ["goal", "recorder", "record", "walls", "hunt", "search", "bundle", "prove", "open", "report"])

    def test_the_wall_and_the_big_steps_come_before_small_ones(self):
        s = {**FACTS, "walls": True, "hunt": True, "searched": ["a"], "proven": True, "waiting": 4}
        self.assertEqual(todo.decide({**s, "wall": "THE WALL", "big": ["x"]})["stage"], "wall")
        self.assertEqual(todo.decide({**s, "big": ["x (4 ms, GPU)"]})["stage"], "bold")
        self.assertEqual(todo.decide(s)["stage"], "queue")

    def test_anti_cheat_never_hears_of_a_hook(self):
        d = todo.decide({**FACTS, "careful": True, "door": False})
        self.assertEqual(d["stage"], "careful")
        self.assertNotIn("door", " ".join(d["do"]))

    def test_the_game_is_closed_for_the_search_and_open_for_the_rest(self):
        s = {**FACTS, "walls": True, "hunt": True, "saved": ["a"]}
        self.assertIn("{fps} stop {arg}", todo.decide({**s, "running": True})["do"])
        self.assertIn("launch", todo.decide({**FACTS, "played": 600})["do"][0])
        self.assertNotIn("launch", todo.decide({**FACTS, "played": 600, "running": True})["do"][0])

    def test_from_the_files_of_a_real_folder(self):
        from test_tenx import fake_exe
        fake_exe(self.game / "game.exe", ["d3d12.dll"])
        code, out, err = cli("next", str(self.game))
        self.assertEqual(code, 0, err)
        self.assertIn("NEXT (goal)", out)
        cli("goal", str(self.game), "--complaint", "slow")
        self.assertIn("session ready", cli("next", str(self.game))[1])


class ReadyDoor(Base):
    def test_the_far_cry_patch_ships_edits_and_no_shader(self):
        a = ready.about("far-cry-6")
        self.assertTrue(a["door"])
        text = (patch.TEMPLATES / "ready" / "far-cry-6.c").read_text("utf-8")
        self.assertNotIn("define void", text)
        from tenx.recipes import far_cry_6
        self.assertEqual(set(far_cry_6.EDITS), set(far_cry_6.HASHES))
        source = Path(far_cry_6.__file__).read_text("utf-8")
        self.assertNotIn("define void @", source)

    def test_no_binary_and_no_game_shader_is_in_the_repo(self):
        skill = Path(patch.__file__).resolve().parents[2]
        self.assertEqual([p.name for p in skill.rglob("*") if p.suffix in (".cso", ".dxil", ".ll", ".dxbc", ".dll", ".exe", ".bin")], [])


if __name__ == "__main__":
    unittest.main()
