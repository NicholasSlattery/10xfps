"""The machine: hardware, and the Windows settings that quietly cost frames. Read-only."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import display

PS = r"""
$ErrorActionPreference='SilentlyContinue'
$cpu=Get-CimInstance Win32_Processor | Select-Object -First 1
$mem=@{}
Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*' | ForEach-Object { if($_.DriverDesc -and $_.'HardwareInformation.qwMemorySize'){$mem[$_.DriverDesc]=[math]::Round($_.'HardwareInformation.qwMemorySize'/1MB)} }
$gpu=@(Get-CimInstance Win32_VideoController | ForEach-Object { [ordered]@{name=$_.Name;vram_mb=$mem[$_.Name];driver=$_.DriverVersion;driver_date=if($_.DriverDate){$_.DriverDate.ToString('yyyy-MM-dd')}} })
$ram=@(Get-CimInstance Win32_PhysicalMemory | ForEach-Object { [ordered]@{gb=[math]::Round($_.Capacity/1GB);rated=$_.Speed;running=$_.ConfiguredClockSpeed;slot=$_.DeviceLocator;bank=$_.BankLabel} })
$dg=Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard Win32_DeviceGuard
$bat=Get-CimInstance Win32_Battery | Select-Object -First 1
$hags=(Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\GraphicsDrivers').HwSchMode
$gm=(Get-ItemProperty 'HKCU:\Software\Microsoft\GameBar').AutoGameModeEnabled
$dvr=(Get-ItemProperty 'HKCU:\System\GameConfigStore').GameDVR_Enabled
$bg=(Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\GameDVR').HistoricalCaptureEnabled
$plan=(powercfg /getactivescheme) -join ' '
$os=Get-CimInstance Win32_OperatingSystem
$top=@(Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 6 | ForEach-Object { [ordered]@{name=$_.ProcessName;mb=[math]::Round($_.WorkingSet64/1MB)} })
$over=@(Get-Process | Where-Object { $_.ProcessName -match '^(RTSS|MSIAfterburner|Discord|Overwolf|GameBar|NVIDIA Overlay|NVIDIA Broadcast|Medal|obs64|wallpaper64|wallpaper32|iCUE|ArmouryCrate.*|RazerCortex|NZXT CAM|SteelSeriesGG|AMDRSServ|LosslessScaling)$' } | Select-Object -ExpandProperty ProcessName -Unique)
[ordered]@{cpu=$cpu.Name.Trim();cores=$cpu.NumberOfCores;threads=$cpu.NumberOfLogicalProcessors;gpus=$gpu;ram=$ram;hvci=($dg.SecurityServicesRunning -contains 2);battery=[bool]$bat;on_ac=(-not $bat -or $bat.BatteryStatus -ne 1);hags=$hags;game_mode=$gm;background_recording=$bg;plan=$plan;os=$os.Caption;build=$os.BuildNumber;free_ram_gb=[math]::Round($os.FreePhysicalMemory/1MB,1);top=$top;overlays=$over} | ConvertTo-Json -Depth 4 -Compress
"""
NV = ["name", "memory.total", "memory.used", "driver_version", "pcie.link.width.current", "pcie.link.width.max",
      "temperature.gpu"]


def _run(cmd: list[str], timeout: int = 60) -> str:
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
                           creationflags=flags, stdin=subprocess.DEVNULL)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read() -> dict:
    if sys.platform == "win32":
        raw = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS])
        hw = json.loads(raw) if raw.strip().startswith("{") else {"gpus": [], "ram": []}
    else:
        lspci = _run(["lspci"])
        about = _run(["lscpu"])
        cpu, per, sockets, threads = (re.search(p, about) for p in (r"Model name:\s*(.+)", r"Core\(s\) per socket:\s*(\d+)", r"Socket\(s\):\s*(\d+)", r"(?m)^CPU\(s\):\s*(\d+)"))
        try:
            product = Path("/sys/devices/virtual/dmi/id/product_name").read_text("utf-8").strip()  # Jupiter or Galileo: a Steam Deck
        except OSError:
            product = ""
        hw = {"cpu": cpu[1] if cpu else "unknown", "ram": [], "os": "Linux", "product": product, "cores": int(per[1]) * int(sockets[1]) if per and sockets else None, "threads": int(threads[1]) if threads else None,
              "gpus": [{"name": m} for m in re.findall(r"(?:VGA|3D|Display)[^:]*: (.+)", lspci)]}
    if shutil.which("nvidia-smi"):
        row = _run(["nvidia-smi", f"--query-gpu={','.join(NV)}", "--format=csv,noheader,nounits"], 20).splitlines()
        if row:
            hw["nvidia"] = dict(zip(NV, (x.strip() for x in row[0].split(","))))
            bar = re.search(r"BAR1 Memory Usage\s+Total\s+: (\d+) MiB", _run(["nvidia-smi", "-q", "-d", "MEMORY"], 20))
            if bar:
                hw["nvidia"]["bar1_mb"] = int(bar[1])
    hw["displays"] = display.read()
    hw["findings"] = findings(hw)
    hw["facts"] = sorted(facts(hw))
    return hw


def _number(x: str) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def preflight() -> list[dict]:
    """What would make every number of the next hours wrong. Asked once, before the first start: found later, it costs a restart, and found by guessing
    it costs the user's trust."""
    hw = read()
    out = [f for f in hw["findings"] if f["level"] == "fix"]
    if shutil.which("nvidia-smi"):
        q = ("enforced.power.limit", "power.max_limit", "utilization.encoder", "utilization.gpu")
        row = _run(["nvidia-smi", f"--query-gpu={','.join(q)}", "--format=csv,noheader,nounits"], 20).splitlines()
        v = dict(zip(q, (_number(x.strip()) for x in row[0].split(",")))) if row else {}
        if v.get("utilization.encoder"):
            out.append({"level": "ask", "what": f"Something is recording or streaming video right now (the card's encoder is {v['utilization.encoder']:.0f}% busy).",
                        "do": "Ask once whether that can stay off while you measure. Believe the answer."})
        if v.get("utilization.gpu", 0) > 15:
            out.append({"level": "ask", "what": f"The graphics card is {v['utilization.gpu']:.0f}% busy before the game runs.", "do": "Task Manager, Processes, sort by GPU: ask the user to close what they do not need."})
        if 0 < v.get("enforced.power.limit", 0) < 0.8 * v.get("power.max_limit", 0):
            out.append({"level": "ask", "what": f"The card may use {v['enforced.power.limit']:.0f} of {v['power.max_limit']:.0f} W now. On a laptop the maker's own performance mode and the charger decide that.",
                        "do": "Ask once which mode it is in. Whatever it is: it has to stay the same from the first number to the last."})
    if hw.get("overlays"):
        out.append({"level": "ask", "what": "Running beside the game: " + ", ".join(hw["overlays"]) + ".", "do": "Overlays hook the same functions as the lab. Ask whether they can stay closed while you work."})
    return out


def preflight_text(found: list[dict]) -> str:
    L = ["Before the first start: " + ("all good, nothing to ask." if not found else "ask the user about these, all in one message, once:")]
    L += [f"  - {f['what']}\n    {f['do']}" for f in found]
    return "\n".join(L + (["Then drop it. A guess about their PC is never the reason for a bad number, and closing programs is never the plan: the plan is the game's code."] if found else []))


def facts(hw: dict) -> set[str]:
    names = " ".join(g.get("name") or "" for g in hw["gpus"]).lower()
    f = {f"gpu:{v}" for v, pat in (("nvidia", "nvidia|geforce"), ("amd", "amd|radeon"), ("intel", "intel"),
                                   ("arc", r"\barc\b"), ("rtx", r"\brtx\b"), ("rtx50", r"rtx\s*50\d0"))
         if re.search(pat, names)}
    return f | {f"os:{'windows' if 'windows' in (hw.get('os') or '').lower() else 'linux'}",
                "laptop:yes" if hw.get("battery") else "laptop:no"}


def findings(hw: dict) -> list[dict]:
    """Each: what, why it matters, how to change it, and what it costs. Nothing here is applied automatically."""
    out = []

    def add(level, what, do):
        out.append({"level": level, "what": what, "do": do})
    if hw.get("battery") and not hw.get("on_ac"):
        add("fix", "Running on battery: laptop CPUs and GPUs are heavily power-limited.", "Plug in before testing anything.")
    ram = [r for r in hw["ram"] if r.get("gb")]
    if len(ram) == 1:
        add("hardware", f"One memory stick ({ram[0]['gb']} GB): single-channel memory halves bandwidth and hurts CPU-bound "
            "games and integrated graphics.", "Add a matching stick.")
    if ram and all(r.get("running") and r.get("rated") for r in ram):
        r = ram[0]
        if r["running"] < r["rated"] * 0.9:
            add("fix", f"Memory runs at {r['running']} MT/s but is rated for {r['rated']}.",
                "Turn on XMP/EXPO in the BIOS, if the CPU and board support that speed.")
    for f in display.findings(hw.get("displays") or []):
        add(*f)
    if hw.get("hvci"):
        add("tradeoff", "Memory integrity (HVCI) is on. Microsoft lists turning it off as a gaming performance option.",
            "Usually leave it on: it is a security feature, and some anti-cheats require it. The user decides, never the agent.")
    if hw.get("background_recording") == 1:
        add("fix", "Background game recording is on: it encodes video the whole time you play.",
            "Settings > Gaming > Captures > Record what happened: off.")
    if hw.get("game_mode") == 0:
        add("fix", "Game Mode is off.", "Settings > Gaming > Game Mode: on.")
    if "power saver" in (hw.get("plan") or "").lower():
        add("fix", "The Power saver plan is active.", "Switch to Balanced or High performance.")
    nv = hw.get("nvidia") or {}
    try:
        total = int(nv.get("memory.total", 0))
        used = int(nv.get("memory.used", 0))
        if nv.get("bar1_mb") and nv["bar1_mb"] <= 256 < total:
            add("fix", "Resizable BAR is off (256 MB window).", "Enable Above 4G Decoding and Resizable BAR in the BIOS.")
        if total and used / total > 0.35:
            add("fix", f"{used} of {total} MB of video memory is already in use before the game starts.",
                "Close browsers, wallpaper engines and local AI models first, then test again.")
        w, wmax = int(nv.get("pcie.link.width.current", 0)), int(nv.get("pcie.link.width.max", 0))
        if w and wmax and w < wmax:
            add("check", f"GPU link is x{w} of x{wmax}.", "Desktop: check the slot. Laptop: often normal, or idle power saving.")
    except ValueError:
        pass
    names = [g.get("name") or "" for g in hw["gpus"]]
    if any("nvidia" in n.lower() or "radeon rx" in n.lower() for n in names) and any(
            re.search(r"iris|uhd|intel.*graphics|radeon\(tm\) graphics", n, re.I) for n in names):
        add("check", "Two GPUs. Old games often start on the weak integrated one, and frames may be copied through it.",
            "Settings > Display > Graphics: add the game's exe, set High performance. If the laptop has a MUX switch "
            "or an external display port wired to the GPU, use it.")
    if (hw.get("free_ram_gb") or 99) < 4:
        add("fix", f"Only {hw['free_ram_gb']} GB of memory is free.",
            "Biggest users: " + ", ".join(f"{t['name']} {t['mb']} MB" for t in hw.get("top", [])[:4]) + ".")
    if "NVIDIA Broadcast" in (hw.get("overlays") or []):
        add("check", "NVIDIA Broadcast is running: its noise and camera effects are AI on the same graphics card the game needs.",
            "Close it while playing without a call, and measure once without it.")
    if "NVIDIA Overlay" in (hw.get("overlays") or []):
        add("check", "NVIDIA's overlay is running. Its Instant Replay records video all the time you play, if it is on.",
            "Alt+Z: look at Instant Replay, or for its icon in a screenshot of the game. Measure once with it off.")
    if hw.get("overlays"):
        add("check", "Overlays or background tools running: " + ", ".join(hw["overlays"]) + ".",
            "Test once with them closed. Keep them if the numbers do not move.")
    return out
