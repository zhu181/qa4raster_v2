"""Is the missing June in the source too, or did the conversion drop it?

`fy3c_mwri_2015.zarr` is missing 2015-05-30..07-10. The archive
`fy3c_2015_D.zarr` is the input the conversion read, so if the gap is
there too, the source is short and rebuilding will not help; if the
archive is complete, the conversion dropped a block and is worth
re-running.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import zarr

ARCHIVE = Path(r"F:\DATA\archive\fy3c\fy3c_2015_D.zarr")
CONVERTED = Path(r"F:\DATA\zarr\fy3c_mwri_2015.zarr")
DAY = 86_400_000_000_000


def show(path: Path, label: str) -> None:
    print(f"--- {label}: {path}")
    if not path.is_dir():
        print("    absent")
        return
    g = zarr.open_group(path, mode="r")
    print(f"    arrays: {list(g.array_keys())}")
    for k, a in g.arrays():
        print(f"    {k:20s} shape {str(a.shape):20s} dtype {a.dtype}")
    tkey = next((k for k in ("time", "t", "datetime", "date") if k in g.array_keys()), None)
    if tkey is None:
        return
    t = np.asarray(g[tkey][:], dtype="int64")
    if t.max() > 1e15:  # nanoseconds
        days = t // DAY
    elif t.max() > 1e8:  # seconds
        days = t // 86400
    else:  # already days
        days = t
    days = np.unique(days)
    d = np.diff(days)
    print(
        f"    time steps: {len(days)}  {days.astype('datetime64[D]')[0]} .. "
        f"{days.astype('datetime64[D]')[-1]}"
    )
    gaps = np.flatnonzero(d > 1)
    if gaps.size:
        for i in gaps:
            print(
                f"    GAP {days[i]} -> {days[i + 1]} "
                f"({days.astype('datetime64[D]')[i]} -> "
                f"{days.astype('datetime64[D]')[i + 1]}), {int(d[i]) - 1} days"
            )
    else:
        print("    contiguous daily coverage, no gaps")


show(ARCHIVE, "archive source")
print()
show(CONVERTED, "converted store")
print()
print("comparison years, archive coverage:")
for year in (2014, 2016, 2017):
    show(Path(rf"F:\DATA\archive\fy3c\fy3c_{year}_D.zarr"), f"archive {year}")
    print()
