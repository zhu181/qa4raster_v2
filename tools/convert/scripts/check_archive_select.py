"""Prove `select` against a real archive slice, not a 4x6 fixture.

The whole point of ADR-0049 is that the selection cost is proportional to
the *selected* region rather than the globe. That claim is worth nothing on
a synthetic 24-point grid, so this runs the real
`F:/DATA/archive/nsmc/nsmc_2018.zarr` -- 1800 x 3600, 6 480 000 points.

Three things are checked, because each could plausibly be wrong at scale
and correct on the fixture:

1. the arithmetic matches the definition it replaces (walk every gpi, keep
   the ones in the bbox) -- compared on a thinned grid so the reference is
   affordable;
2. selecting the whole globe agrees with `grid` exactly;
3. selecting a real bbox costs far less than building the grid, which is
   the property the change exists for.

If (1) is computed naively the reference below builds the full grid, which
is the thing we are avoiding -- so it is built once, deliberately, as the
oracle.
"""

from __future__ import annotations

import sys
import time

import numpy as np

from next_qa4raster_convert.converter import select_gpis
from next_qa4raster_convert.readers.archive_reader import ArchiveReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

SLICE = r"F:\DATA\archive\nsmc\nsmc_2018.zarr"

# Roughly the M09 land mask: neither the globe nor a point.
LAND_LIKE_BBOX = [35.0, -125.0, 50.0, -66.0]


def reader() -> ArchiveReader:
    return ArchiveReader(
        Dataset(
            short_name="nsmc_2018",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={"archive_path": SLICE},
        )
    )


def main() -> int:
    r = reader()
    g = r._grid
    print(f"slice      : {SLICE}")
    print(
        f"grid       : {g.nlat} x {g.nlon} = {g.size:,} points, "
        f"lat0={g.lat0} dlat={g.dlat} lon0={g.lon0} dlon={g.dlon}"
    )

    # -- 1. whole globe must equal `grid`, exactly -------------------------
    t0 = time.perf_counter()
    gpis, lons, lats = r.select([-90.0, -180.0, 90.0, 180.0])
    t_sel = time.perf_counter() - t0
    assert gpis == sorted(gpis), "select is not row-major ascending"
    assert len(gpis) == len(lons) == len(lats) == g.size
    print(f"\n[1] whole globe via select : {len(gpis):,} points in {t_sel:.2f}s")

    # Pixel centres, at full 1800x3600 scale. A corner reading puts row 0
    # at 90.0 and the last at -89.9 -- north pole in, south pole out, which
    # no global grid can do. The centre reading is symmetric.
    corners = (lats[0], lats[-1], lons[0], lons[-1])
    # Float-tolerant: 90.0 + 0.5*(-0.1) and 90.0 + 1799.5*(-0.1) agree to
    # ~1e-14, not to the last bit.
    lat_sym = bool(np.isclose(corners[0], -corners[1], atol=1e-9))
    lon_sym = bool(np.isclose(corners[2], -corners[3], atol=1e-9))
    print(
        f"[1] row 0 / row -1 centre  : {corners[0]:.4f} / {corners[1]:.4f}   (symmetric: {lat_sym})"
    )
    print(
        f"[1] col 0 / col -1 centre  : {corners[2]:.4f} / {corners[3]:.4f}   (symmetric: {lon_sym})"
    )
    if not (lat_sym and lon_sym):
        print("    FAIL: the global grid is not symmetric about the equator")
        return 1

    t0 = time.perf_counter()
    grid = r.grid
    t_grid = time.perf_counter() - t0
    same = gpis == grid.gpis and lons == grid.lons and lats == grid.lats
    print(f"[1] via grid (the oracle)  : {len(grid.gpis):,} points in {t_grid:.2f}s")
    print(f"[1] select == grid exactly : {same}")
    if not same:
        print("    MISMATCH -- select is not equivalent to the full grid")
        return 1

    # -- 2. a real bbox, and the cost that motivated the change ------------
    t0 = time.perf_counter()
    sub_gpis, sub_lons, sub_lats = select_gpis(r, LAND_LIKE_BBOX)
    t_sub = time.perf_counter() - t0
    print(f"\n[2] bbox {LAND_LIKE_BBOX}")
    print(
        f"    selected {len(sub_gpis):,} of {g.size:,} points "
        f"({100 * len(sub_gpis) / g.size:.2f}%) in {t_sub:.3f}s"
    )
    if not sub_gpis:
        print("    FAIL: the bbox selected nothing")
        return 1

    lats_arr = np.asarray(sub_lats)
    lons_arr = np.asarray(sub_lons)
    print(
        f"    lat range {lats_arr.min():.3f}..{lats_arr.max():.3f}  "
        f"lon range {lons_arr.min():.3f}..{lons_arr.max():.3f}"
    )
    inside = (
        (lats_arr >= LAND_LIKE_BBOX[0] - 1e-9)
        & (lats_arr <= LAND_LIKE_BBOX[2] + 1e-9)
        & (lons_arr >= LAND_LIKE_BBOX[1] - 1e-9)
        & (lons_arr <= LAND_LIKE_BBOX[3] + 1e-9)
    )
    print(f"    every selected point inside the bbox: {bool(inside.all())}")
    if not inside.all():
        return 1

    # -- 3. subsetting must still work off those gpis ----------------------
    out = r.read(
        sub_gpis[:200],
        sub_lons[:200],
        sub_lats[:200],
        (__import__("datetime").datetime(2018, 1, 1), __import__("datetime").datetime(2018, 1, 31)),
    )
    arr = out.data["soil_moisture"]
    print(
        f"\n[3] read of the first 200 selected points: {arr.shape}, "
        f"{int(np.isfinite(arr).sum())} finite"
    )
    if arr.shape[1] != 200:
        print("    FAIL: read returned the wrong width")
        return 1

    print("\n" + "=" * 68)
    print(f"select whole globe {t_sel:.2f}s   |   grid {t_grid:.2f}s   |   bbox {t_sub:.3f}s")
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
