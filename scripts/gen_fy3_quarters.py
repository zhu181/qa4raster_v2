"""Generate convert presets for the FY-3 satellites.

Task 85 / 86 (shape ④). Hand-writing 96 presets is a transcription
error waiting to happen, so they are generated from one template.

**Use ``--slice year``.** The default is quarters, but the original
justification -- the peak-RSS model ``397 + 62.7·T`` MB putting a whole
year at ~22.7 GB on a 31.9 GB box -- was measured and found to
over-predict by 12% at the worst FY-3B year (19 622 MB) and 50% at the
best (11 041 MB). Whole years fit comfortably, and they are *better*:
they produce 2 composite-edge-affected days per year instead of 8,
because quarter-merging adds 2 artificial edge days per quarter. See
tasks/todo.md Task 85. The quarter path is kept for reproducing that
measurement, not because it is the better way to run this.

See SPEC-convert § Regrid-to-SMAP-grid for why FY-3 is the only
product that composites at all, and therefore the only one where the
slice-edge effect in the Task 85 acceptance criteria can arise.

Usage::

    python scripts/gen_fy3_quarters.py --sat B --years 2011-2018 --slice year
    python scripts/gen_fy3_quarters.py --sat C --years 2014,2016,2017,2019 --slice year
    python scripts/gen_fy3_quarters.py --sat D --years 2018,2019,2020,2022,2023 --slice year
"""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "presets" / "convert" / "fy3"

# FY-3 MWRI L3 swath grid, before the regrid onto the SMAP 9 km target.
FY3_GRID = {
    "n_cols": 3600,
    "n_rows": 1800,
    "lon_origin": -180.0,
    "lat_origin": 90.0,
    "dx": 0.1,
    "dy": 0.1,
    "crs": "EPSG:4326",
}

PASS = {
    # Measured from the archive filenames by scripts/survey_fy3_archive.py,
    # not assumed. Each satellite here has exactly **one** pass, which is
    # why the list is one entry and not a tuple: the earlier
    # `PASSES = ("A", "B")` with `PASSES[0]` happened to be right for
    # FY-3B and FY-3D and wrong for FY-3C, which would have generated
    # 12 presets pointing at files that do not exist.
    "B": "A",
    "C": "D",
    "D": "A",
}


def _quarters(year: int) -> list[tuple[str, date, date]]:
    """Calendar quarters clipped to the year, as (label, start, end)."""
    out = []
    for q in range(4):
        first = date(year, 3 * q + 1, 1)
        nxt = date(year + 1, 1, 1) if q == 3 else date(year, 3 * q + 4, 1)
        out.append((f"q{q + 1}", first, nxt - timedelta(days=1)))
    return out


def _whole(year: int) -> list[tuple[str, date, date]]:
    """The year as a single slice, as (label, start, end)."""
    return [("", date(year, 1, 1), date(year, 12, 31))]


def _slices(year: int, kind: str) -> list[tuple[str, date, date]]:
    return _whole(year) if kind == "year" else _quarters(year)


def build(sat: str, year: int, label: str, start: date, end: date) -> dict:
    """One quarter-slice convert config, matching the shape of
    ``presets/convert/fy3b_2017q3.json`` field for field."""
    return {
        "dataset": {
            "short_name": f"fy3{sat.lower()}_mwri_{year}{label}",
            "reader": "geo_raster_file",
            "storage_path": "F:/DATA/验证数据/卫星数据",
            "variable": "sm",
            "bbox": [-90.0, -180.0, 90.0, 180.0],
            "reader_options": {
                "format": "geotiff_strip",
                "grid": dict(FY3_GRID),
                "regrid_target_grid": "smap_9km_ease_grid_2",
                "composite_window_hours": 24.0,
                "path_template": "FY3{sat}/{year}/FY3{sat}_MWRI_{pass}_{date}.TIFF",
                "filename_glob": "*.TIFF",
                "date_regex": r"(20\d{2})(\d{2})(\d{2})",
                "date_groups": {"year": 1, "month": 2, "day": 3},
                "date_format": "%Y%m%d",
                "template_vars": {"sat": sat, "pass": PASS[sat]},
                "fill_value": None,
                "parallel_io": {"enabled": True, "max_workers": 4},
            },
        },
        "time_range": [start.isoformat(), end.isoformat()],
        "chunk_hint_pixels": 4096,
        "idempotency": "mtime",
        "output": f"F:/DATA/zarr/fy3{sat.lower()}_mwri_{year}{label}.zarr",
    }


def parse_years(spec: str) -> list[int]:
    if "-" in spec:
        lo, hi = (int(x) for x in spec.split("-", 1))
        return list(range(lo, hi + 1))
    return [int(x) for x in spec.split(",") if x]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sat", required=True, choices=list("BCD"))
    ap.add_argument("--years", required=True, help="e.g. 2011-2018 or 2011,2013")
    ap.add_argument(
        "--slice",
        default="quarter",
        choices=("quarter", "year"),
        help=(
            "quarter = 4 slices/year, ~6.1 GB peak each, but merging "
            "degrades ~6 days per year at the internal boundaries "
            "(day 0 finite-fraction 0.701 and day 89 = 0.749 vs ~0.86 "
            "interior, measured on 2011q1). year = 1 slice/year, no thin "
            "days, but T=365 projects ~22.7 GB against a 31.9 GB box and "
            "forces serial execution."
        ),
    )
    ap.add_argument("--dry-run", action="store_true", help="print paths, write nothing")
    args = ap.parse_args()

    years = parse_years(args.years)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    for year in years:
        for label, start, end in _slices(year, args.slice):
            cfg = build(args.sat, year, label, start, end)
            path = OUT_DIR / f"fy3{args.sat.lower()}_mwri_{year}{label}.json"
            if args.dry_run:
                print(f"would write {path.relative_to(REPO_ROOT)}")
            else:
                path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
                written.append(path)
            print(f"  {year}{label}  {start} .. {end}")

    if not args.dry_run:
        print(f"\nwrote {len(written)} presets to {OUT_DIR.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
