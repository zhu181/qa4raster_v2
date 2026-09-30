"""Which ISMN networks are scorable in each year, and does that change?

Task 84 shape 2. The yearly scorable count falls from ~2 900 in
2017-2019 to ~2 080 in 2020-2021, in both shape 1 and shape 2. Before
reading a year-to-year trend in the medians, the composition of the
scorable set has to be checked: a median over a different mix of
networks is not the same statistic, and the medians in the summary
table are directly comparable only if the mix is stable.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np
import zarr

ISMN = Path("F:/DATA/zarr/ismn_2010_2024.zarr")
RESULTS = Path("F:/DATA/zarr/results")

stations = json.loads((ISMN / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8"))
cols = stations["columns"]
ci = {c: i for i, c in enumerate(cols)}
# The result zarr's `gpi` is a land_pixel_id, not a row index into
# `rows`; the sidecar carries land_pixel_id per row precisely so this
# join is possible. Indexing rows by position silently produced one
# "network" per pixel and ~1164 of them.
net_of_pixel = {row[ci["land_pixel_id"]]: row[ci["network"]] for row in stations["rows"]}
print("station columns:", cols)
print("n_stations:", stations["n_stations"])

years = [2017, 2018, 2019, 2020, 2021]
per_year: dict[int, Counter] = {}

for y in years:
    store = RESULTS / f"ismn_vs_nsmc_smap_{y}.zarr"
    if not store.exists():
        continue
    g = zarr.open_group(store, mode="r")
    gpi = g["gpi"][:]
    val = g["pairwise_cmp1_ubrmsd"][:]  # smap; presence == scorable
    ok = np.isfinite(val)
    nets = Counter()
    for pixel in gpi[ok]:
        key = int(pixel)
        nets[net_of_pixel.get(key, f"unmapped#{key}")] += 1
    per_year[y] = nets

print()
print(f"{'year':<6}{'scorable':>10}  networks")
for y, nets in per_year.items():
    print(f"{y:<6}{sum(nets.values()):>10}  {len(nets)}")
print()

# Per-network share, to see whether the drop is a whole-network
# disappearance or a thinning across networks that stay.
all_nets = sorted(set().union(*[set(c) for c in per_year.values()]))
print(f"{'network':<14}{'2017':>8}{'2018':>8}{'2019':>8}{'2020':>8}{'2021':>8}")
for net in all_nets:
    cells = "".join(f"{per_year.get(y, {}).get(net, 0):>8}" for y in years)
    print(f"{str(net):<14}{cells}")

print()
print("networks present in 2017 but gone by 2020:")
gone = [n for n in all_nets if per_year[2017].get(n) and not per_year[2020].get(n)]
print("  " + (", ".join(map(str, gone)) if gone else "(none)"))
print("networks present in 2020 but absent in 2017:")
new = [n for n in all_nets if per_year[2020].get(n) and not per_year[2017].get(n)]
print("  " + (", ".join(map(str, new)) if new else "(none)"))
