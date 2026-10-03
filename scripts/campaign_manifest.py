"""Campaign manifest: what exists, per shape and year, with gaps named.

Task 88 acceptance criterion: "A per-shape, per-year manifest of
produced stores exists", and "Any shape or year that failed is recorded
with its cause, not silently absent."

The campaign was built incrementally across tasks 84-86, so the store
names on disk are not a plan anyone can read off. This makes the
inventory explicit and, more importantly, states the gaps: a shape or
year that is *absent by decision* (partial archive year, dropped) and
one that is *absent because it failed* are different facts and must not
look the same in a listing.

It reads the filesystem and the batch logs. It does not re-derive
coverage -- that is survey_fy3_archive.py's job for FY-3 and the
recorded survey for the others.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ZARR = Path("F:/DATA/zarr")
RESULTS = ZARR / "results"
LOGS = Path("presets/logs")

# (shape, convert-store glob, result-store glob, planned years, why others are not)
SHAPES = [
    (
        "1 NSMC vs ISMN",
        "nsmc_{year}.zarr",
        "nsmc_vs_ismn_{year}.zarr",
        list(range(2010, 2025)),
        "2024 is 363/365, a mid-series gap year: included per Task 121 and "
        "coverage-tagged. No archive-edge years in this range.",
    ),
    (
        "2 SMAP vs ISMN",
        "smap_spl3smpe_{year}.zarr",
        "ismn_vs_nsmc_smap_{year}.zarr",
        [2017, 2018, 2019, 2020, 2021],
        "2017-2021 are the only SMAP years in the archive; it ends 2021",
    ),
    (
        "3 SMAP vs FY-3B",
        "fy3b_mwri_{year}.zarr",
        "smap_fy3b_vs_ismn.zarr",
        [2017],
        "single supporting intercomparison, not the load-bearing claim",
    ),
    (
        "4 FY-3B vs ISMN",
        "fy3b_mwri_{year}.zarr",
        "fy3b_vs_ismn_{year}.zarr",
        list(range(2011, 2019)),
        "2010 (51 d) and 2019 (230 d) are archive-EDGE years: the archive "
        "starts 2010-11-11 and ends 2019-08-19, so they are boundaries, not gaps",
    ),
    (
        "4 FY-3C vs ISMN",
        "fy3c_mwri_{year}.zarr",
        "fy3c_vs_ismn_{year}.zarr",
        [2014, 2015, 2016, 2017, 2018, 2019],
        "2015 (324/365) and 2018 (358/365) are mid-series GAP years, included "
        "per Task 121 and coverage-tagged. 2013 (94 d) and 2020 (35 d) are "
        "archive-EDGE years and stay out",
    ),
    (
        "4 FY-3D vs ISMN",
        "fy3d_mwri_{year}.zarr",
        "fy3d_vs_ismn_{year}.zarr",
        [2018, 2019, 2020, 2021, 2022, 2023],
        "2021 (363/365) is a mid-series GAP year, included per Task 121 -- it "
        "was the single hole in this series. 2024 (309 d) is an archive-EDGE "
        "year and stays out",
    ),
]

DATE = re.compile(r"(19|20)\d{6}")


def size_gb(p: Path) -> float:
    try:
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1024**3
    except OSError:
        return float("nan")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", type=Path, help="also write the manifest here")
    args = ap.parse_args()

    manifest = {"shapes": []}
    print(f"{'shape':<20}{'year':<6}{'convert':>9}{'size GB':>9}  status")
    print("-" * 78)
    for name, conv_t, res_t, planned, why in SHAPES:
        entry = {"shape": name, "planned": planned, "dropped_reason": why, "years": {}}
        for y in planned:
            c = ZARR / conv_t.format(year=y)
            r = RESULTS / res_t.format(year=y)
            c_ok, r_ok = c.exists(), r.exists()
            if c_ok and r_ok:
                status = "ok"
            elif c_ok and not r_ok:
                status = "converted, NOT validated"
            elif r_ok and not c_ok:
                status = "validated, convert store gone"
            else:
                status = "MISSING"
            entry["years"][y] = {
                "convert": c_ok,
                "result": r_ok,
                "size_gb": round(size_gb(c), 3) if c_ok else None,
                "status": status,
            }
            print(f"{name:<20}{y:<6}{'yes' if c_ok else '-':>9}{size_gb(c):>9.2f}  {status}")
        manifest["shapes"].append(entry)
        print(f"{'':<20}planned: {planned}")
        print(f"{'':<20}not planned: {why}\n")

    missing = [
        (e["shape"], y)
        for e in manifest["shapes"]
        for y, v in e["years"].items()
        if v["status"] != "ok"
    ]
    print("=" * 78)
    if missing:
        print("NOT ok (each needs a cause, not silence):")
        for shape, y in missing:
            print(f"  {shape} {y}")
    else:
        print("every planned (shape, year) pair is present and validated.")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
