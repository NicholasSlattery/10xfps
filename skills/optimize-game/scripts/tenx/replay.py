"""Offline worker for trusted local adapters. Each candidate gets a fresh process."""
from __future__ import annotations

import ctypes
import importlib.util
import json
import os
import random
import statistics
import struct
import sys
import time
from pathlib import Path

HEADER = struct.Struct("<4I")
LIMIT = 64 << 20
FIELDS = ("return", "writes", "effects")


def record(stream, data: bytes, result: bytes, writes: bytes, effects: bytes) -> None:
    """Capture one completed call, in the same format as capture.h."""
    parts = (data, result, writes, effects)
    if any(type(x) is not bytes for x in parts) or not any(parts[1:]):
        raise ValueError("Use bytes for every field and record at least one observable byte.")
    lengths = list(map(len, parts))
    if stream.tell() + HEADER.size + sum(lengths) > LIMIT:
        raise ValueError("Capture exceeds 64 MiB.")
    stream.write(HEADER.pack(*lengths))
    for field in parts:
        stream.write(field)


def records(path):
    if path.stat().st_size > LIMIT:
        raise ValueError("Capture exceeds 64 MiB.")
    with path.open("rb") as f:
        while header := f.read(HEADER.size):
            if len(header) != HEADER.size:
                raise ValueError("Truncated capture header.")
            sizes = HEADER.unpack(header)
            if sum(sizes) > LIMIT or not any(sizes[1:]):
                raise ValueError("Invalid capture lengths or no observable output.")
            parts = tuple(f.read(n) for n in sizes)
            if tuple(map(len, parts)) != sizes:
                raise ValueError("Truncated capture data.")
            yield parts[0], parts[1:]


def native(library, sizes, symbol="replay"):
    """C ABI for C, C++, Rust etc. sizes = (return bytes, write bytes, effect bytes)."""
    fn = getattr(ctypes.CDLL(str(Path(library).resolve())), symbol)
    fn.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    fn.restype = ctypes.c_int

    def run(data):
        a, b, c = sizes(data) if callable(sizes) else sizes
        if min(a, b, c) < 0 or not 0 < a + b + c <= LIMIT:
            raise ValueError("Invalid output size.")
        out = ctypes.create_string_buffer(a + b + c)
        if fn(ctypes.create_string_buffer(data), len(data), out, len(out)) != 0:
            raise ValueError("Native adapter reported failure.")
        raw = out.raw
        return raw[:a], raw[a:a+b], raw[a+b:]

    return run


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def check(fn, data, expected, case):
    compare_bytes(fn(data), expected, case)


def compare_bytes(got, expected, case):
    if type(got) is not tuple or len(got) != 3 or any(type(x) is not bytes for x in got):
        raise ValueError("run must return three byte strings in a tuple.")
    for field, a, b in zip(FIELDS, expected, got):
        if a != b:
            offset = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            raise ValueError(f"Case {case}, {field} differs at byte {offset} (lengths {len(a)}, {len(b)}).")


def prepare(original, path, seed, count):
    counts = dict(captured=0, edge=0, random=0)
    rng = random.Random(seed)
    with path.open("wb") as f:
        for data, expected in records(Path("calls.bin")):
            check(original.run, data, expected, f"captured {counts['captured']}")
            record(f, data, *expected)
            counts["captured"] += 1
            if counts["captured"] > 10000:
                raise ValueError("Keep at most 10000 representative calls.")
        for kind, cases in (("edge", original.edges()), ("random", (original.random_case(rng) for _ in range(count)))):
            for data in cases:
                if counts[kind] >= 10000:
                    raise ValueError("Too many generated cases.")
                record(f, data, *original.run(data))
                counts[kind] += 1
    if not all(counts.values()):
        raise ValueError("Need captured calls, edge cases and seeded random inputs.")
    return counts


def measure(module, calls, rounds):
    # Check even the timed outputs. Bound batches for large textures.
    batch = max(1, min(10000 // len(calls), (8 << 20) // sum(sum(map(len, out)) for _, out in calls)))
    elapsed = 0
    for i in range(0, rounds, batch):
        work = calls * min(batch, rounds - i)
        start = time.perf_counter_ns()
        results = [module.run(data) for data, _ in work]
        elapsed += time.perf_counter_ns() - start
        for j, got in enumerate(results):
            compare_bytes(got, work[j][1], j % len(calls))
        del results
    return elapsed / (len(calls) * rounds)


def traffic(module, calls):
    if not hasattr(module, "traffic"):
        return None
    counts = [module.traffic(data) for data, _ in calls]
    if any(len(pair) != 2 or any(type(n) is not int or n < 0 for n in pair) for pair in counts):
        raise ValueError("traffic must return nonnegative read and write byte counts.")
    return [statistics.mean(col) for col in zip(*counts)]


def compare(original, candidate, path, captured, repeats):
    cases = list(records(path))
    for order in (range(len(cases)), reversed(range(len(cases)))):
        for i in order:
            for module in (original, candidate):
                check(module.run, *cases[i], i)
    calls = cases[:captured]
    times = [[], []]
    modules = (original, candidate)
    # Calibrate once, use identical work per side. Only representative calls are timed.
    ns = max(measure(m, calls, 1) for m in modules)
    rounds = max(1, min(10000, int(5_000_000 / max(ns * captured, 1))))
    for r in range(repeats):
        for i in (r % 2, 1 - r % 2):
            times[i].append(measure(modules[i], calls, rounds))
    for i, (data, expected) in enumerate(cases):
        for module in modules:
            check(module.run, data, expected, i)
    medians = list(map(statistics.median, times))
    if min(medians) <= 0:
        raise ValueError("Timer resolution too low.")
    return dict(ns_per_call=times, median_ns=medians, speedup=medians[0] / medians[1],
                faster=max(times[1]) < min(times[0]) * 0.97, calls_per_round=rounds * captured,
                adapter_bytes_read_written=[traffic(m, calls) for m in modules])


if __name__ == "__main__":
    if os.name == "nt":
        ctypes.windll.kernel32.SetErrorMode(0x8003)  # a bad adapter must not open a crash dialog
    sys.modules["replay"] = sys.modules[__name__]
    sys.path.append(str(Path.cwd()))
    name, corpus, first, second = sys.argv[1:]
    # Never load stale bytecode after two same-size edits within one second.
    sys.pycache_prefix = str(Path(corpus).parent / "unused")
    try:
        ref = load("original")
        if name == "original":
            result = prepare(ref, Path(corpus), int(first), int(second))
        else:
            result = compare(ref, load(name), Path(corpus), int(first), int(second))
        print(json.dumps(result))
    except Exception as exc:
        sys.exit(f"{type(exc).__name__}: {exc}")
