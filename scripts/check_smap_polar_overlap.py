"""Do the Polar groups share a cell space with the global M09 groups?

`convert`'s output is sparse over the 1 608 531 M09 land pixels, i.e.
one shared cell space. SMAP ships four half-orbit groups, and two of
them are stored 2000x2000 rather than 1624x3856. The question this
answers decides whether the polar data is *additive* (new coverage
that has to be regridded in, costing a second grid in the output) or
*overlapping* (the same cells again, cheap to merge).

Two parts:
  1. Do the polar EASE indices address M09 cells, or only the 2000x2000
     storage array? (Cheap: attribute + index ranges.)
  2. Sample valid polar pixels, locate the AM cell at the same
     lat/lon via a KD-tree, and compare the retrievals.

Memory: the AM lat/lon planes are read whole (25 MB each) and indexed
once; queries go through a cKDTree, never a pairwise distance matrix.
Peak stays around 150 MB regardless of sample size -- an earlier
brute-force version of part 2 allocated a 2000 x 1.6M distance
matrix and died.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import h5py
import numpy as np
from scipy.spatial import cKDTree

G_AM = "Soil_Moisture_Retrieval_Data_AM"
G_POLAR = "Soil_Moisture_Retrieval_Data_Polar_AM"
FILL = 65534
M09_ROWS, M09_COLS = 1624, 3856


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", type=Path)
    ap.add_argument("--n", type=int, default=20_000, help="polar pixels to sample (default 20 000)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    with h5py.File(args.path, "r") as fh:
        am, pol = fh[G_AM], fh[G_POLAR]

        am_sm = am["soil_moisture"]
        am_fill = am_sm.attrs["_FillValue"]
        am_lat = am["latitude"][...]
        am_lon = am["longitude"][...]
        am_valid = am_sm[...] != am_fill

        pol_sm = pol["soil_moisture"]
        pol_lat = pol["latitude"][...]
        pol_lon = pol["longitude"][...]
        pol_r = pol["EASE_row_index"][...]
        pol_c = pol["EASE_column_index"][...]
        pol_valid = pol_sm[...] != pol_sm.attrs["_FillValue"]

        print(f"AM    grid {tuple(am_sm.shape)}  valid {am_valid.sum():>9,}")
        print(f"Polar grid {tuple(pol_sm.shape)}  valid {pol_valid.sum():>9,}")
        print()

        # --- 1. latitude coverage -------------------------------------
        print("latitude coverage (valid pixels only):")
        for nm, lat, v in (("AM   ", am_lat, am_valid), ("Polar", pol_lat, pol_valid)):
            la = lat[v]
            print(
                f"  {nm} lat {la.min():8.3f} .. {la.max():8.3f}   "
                f"|lat|>50: {100.0 * (np.abs(la) > 50).mean():5.1f}%   "
                f"|lat|>60: {100.0 * (np.abs(la) > 60).mean():5.1f}%"
            )
            del la
        print()

        # --- 2. are the polar EASE indices M09 cell ids? ---------------
        # M09 declares rows 0..1623 and cols 0..3855. Indices running to
        # 1999 address the 2000x2000 storage array instead.
        v = pol_valid & (pol_r != FILL)
        rmax = int(pol_r[v].max())
        cmax = int(pol_c[v].max())
        print("polar EASE index ranges (valid pixels):")
        print(f"  row 0 .. {rmax}   col 0 .. {cmax}")
        print(f"  M09 declares      row 0 .. {M09_ROWS - 1}   col 0 .. {M09_COLS - 1}")
        within = rmax <= M09_ROWS - 1 and cmax <= M09_COLS - 1
        print(f"  inside M09's range: {within}")
        print(
            "  => polar indices are STORAGE indices of the 2000x2000 array, not M09 cell ids"
            if not within
            else "  => polar indices ARE M09 cell ids"
        )
        print()

        # --- 3. sample polar pixels, find them in the AM grid ----------
        # Index the tree over AM cells that actually carry data, so a
        # "found" hit means a real retrieval rather than an ocean cell.
        rows, cols = np.nonzero(am_valid)
        print(f"building KD-tree over {rows.size:,} AM cells with retrievals...")
        tree = cKDTree(np.column_stack((am_lat[rows, cols], am_lon[rows, cols])))
        # h5py rejects unsorted fancy indices, so read the plane once
        # (25 MB) and gather with numpy rather than through the dataset.
        am_vals = am_sm[...].ravel()[rows * M09_COLS + cols]

        idx = np.flatnonzero(pol_valid.ravel())
        rng = np.random.default_rng(args.seed)
        n = min(args.n, idx.size)
        pick = rng.choice(idx, size=n, replace=False)
        la = pol_lat.ravel()[pick].astype(np.float64)
        lo = pol_lon.ravel()[pick].astype(np.float64)
        pv = pol_sm[...].ravel()[pick]

        dist, hit = tree.query(np.column_stack((la, lo)), k=1, workers=-1)
        av = am_vals[hit]
        am_ok = av != am_fill

        # "Same cell" at 9 km: 0.2 deg of slack absorbs the difference
        # between the two grids' cell centroids and the KD-tree's
        # nearest-neighbour pick.
        near = dist < 0.2
        both = int((am_ok & near).sum())
        only_pol = int((~am_ok & near).sum())
        agree = int((np.abs(av[am_ok & near] - pv[am_ok & near]) < 1e-3).sum())

        print(f"sampled {n:,} valid polar pixels, matched into the AM grid:")
        if near.any():
            print(
                f"  median match distance : {np.median(dist[near]):.4f} deg "
                f"(~{np.median(dist[near]) * 111:.1f} km)"
            )
        print(f"  polar pixel HAS AM data: {both:>7,} ({100.0 * both / n:.1f}%)")
        print(f"  polar pixel has NO AM  : {only_pol:>7,} ({100.0 * only_pol / n:.1f}%)")
        if both:
            print(
                f"  retrievals agree       : {agree:>7,} "
                f"({100.0 * agree / both:.1f}% of the matched set)"
            )
        print()
        ratio = both / max(n, 1)
        print(
            "  VERDICT: DUPLICATE coverage on the same cells -- the polar"
            " grids restate cells AM already has"
            if ratio > 0.9
            else "  VERDICT: ADDITIVE coverage -- the polar grid reaches cells"
            " the global groups do not"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
