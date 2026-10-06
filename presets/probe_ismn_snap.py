"""Which ISMN sensors cannot be placed on the shared M09 land set?

Task 90/91 made the all-networks convert run to completion of its read
(15 867 sensors, 499 029 050 observations, peak RSS 15.85 GB). It then
failed in ``_station_rows`` on station '1.01' at (1.0100, 56.0193) --
mid-ocean, further than ``land_snap_radius_km`` (default 25) from any
SMAP-derived land pixel. rev F makes that a hard error rather than a
guessed id, so the convert cannot finish.

Widening from ``network_filter: ["COSMOS"]`` to all 85 networks is what
introduces such stations. This enumerates every discovered grid point
against the committed M09 land asset at several candidate radii, so the
next decision (widen the radius, drop whole networks, or skip individual
sensors) is made on the real count rather than on whichever station
happened to fail first.

Run with the convert venv::

    tools\\convert\\.venv\\Scripts\\python.exe presets\\probe_ismn_snap.py
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools" / "convert" / "src"))

from next_qa4raster_convert.grids.smap_grid import nearest_land_pixel  # noqa: E402
from next_qa4raster_convert.readers import stable_gpi  # noqa: E402
from next_qa4raster_convert.readers.ismn_stm import IsmnStmReader  # noqa: E402
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable  # noqa: E402
from next_qa4raster_convert.readers.parser_ismn import parse_stm_header  # noqa: E402

SRC = Path("F:/DATA/Data_separate_files_header_19500101_20250801_12406_UABm_20250801")
RADII_KM = (25.0, 50.0, 100.0, 500.0)


def main() -> int:
    dataset = Dataset(
        short_name="ismn_probe",
        reader="ismn_stm",
        storage_path=str(SRC),
        variable=DatasetVariable(short_name="soil_moisture"),
        reader_options={
            "variable_filter": "sm",
            "min_depth_m": 0.0,
            "max_depth_m": 0.2,
        },
    )
    reader = IsmnStmReader(dataset)
    grid = reader.grid
    print(f"grid points: {len(grid.gpis):,}")

    # One pass over the archive to build gpi -> (network, station). Built
    # eagerly rather than re-globbing per miss: the miss set can be large,
    # and a per-miss walk over 34 823 files is the difference between
    # seconds and hours.
    ident: dict[int, tuple[str, str]] = {}
    for net_dir in sorted(p for p in SRC.iterdir() if p.is_dir()):
        for station_dir in sorted(net_dir.iterdir()):
            if not station_dir.is_dir():
                continue
            for stm in station_dir.glob("*.stm"):
                _h, sid = parse_stm_header(stm)
                if sid is not None:
                    ident[stable_gpi(stm)] = (sid.network, sid.station)
    print(f"headers parsed: {len(ident):,}")

    coords = list(zip(grid.gpis, grid.lats, grid.lons))
    misses: dict[float, list[int]] = {}
    for radius in RADII_KM:
        bad = [gpi for gpi, lat, lon in coords if nearest_land_pixel(lat, lon, max_km=radius) is None]
        misses[radius] = bad
        print(f"  radius {radius:6.0f} km -> {len(bad):,} unplaceable sensor(s)")

    bad = misses[RADII_KM[0]]
    if not bad:
        print("\nEvery sensor places at the default 25 km radius.")
        return 0

    per_network = Counter(ident[g][0] for g in bad if g in ident)
    by_gpi = {g: (lat, lon) for g, lat, lon in coords}
    print(f"\nunplaceable at the default 25 km: {len(bad):,} sensor(s)")
    print(f"across {len(per_network)} network(s) of {len(set(n for n, _ in ident.values()))}:")
    for net, count in per_network.most_common():
        print(f"  {net:<12} {count:>5}")
    print("\nfirst 15 (network, station, lat, lon):")
    for gpi in bad[:15]:
        net, station = ident.get(gpi, ("?", "?"))
        lat, lon = by_gpi[gpi]
        print(f"  {net:<12} {station:<10} ({lat:8.4f}, {lon:9.4f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
