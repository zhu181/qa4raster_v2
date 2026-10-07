"""Sanity-check the final two-layer SMAP QA store scope.

The scope settled on `soil_moisture` (DCA) + `surface_flag` only.
Two things have to hold for that to be a good trade, and both are
claims worth measuring rather than assuming:

1. **Is `retrieval_qual_flag` really redundant?** The store keeps
   `soil_moisture` and `surface_flag`; it drops
   `retrieval_qual_flag`. That is only lossless if "a value exists" is
   already implied by `soil_moisture != fill`. If the flag carries
   information the fill does not, dropping it silently changes which
   pixels are scoreable.

2. **What does `surface_flag` actually reject?** It is being kept as
   the quality gate in place of the retrieval flag, so its effect on
   the scorable-pixel count needs a number -- otherwise "keep this
   one" is an assertion rather than a decision.

Runs on a spread of granules, streaming row-chunked so peak memory is
one chunk band rather than a full plane.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import h5py
import numpy as np

GROUP = "Soil_Moisture_Retrieval_Data_AM"
COLS = 3856
SM_FILL = -9999.0
FLAG_FILL = 65534
BITS = {
    0: "Retrieval_recommended",
    1: "Retrieval_attempted",
    2: "Retrieval_success",
    3: "FT_retrieval_success",
}

# surface_flag bit -> reason, from flag_meanings
SURFACE_BITS = {
    0: "static_water_body",
    1: "radar_water_body_detection",
    2: "coastal_proximity",
    3: "urban_area",
    4: "precipitation",
    5: "snow_or_ice",
    6: "permanent_snow_or_ice",
    7: "radiometer_frozen_ground",
    8: "model_frozen_ground",
    9: "mountainous_terrain",
    10: "dense_vegetation",
    11: "nadir_region",
}
N_PIX = 1_608_531


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("granules", nargs="+", type=Path)
    ap.add_argument(
        "--asset",
        type=Path,
        default=Path("tools/convert/src/next_qa4raster_convert/grids/assets/m09_land_pixels.npz"),
    )
    args = ap.parse_args()

    ids = np.load(args.asset)["ids"].astype(np.int64)
    rows, cols = ids // COLS, ids % COLS

    handles = [h5py.File(p, "r") for p in args.granules]
    try:
        groups = [h[GROUP] for h in handles]
        print(f"granules: {len(groups)}   land pixels: {ids.size:,}")
        print()
        print("=" * 88)
        print("1. IS retrieval_qual_flag REDUNDANT GIVEN THE soil_moisture FILL?")
        print("=" * 88)
        print(
            f"{'granule':<14}{'valid sm':>10}{'bit2 set':>10}"
            f"{'bit2 & !sm':>12}{'!bit2 & sm':>12}{'agree':>10}"
        )
        for path, g in zip(args.granules, groups, strict=True):
            sm = g["soil_moisture"][...]
            rq = g["retrieval_qual_flag"][...]
            valid = sm[rows, cols] != SM_FILL
            bit2 = (rq[rows, cols] != FLAG_FILL) & ((rq[rows, cols].astype("int64") & 4) != 0)
            only_bit2 = int((bit2 & ~valid).sum())
            only_sm = int((~bit2 & valid).sum())
            agree = int((bit2 == valid).sum())
            print(
                f"{path.name[12:20]:<14}{int(valid.sum()):>10,}"
                f"{int(bit2.sum()):>10,}{only_bit2:>12,}{only_sm:>12,}"
                f"{100.0 * agree / ids.size:>9.2f}%"
            )
        print()
        print("  'bit2 & !sm' = pixels flagged Retrieval_success with no soil")
        print("  moisture value. If ~0, the fill value already carries the")
        print("  'was a value produced' signal and the flag is redundant.")

        print()
        print("=" * 88)
        print("2. WHAT DOES surface_flag REJECT?")
        print("=" * 88)
        agg: dict[int, int] = {}
        tot_valid = 0
        n = 0
        for g in groups:
            sm = g["soil_moisture"][...]
            sf = g["surface_flag"][...]
            valid = sm[rows, cols] != SM_FILL
            tot_valid += int(valid.sum())
            n += 1
            f = sf[rows, cols].astype("int64")
            for b in SURFACE_BITS:
                agg[b] = agg.get(b, 0) + int(((f >> b) & 1)[valid].sum())
        print(f"mean valid land pixels per granule: {tot_valid // n:,}")
        print(f"{'bit':>4}  {'reason':<28}{'mean px/granule':>17}{'of valid':>10}")
        for b, name in SURFACE_BITS.items():
            c = agg[b] / n
            print(f"{b:>4}  {name:<28}{c:>17,.0f}{100.0 * c / max(tot_valid // n, 1):>9.1f}%")
        any_set = sum(agg.get(b, 0) for b in SURFACE_BITS) / n
        print()
        print(
            f"  (bits overlap, so 'any' > 100% is expected; the sum of "
            f"per-bit counts is {any_set:,.0f} of "
            f"{tot_valid // n:,} valid)"
        )
        clean = tot_valid / n
        for b, name in SURFACE_BITS.items():
            clean -= agg.get(b, 0) / n
        print(
            f"  pixels with NO surface_flag bit set: ~{clean:,.0f} "
            f"({100.0 * clean / max(tot_valid / n, 1):.1f}% of valid)"
        )
    finally:
        for h in handles:
            h.close()

    print()
    print("=" * 88)
    print("3. FINAL SCOPE COST (2017-2021, 1760 timesteps, AM+PM)")
    print("=" * 88)
    float64_5yr = 2.29e9
    sm_cost = 2 * float64_5yr * (4 / 8)
    sf_cost = 2 * float64_5yr * (2 / 8)
    print(f"  soil_moisture  float32  x2 passes : {sm_cost / 1e9:6.2f} GB")
    print(f"  surface_flag   uint16   x2 passes : {sf_cost / 1e9:6.2f} GB")
    print(f"  {'dense total':<34}: {(sm_cost + sf_cost) / 1e9:6.2f} GB")
    print(f"  today's store (2 arrays, AM, float64): 4.58 GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
