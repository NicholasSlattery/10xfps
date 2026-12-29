"""How hard each part of the PC works while the game runs, and what holds it back: load, clocks, power, heat. Read-only, no admin.

Windows shows no real CPU temperature to programs without a driver of their own. What the firmware reports ("thermal zone") is
printed where there is one; it is often a sensor near the CPU, not the CPU itself."""
from __future__ import annotations

import ctypes as C
import re
import shutil
import statistics as st
import subprocess
import sys
import threading
import time

NV = ["utilization.encoder", "encoder.stats.sessionCount", "utilization.gpu", "power.draw", "enforced.power.limit", "clocks.gr", "clocks.max.gr", "temperature.gpu", "memory.used", "memory.total",
      "clocks_event_reasons.active"]
REASONS = {0x4: "power limit", 0x8: "hardware slowdown", 0x20: "heat", 0x40: "heat (hardware)", 0x80: "power brake"}
COUNTERS = {"cpu": r"\Processor Information(_Total)\% Processor Utility", "clock": r"\Processor Information(_Total)\% Processor Performance",
            "cores": r"\Processor Information(*)\% Processor Time", "zones": r"\Thermal Zone Information(*)\Temperature",
            "gpu3d": r"\GPU Engine(*engtype_3D)\Utilization Percentage", "disk": r"\PhysicalDisk(_Total)\% Idle Time",
            "free_mb": r"\Memory\Available MBytes", "power": r"\Energy Meter(*)\Power"}


class _Value(C.Structure):
    _fields_ = [("status", C.c_uint32), ("value", C.c_double)]


class _Item(C.Structure):
    _fields_ = [("name", C.c_wchar_p), ("v", _Value)]


def package(meters: dict[str, float]) -> float | None:
    """The whole processor's watts, from its own energy counter (Windows 11, no admin). Windows gives milliwatts, one meter per part of the chip."""
    w = [v / 1000 for k, v in meters.items() if "PKG" in k.upper()]
    return sum(w) if w and 0.5 < sum(w) < 1000 else None


