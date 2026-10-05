"""Does convert's peak memory scale with the time window?

A 31-day month peaked at 5 551 MiB. Task 131 needs 1 760 days. If
memory is bounded by chunking, one invocation is fine; if it grows with
the window, the 5-year build cannot run at all and has to be split or
the writer made streaming.

This measures three window lengths and reports the trend, rather than
extrapolating from one point.
"""

import json
import shutil
import time
from pathlib import Path

from next_qa4raster_convert.config import load_config
from next_qa4raster_convert.converter import convert

import ctypes
from ctypes import wintypes


class PMC(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


_PSAPI = ctypes.WinDLL("psapi.dll")
_K32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)
_PSAPI.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
_K32.GetCurrentProcess.restype = wintypes.HANDLE


def peak_mb() -> float:
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    ok = _PSAPI.GetProcessMemoryInfo(_K32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.PeakWorkingSetSize / (1024**2) if ok else -1.0


OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_mem")
WINDOWS = [
    ("2017-01-01", "2017-01-10", 10),
    ("2017-01-01", "2017-01-20", 20),
    ("2017-01-01", "2017-01-31", 31),
]


def main() -> int:
    if not Path(r"F:\DATA\smap").exists():
        print("F: not mounted")
        return 2
    if OUT.exists():
        shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)
    base = json.loads(
        Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json").read_text(encoding="utf-8")
    )
    base.pop("_doc", None)

    print(f"{'days':>6s} {'peak RSS MiB':>14s} {'MiB/day':>10s} {'wall s':>8s}")
    print("-" * 44)
    rows = []
    for start, end, days in WINDOWS:
        blob = json.loads(json.dumps(base))
        blob["time_range"] = [start, end]
        blob["output"] = str(OUT / f"w{days}.zarr")
        blob["idempotency"] = "off"
        p = OUT / f"w{days}.json"
        p.write_text(json.dumps(blob, indent=2), encoding="utf-8")
        t0 = time.time()
        convert(load_config(p), dense=False)
        el = time.time() - t0
        peak = peak_mb()
        rows.append((days, peak, el))
        print(f"{days:6d} {peak:14.0f} {peak / days:10.1f} {el:8.0f}")
        shutil.rmtree(OUT / f"w{days}.zarr", ignore_errors=True)

    print()
    d0, p0, _ = rows[0]
    d1, p1, _ = rows[-1]
    slope = (p1 - p0) / (d1 - d0)
    intercept = p0 - slope * d0
    print(f"  linear fit: peak ~= {intercept:.0f} + {slope:.0f} * days  (MiB)")
    projected = intercept + slope * 1760
    print(f"  1 760 days would peak at {projected / 1024:.1f} GiB")
    print(f"  {'BOUNDED - one invocation is fine' if slope < 20 else 'GROWS WITH THE WINDOW - must be split'}")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
