"""Per-year ISMN coverage from the daily store (Task 84, AC5).

Task 84 requires that "years where ISMN coverage is too thin to score
are **identified**, not silently reported as zero". That needs a
measurement, so this computes it once from the store rather than
discovering it as empty result tables 15 years later.

The question is not "how many sensors exist" -- the store has all
15 668 for every year by construction, because the time axis is the
union across sensors (rev M). The question is how many of them actually
carry a daily mean in a given year, since that is what bounds the
station table and, more importantly, what bounds the co-valid sample
each correlation metric sees.

Reports, per calendar year:
  * sensors with at least one day, and the distinct land pixels and
    networks behind them
  * the day-count distribution, so "scorable" can be chosen from the
    data rather than assumed
  * counts at several candidate thresholds, since what counts as
    scorable depends on which metrics are requested (a pairwise
    correlation over 30 days is a different claim from one over 300)

Usage::

    tools\\convert\\.venv\\Scripts\\python.exe presets\\ismn_year_coverage.py \\
        F:/DATA/zarr/ismn_2010_2024.zarr
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import zarr

# Candidate minimum-day thresholds. Chosen to bracket the regimes the
# metric set actually spans: ubrmsd is defined for any non-empty
# overlap, pearson_r needs a few, and a seasonal/annual claim needs most
# of a year.
THRESHOLDS = (1, 30, 90, 180, 300)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    store = Path(argv[1])

    g = zarr.open_group(store, mode="r")
    values = g["sm"]
    time_ns = np.asarray(g["time"][:], dtype=np.int64)
    n_sensors = values.shape[1]

    sidecar = json.loads((store / ".q4r" / "ismn_stations.json").read_text("utf-8"))
    columns = sidecar["columns"]
    rows = sidecar["rows"]
    net_i = columns.index("network")
    pid_i = columns.index("land_pixel_id")
    networks = np.asarray([r[net_i] for r in rows])
    pixels = np.asarray([r[pid_i] for r in rows], dtype=np.int64)

    # Year-of-day must come from the nanosecond values: deriving it from a
    # day count collapses every timestamp into 1970. Reinterpret the int64
    # as datetime64[ns], then truncate to years.
    year_of_day = time_ns.astype("datetime64[ns]").astype("datetime64[Y]").astype(np.int64) + 1970
    years = sorted(set(year_of_day.tolist()))

    print("=" * 100)
    print(f"store   : {store}")
    print(f"shape   : T={values.shape[0]} (days)  N={n_sensors} (sensors)")
    first_day = np.datetime64(int(time_ns[0]), "ns")
    last_day = np.datetime64(int(time_ns[-1]), "ns")
    print(f"span    : {first_day} .. {last_day}")
    print(f"networks: {len(set(networks))}   land pixels: {len(set(pixels.tolist()))}")
    print("=" * 100)
    header = f"{'year':<6}{'days':>6}{'sensors':>9}{'pixels':>8}{'nets':>6}"
    header += "".join(f"{'>= ' + str(t):>8}" for t in THRESHOLDS)
    header += f"{'med d':>7}{'p90 d':>7}{'cellfill':>10}"
    print(header)
    print("-" * len(header))

    summary = []
    for year in years:
        sel = year_of_day == year
        block = np.asarray(values[np.flatnonzero(sel), :])
        n_days = int(sel.sum())
        per_sensor = np.count_nonzero(~np.isnan(block), axis=0)
        active = per_sensor > 0
        n_active = int(active.sum())

        row = {"year": year, "days": n_days, "sensors": n_active}
        for t in THRESHOLDS:
            row[f"ge{t}"] = int((per_sensor >= t).sum())

        nz = per_sensor[active]
        row["median_days"] = float(np.median(nz)) if nz.size else 0.0
        row["p90_days"] = float(np.percentile(nz, 90)) if nz.size else 0.0
        row["cell_fill"] = float(nz.sum()) / (n_days * n_sensors) if n_days else 0.0
        row["pixels"] = int(len(set(pixels[active].tolist())))
        row["networks"] = int(len(set(networks[active].tolist())))
        summary.append(row)

        print(
            f"{year:<6}{n_days:>6}{n_active:>9}{row['pixels']:>8}{row['networks']:>6}"
            + "".join(f"{row['ge' + str(t)]:>8}" for t in THRESHOLDS)
            + f"{row['median_days']:>7.0f}{row['p90_days']:>7.0f}{row['cell_fill']:>9.1%}"
        )

    print()
    print("=" * 100)
    print("Where the network mass is (sensors with >= 1 day, by year)")
    print("=" * 100)
    for year in years:
        sel = year_of_day == year
        block = np.asarray(values[np.flatnonzero(sel), :])
        per_sensor = np.count_nonzero(~np.isnan(block), axis=0)
        active = per_sensor > 0
        top = Counter(networks[active].tolist()).most_common(4)
        top_s = ", ".join(f"{k}={v}" for k, v in top)
        share = top[0][1] / max(1, int(active.sum()))
        print(f"  {year}: {top_s}   (top network = {share:.0%} of active)")

    print()
    print("=" * 100)
    print("Reading this")
    print("=" * 100)
    print("  * 'sensors' is sensors with >=1 daily mean that year -- the upper")
    print("    bound on the station table. The scored count is lower: a sensor")
    print("    also needs to land on a pixel the satellite covers, and to share")
    print("    days with it.")
    print("  * A year whose '>=180' column collapses is a year whose metrics are")
    print("    seasonal at best. Report it, do not average it away.")
    print("  * A high top-network share means a year whose headline number is one")
    print("    network's climate, not the campaign's.")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
