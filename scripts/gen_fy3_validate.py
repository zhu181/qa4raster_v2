"""Generate the FY-3 x ISMN validate configs for the shape-4 campaign.

Task 86. One config per (satellite, calendar year) over the full-ISMN
reference, so every campaign year across FY-3B, FY-3C and FY-3D is
measured the same way.

**Reference choice (decided 2026-10-01).** ``ismn_2010_2024.zarr``:
8079 stations, 82 networks, 180 sensor types, 2010-2024. The campaign
spans 2011-2023 and COSMOS stops at 2018, so COSMOS would have covered
1 of FY-3D's 5 full years and 3 of FY-3C's 4. The cost is that the
network mix drifts across the span -- 40 networks reporting in 2011
against 22 in 2023 -- so per-year medians are **not** automatically
comparable and the composition check in
``scripts/ismn_network_composition.py`` gates any trend claim.

**Year list.** Only full calendar years. FY-3C 2013 (25.8%) and 2020
(9.6%) and FY-3D 2021 (99.5%) and 2024 (84.4%) are dropped, matching
how FY-3B's partial 2010 and 2019 were dropped, so that "one campaign
year" means the same thing in every table.

Full-year windows throughout, because the stores are whole-year
converts (Task 85) and a sliced validation window would understate the
composite coverage the store actually carries.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "presets" / "validate" / "fy3_years"

ISMN = "F:/DATA/zarr/ismn_2010_2024.zarr"
STORE = "F:/DATA/zarr/fy3{sat}_mwri_{year}.zarr"
RESULT = "F:/DATA/zarr/results/fy3{sat}_vs_ismn_{year}.zarr"

# Full calendar years only, from scripts/survey_fy3_archive.py.
YEARS = {
    "b": [2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018],
    "c": [2014, 2016, 2017, 2019],
    "d": [2018, 2019, 2020, 2022, 2023],
}


def days_in(year: int) -> int:
    return 366 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 365


def build(sat: str, year: int) -> dict:
    return {
        "version": 1,
        "reference": {
            "short_name": "ismn",
            "dataset_zarr": ISMN,
            "variable": "sm",
        },
        "comparisons": [
            {
                "short_name": f"fy3{sat}",
                "dataset_zarr": STORE.format(sat=sat, year=year),
                "variable": "sm",
                "window_hours": 24.0,
            }
        ],
        "metrics": {
            "scope": "pairwise",
            "pairwise": ["pearson_r", "spearman_r", "rmsd", "bias", "ubrmsd"],
        },
        "time_range": [f"{year}-01-01", f"{year}-12-31"],
        "output": RESULT.format(sat=sat, year=year),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sats", default="b,c,d")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    written = 0
    for sat in [s.strip().lower() for s in args.sats.split(",") if s.strip()]:
        for year in YEARS[sat]:
            cfg = build(sat, year)
            path = OUT_DIR / f"fy3{sat}_ismn_{year}.json"
            if not args.dry_run:
                path.write_text(json.dumps(cfg, indent=2) + "\n")
                written += 1
            store = Path(STORE.format(sat=sat, year=year))
            flag = "ok" if store.exists() else "STORE MISSING"
            print(f"  fy3{sat} {year}  T={days_in(year):<4} {flag}")
    if not args.dry_run:
        print(f"\nwrote {written} configs to {OUT_DIR.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
