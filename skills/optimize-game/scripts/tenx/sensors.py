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

NV = ["utilization.gpu", "power.draw", "enforced.power.limit", "clocks.gr", "clocks.max.gr", "temperature.gpu", "memory.used", "memory.total",
      "clocks_event_reasons.active"]
REASONS = {0x4: "power limit", 0x8: "hardware slowdown", 0x20: "heat", 0x40: "heat (hardware)", 0x80: "power brake"}
COUNTERS = {"cpu": r"\Processor Information(_Total)\% Processor Utility", "clock": r"\Processor Information(_Total)\% Processor Performance",
            "cores": r"\Processor Information(*)\% Processor Time", "zones": r"\Thermal Zone Information(*)\Temperature",
            "gpu3d": r"\GPU Engine(*engtype_3D)\Utilization Percentage", "disk": r"\PhysicalDisk(_Total)\% Idle Time",
            "free_mb": r"\Memory\Available MBytes"}


class _Value(C.Structure):
    _fields_ = [("status", C.c_uint32), ("value", C.c_double)]


class _Item(C.Structure):
    _fields_ = [("name", C.c_wchar_p), ("v", _Value)]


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
                self.nv.append(dict(zip(NV, map(num, p))))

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
            self.rows.append(row)
        pdh.PdhCloseQuery(q)

    def summary(self) -> dict:
        out: dict = {"seconds": max(len(self.rows), len(self.nv))}

        def one(k):
            return [next(iter(r[k].values())) for r in self.rows if r.get(k)]

        def mean(xs):
            return round(st.fmean(xs), 1) if xs else None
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
                          "held_back_by": {k: v for k, v in why.items() if v >= 0.05}}
        else:
            load = [sum(r["gpu3d"].values()) for r in self.rows if r.get("gpu3d")]
            if load:
                out["gpu"] = {"busy": round(min(100, st.fmean(load)), 1)}
        return out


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
    if s.get("disk_busy") is not None:
        L.append(f"Disk {s['disk_busy']:.0f}% busy, at least {s.get('free_ram_mb', 0)} MB of memory free")
    L += ["Not used: " + "; ".join(idle)] if idle else []
    return "\n".join(L) or "Nothing could be read."
