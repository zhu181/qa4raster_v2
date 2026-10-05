"""Find the largest safe build window on this machine.

Per-year (365 days) extrapolates to ~59.6 GiB, over the 23 GiB free
here, so the per-year option is not available as stated. This measures a
real quarter instead of extrapolating, so the restated deliverable rests
on a number that was observed rather than fitted.

Linear model from task131_memory_scaling.py: peak ~= 540 + 162 * days.
Budget is 80 % of free RAM, leaving headroom for the OS and the
compression buffers.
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


OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_q")
QUARTER = ("2017-01-01", "2017-03-31")
FREE_MIB = 23.0 * 1024
BUDGET = FREE_MIB * 0.8


def main() -> int:
    if not Path(r"F:\DATA\smap").exists():
        print("F: not mounted")
        return 2
    if OUT.exists():
        shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)
    blob = json.loads(
        Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json").read_text(encoding="utf-8")
    )
    blob.pop("_doc", None)
    blob["time_range"] = list(QUARTER)
    blob["output"] = str(OUT / "q1.zarr")
    blob["idempotency"] = "off"
    p = OUT / "q1.json"
    p.write_text(json.dumps(blob, indent=2), encoding="utf-8")

    print(f"building {QUARTER[0]}..{QUARTER[1]} (a quarter) ...")
    t0 = time.time()
    data = convert(load_config(p), dense=False)
    el = time.time() - t0
    peak = peak_mb()
    size = sum(f.stat().st_size for f in (OUT / "q1.zarr").rglob("*") if f.is_file()) / 1024**2

    print(f"  timesteps      {data.n_timesteps}")
    print(f"  land pixels    {data.n_pixels}")
    print(f"  wall clock     {el:.0f} s")
    print(f"  store on disk  {size:.1f} MiB ({size / data.n_timesteps:.2f} MiB/day)")
    print(f"  peak RSS       {peak:.0f} MiB  (budget {BUDGET:.0f} MiB)")
    print(f"  headroom       {BUDGET - peak:.0f} MiB")
    verdict = "FITS" if peak < BUDGET else "OVER BUDGET"
    print(f"  verdict: {verdict}")
    shutil.rmtree(OUT / "q1.zarr", ignore_errors=True)
    return 0 if peak < BUDGET else 1


if __name__ == "__main__":
    import sys

    sys.exit(main())
