"""Why is fy3c_vs_ismn_2015 degraded on every metric at once?

Panel 2 found FY-3B and FY-3C disagreeing by 0.110 in 2015 against a
median spread of 0.023, and FY-3C worse on r, Spearman, uRMSD, RMSD and
bias simultaneously. A real instrument difference would not move all five
in step, so the question is whether the FY-3C 2015 *input* is bad, or
whether the validation run is bad, or whether the store predates a fix.

Checks, cheapest first:

1. mtime against neighbours -- a store that predates a kernel fix holds
   whatever that fix corrected.
2. the input zarr itself -- NaN fraction and value distribution against
   the years on either side. This is the decisive one: a degraded input
   shows up before any metric is computed.
3. whether the degradation is in the input or introduced by pairing, by
   checking the reference (NSMC 2015) against both.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import zarr

RESULTS = Path(r"F:\DATA\zarr\results")
ZARR = Path(r"F:\DATA\zarr")


def mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")


def describe_store(path: Path, label: str) -> dict:
    g = zarr.open_group(path, mode="r")
    keys = [k for k in zarr.open_group(path, mode="r").array_keys()]
    data_key = next((k for k in ("sm", "soil_moisture") if k in keys), None)
    if data_key is None:
        print(f"  {label:28s} no data array (keys: {keys[:6]})")
        return {}
    arr = g[data_key]
    if arr.ndim == 3:
        # Strided sample, not a contiguous slice: these stores are
        # 1.6 M pixels and reading [0:200000, 0:200000] decompresses a
        # quarter of the cube. A stride of 23 keeps ~150k cells and
        # spreads over the whole grid rather than one corner.
        ny, nx = arr.shape[1], arr.shape[2]
        v = np.asarray(arr[:, ::23, ::23], dtype=np.float64)
        shape = f"{ny}x{nx}"
    else:
        v = np.asarray(arr[::23], dtype=np.float64)
        shape = f"{arr.shape[0]}"
    fin = v[np.isfinite(v)]
    stats = {
        "shape": shape,
        "n_total": v.size,
        "n_finite": fin.size,
        "frac_nan": 1.0 - fin.size / max(v.size, 1),
        "p01": float(np.percentile(fin, 1)) if fin.size else float("nan"),
        "median": float(np.median(fin)) if fin.size else float("nan"),
        "p99": float(np.percentile(fin, 99)) if fin.size else float("nan"),
        "n_neg": int((fin < 0).sum()),
        "n_big": int((fin > 1.0).sum()),
    }
    print(
        f"  {label:22s} {shape:>11s}  NaN {100 * stats['frac_nan']:5.1f}%  "
        f"p01 {stats['p01']:+.4f}  med {stats['median']:+.4f}  "
        f"p99 {stats['p99']:+.4f}  <0: {stats['n_neg']:>7,}  "
        f">1: {stats['n_big']:>7,}"
    )
    return stats


print("=== 1. result-store mtimes ===")
for year in (2014, 2015, 2016):
    for plat in ("fy3b", "fy3c"):
        p = RESULTS / f"{plat}_vs_ismn_{year}.zarr"
        if p.is_dir():
            print(f"  {plat}_vs_ismn_{year}   {mtime(p)}")

print("\n=== 2. FY-3C input stores ===")
for year in (2014, 2015, 2016, 2017):
    p = ZARR / f"fy3c_mwri_{year}.zarr"
    if p.is_dir():
        print(f"  fy3c_mwri_{year}  ({mtime(p)})")
        describe_store(p, f"    {year}")

print("\n=== 3. FY-3B input store for the same years ===")
for year in (2014, 2015, 2016):
    p = ZARR / f"fy3b_mwri_{year}.zarr"
    if p.is_dir():
        print(f"  fy3b_mwri_{year}  ({mtime(p)})")
        describe_store(p, f"    {year}")

print("\n=== 4. NSMC reference store (shared by both) ===")
for year in (2014, 2015, 2016):
    p = ZARR / f"nsmc_{year}.zarr"
    if p.is_dir():
        print(f"  nsmc_{year}  ({mtime(p)})")
        describe_store(p, f"    {year}")
