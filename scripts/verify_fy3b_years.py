"""Verify the FY-3B whole-year stores for Task 85 (shape ④).

Two checks per year:

1. **Timestep count** against the archive survey recorded in
   ``tasks/todo.md`` Task 85. Cheap — the time array alone.
2. **Composite slice-edge effect.** The acceptance criterion asks for the
   count of thin days per year, where "thin" means the timestep's
   finite-pixel fraction falls below the year's interior floor.

Check 2 is deliberately *sampled* rather than exhaustive. A full sweep
reads every timestep of every year, which is ~37 GB across 8 stores and
measured at over 30 minutes of I/O. The effect being measured lives at
the **edges** — it is created by a 24-hour composite window running off
the start or end of available data — so the first and last days are read
in full and the interior is sampled to establish the baseline. A sample
of the interior is sufficient to locate its floor, and a year whose
*interior* had anomalous thin days would be a different defect that this
check is not trying to detect.

Pass ``--full`` to do the exhaustive sweep when that is what you want.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import zarr

# Distinct days actually present per year in the FY-3B archive, from the
# filename survey recorded in tasks/todo.md Task 85.
EXPECTED = {
    2011: 365,
    2012: 366,
    2013: 365,
    2014: 365,
    2015: 363,
    2016: 366,
    2017: 365,
    2018: 364,
}

EDGE = 3  # timesteps read in full at each end


def _finite_fraction(arr, i: int) -> float:
    return float(np.isfinite(np.asarray(arr[i])).mean())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default="F:/DATA/zarr")
    ap.add_argument("--full", action="store_true", help="exhaustive interior sweep")
    ap.add_argument("--step", type=int, default=5, help="interior sample stride")
    args = ap.parse_args()

    root = Path(args.root)
    print(
        f"{'year':<6}{'T':>5}{'exp':>6}{'ok':>4}  {'day0':>8}{'last':>8}  "
        f"{'med':>8}  {'edge':>5}{'int?':>6}  anomalously-thin-interior-days"
    )
    print("-" * 84)
    bad = 0
    for year, exp in sorted(EXPECTED.items()):
        path = root / f"fy3b_mwri_{year}.zarr"
        if not path.exists():
            print(f"{year:<6}  MISSING STORE {path}")
            bad += 1
            continue
        s = zarr.open(str(path), mode="r")
        t = np.asarray(s["time"][:])
        v = s["sm"]
        n = t.shape[0]

        edge_idx = list(range(min(EDGE, n))) + list(range(max(EDGE, n - EDGE), n))
        if args.full:
            interior_idx = list(range(EDGE, n - EDGE))
        else:
            interior_idx = list(range(EDGE, n - EDGE, args.step))

        known = {}
        for i in edge_idx:
            known[i] = _finite_fraction(v, i)
        for i in interior_idx:
            known[i] = _finite_fraction(v, i)

        interior = np.asarray([known[i] for i in interior_idx])
        med = float(np.median(interior))
        # An edge-affected day is one the *composite slice* degraded, so
        # it is judged against the interior **median**, not the interior
        # floor. An earlier version of this script used the floor and was
        # wrong in a way that inverted the result: a year containing one
        # anomalously thin interior day drags the floor down until
        # *nothing* reads as thin, so 2015 -- which has a 0.379 interior
        # day -- reported zero thin days while looking like the cleanest
        # year in the set.
        edge_thin = [i for i in (0, n - 1) if known.get(i, 1.0) < 0.9 * med]
        # Interior anomalies are a different question and are reported
        # separately: they are data quality, not slicing.
        interior_bad = [i for i in interior_idx if known[i] < 0.5 * med]
        ok = n == exp
        bad += 0 if ok else 1
        print(
            f"{year:<6}{n:>5}{exp:>6}{'  ok' if ok else '  NO':>4}  "
            f"{known[0]:>8.4f}{known[n - 1]:>8.4f}  {med:>8.4f}  "
            f"{len(edge_thin):>4}  {len(interior_bad):>4}  "
            f"{[str(t[i])[:10] for i in interior_bad][:3]}"
        )
    print("-" * 90)
    print(f"years checked: {len(EXPECTED)}   count mismatches: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
