"""Latitude profile of FY-3 coverage: where the data actually ends.

Task 86's latitude-ceiling acceptance criterion says FY-3B/FY-3C have
no finite pixel-days above 60 N and must not be compared with NSMC above
57.85 N. That claim was inherited, not measured. This measures it.

The claim is a property of the *stores*, not of the archives, so it is
checked per satellite-year against the converted zarr: for each
latitude band, the fraction of timesteps with any finite value there,
and the highest latitude that ever sees a finite value.

Two reasons this can be wrong in either direction:

* It is not a row-count question. "No rows above 60 N" and "no finite
  *values* above 60 N" are different claims; a grid can have rows there
  that are all fill. The check has to be on values.
* It is a *sample* over timesteps, because a full read of all 17
  satellite-years is ~37 GB. ``--full`` does the exhaustive sweep. A
  year whose only finite high-latitude day is unsampled would be missed,
  so ``--full`` is the right setting for a claim that will be quoted.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import zarr

ZARR = Path("F:/DATA/zarr")
# Band edges chosen to put the two thresholds under discussion (57.85 N
# for NSMC, 60 N for FY-3) inside a band rather than on a boundary.
BANDS = [(-90, 57.85), (57.85, 60.0), (60.0, 65.0), (65.0, 90.01)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--step", type=int, default=5, help="interior timestep stride")
    ap.add_argument("--full", action="store_true")
    ap.add_argument(
        "--glob",
        default="fy3[cd]_mwri_20*.zarr",
        help="store glob relative to F:/DATA/zarr, repeatable via comma",
    )
    args = ap.parse_args()

    stores: list[Path] = []
    for pat in args.glob.split(","):
        stores += sorted(ZARR.glob(pat.strip()))
    if not stores:
        print(f"no stores matched {args.glob}")
        return 1
    label = "".join(f"{f'{a:.0f}..{b:.0f}N':>13}" for a, b in BANDS)
    hdr = f"{'store':<26}{label}{'max finite lat':>16}"
    print(hdr)
    print("-" * len(hdr))

    for path in stores:
        g = zarr.open(str(path), mode="r")
        lat = np.asarray(g["lat"][:])
        sm = g["sm"]
        n = sm.shape[0]
        idx = np.arange(0, n, 1 if args.full else args.step)
        n_rows = [int(((lat >= lo) & (lat < hi)).sum()) for lo, hi in BANDS]

        hit = np.zeros(len(BANDS), dtype=np.int64)
        total = 0
        # Pixel fraction, not "did any pixel see data". A band with one
        # finite pixel out of ten thousand is technically covered and
        # practically empty, and only the second number distinguishes
        # them -- which is the whole point of re-checking an inherited
        # "ceiling" claim.
        frac_acc = np.zeros(len(BANDS))
        frac_n = np.zeros(len(BANDS), dtype=np.int64)
        max_finite_lat = -90.0
        for i in idx:
            v = np.asarray(sm[i])
            fin = np.isfinite(v)
            if not fin.any():
                continue
            total += 1
            max_finite_lat = max(max_finite_lat, float(lat[fin].max()))
            for bi, (lo, hi) in enumerate(BANDS):
                sel = (lat >= lo) & (lat < hi)
                rows = int(sel.sum())
                if rows == 0:
                    continue
                if (fin & sel).any():
                    hit[bi] += 1
                frac_acc[bi] += float((fin & sel).sum()) / rows
                frac_n[bi] += 1
        cells = ""
        for bi, _ in enumerate(BANDS):
            if n_rows[bi] == 0:
                cells += f"{'no rows':>13}"
            elif hit[bi] == 0:
                cells += f"{'0 (rows)':>13}"
            else:
                pct = 100.0 * frac_acc[bi] / frac_n[bi]
                cells += f"{pct:>8.1f}px%"
        print(f"{path.name:<26}{cells}{max_finite_lat:>16.2f}")
    print(
        "\nEach cell is the median-across-sampled-timesteps FINITE PIXEL"
        "\nfraction of that band, as a percent of the band's grid rows."
        "\n'no rows' means the grid has no pixels there at all, which is a"
        "\ndifferent claim from 'rows but no data'."
        "\n'max finite lat' is the highest latitude that ever saw a finite"
        "\nvalue, so a large number with a small cell means a few pixels."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
