"""Bounded parity re-check: an archive slice against its own raw source.

The full-fidelity version of this check is `verify --against-raw` in
`tools/archive`, which reads an entire raster per day. That is the right
tool for a campaign and the wrong tool for a sanity check on a
developer's machine, so this script reads a **spatial patch** of a
**few days** and compares only that.

**It is bounded by construction.** The peak allocation is
`days x 26 MB` per side, independent of the slice size and of the
campaign length — a 365-day slice and a 3-day slice cost the same here.
That is the whole point: the same script is safe to run on a laptop
during development and is what Task 120 will use for spot-checks
between sweep batches.

    python check_archive_parity.py --product nsmc --year 2017
    python check_archive_parity.py --product fy3c --days 5 --patch 400

Exit code 0 means every compared cell agreed; 1 means a difference.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

from next_qa4raster_convert.readers.archive_reader import ArchiveReader
from next_qa4raster_convert.readers.geo_raster_file import GeoRasterFileReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

NLAT, NLON = 1800, 3600

#: Per-raster footprint, quoted in the report so the bound is visible
#: rather than implied: 1800 x 3600 x 4 bytes = 25.92 MB.
RASTER_MB = NLAT * NLON * 4 / 1e6

PRODUCTS = {
    "nsmc": {
        "archive_root": Path("F:/DATA/archive/nsmc"),
        "raw_root": Path("F:/DATA/\u6570\u636e\u96c6"),
        "sat": None,
        "pass_letter": None,
        "format": "envi_bsq",
        "path_template": "SmC_MERG_Day_{date}_Global.img",
        "filename_glob": "*.img",
        "date_regex": r"SmC_MERG_Day_(\d{8})",
        "template_vars": {},
    },
    "fy3b": {
        "archive_root": Path("F:/DATA/archive/fy3b"),
        "raw_root": Path("F:/DATA/\u9a8c\u8bc1\u6570\u636e/\u536b\u661f\u6570\u636e"),
        "sat": "B",
        "pass_letter": "A",
        "format": "geotiff_strip",
        "path_template": "FY3{sat}/{year}/FY3{sat}_MWRI_{pass}_{date}.TIFF",
        "filename_glob": "*.TIFF",
        "date_regex": r"(20\d{2})(\d{2})(\d{2})",
        "template_vars": {"sat": "B", "pass": "A"},
    },
    "fy3c": {
        "archive_root": Path("F:/DATA/archive/fy3c"),
        "raw_root": Path("F:/DATA/\u9a8c\u8bc1\u6570\u636e/\u536b\u661f\u6570\u636e"),
        "sat": "C",
        "pass_letter": "D",
        "format": "geotiff_strip",
        "path_template": "FY3{sat}/{year}/FY3{sat}_MWRI_{pass}_{date}.TIFF",
        "filename_glob": "*.TIFF",
        "date_regex": r"(20\d{2})(\d{2})(\d{2})",
        "template_vars": {"sat": "C", "pass": "D"},
    },
    "fy3d": {
        "archive_root": Path("F:/DATA/archive/fy3d"),
        "raw_root": Path("F:/DATA/\u9a8c\u8bc1\u6570\u636e/\u536b\u661f\u6570\u636e"),
        "sat": "D",
        "pass_letter": "A",
        "format": "geotiff_strip",
        "path_template": "FY3{sat}/{year}/FY3{sat}_MWRI_{pass}_{date}.TIFF",
        "filename_glob": "*.TIFF",
        "date_regex": r"(20\d{2})(\d{2})(\d{2})",
        "template_vars": {"sat": "D", "pass": "A"},
    },
}


def _patch_gpis(patch: int) -> list[int]:
    """A contiguous block over land plus a scattered spread.

    The block catches within-raster structure; the scattered points
    catch a grid or offset error that a block would hide, because a
    block is contiguous and a one-row shift is invisible inside it.
    """
    gpis: list[int] = []
    row0 = NLAT // 2 - patch // 2
    col0 = NLON // 2 - patch // 2
    for r in range(row0, row0 + patch):
        base = r * NLON
        gpis.extend(range(base + col0, base + col0 + patch))
    for r in (0, NLAT // 4, NLAT // 2, 3 * NLAT // 4, NLAT - 1):
        for c in (0, NLON // 3, NLON // 2, 2 * NLON // 3, NLON - 1):
            gpis.append(r * NLON + c)
    return gpis


def _read_dates(slice_path: Path, limit: int) -> list[str]:
    """The first ``limit`` observation dates, taken from the slice."""
    import zarr

    group = zarr.open_group(slice_path, mode="r")
    ns = np.asarray(group["time"][...], dtype="int64")[:limit]
    return [datetime.fromtimestamp(int(v) // 1_000_000_000).strftime("%Y%m%d") for v in ns]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, choices=sorted(PRODUCTS))
    parser.add_argument("--year", type=int, default=2017)
    parser.add_argument("--days", type=int, default=3, help="how many days to compare")
    parser.add_argument("--patch", type=int, default=120, help="block edge in pixels")
    parser.add_argument(
        "--start-index", type=int, default=0, help="which observation to start from (0-based)"
    )
    args = parser.parse_args(argv)

    spec = PRODUCTS[args.product]
    suffix = f"_{spec['pass_letter']}" if spec["pass_letter"] else ""
    slice_path = spec["archive_root"] / f"{args.product}_{args.year}{suffix}.zarr"
    if not slice_path.is_dir():
        print(f"no slice at {slice_path}", file=sys.stderr)
        return 2

    dates = _read_dates(slice_path, args.start_index + args.days)[args.start_index :]
    if not dates:
        print("the slice has no observations in that range", file=sys.stderr)
        return 2

    year = dates[0][:4]
    # NSMC's template has no year component, so the root is the year
    # directory. FY-3's template already carries `{year}` under
    # `FY3<sat>/`, so the root is the satellite-data directory -- adding
    # the year again produced `.../卫星数据/2017`, which does not exist.
    raw_root = (
        spec["raw_root"] / year if "{year}" not in spec["path_template"] else spec["raw_root"]
    )

    raw_options = {
        "format": spec["format"],
        "path_template": spec["path_template"],
        "filename_glob": spec["filename_glob"],
        "grid": {
            "n_cols": NLON,
            "n_rows": NLAT,
            "lon_origin": -180.0,
            "lat_origin": 90.0,
            "dx": 0.1,
            "dy": 0.1,
            "crs": "EPSG:4326",
        },
        "date_regex": spec["date_regex"],
        "date_groups": {"year": 1, "month": 2, "day": 3},
        "date_format": "%Y%m%d",
        "template_vars": spec["template_vars"],
        # The measured headers declare no ignore value; the sentinel is
        # NaN in the pixels. Matching the real preset exactly matters --
        # a parity check on a different config proves less.
        "fill_value": None,
        "parallel_io": {"enabled": False},
    }
    raw = GeoRasterFileReader(
        Dataset(
            short_name=f"{args.product}_raw",
            reader="geo_raster_file",
            storage_path=str(raw_root),
            variable=DatasetVariable(short_name="sm"),
            reader_options=raw_options,
        )
    )
    arc = ArchiveReader(
        Dataset(
            short_name=f"{args.product}_arc",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={"archive_path": str(slice_path)},
        )
    )

    gpi = _patch_gpis(args.patch)
    # `coordinates` rather than `reader.grid.lons[g]` in a comprehension:
    # the latter evaluates the grid property once per gpi.
    lons, lats = arc.coordinates(gpi)

    # The period MUST be the selected days, not the year.
    #
    # This was a real bug in the first draft: it computed the days for
    # the report and then read with a Jan-Dec window, so the archive
    # reader materialised every observation in the slice (~95 GB for a
    # year) and the raw reader decoded all 365 files. Peak memory is
    # `len(dates)` rasters precisely because the window is the window.
    lo = (
        datetime.strptime(dates[0], "%Y%m%d"),
        datetime.strptime(dates[-1], "%Y%m%d"),
    )

    print(f"product   : {args.product} {year}")
    print(f"slice     : {slice_path}")
    print(f"raw       : {raw_root}")
    print(f"days      : {len(dates)} ({', '.join(dates)})")
    print(f"pixels    : {len(gpi)}  ({args.patch}x{args.patch} block + 25 scattered)")
    print(
        f"bound     : ~{RASTER_MB * len(dates) * 2:.0f} MB peak "
        f"({RASTER_MB:.1f} MB/raster x {len(dates)} days x 2 readers)"
    )
    print()

    try:
        raw_result = raw.read(gpi, lons, lats, lo)
        arc_result = arc.read(gpi, lons, lats, lo)
    finally:
        raw.close()

    # Fail loudly rather than compare the wrong window. Both readers
    # return the observations that matched; if either saw more than the
    # days we asked for, the comparison below is not the one that was
    # reported, and the memory bound is not the one that was claimed.
    if len(raw_result.times) != len(dates) or len(arc_result.times) != len(dates):
        print(
            f"window mismatch: asked for {len(dates)} day(s) "
            f"({dates[0]}..{dates[-1]}) but the readers returned "
            f"raw={len(raw_result.times)} archive={len(arc_result.times)}",
            file=sys.stderr,
        )
        return 2

    raw_values = raw_result.data["sm"]
    arc_values = arc_result.data["soil_moisture"]
    # The raw reader widens to float64 internally; the archive keeps the
    # on-disk float32. Compare on the archive's own width.
    narrowed = raw_values.astype(np.float32)
    same_nan = np.array_equal(np.isnan(raw_values), np.isnan(arc_values))
    same_val = np.array_equal(narrowed, arc_values, equal_nan=True)
    # Count real differences, treating NaN-vs-NaN as agreement. A plain
    # `!=` counts every missing pair as a difference -- 41 348 of them
    # in an early run of this script, which made the report claim a
    # mismatch on the same line that reported a match.
    both_nan = np.isnan(narrowed) & np.isnan(arc_values)
    # Parenthesised: `&` binds tighter than `!=`, so without them this
    # reads as `narrowed != (arc_values & ~both_nan)` and compares an
    # array to a boolean array.
    differing = int(((narrowed != arc_values) & ~both_nan).sum())

    print(f"raw times : {[t.strftime('%Y-%m-%d') for t in raw_result.times]}")
    print(f"arc times : {[t.strftime('%Y-%m-%d') for t in arc_result.times]}")
    print(f"raw dtype : {raw_values.dtype}   arc dtype: {arc_values.dtype}")
    print()
    print(f"cells compared : {arc_values.size:,}")
    print(f"non-nan cells  : {int(np.isfinite(arc_values).sum()):,}")
    print(
        f"value range    : {float(np.nanmin(arc_values)):.6f} .. {float(np.nanmax(arc_values)):.6f}"
    )
    print()
    print(f"NaN cells        : {int(np.isnan(arc_values).sum()):,}")
    print(f"NaN masks identical : {same_nan}")
    print(f"values identical    : {same_val}")
    print(f"differing cells     : {differing:,}")

    manifest = arc.manifest()
    if manifest:
        print(
            f"manifest observations: {manifest['totals']['observations']} "
            f"({manifest['totals']['files']:,} files)"
        )

    ok = same_nan and same_val
    print()
    print("PARITY OK" if ok else "PARITY BROKEN")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
