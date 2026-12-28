"""Exercise capture, replay and the handoff to a simulated lab. No installed games."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/optimize-game/scripts"))
import fps
from tenx import Fail, bench, lab, ledger, patch, replay, rewrite, storage

ORIGINAL = """
def run(data):
    return data[::-1], data, b'!'
def edges():
    return [b'', b'x', bytes(range(256))]
def random_case(rng):
    return rng.randbytes(rng.randrange(65))
def traffic(data):
    return len(data), len(data) * 2
"""


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, TENXFPS_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        exe = Path(tmp.name) / "toy.exe"
        exe.write_bytes(b"toy")
        self.scan = dict(name="toy", exe=str(exe), anticheat=[])
        if sys.platform != "win32":
            allowed = mock.patch.object(patch, "allowed")
            allowed.start()
            self.addCleanup(allowed.stop)
        ledger.set_goal("toy", "10x", "hitch", 60, False, fidelity="exact")
        r = rewrite.new(self.scan, "sort", "hitch at 7s", "sort=1", "bytes, reversed bytes, copy, event")
        self.d = Path(r["folder"])
        (self.d / "original.py").write_text(ORIGINAL)
        (self.d / "fast.py").write_text("def run(data): return bytes(reversed(data)), data, b'!'")
        with (self.d / "calls.bin").open("wb") as f:
            replay.record(f, b"abc", b"cba", b"abc", b"!")

    def run_cases(self, *names):
        return rewrite.run(self.scan, "sort", names or ["fast"], count=12, repeats=3)

    def test_mismatches_and_crash_do_not_disqualify_good_adapter(self):
        for name, expr in (("value", "b'cba', data, b'!'"), ("state", "data[::-1], b'', b'!'"),
                           ("effect", "data[::-1], data, b'?'")):
            (self.d / (name + ".py")).write_text("def run(data): return " + expr)
        (self.d / "bad.py").write_text("import os; os._exit(17)")
        result = self.run_cases("value", "state", "effect", "bad", "fast")
        self.assertEqual(result["counts"], {"captured": 1, "edge": 3, "random": 12})
        for row, why in zip(result["candidates"], ("return differs", "writes differs", "effects differs", "17")):
            self.assertFalse(row["matched"])
            self.assertIn(why, row["reason"])
            self.assertNotIn("speedup", row)
        last = result["candidates"][-1]
        self.assertTrue(last["matched"])
        self.assertEqual([len(x) for x in last["ns_per_call"]], [3, 3])
        self.assertEqual(last["adapter_bytes_read_written"], [[3, 6], None])
        self.assertEqual(ledger.results("toy"), [])
        self.assertEqual(result["corpus"], self.run_cases()["corpus"])

    def test_stale_or_wrong_target(self):
        self.run_cases()
        def evidence(name="sort/fast", key="sort=1"):
            return rewrite.evidence(self.scan, [name], [key])
        self.assertTrue(evidence())
        self.assertRaises(Fail, evidence, "sort/no")
        self.assertRaises(Fail, evidence, "sort/fast", "sort=2")
        (self.d.parents[1] / "patch.c").write_text("changed")
        self.assertRaisesRegex(Fail, "Stale", evidence)
        Path(self.scan["exe"]).write_bytes(b"another build")
        self.assertRaisesRegex(Fail, "Different game", self.run_cases)

    def test_unknown_reference_empty_and_truncated_capture(self):
        self.run_cases()
        for data, why in ((b"", "Need captured"), (b"x", "Truncated"), (replay.HEADER.pack(1, 1, 1, 1) + b"1234", "return differs")):
            (self.d / "calls.bin").write_bytes(data)
            self.assertRaisesRegex(Fail, why, self.run_cases)
            self.assertFalse((self.d / "report.json").exists())

    def test_nondeterministic_reference_and_timed_mismatch(self):
        (self.d / "original.py").write_text(ORIGINAL.replace("data[::-1]", "data[::-1] if data else __import__('os').urandom(16)"))
        self.assertFalse(self.run_cases()["candidates"][0]["matched"])
        (self.d / "original.py").write_text(ORIGINAL)
        (self.d / "fast.py").write_text("n = 0\ndef run(data):\n global n\n n += 1\n return data[::-1], data, b'?' if n==40 else b'!'")
        self.assertIn("effects differs", self.run_cases()["candidates"][0]["reason"])

    def test_restrictions_and_storage(self):
        self.assertRaises(Fail, rewrite.directory, "toy", "../x")
        self.assertRaises(Fail, self.run_cases, "../original")
        self.assertRaises(Fail, self.run_cases, "original")
        self.assertRaises(Fail, rewrite.enabled, ["m 0x0 i 0 1"])
        self.assertRaises(Fail, ledger.lock, "toy", "toy", "trade", "yes", True)
        self.assertRaises(Fail, rewrite.for_keep, self.scan, {}, [], "")
        storage.clean()
        self.assertTrue((self.d / "calls.bin").exists())
        self.assertGreater(storage.report()["kept"]["lab"], 0)
        if sys.platform == "win32":
            self.scan["anticheat"] = ["protected"]
            self.assertRaisesRegex(Fail, "protected", self.run_cases)

    def test_hitch_needs_a_tail_win_and_no_regression(self):
        for label, avg, low, hitches in (("off", 100, 50, 8), ("avg", 130, 50, 8), ("low", 110, 40, 2), ("good", 100, 50, 2)):
            for _ in range(3):
                bench.save("toy", label, dict(avg_fps=avg, low1_fps=low, low01_fps=30, hitches_per_min=hitches,
                                              replays=[dict(step="hitch at 7s")]), "lake")
        for label, result in (("avg", "nothing"), ("low", "slower"), ("good", "faster")):
            self.assertEqual(ledger._proof("toy", "bench:off:" + label)["result"], result)

    def test_end_to_end_proof_and_receipt(self):
        state = {"game": "toy", "exe": "toy.exe", "bits": 64, "timer": False, "set": {"sort": "1"}, "spot": {"text": "lake"}}
        (lab.folder("toy") / "patch.c").write_text('on("sort")')
        with mock.patch.object(fps.games, "find", return_value=self.scan), mock.patch.object(fps.scan, "scan", return_value=self.scan), mock.patch("builtins.print"):
            self.assertEqual(fps.main(["rewrite", "run", "toy", "sort", "--candidate", "fast", "--json"]), 0)
            self.assertEqual(fps.main(["rewrite", "show", "toy", "sort"]), 0)
            self.assertEqual(fps.main(["lab", "prove", "toy", "--same-picture"]), 1)
            self.assertEqual(fps.main(["install", "toy"]), 1)
            def measure(s, where, dog, dll, items, side, seconds):
                return dict(avg_fps=100+20*side, low1_fps=80+10*side, low01_fps=70, hitches_per_min=0, trial=1, cap=None)
            with mock.patch.multiple(lab, state=lambda g: state, connect=lambda *a: None, build=lambda *a: (Path("p.dll"), "b"),
                                     _measure=measure), mock.patch.object(lab.win, "Watchdog"), mock.patch.object(lab.win, "in_front", return_value=False):
                self.assertEqual(fps.main(["lab", "prove", "toy", "--everything", "--name", "pk", "--exact", "sort/fast"]), 0)
        refs = rewrite.for_keep(self.scan, {"sort": "1"}, [], "pk")
        self.assertRaises(Fail, rewrite.for_keep, self.scan, {"sort": "2"}, [], "pk")
        ledger.tried("toy", "hitch at 7s", "rewrite", "bench:pk-off:pk-on")
        self.assertIn("exact on 132 replay cases", ledger.report("toy", []))
        built = dict(name="toy", dll=str(self.d.parent / "toy.dll"), ini=str(self.d.parent / "toy.ini"))
        puts = [built["dll"], built["ini"]]
        for file in puts:
            Path(file).write_bytes(b"built")
        rewrite.receipt("toy", built, refs)
        rewrite.check_install(self.scan, "toy", puts)
        Path(puts[0]).write_bytes(b"changed")
        self.assertRaises(Fail, rewrite.check_install, self.scan, "toy", puts)

    @unittest.skipUnless(sys.platform == "win32", "Windows native adapter")
    def test_native_capture_and_replay(self):
        try:
            env = patch.compiler(64)
        except Fail as e:
            self.skipTest(str(e))
        # Use the same native static library in a replay DLL and the lab's C build.
        parts = self.d / "parts"
        parts.mkdir()
        (parts / "kernel.cpp").write_text('''
extern "C" void reverse_bytes(const unsigned char *x, size_t n, unsigned char *out) {
    for (size_t i=0; i<n; ++i) out[i]=x[n-i-1];
}
''')
        before = patch.fingerprint(*patch.build_inputs(self.d))
        for tool, args in (("cl.exe", ["/c", "/O2", "/MT", "kernel.cpp"]), ("lib.exe", ["/out:kernel.lib", "kernel.obj"])):
            subprocess.run([shutil.which(tool, path=env["PATH"]), "/nologo", *args], cwd=parts, env=env, check=True, capture_output=True)
        self.assertNotEqual(before, patch.fingerprint(*patch.build_inputs(self.d)))
        (self.d / "toy.c").write_text(r'''
#include "capture.h"
#pragma comment(lib, "parts/kernel.lib")
void reverse_bytes(const unsigned char *, size_t, unsigned char *);
__declspec(dllexport) int replay(unsigned char *x, size_t n, unsigned char *out, size_t cap) {
    size_t i;
    if (cap != n*2+1) return -1;
    reverse_bytes(x, n, out);
    for (i=0; i<n; i++) out[n+i]=x[i];
    out[n*2]='!';
    return 0;
}
__declspec(dllexport) int capture(void) {
    FILE *f = _wfopen(TENX_CAPTURE, L"wb");
    if (!f) return 0;
    int ok = tenx_capture(f, "abc", 3, "cba", 3, "abc", 3, "!", 1);
    fclose(f);
    return ok;
}
''', encoding="utf-8")
        patch.cl(self.d, "toy.c", "toy.dll", 64, more=("/utf-8",))
        subprocess.run([sys.executable, "-c", "import ctypes; assert ctypes.CDLL(r'./toy.dll').capture()"], cwd=self.d, check=True)
        (self.d / "fast.py").write_text("from replay import native\nrun = native('toy.dll', lambda x: (len(x), len(x), 1))")
        self.assertTrue(self.run_cases()["candidates"][0]["matched"])
