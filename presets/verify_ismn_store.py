"""Verify the Task 83 ISMN all-network re-convert against its acceptance criteria.

Reads a converted ISMN store and reports, in one pass, every number
Task 83's acceptance criteria ask for:

  AC1  the config sets no network_filter, quality_flags ["G"], 0-0.2 m, 2010-2024
  AC2  N (the store's sparse N) and the sidecar's sensor count agree
  AC3  the sidecar has >1 network and a populated sensor_type
  AC4  land_pixel_id is many-to-one (sensors per station)
  --   plus the reader-aggregation check from Checkpoint C: aggregate the
       store's own metric-less row table through the same grouping keys
       Task 82 widened, and count distinct same-band sensors.

Run it with the convert venv (needs zarr only, not the native ext)::

    tools\\convert\\.venv\\Scripts\\python.exe presets\\verify_ismn_store.py \\
        F:/DATA/zarr/ismn_2010_2024.zarr presets\\convert\\ismn_all_networks_2010_2024.json
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import zarr


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    store = Path(argv[1])
    cfg_path = Path(argv[2])

    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    ro = cfg["dataset"]["reader_options"]

    # -- AC1: the config itself -------------------------------------------
    print("=" * 72)
    print("AC1  convert config")
    print("=" * 72)
    print(f"  file              : {cfg_path}")
    print(f"  network_filter    : {ro.get('network_filter', '<absent>')}")
    assert "network_filter" not in ro, "AC1: network_filter must be absent"
    print(f"  quality_flags     : {ro.get('quality_flags')}")
    assert ro.get("quality_flags") == ["G"], "AC1: quality_flags must be ['G']"
    print(f"  depth range       : {ro.get('min_depth_m')} .. {ro.get('max_depth_m')} m")
    assert ro.get("min_depth_m") == 0.0 and ro.get("max_depth_m") == 0.2
    print(f"  time_range        : {cfg['time_range'][0]} .. {cfg['time_range'][1]}")
    assert cfg["time_range"] == ["2010-01-01", "2024-12-31"]
    print(f"  land_snap         : {ro.get('land_snap', '<absent>')}")
    assert ro.get("land_snap") == "skip", "AC1: land_snap must be 'skip' (rev L)"
    print(f"  time_aggregation  : {ro.get('time_aggregation', '<absent>')}")
    assert ro.get("time_aggregation") == "daily", "AC1: time_aggregation must be 'daily' (rev M)"

    # -- store shape --------------------------------------------------------
    g = zarr.open_group(store, mode="r")
    arrays = sorted(g.array_keys())
    n = g["sm"].shape[1] if "sm" in arrays else None
    t = g["sm"].shape[0] if "sm" in arrays else None

    print()
    print("=" * 72)
    print("store shape")
    print("=" * 72)
    print(f"  path       : {store}")
    print(f"  arrays     : {arrays}")
    print(f"  T          : {t}")
    print(f"  N          : {n}")

    # -- daily time axis (rev M) -------------------------------------------
    # Every timestamp must be midnight UTC and consecutive days must be one
    # apart. This is the check that would catch an off-by-one in the day
    # key, which a shape check alone cannot.
    time_ns = g["time"][:]
    days = time_ns // 86_400_000_000_000
    all_midnight = bool((time_ns % 86_400_000_000_000 == 0).all())
    strictly_increasing = bool((time_ns[1:] > time_ns[:-1]).all())
    day_gaps = set(np.unique(np.diff(days)).tolist())
    print()
    print("=" * 72)
    print("AC5  daily time axis (rev M)")
    print("=" * 72)
    print(f"  first day        : {np.datetime64(int(time_ns[0]), 'ns')}")
    print(f"  last day         : {np.datetime64(int(time_ns[-1]), 'ns')}")
    print(f"  all midnight UTC : {all_midnight}")
    print(f"  strictly incr.   : {strictly_increasing}")
    print(f"  distinct day gaps: {sorted(day_gaps)}")
    assert all_midnight, "AC5: every time value must be midnight UTC"
    assert strictly_increasing, "AC5: time must be strictly increasing"
    assert day_gaps == {1}, f"AC5: expected every consecutive pair to be 1 day, got {day_gaps}"
    assert t is not None and t == len(time_ns), "AC5: T must equal the time array length"

    # -- daily fill fraction ------------------------------------------------
    # There is no coverage floor by decision (rev M), so what matters is how
    # much of the (T, N) grid actually holds a mean. Sampled over the first
    # 512 sensors: reading all 15 668 columns is 687 MB and buys little.
    sample_cols = min(512, n)
    sample = g["sm"][:, :sample_cols]
    filled = int(np.count_nonzero(~np.isnan(sample)))
    total = int(sample.size)
    per_day = np.count_nonzero(~np.isnan(sample), axis=1)
    print()
    print("=" * 72)
    print("AC6  daily fill (sampled)")
    print("=" * 72)
    print(f"  sampled columns      : {sample_cols} of {n}")
    print(f"  non-empty day-cells  : {filled} of {total} ({filled / total:.1%})")
    print(f"  days with no value   : {int((per_day == 0).sum())} of {per_day.size}")
    nz = per_day[per_day > 0]
    if nz.size:
        print(f"  sensors/day, median  : {float(np.median(nz))}")
        print(f"  sensors/day, p90     : {float(np.percentile(nz, 90)):.0f}")

    # -- AC2: N and the sidecar sensor count agree -------------------------
    sidecar_path = store / ".q4r" / "ismn_stations.json"
    payload = json.loads(sidecar_path.read_text(encoding="utf-8"))
    rows = payload["rows"]
    columns = payload["columns"]

    print()
    print("=" * 72)
    print("AC2  N vs sidecar sensor count")
    print("=" * 72)
    print(f"  sidecar columns  : {columns}")
    print(f"  sidecar rows     : {len(rows)}")
    print(f"  store N          : {n}")
    ok2 = len(rows) == n
    print(f"  agree            : {ok2}")
    assert ok2, f"AC2: sidecar has {len(rows)} rows but store N is {n}"

    # -- AC3: more than one network, sensor_type populated -----------------
    net_i = columns.index("network")
    sens_i = columns.index("sensor_type")
    dep_f = columns.index("depth_from")
    dep_t = columns.index("depth_to")
    stn_i = columns.index("station_id")
    pid_i = columns.index("land_pixel_id")

    networks = Counter(r[net_i] for r in rows)
    sensor_types = Counter(r[sens_i] for r in rows)
    print()
    print("=" * 72)
    print("AC3  networks and sensor_type")
    print("=" * 72)
    print(f"  distinct networks     : {len(networks)}")
    print(f"  distinct sensor_types : {len(sensor_types)}")
    top = ", ".join(f"{k}={v}" for k, v in networks.most_common(8))
    print(f"  top networks          : {top}")
    assert len(networks) > 1, "AC3: expected more than one network"
    assert len(sensor_types) > 1, "AC3: expected more than one sensor_type"
    assert all(r[sens_i] for r in rows), "AC3: every sensor_type must be non-empty"
    st_list = ", ".join(f"{k}={v}" for k, v in sensor_types.most_common(8))
    print(f"  top sensor_types      : {st_list}")

    # -- AC4: land_pixel_id is many-to-one (sensors per station) ------------
    per_pixel = Counter(r[pid_i] for r in rows)
    per_station = Counter(r[stn_i] for r in rows)
    multi_pixel = {p: c for p, c in per_pixel.items() if c > 1}
    multi_station = {s: c for s, c in per_station.items() if c > 1}
    print()
    print("=" * 72)
    print("AC4  land_pixel_id many-to-one")
    print("=" * 72)
    print(f"  distinct land_pixel_id : {len(per_pixel)}")
    print(f"  pixels with >1 sensor  : {len(multi_pixel)}")
    print(f"  max sensors on a pixel : {max(per_pixel.values()) if per_pixel else 0}")
    print(f"  distinct station_id    : {len(per_station)}")
    print(f"  stations with >1 sensor: {len(multi_station)}")
    print(f"  max sensors on a station: {max(per_station.values()) if per_station else 0}")
    assert len(multi_station) > 0, (
        "AC4: expected at least one station carrying more than one sensor"
    )

    # -- Checkpoint C: does the reader key collapse same-band sensors? ------
    # Reproduce Task 82's station-level grouping key in pure Python and
    # count the rows it would emit. The point is the comparison: a station
    # with two same-band sensors must yield TWO rows, not one.
    keys = [
        (r[pid_i], r[net_i], r[dep_f], r[dep_t], r[sens_i], r[stn_i]) for r in rows
    ]
    narrow_keys = [(r[pid_i], r[net_i], r[dep_f], r[stn_i]) for r in rows]

    print()
    print("=" * 72)
    print("Checkpoint C  same-band sensors are not collapsed")
    print("=" * 72)
    print(f"  station-level rows (full identity)   : {len(set(keys))}")
    print(f"  station-level rows (pre-ADR-0044 key): {len(set(narrow_keys))}")
    print(f"  sensors the wide key keeps distinct  : {len(set(keys)) - len(set(narrow_keys))}")
    assert len(set(keys)) > len(set(narrow_keys)), (
        "Checkpoint C: the wide key must yield MORE rows than the narrow one"
    )

    # Show a concrete example station for the manual check.
    dup_station = max(multi_station, key=lambda s: multi_station[s])
    example = [r for r in rows if r[stn_i] == dup_station]
    print(f"  example station {dup_station!r} carries {len(example)} sensors:")
    for r in example:
        print(
            f"    land_pixel_id={r[pid_i]} network={r[net_i]} "
            f"depth={r[dep_f]}..{r[dep_t]} sensor_type={r[sens_i]!r}"
        )

    print()
    print("all Task 83 checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
