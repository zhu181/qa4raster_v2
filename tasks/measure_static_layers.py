"""Which SMAP layers are genuinely time-invariant, on the real product?

The static form (rev U #16) is only for layers whose value at a pixel
does not change across the window. The interview settled on keeping
`surface_flag` for a validator to filter with — and the Checkpoint C
build refused to collapse it, reporting a 2047 bit-difference at pixel
86109. That is worth measuring properly rather than working around: the
answer decides what the static store can hold at all.

Read two real granules a year apart and compare every AM-group layer
element-wise, reporting the share of pixels that move and by how much.
"""

from pathlib import Path

import numpy as np

A = Path(r"F:\DATA\smap\2017.01.01\SMAP_L3_SM_P_E_20170101_R19240_001.h5")
# 2019.07.04 is inside the measured 33-day gap (2019-06-20..2019-07-22)
# and has no granule; 07-23 is the first day after it.
B = Path(r"F:\DATA\smap\2019.07.23\SMAP_L3_SM_P_E_20190723_R19240_001.h5")
GROUP = "Soil_Moisture_Retrieval_Data_AM"


def main() -> None:
    for p in (A, B):
        if not p.exists():
            print(f"missing {p}; cannot measure")
            return
    import h5py

    with h5py.File(A, "r") as fa, h5py.File(B, "r") as fb:
        names = sorted(set(fa[GROUP].keys()) & set(fb[GROUP].keys()))
        print(f"comparing {len(names)} layers shared by both granules\n")
        print(f"{'layer':32s} {'dtype':9s} {'fill':>10s} {'compared':>9s} {'moved %':>8s}  {'max|diff|':>11s}  verdict")
        print("-" * 100)
        static, dynamic, skipped = [], [], []
        for name in names:
            da, db = fa[GROUP][name], fb[GROUP][name]
            if da.dtype.kind not in "fiu":
                skipped.append(name)
                continue
            a = np.asarray(da[...]).astype(np.float64)
            b = np.asarray(db[...]).astype(np.float64)
            # Use the product's OWN fill sentinel, not a guessed threshold.
            # A guessed one produced the nonsense result that `latitude`
            # "varied by 10083.7" — that was fill-vs-real between two
            # different daily footprints, not a coordinate moving.
            fill = da.attrs.get("Fill_Value", None)
            if fill is not None:
                a = np.where(a == float(fill), np.nan, a)
                b = np.where(b == float(fill), np.nan, b)
            else:
                a = np.where(np.abs(a) > 1e4, np.nan, a)
                b = np.where(np.abs(b) > 1e4, np.nan, b)
            both = np.isfinite(a) & np.isfinite(b)
            n = int(both.sum())
            if n == 0:
                skipped.append(f"{name}(no overlap)")
                continue
            diff = np.abs(a[both] - b[both])
            moved = float((diff > 0).mean() * 100.0)
            worst = float(np.nanmax(diff))
            is_static = worst == 0.0
            (static if is_static else dynamic).append(name)
            print(f"{name:32s} {str(da.dtype):9s} {str(fill):>10s} {n:9d} {moved:8.3f}  {worst:11.6g}  "
                  f"{'STATIC' if is_static else 'varies'}")

    print(f"\nSTATIC  ({len(static)}): {', '.join(static) or 'none'}")
    print(f"varies  ({len(dynamic)}): {', '.join(dynamic) or 'none'}")
    print(f"skipped ({len(skipped)}): {', '.join(skipped) or 'none'}")


if __name__ == "__main__":
    main()
