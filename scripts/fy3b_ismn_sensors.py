"""Per-sensor station table for FY-3B x ISMN COSMOS, all years.

Task 85 acceptance criterion: "Each yearly store against ISMN produces
a result with a per-sensor station table."

The reference is ISMN COSMOS: 56 stations, one network, 51 distinct land
pixels, and a single sensor type (``Cosmic-ray Probe``). So the
per-sensor breakdown is degenerate -- one row, and it cannot say
anything. That is a property of the network, not a failure of the
table, and it is reported rather than hidden. The informative
breakdown is per station, so that is what the table leads with.

**How the result rows are joined to the stations.** Positionally, and
guarded by an assertion. A result store's ``gpi`` is a ``land_pixel_id``
and *is not* a row index, so the correct join is through
``land_pixel_id`` -- indexing by position silently produced ~1164
phantom networks in the Task 84 survey. But that survey joined a result
store to a *different* store's sidecar; here the validation ran against
``ismn_cosmos.zarr`` itself, so the result rows are the reference rows
in order, which this script verifies rather than assumes.

Going through a ``land_pixel_id -> station`` dict is therefore wrong
here even though it is the right instinct: 56 stations share 51 pixels,
so such a dict keeps only one station per shared pixel and merges 5
pairs into mislabelled rows. The ``assert`` is load-bearing; if the
result store ever stops preserving reference order, positional indexing
silently produces confidently wrong station names.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import zarr

ISMN = Path("F:/DATA/zarr/ismn_cosmos.zarr")
RESULTS = Path("F:/DATA/zarr/results")
YEARS = list(range(2011, 2019))
METRICS = ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"]


def main() -> int:
    side = json.loads((ISMN / ".q4r" / "ismn_stations.json").read_text(encoding="utf-8"))
    ci = {c: i for i, c in enumerate(side["columns"])}
    rows = side["rows"]
    side_gpi = np.asarray([r[ci["land_pixel_id"]] for r in rows])
    station = np.asarray([r[ci["station_id"]] for r in rows])
    sensor = np.asarray([r[ci["sensor_type"]] for r in rows])
    sensors = sorted(set(sensor))
    print(f"stations: {side['n_stations']}  networks: COSMOS  sensors: {sensors}")
    print(
        "NOTE: COSMOS carries a single sensor type, so the per-sensor "
        "breakdown is one row. Per-station follows.\n"
    )

    per_year: dict[int, dict] = {}
    for y in YEARS:
        path = RESULTS / f"fy3b_vs_ismn_{y}.zarr"
        if not path.exists():
            print(f"{y}: MISSING {path.name}")
            continue
        g = zarr.open_group(str(path), mode="r")
        gpi = np.asarray(g["gpi"][:])
        assert np.array_equal(gpi, side_gpi), (
            f"{path.name}: result rows do not match the reference sidecar in "
            f"order. Positional join is only valid while the validation runs "
            f"against the same reference store it read here."
        )
        vals = {m: np.asarray(g[f"pairwise_cmp0_{m}"][:]) for m in METRICS}
        # "Scorable" = at least one finite metric, which is the run's own
        # definition, so the table cannot disagree with the log line.
        scorable = np.isfinite(np.vstack(list(vals.values()))).any(axis=0)
        per_year[y] = {"scorable": scorable, **vals}

    # --- per-year summary -------------------------------------------------
    print("PER YEAR")
    print(f"{'year':<6}{'scorable':>10}{'  '}  " + "".join(f"{m:>12}" for m in METRICS))
    for y, d in per_year.items():
        s = d["scorable"]
        cells = ""
        for m in METRICS:
            v = d[m][s]
            v = v[np.isfinite(v)]
            cells += f"{np.median(v):>12.4f}" if v.size else f"{'--':>12}"
        print(f"{y:<6}{int(s.sum()):>4}/{s.size:<5}  {cells}")
    print("\nmedians over the scorable set; a dash means no finite value in that year")

    # --- per-sensor -------------------------------------------------------
    print("PER SENSOR (scorable stations)")
    header = f"{'sensor':<22}" + "".join(f"{y:>7}" for y in per_year)
    print(header)
    print("-" * len(header))
    for s in sensors:
        counts = ""
        for _y, d in per_year.items():
            counts += f"{int(((sensor == s) & d['scorable']).sum()):>7}"
        print(f"{s:<22}{counts}")
    print("-" * len(header))
    print(f"{'ALL':<22}" + "".join(f"{int(d['scorable'].sum()):>7}" for d in per_year.values()))

    for metric in ("pearson_r", "ubrmsd"):
        print(f"\nMEDIAN {metric} by sensor")
        print(header)
        for s in sensors:
            cells = ""
            for _y, d in per_year.items():
                v = d[metric][(sensor == s) & d["scorable"]]
                v = v[np.isfinite(v)]
                cells += f"{np.median(v):>7.3f}" if v.size else f"{'--':>7}"
            print(f"{s:<22}{cells}")

    # --- per-station, the table the criterion actually wants -------------
    print("\nPER STATION  (years scorable across 2011-2018, mean pearson_r)")
    print(f"{'station':<24}{'years scorable':>22}{'mean r':>9}")
    print("-" * 55)
    by_st: dict[str, list] = {}
    for y, d in per_year.items():
        for i in np.where(d["scorable"])[0]:
            by_st.setdefault(str(station[i]), []).append((y, float(d["pearson_r"][i])))
    for st in sorted(by_st, key=lambda s: (-len(by_st[s]), s)):
        vals = sorted(by_st[st])
        yrs = ",".join(str(y) for y, _ in vals)
        rs = [r for _, r in vals if np.isfinite(r)]
        mr = f"{np.mean(rs):>9.3f}" if rs else f"{'--':>9}"
        print(f"{st:<24}{yrs:>22}{mr}")
    print("-" * 55)
    full = sum(1 for v in by_st.values() if len(v) == len(per_year))
    print(f"stations with all 8 years scorable: {full}/{len(by_st)}")
    neg = sorted(s for s, v in by_st.items() if np.nanmean([r for _, r in v]) < 0)
    print(f"stations with negative mean r: {', '.join(neg) if neg else '(none)'}")

    # Rows that never clear the scorable bar are invisible in the table
    # above, so they are named explicitly. A station absent for all 8
    # years is a different problem from one that is simply hard, and the
    # two should not be read off the same column.
    never = sorted(set(station) - set(by_st))
    print(f"\nnever scorable in any year: {len(never)} of {station.size} rows")
    if never:
        print("  " + ", ".join(never))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
