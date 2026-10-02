"""Whole-year vs quarter-slice coverage on the SAME days.

`fy3_latitude_profile.py` found something it should not have: the
quarter-slice stores carry 93-99% pixel coverage above 60 N while the
whole-year stores made from the same archive carry 38-64%. One of those
is wrong.

This compares the two on their overlapping timesteps, per latitude band,
so a seasonal explanation and a real convert bug can be told apart. If
the slice is a subset of the year, the overlapping days must agree; if
they do not, the whole-year path is losing or inventing coverage and
that is a convert defect worth fixing before any of these stores are
quoted.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import zarr

ZARR = Path("F:/DATA/zarr")
BANDS = [(-90, 57.85), (57.85, 60.0), (60.0, 65.0), (65.0, 90.01)]
PAIRS = [
    ("fy3b_mwri_2017.zarr", "fy3b_mwri_2017q3.zarr"),
    ("fy3b_mwri_2011.zarr", "fy3b_mwri_2011q1.zarr"),
    ("fy3c_mwri_2017.zarr", "fy3c_mwri_2017_s27.zarr"),
]


def bands(lat: np.ndarray) -> list[np.ndarray]:
    return [np.asarray((lat >= lo) & (lat < hi)) for lo, hi in BANDS]


def load(name: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    g = zarr.open(str(ZARR / name), mode="r")
    return np.asarray(g["lat"][:]), np.asarray(g["time"][:]), g["sm"]


def main() -> int:
    for whole_name, slice_name in PAIRS:
        if not (ZARR / whole_name).exists() or not (ZARR / slice_name).exists():
            print(f"skip {whole_name} vs {slice_name}: missing")
            continue
        lat, tw, smw = load(whole_name)
        _, ts, sms = load(slice_name)
        bmask = bands(lat)
        nrows = [int(m.sum()) for m in bmask]

        # Map slice timestamps onto indices in the whole-year time axis.
        common, wi, si = np.intersect1d(tw, ts, return_indices=True)
        print(f"\n=== {whole_name} vs {slice_name} ===")
        print(f"whole year {tw.shape[0]} days, slice {ts.shape[0]} days, {common.shape[0]} shared")
        if common.shape[0] == 0:
            print("  no shared timestamps")
            continue

        label = "".join(f"{f'{a:.0f}..{b:.0f}N':>13}" for a, b in BANDS)
        print(f"{'source':<10}{'n days':>8}{label}")
        print("-" * (18 + 13 * len(BANDS)))
        acc = {}
        for tag, arr, idx in (("whole", smw, wi), ("slice", sms, si)):
            fr = np.zeros(len(BANDS))
            for i in idx:
                fin = np.isfinite(np.asarray(arr[i]))
                for bi, m in enumerate(bmask):
                    if nrows[bi]:
                        fr[bi] += float((fin & m).sum()) / nrows[bi]
            fr /= max(idx.shape[0], 1)
            acc[tag] = fr
            print(f"{tag:<10}{idx.shape[0]:>8}" + "".join(f"{100 * v:>12.1f}px%" for v in fr))
        print(
            f"{'diff':<10}{'':>8}"
            + "".join(
                f"{100 * (acc['slice'][bi] - acc['whole'][bi]):>+12.1f}pp"
                for bi in range(len(BANDS))
            )
        )
        print(
            "\n  positive diff = the slice is denser than the whole year on the"
            "\n  same days. The whole-year path is the one the campaign uses."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
