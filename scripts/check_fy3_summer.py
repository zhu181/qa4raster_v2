"""Median metrics for the re-windowed FY-3 example presets (Task 101).

Task 100's presets scored 0 of 56 COSMOS stations on a 2017-01-01
winter week. These re-run the same three presets on a 2017-07-01
growing-season fortnight, so the medians have to land in a plausible
band rather than merely be non-null.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import zarr

RESULTS = Path("F:/DATA/zarr/results")
STORES = [
    ("fy3b_vs_ismn", "FY-3B vs ISMN (pairwise)"),
    ("smap_fy3b_vs_ismn", "SMAP + FY-3B + ISMN (tcol)"),
    ("fy3_all_vs_ismn", "FY-3B + FY-3C vs ISMN (pairwise)"),
]


def med(arr: np.ndarray) -> tuple[float, int]:
    v = arr[np.isfinite(arr)]
    return (float(np.median(v)) if v.size else float("nan")), v.size


for name, label in STORES:
    p = RESULTS / f"{name}.zarr"
    if not p.exists():
        print(f"{name}: MISSING")
        continue
    g = zarr.open_group(p, mode="r")
    print(f"\n{name}  --  {label}")
    arrays = sorted(k for k in g.array_keys())
    for k in arrays:
        a = g[k][:]
        if a.ndim == 1:
            m, n = med(a)
            print(f"   {k:<34} median {m:>9.4f}  (n={n})")
        else:
            # tcol family arrays are (n_pixels, 3)
            cols = [med(a[:, i]) for i in range(a.shape[1])]
            s = "  ".join(f"col{i}={m:.4f}({n})" for i, (m, n) in enumerate(cols))
            print(f"   {k:<34} {s}")
