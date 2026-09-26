"""Build the frozen M09 land-pixel asset from real SMAP L3 granules.

Per the 2026-09-26 decision, the shared regrid destination grid is derived
once from SMAP L3 SPL3SMP_E data and committed, so every ``convert`` run
puts its output on the *same* land-pixel set without re-deriving it:

* the land set is the union of the AM ``soil_moisture`` valid mask
  (``isfinite`` and inside ``[0, 1]``) across the sampled granules;
* each land pixel's id is the M09 full-grid index
  ``EASE_row_index * 3856 + EASE_column_index`` read from the file;
* ``lat``/``lon`` are the file's own per-pixel coordinates (SMAP's grid is
  authoritative; the module's synthetic projection carries a ~0.5 deg
  latitude bias and must not be used for the asset).

Output (committed):

    tools/convert/src/next_qa4raster_convert/grids/assets/
        m09_land_pixels.npz     ids int32 + lat/lon float32
        m09_land_pixels.json    provenance (source, days, counts, hash)

Usage:
    python tools/build_m09_land_asset.py [--year 2017] [--per-month 2]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import h5py
import numpy as np

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT / "tools" / "convert" / "src"))
from next_qa4raster_convert.grids.smap_grid import (  # noqa: E402
    M09_N_COLS,
    M09_N_PIXELS,
    M09_N_ROWS,
)

ASSET_DIR = ROOT / "tools" / "convert" / "src" / "next_qa4raster_convert" / "grids" / "assets"
SMAP_ROOT = Path("F:/DATA/smap")


def _granules_for_year(year: int, per_month: int) -> list[Path]:
    """Sample ``per_month`` granules from each month of ``year``."""
    picked: list[Path] = []
    months: dict[int, list[Path]] = {}
    for day in sorted(p for p in SMAP_ROOT.iterdir() if p.is_dir()):
        if not day.name.startswith(f"{year}."):
            continue
        month = int(day.name.split(".")[1])
        for f in sorted(day.glob("*.h5")):
            months.setdefault(month, []).append(f)
    for month in sorted(months):
        files = months[month]
        step = max(1, len(files) // per_month)
        picked.extend(files[::step][:per_month])
    return picked


def _land_ids_from_granule(path: Path, criterion: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return ``(ids, lat, lon)`` for one granule's land pixels.

    ``criterion="water"`` (the default) treats every pixel with
    ``static_water_body_fraction < 1`` as land. That is a *geometric*
    property of the EASE 9 km cell, so the resulting set is identical for
    every granule — the stable, day-independent land mask the shared grid
    needs. ``criterion="valid"`` instead uses the AM soil-moisture valid
    mask, which is what a single retrieval day has data for; it varies
    daily and is kept only for diagnostics.
    """
    with h5py.File(path, "r") as f:
        key = next((k for k in f if k.startswith("Soil_Moisture_Retrieval_Data_AM")), None)
        if key is None:
            return (np.empty(0, np.int32), np.empty(0, np.float32), np.empty(0, np.float32))
        g = f[key]
        row = np.asarray(g["EASE_row_index"][:])
        col = np.asarray(g["EASE_column_index"][:])
        lat = np.asarray(g["latitude"][:], dtype=np.float32)
        lon = np.asarray(g["longitude"][:], dtype=np.float32)
        if criterion == "water":
            wbf = np.asarray(g["static_water_body_fraction"][:], dtype=np.float32)
            valid = np.isfinite(wbf) & (wbf < 1.0)
        else:
            sm = np.asarray(g["soil_moisture"][:], dtype=np.float32)
            valid = np.isfinite(sm) & (sm >= 0.0) & (sm <= 1.0)
    valid &= (row < M09_N_ROWS) & (col < M09_N_COLS)
    valid &= np.isfinite(lat) & np.isfinite(lon)
    ids = row[valid].astype(np.int64) * M09_N_COLS + col[valid].astype(np.int64)
    order = np.argsort(ids, kind="stable")
    return ids[order].astype(np.int32), lat[valid][order], lon[valid][order]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=2017)
    ap.add_argument("--per-month", type=int, default=2)
    ap.add_argument(
        "--criterion",
        choices=("water", "valid"),
        default="water",
        help="land criterion (default: static_water_body_fraction < 1)",
    )
    ap.add_argument(
        "--mode",
        choices=("intersection", "union"),
        default="intersection",
        help=(
            "how to combine granules (default: intersection — a pixel is land "
            "only if every sampled granule marks it land, which gives a stable "
            "water-free land mask)"
        ),
    )
    ap.add_argument(
        "--include-valid",
        action="store_true",
        help="also union in the valid-soil-moisture pixels of every sampled granule",
    )
    ap.add_argument(
        "--include-date",
        action="append",
        default=[],
        metavar="YYYY.MM.DD",
        help=(
            "also sample every granule under this day directory (repeatable); "
            "use it to guarantee a specific smoke day's pixels are in the set"
        ),
    )
    args = ap.parse_args()

    files = _granules_for_year(args.year, args.per_month)
    for day_name in args.include_date:
        day_dir = SMAP_ROOT / day_name
        extra = sorted(day_dir.glob("*.h5")) if day_dir.is_dir() else []
        if not extra:
            print(f"warn: no granules under {day_dir}")
        files.extend(extra)
    # de-duplicate, keep order
    files = list(dict.fromkeys(files))
    if not files:
        print(f"no SMAP granules found for {args.year} under {SMAP_ROOT}")
        return 1
    print(
        f"sampling {len(files)} granule(s) from {args.year} "
        f"(criterion={args.criterion}, mode={args.mode}, include_valid={args.include_valid})"
    )

    by_id: dict[int, tuple[float, float]] = {}
    per_granule: list[dict] = []
    sets: list[set[int]] = []
    valid_union: set[int] = set()
    coords: dict[int, tuple[float, float]] = {}
    for path in files:
        ids, lat, lon = _land_ids_from_granule(path, args.criterion)
        for i, la, lo in zip(ids.tolist(), lat.tolist(), lon.tolist(), strict=True):
            coords.setdefault(i, (la, lo))
        sets.append(set(int(i) for i in ids.tolist()))
        if args.include_valid:
            vids, vlat, vlon = _land_ids_from_granule(path, "valid")
            for i, la, lo in zip(vids.tolist(), vlat.tolist(), vlon.tolist(), strict=True):
                coords.setdefault(i, (la, lo))
            valid_union |= set(int(i) for i in vids.tolist())
        per_granule.append(
            {
                "file": path.name,
                "n_valid": int(ids.size),
                "id_min": int(ids.min()) if ids.size else None,
                "id_max": int(ids.max()) if ids.size else None,
            }
        )
        print(f"  {path.name}: {ids.size} land pixels")

    if args.mode == "intersection":
        keep = set.intersection(*sets) if sets else set()
        print(f"intersection across {len(sets)} granule(s): {len(keep)}")
    else:
        keep = set().union(*sets) if sets else set()
        print(f"union across {len(sets)} granule(s): {len(keep)}")
    if args.include_valid:
        before = len(keep)
        keep |= valid_union
        print(f"+ valid-soil-moisture union: {before} -> {len(keep)}")

    missing_coords = [i for i in keep if i not in coords]
    for i in missing_coords:
        coords[i] = by_id.get(i, (np.nan, np.nan))
    ids_sorted = np.array(sorted(keep), dtype=np.int64)
    lat_arr = np.array([coords[int(i)][0] for i in ids_sorted], dtype=np.float32)
    lon_arr = np.array([coords[int(i)][1] for i in ids_sorted], dtype=np.float32)
    print(f"land set: {ids_sorted.size} pixels ({ids_sorted.size / M09_N_PIXELS:.1%} of M09)")
    print(f"id range {ids_sorted.min()}..{ids_sorted.max()}  unique={np.unique(ids_sorted).size}")

    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    npz_path = ASSET_DIR / "m09_land_pixels.npz"
    np.savez_compressed(npz_path, ids=ids_sorted.astype(np.int32), lat=lat_arr, lon=lon_arr)
    digest = hashlib.sha256(npz_path.read_bytes()).hexdigest()
    meta = {
        "version": 1,
        "target_grid": "smap_9km_ease_grid_2",
        "derived_from": (
            "SMAP L3 SPL3SMP_E AM static_water_body_fraction < 1"
            if args.criterion == "water"
            else "SMAP L3 SPL3SMP_E AM soil_moisture valid mask"
        ),
        "land_criterion": args.criterion,
        "combination_mode": args.mode,
        "include_valid_soil_moisture": bool(args.include_valid),
        "included_dates": list(args.include_date),
        "source_root": str(SMAP_ROOT).replace("\\", "/"),
        "year": args.year,
        "per_month": args.per_month,
        "n_full_pixels": int(M09_N_PIXELS),
        "n_land_pixels": int(ids_sorted.size),
        "id_convention": "EASE_row_index * 3856 + EASE_column_index",
        "coordinate_source": "granule latitude/longitude (not the synthetic M09 projection)",
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "npz_sha256": digest,
        "granules": per_granule,
    }
    (ASSET_DIR / "m09_land_pixels.json").write_text(
        json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    size_mb = npz_path.stat().st_size / 1e6
    print(f"wrote {npz_path} ({size_mb:.2f} MB, sha256 {digest[:12]}…)")
    print(f"wrote {ASSET_DIR / 'm09_land_pixels.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
