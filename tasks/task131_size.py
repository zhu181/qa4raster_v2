"""Task 131, step 1: size the SMAP stores from a measured month.

The acceptance criteria say the QA store is "~3.44 GB". The arithmetic
says a single float32 array at 1 608 531 x 1 760 is 11.3 GB, before the
other three arrays, so the two cannot both be right. Rather than pick
one, measure: build 2017-01, measure bytes on disk and peak RSS, and
extrapolate.

Also the thing that actually kills runs: the observation footprint
moves day to day, so a month of SMAP is not 31 copies of one day.
"""

import json
import os
import shutil
import time
from pathlib import Path

import numpy as np

from next_qa4raster_convert.config import load_config
from next_qa4raster_convert.converter import convert

OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131")
QA = OUT / "smap_qa_201701.zarr"
PRESET = Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json")

MONTH = ["2017-01-01", "2017-01-31"]
N_LAND = 1_608_531
FULL_TIMESTEPS = 1_760
DAYS = 31


def rss_mb() -> float:
    """Peak resident set of this process, in MiB (Windows)."""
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

    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb
    )
    return c.PeakWorkingSetSize / (1024 * 1024)


def dir_size_mb(p: Path) -> float:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / (1024**2)


def main() -> int:
    if not Path(r"F:\DATA\smap").exists():
        print("F: not mounted")
        return 2
    if OUT.exists():
        shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)

    blob = json.loads(PRESET.read_text(encoding="utf-8"))
    blob.pop("_doc", None)
    blob["time_range"] = MONTH
    blob["output"] = str(QA)
    blob["idempotency"] = "off"
    cfg_path = OUT / "qa_month.json"
    cfg_path.write_text(json.dumps(blob, indent=2), encoding="utf-8")

    print(f"building {MONTH[0]}..{MONTH[1]} ...")
    t0 = time.time()
    data = convert(load_config(cfg_path), dense=False)
    elapsed = time.time() - t0

    t = data.n_timesteps
    size_mb = dir_size_mb(QA)
    peak = rss_mb()
    print(f"\n  timesteps      {t}   (expected <= {DAYS}, gap-free month)")
    print(f"  land pixels    {data.n_pixels}   (expected {N_LAND})")
    print(f"  wall clock     {elapsed:.1f} s")
    print(f"  store on disk  {size_mb:.1f} MiB = {size_mb / 1024:.2f} GiB")
    print(f"  peak RSS       {peak:.0f} MiB")

    per_day_mb = size_mb / t
    print(f"\n  per timestep   {per_day_mb:.2f} MiB")

    # The full archive: 1 760 timesteps over 2017-2021.
    scale = FULL_TIMESTEPS / t
    projected_gib = size_mb * scale / 1024
    print(f"  projection to {FULL_TIMESTEPS} timesteps: {projected_gib:.2f} GiB")
    print(f"  acceptance criterion says ~3.44 GB -> "
          f"{'CONSISTENT' if 2.5 < projected_gib / 3.44 < 5 else 'INCONSISTENT'}")

    # Per-array breakdown, so the projection can be attributed.
    import zarr
    root = zarr.open_group(QA, mode="r")
    try:
        print(f"\n  {'array':20s} {'dtype':8s} {'MiB/day':>10s}")
        for k in sorted(root.array_keys()):
            a = root[k]
            nbytes = int(np.prod(a.shape)) * a.dtype.itemsize
            if a.ndim == 2:
                print(f"  {k:20s} {str(a.dtype):8s} {nbytes / t / 1024**2:10.2f}")
    finally:
        root.store.close()

    # Footprint: the daily valid-pixel count is the reason a month is
    # not 31 identical slices, and it is what the per-pass masks express.
    am = data.values["sm_am"]
    finite = np.isfinite(am).sum(axis=0)
    print(f"\n  pixels ever observed in the month: {int((finite > 0).sum()):,}")
    daily = np.isfinite(am).sum(axis=1)
    print(f"  per-day observed: min={int(daily.min()):,} "
          f"max={int(daily.max()):,} mean={int(daily.mean()):,}")
    print(f"  a fixed daily count would be {N_LAND:,}")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
