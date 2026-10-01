"""Which ISMN reference to use for the shape-4 campaign, and why it matters.

Task 86 decision input. The campaign spans FY-3B (2011-2018), FY-3C
(2014-2019) and FY-3D (2018-2023), so the reference has to cover
2011-2023. Two candidates:

* ``ismn_cosmos.zarr`` -- 56 stations, one network, one sensor type,
  2010-2018. Used for Task 85. Does not reach FY-3D at all, and its
  per-sensor table is degenerate.
* ``ismn_2010_2024.zarr`` -- 8079 stations, 82 networks, ~190 sensor
  types, 2010-2024.

The deciding question is not station count, it is whether the
*scorable set is comparable year to year*. Task 84 established that a
median over a different mix of networks is not the same statistic, so
this reports per-year station availability and composition, not just
totals.

Note the ``time`` array is **nanoseconds** since the epoch, not days.
Casting it as ``datetime64[D]`` on the raw int64 -- which is what the
first attempt did -- yields years like 3456 and silently ruins every
date-derived statement in the output.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import zarr

NS_PER_DAY = 86_400_000_000_000


def years_of(t: np.ndarray) -> np.ndarray:
    """Calendar year per timestep. ``time`` is ns since the epoch."""
    return (t // NS_PER_DAY).astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default="F:/DATA/zarr/ismn_2010_2024.zarr")
    args = ap.parse_args()

    path = Path(args.store)
    g = zarr.open_group(str(path), mode="r")
    t = np.asarray(g["time"][:])
    sm = g["sm"]
    side = json.loads((path / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8"))
    ci = {c: i for i, c in enumerate(side["columns"])}
    rows = side["rows"]
    network = np.asarray([r[ci["network"]] for r in rows])
    sensor = np.asarray([r[ci["sensor_type"]] for r in rows])

    yr = years_of(t)
    print(f"{path.name}")
    print(f"  timesteps {t.shape[0]}  stations {sm.shape[1]}  {yr[0]}..{yr[-1]}")
    print(f"  networks {len(set(network))}  sensor types {len(set(sensor))}\n")

    # Finite entries per year: how many stations are actually reporting.
    step = max(1, t.shape[0] // 900)  # ~900 samples is enough for a count
    idx = np.arange(0, t.shape[0], step)
    finite = np.isfinite(np.asarray(sm[idx, :]))
    print(f"stations with any data per year (sampled every {step}th timestep):")
    print(f"{'year':<7}{'days':>6}{'stations':>10}{'networks':>11}{'sensors':>9}")
    print("-" * 45)
    for y in range(yr[0], yr[-1] + 1):
        sel = yr[idx] == y
        if not sel.any():
            continue
        any_data = finite[sel].any(axis=0)
        n_net = len(set(network[any_data]))
        n_sen = len(set(sensor[any_data]))
        print(f"{y:<7}{int(sel.sum()):>6}{int(any_data.sum()):>10}{n_net:>11}{n_sen:>9}")
    print(
        "\nA station is counted if it reports in any sampled timestep that\n"
        "year. The scorable set is smaller still, so these are upper bounds."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
