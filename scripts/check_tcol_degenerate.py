"""Is the tcol err_std <= 0 a sample-size problem or a kernel defect?

The SMAP + FY-3B + ISMN tcol run reports negative tcol_err_std values
on column 1 and negative tcol_snr on all three columns. Neither is
physically meaningful: an error standard deviation cannot be below zero,
and a signal-to-error ratio cannot be negative.

The first hypothesis was that a 14-day window is too short to estimate
three error variances. That was tested directly by rebuilding the
preset's window as 2017-07-01..2017-09-30 (92 days, 6.6x the samples)
and re-running. The degeneracy survived essentially unchanged --
col1 err_std still reached -0.166 (from -0.184) and 9 of 27 pixels were
still exactly 0, against 9 of 25 before. So it is NOT sample
starvation; it is a defect in the error-variance estimate itself.

Filed as Task 108. This script is the evidence for it, so it reads the
shipped result store rather than a fixture.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import zarr

g = zarr.open_group(
    Path("F:/DATA/zarr/results/smap_fy3b_vs_ismn.zarr"), mode="r"
)

for name in ("tcol_err_std", "tcol_beta", "tcol_snr"):
    a = g[name][:]
    print(f"\n{name}   shape {a.shape}")
    for i in range(a.shape[1]):
        v = a[:, i]
        v = v[np.isfinite(v)]
        if v.size == 0:
            print(f"  col{i}: no finite values")
            continue
        print(
            f"  col{i}: n={v.size:3d}  min={v.min():>10.5f}  q25={np.percentile(v,25):>9.5f}"
            f"  med={np.median(v):>9.5f}  q75={np.percentile(v,75):>9.5f}"
            f"  max={v.max():>10.5f}  ==0: {int((v == 0).sum())}"
        )
