"""Locate the 42-day gap in fy3c_mwri_2015.

The time axis is int64 nanoseconds since 1970-01-01. The diffs are
exactly two values -- one day, and one 42-day jump -- so the year is
complete except for a single contiguous block. Where that block sits
decides whether fy3c 2015 is a shorter year or a different year: a gap
in the middle is a coverage hole, a gap at one end is a shifted window.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import zarr

ZARR = Path(r"F:\DATA\zarr")
DAY = 86_400_000_000_000  # ns


def report(name: str) -> None:
    path = ZARR / f"{name}.zarr"
    if not path.is_dir():
        print(f"{name}: absent\n")
        return
    g = zarr.open_group(path, mode="r")
    t = np.asarray(g["time"][:], dtype="int64")
    days = t // DAY
    d = np.diff(days)
    gaps = np.flatnonzero(d > 1)
    start = days.astype("datetime64[D]")
    print(f"{name}: {len(days)} steps   {start[0]} .. {start[-1]}")
    if gaps.size == 0:
        print("   contiguous daily coverage, no gaps\n")
        return
    for i in gaps:
        print(
            f"   GAP: {days[i]} -> {days[i + 1]} "
            f"({start[i]} -> {start[i + 1]}), {int(d[i]) - 1} days absent"
        )
    # Which months survive.
    months = sorted({str(x)[:7] for x in start})
    print(f"   months present: {len(months)} ({months[0]} .. {months[-1]})")
    absent = [f"2015-{m:02d}" for m in range(1, 13) if f"2015-{m:02d}" not in months]
    if absent:
        print(f"   months entirely absent: {', '.join(absent)}")
    print()


for name in (
    "fy3c_mwri_2015",
    "fy3b_mwri_2015",
    "fy3c_mwri_2014",
    "fy3c_mwri_2016",
    "fy3c_mwri_2017",
    "fy3d_mwri_2015",
    "nsmc_2015",
    "smap_qa_2015",
):
    report(name)
