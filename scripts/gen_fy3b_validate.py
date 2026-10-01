"""Generate the per-year FY-3B x ISMN validate configs for Task 85.

Shape ④: a point reference (ISMN COSMOS, 56 stations) against a raster
comparison (FY-3B, 1 608 531 land pixels), one config per calendar year
2011-2018 so each yearly store gets its own result store and its own
per-sensor station table.

Each config is the whole-year window rather than a slice, because the
stores are whole-year converts (see tasks/todo.md Task 85) and slicing
the validation window would understate the composite coverage those
stores actually carry.

The reference is always ``ismn_cosmos.zarr``, which spans
2010-01-01..2018-12-31 and therefore covers every year here.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "presets" / "validate" / "fy3b_years"

ISMN = "F:/DATA/zarr/ismn_cosmos.zarr"
STORE = "F:/DATA/zarr/fy3b_mwri_{year}.zarr"
RESULT = "F:/DATA/zarr/results/fy3b_vs_ismn_{year}.zarr"

# Full-year windows, so the validation covers the whole store rather
# than a representative fortnight. 2016 is a leap year.
YEARS = {
    2011: ("2011-01-01", "2011-12-31"),
    2012: ("2012-01-01", "2012-12-31"),
    2013: ("2013-01-01", "2013-12-31"),
    2014: ("2014-01-01", "2014-12-31"),
    2015: ("2015-01-01", "2015-12-31"),
    2016: ("2016-01-01", "2016-12-31"),
    2017: ("2017-01-01", "2017-12-31"),
    2018: ("2018-01-01", "2018-12-31"),
}


def build(year: int, start: str, end: str) -> dict:
    return {
        "version": 1,
        "reference": {
            "short_name": "ismn",
            "dataset_zarr": ISMN,
            "variable": "sm",
        },
        "comparisons": [
            {
                "short_name": "fy3b",
                "dataset_zarr": STORE.format(year=year),
                "variable": "sm",
                "window_hours": 24.0,
            }
        ],
        "metrics": {
            "scope": "pairwise",
            "pairwise": ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"],
        },
        "time_range": [start, end],
        "output": RESULT.format(year=year),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    written = []
    for year, (start, end) in sorted(YEARS.items()):
        cfg = build(year, start, end)
        path = OUT_DIR / f"fy3b_ismn_{year}.json"
        if args.dry_run:
            print(f"would write {path.relative_to(REPO_ROOT)}")
        else:
            path.write_text(json.dumps(cfg, indent=2) + "\n")
            written.append(path)
        store = Path(STORE.format(year=year))
        flag = "ok" if store.exists() else "STORE MISSING"
        print(f"  {year}  {start}..{end}  {flag}")
    if not args.dry_run:
        print(f"\nwrote {len(written)} configs to {OUT_DIR.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