class Watch:
    """with Watch() as w: ...; w.summary()"""

    def __init__(self, every: float = 1.0):
        self.every, self.rows, self.nv = every, [], []
        self.stop, self.threads, self.smi = threading.Event(), [], None

    def __enter__(self):
        if sys.platform == "win32":
            self.threads.append(threading.Thread(target=self._windows, daemon=True))
        if shutil.which("nvidia-smi"):
            self.smi = subprocess.Popen(["nvidia-smi", f"--query-gpu={','.join(NV)}", "--format=csv,noheader,nounits", "-l", "1"], stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.threads.append(threading.Thread(target=self._nvidia, daemon=True))
        for t in self.threads:
            t.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        if self.smi:
            self.smi.kill()
        for t in self.threads:
            t.join(5)

    def _nvidia(self):
        for line in self.smi.stdout:
            p = [x.strip() for x in line.split(",")]
            if len(p) == len(NV):
                def num(x):
                    try:
                        return float(int(x, 16)) if x.startswith("0x") else float(x)
                    except ValueError:
                        return None
                self.nv.append({**dict(zip(NV, map(num, p))), "at": time.time()})

    def _windows(self):
        try:
            pdh, q = C.WinDLL("pdh"), C.c_void_p()
        except OSError:
            return
        if pdh.PdhOpenQueryW(None, None, C.byref(q)):
            return
        handles = {}
        for k, path in COUNTERS.items():
            h = C.c_void_p()
            if pdh.PdhAddEnglishCounterW(q, path, None, C.byref(h)) == 0:
                handles[k] = h
        pdh.PdhCollectQueryData(q)
        while not self.stop.wait(self.every):
            pdh.PdhCollectQueryData(q)
            row = {}
            for k, h in handles.items():
                size, count = C.c_uint32(), C.c_uint32()
                pdh.PdhGetFormattedCounterArrayW(h, 0x8200, C.byref(size), C.byref(count), None)  # double, no cap at 100
                if not size.value:
                    continue
                buf = C.create_string_buffer(size.value)
                if pdh.PdhGetFormattedCounterArrayW(h, 0x8200, C.byref(size), C.byref(count), buf):
                    continue
                items = C.cast(buf, C.POINTER(_Item))
                row[k] = {items[i].name: items[i].v.value for i in range(count.value) if items[i].v.status in (0, 1)}
            self.rows.append({**row, "at": time.time()})
        pdh.PdhCloseQuery(q)

    def summary(self) -> dict:
        out: dict = {"seconds": max(len(self.rows), len(self.nv))}

        def one(k):
            return [next(iter(r[k].values())) for r in self.rows if r.get(k)]

        def mean(xs):
            return round(st.fmean(xs), 1) if xs else None
        cpu_watts = [w for r in self.rows if (w := package(r.get("power") or {}))]
        if cpu_watts:
            out["cpu_watts"] = mean(cpu_watts)
        cores = [{n: v for n, v in r["cores"].items() if "_Total" not in n} for r in self.rows if r.get("cores")]
        if cores:
            each = {n: st.fmean([c.get(n, 0) for c in cores]) for n in set().union(*cores)}
            out["cpu"] = {"threads": len(each), "busy": mean([st.fmean(c.values()) for c in cores]), "busiest_now": mean([max(c.values()) for c in cores]),
                          "clock_percent_of_base": mean(one("clock")), "idle_threads": sum(v < 10 for v in each.values())}
        zones = [max(v for v in r["zones"].values()) - 273.15 for r in self.rows if r.get("zones")]
        if zones and max(zones) > 45:  # many PCs have only a dummy sensor that says 28 C forever
            out.setdefault("cpu", {})["zone_c"] = [round(st.fmean(zones)), round(max(zones))]
        if one("disk"):
            out["disk_busy"] = round(max(0.0, 100 - st.fmean(one("disk"))), 1)
        if one("free_mb"):
            out["free_ram_mb"] = round(min(one("free_mb")))
        if self.nv:
            for r in self.nv:  # some laptop drivers report nonsense while the card sleeps
                if (r["power.draw"] or 0) > 1.6 * (r["enforced.power.limit"] or 1e9):
                    r["power.draw"] = None

            def nv(k):
                return [r[k] for r in self.nv if r[k] is not None]
            why = {name: round(sum(int(r[NV[-1]] or 0) & bit > 0 for r in self.nv) / len(self.nv), 2) for bit, name in REASONS.items()}
            out["gpu"] = {"busy": mean(nv("utilization.gpu")), "watts": mean(nv("power.draw")), "watts_allowed": mean(nv("enforced.power.limit")),
                          "mhz": mean(nv("clocks.gr")), "mhz_max": mean(nv("clocks.max.gr")), "temp_c": [mean(nv("temperature.gpu")), max(nv("temperature.gpu"), default=None)],
                          "memory_mb": [max(nv("memory.used"), default=None), max(nv("memory.total"), default=None)],
                          "held_back_by": {k: v for k, v in why.items() if v >= 0.05},
                          "encoder": mean(nv("utilization.encoder")), "encoding": max(nv("encoder.stats.sessionCount"), default=None)}
            if out.get("cpu_watts") and out["gpu"]["watts"]:
                out["watts"] = round(out["cpu_watts"] + out["gpu"]["watts"], 1)
        else:
            load = [sum(r["gpu3d"].values()) for r in self.rows if r.get("gpu3d")]
            if load:
                out["gpu"] = {"busy": round(min(100, st.fmean(load)), 1)}
        return out


# --- does the whole computer stop now and then? ----------------------------------------------------------------------
# Laptop makers' tools ask the firmware for readings every few seconds, and while the firmware answers, no program runs on any core. In a game
# that is a hitch every 5 s that no profiler of the game can explain. Two clocks on two cores see it, and the cycle counters name who was at work.

CLOCK = """import sys,time
p=time.perf_counter;end=p()+float(sys.argv[1]);a=p()
while a<end:
    b=p()
    if b-a>.003: print(a,b,flush=True)
    a=b"""


def _work() -> dict[tuple[int, str], int]:
    """Processor cycles used so far, per program, also for those of the system. No admin needed."""
    size, out = C.c_ulong(1 << 20), {}
    while True:
        buf = C.create_string_buffer(size.value)
        status = C.WinDLL("ntdll").NtQuerySystemInformation(5, buf, size, C.byref(size)) & 0xFFFFFFFF
        if status != 0xC0000004:  # too small: it says how much it wants
            break
        size.value += 1 << 16
    if status or C.sizeof(C.c_void_p) != 8:
        return {}
    at, base = 0, C.addressof(buf)
    while True:
        step, cycles = C.c_uint32.from_buffer(buf, at).value, C.c_uint64.from_buffer(buf, at + 24).value
        n, where = C.c_uint16.from_buffer(buf, at + 56).value, C.c_uint64.from_buffer(buf, at + 64).value
        pid = C.c_uint64.from_buffer(buf, at + 80).value
        out[pid, C.wstring_at(where, n // 2) if where and base <= where < base + len(buf) else "idle"] = cycles
        if not step:
            return out
        at += step


def together(clocks: list[list[tuple[float, float]]], least: float = 0.003) -> list[tuple[float, float]]:
    """The gaps that every clock saw at the same time. One program that has to wait its turn is seen by one clock only."""
    out = []
    for a, b in clocks[0]:
        for other in clocks[1:]:
            hit = next(((max(a, x), min(b, y)) for x, y in other if x < b and y > a), None)
            if not hit:
                break
            a, b = hit
        else:
            if b - a >= least:
                out.append((a, b))
    return out


def at_work(rows: list[tuple[float, dict]], events: list[float], before: float = 0.06, after: float = 0.05) -> list[dict]:
    """Programs that do most of their work right at the stops, although they had all the time in between."""
    if len(rows) < 3 or not events:
        return []
    near: dict = {}
    for (t0, a), (t1, b) in zip(rows, rows[1:]):
        for i, e in enumerate(events):
            if t1 > e - before and t0 < e + after:
                for k, v in b.items():
                    if v > a.get(k, v):
                        near.setdefault(k, {}).setdefault(i, 0)
                        near[k][i] += v - a[k]
                break
    fair, out = len(events) * (before + after) / (rows[-1][0] - rows[0][0]), []
    for k, hits in near.items():
        total = rows[-1][1].get(k, 0) - rows[0][1].get(k, 0)
        share = sum(hits.values()) / total if total > 0 else 0
        if k[1] != "idle" and len(hits) >= max(2, len(events) - 1) and share > max(0.3, 3 * fair):
            out.append({"program": k[1], "pid": k[0], "share": round(share, 2)})
    return sorted(out, key=lambda x: -x["share"])


def stops(seconds: float) -> dict:
    flags = getattr(subprocess, "HIGH_PRIORITY_CLASS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    clocks = [subprocess.Popen([sys.executable, "-c", CLOCK, str(seconds)], stdout=subprocess.PIPE, text=True, creationflags=flags) for _ in range(2)]
    rows, end = [], time.perf_counter() + seconds
    while time.perf_counter() < end:
        rows.append((time.perf_counter(), _work() if sys.platform == "win32" else {}))
        time.sleep(0.01)
    seen = together([[tuple(map(float, x.split())) for x in c.communicate(timeout=30)[0].splitlines()] for c in clocks])
    groups = [e for i, e in enumerate(seen) if i == 0 or e[0] - seen[i - 1][0] > 1]  # two stops shortly after each other are one event
    gaps = [b[0] - a[0] for a, b in zip(groups, groups[1:])]
    return {"seconds": seconds, "stops": [{"at": round(a - rows[0][0], 2), "ms": round((b - a) * 1000, 1)} for a, b in seen], "events": len(groups),
            "every": round(st.median(gaps), 2) if len(gaps) > 1 and max(gaps) < 1.3 * min(gaps) else None, "programs": at_work(rows, [e[0] for e in groups])}


def describe_stops(r: dict) -> str:
    if not r["events"]:
        return f"The computer never stopped as a whole in {r['seconds']:.0f} s. Hitches in the game have their cause in the game, its driver or its files."
    worst = max(x["ms"] for x in r["stops"])
    L = [f"! The WHOLE computer stopped {r['events']} times in {r['seconds']:.0f} s, up to {worst:.0f} ms, on all cores at once" + (f", every {r['every']:g} s" if r["every"] else "")
         + ". Every game hitches then. No patch of a game cures that."]
    if r["programs"]:
        L.append("At work at just those moments: " + ", ".join(f"{p['program']} ({p['share']:.0%} of its work)" for p in r["programs"][:6]))
        L.append("Is one of them a tool of the PC's maker, a fan or light control, or a hardware monitor? Ask the user to close its window, and measure again. "
                 "Do not stop services yourself.")
    else:
        L.append("No program stands out: a driver or the firmware. Look for tools of the PC's maker and hardware monitors that are open.")
    return "\n".join(L)


def describe(s: dict) -> str:
    L, idle = [], []
    g, c = s.get("gpu") or {}, s.get("cpu") or {}
    if g:
        watts = f", {g['watts']:.0f} W" + (f" of {g['watts_allowed']:.0f} W allowed" if g.get("watts_allowed") else "") if g.get("watts") else ""
        rest = (f", {g['mhz']:.0f} of {g['mhz_max']:.0f} MHz, {g['temp_c'][0]:.0f} C (peak {g['temp_c'][1]:.0f}), memory {g['memory_mb'][0]:.0f} of {g['memory_mb'][1]:.0f} MB"
                if g.get("mhz") else "")
        L.append(f"Graphics card: {g['busy']:.0f}% busy{watts}{rest}")
        if g.get("held_back_by") and g["busy"] >= 50:  # a card with nothing to do is not held back
            L.append("  held back by: " + ", ".join(f"{k} {v:.0%} of the time" for k, v in g["held_back_by"].items()))
        if g["busy"] < 85:
            idle.append(f"the graphics card ({100 - g['busy']:.0f}% unused: the CPU or a wait is the limit)")
        mem = g.get("memory_mb") or [None, None]
        if mem[0] and mem[1] and mem[0] > 0.93 * mem[1]:
            L.append("  ! video memory is full: textures get moved over the bus, which hitches")
    if c.get("busy") is not None:
        L.append(f"CPU: {c['busy']:.0f}% busy over {c['threads']} threads, the busiest one {c['busiest_now']:.0f}%"
                 + (f", clock {c['clock_percent_of_base']:.0f}% of base" if c.get("clock_percent_of_base") else "")
                 + (f", firmware sensor {c['zone_c'][0]} C (peak {c['zone_c'][1]})" if c.get("zone_c") else ", temperature not readable without a driver (HWiNFO shows it)"))
        if c["idle_threads"] >= c["threads"] / 4:
            idle.append(f"{c['idle_threads']} of {c['threads']} CPU threads: work on the main thread could move there")
    if s.get("cpu_watts"):
        L.append(f"Processor: {s['cpu_watts']:.0f} W" + (f", with the card {s['watts']:.0f} W" if s.get("watts") else ""))
    if g.get("encoder") or g.get("encoding"):
        L.append(f"  ! Something records or streams video with this card ({g.get('encoding') or 0:.0f} at work, encoder {g.get('encoder') or 0:.0f}% busy). It takes power and time from the game: both sides of a comparison need the same")
    if s.get("disk_busy") is not None:
        L.append(f"Disk {s['disk_busy']:.0f}% busy, at least {s.get('free_ram_mb', 0)} MB of memory free")
    L += ["Not used: " + "; ".join(idle)] if idle else []
    return "\n".join(L) or "Nothing could be read."
