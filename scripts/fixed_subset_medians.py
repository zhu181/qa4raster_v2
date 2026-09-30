"""Are the shape 2 year-to-year medians a real trend, or composition?

Task 84 shape 2. The scorable population changes across the five years:
48 networks in 2017 down to 31 in 2021, with RISMA, PBO-H2O, KIHS,
NAQU, NGARI, MAQU and others going to zero, and the US networks
(SNOTEL, SCAN, USCRN) growing from 41% to 59% of the scorable set.

A median over a different mix is a different statistic. This compares
the all-network median against a median restricted to the networks
present in *every* year, so the comparison holds the population fixed.
If the two move together, the trend is composition; if only the
restricted one moves, it is real.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np
import zarr

ISMN = Path("F:/DATA/zarr/ismn_2010_2024.zarr")
RESULTS = Path("F:/DATA/zarr/results")
YEARS = [2017, 2018, 2019, 2020, 2021]
METRICS = ("pearson_r", "ubrmsd")

stations = json.loads((ISMN / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8"))
ci = {c: i for i, c in enumerate(stations["columns"])}
net_of_pixel = {r[ci["land_pixel_id"]]: r[ci["network"]] for r in stations["rows"]}

# Which pixels are scorable in each year, and which network each is.
scorable: dict[int, dict[int, str]] = {}
for y in YEARS:
    g = zarr.open_group(RESULTS / f"ismn_vs_nsmc_smap_{y}.zarr", mode="r")
    ok = np.isfinite(g["pairwise_cmp1_ubrmsd"][:])
    scorable[y] = {int(p): net_of_pixel[int(p)] for p in g["gpi"][:][ok]}

nets_per_year = {y: set(scorable[y].values()) for y in YEARS}
common = set.intersection(*nets_per_year.values())
# The pixel ids belonging to those networks, so the subset can be applied
# as a mask on any year's gpi without re-deriving it per year.
common_pixels = np.array(sorted(p for p, n in net_of_pixel.items() if n in common))
print(f"networks in every year: {len(common)} of {len(set.union(*nets_per_year.values()))}")
print(f"  {' '.join(sorted(common))}\n")

print(
    f"{'year':<6}{'all':>6}{'common':>8}   "
    + "".join(f"{m + '/' + p:>22}" for m in METRICS for p in ("all", "common"))
)
print("-" * 92)

for cmp_idx, product in ((0, "nsmc"), (1, "smap")):
    print(f"[{product}]")
    for y in YEARS:
        g = zarr.open_group(RESULTS / f"ismn_vs_nsmc_smap_{y}.zarr", mode="r")
        gpi = g["gpi"][:]
        cells, counts = "", {}
        for m in METRICS:
            vals = g[f"pairwise_cmp{cmp_idx}_{m}"][:]
            ok = np.isfinite(vals)
            for scope, mask in (("all", ok), ("common", ok & np.isin(gpi, common_pixels))):
                sel = vals[mask]
                cells += f"{np.median(sel):>22.4f}" if sel.size else f"{'-':>22}"
                counts[scope] = sel.size
        print(f"{y:<6}{counts['all']:>6}{counts['common']:>8}   {cells}")

print("\ncommon-subset pixel ids:", len(common_pixels))
