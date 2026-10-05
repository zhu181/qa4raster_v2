"""Verify the SMAP granule geometry against the frozen M09 land asset.

The convert module pins its sparse output to a frozen land-pixel set
(``grids/smap_grid.py`` + ``assets/m09_land_pixels.npz``), keyed by
``EASE_row_index * 3856 + EASE_column_index``. A full-store dump
inherits that key, so the key has to be checked against the real
granule rather than assumed:

  * is the global grid really 1624 x 3856, and are the EASE index
    layers a faithful in-file image of ``arange(row)``/``arange(col)``?
  * do the four half-orbit groups share one global index space, or do
    the two 2000x2000 polar grids carry their own EASE indices?
  * do the granule's own ``latitude``/``longitude`` agree with the
    asset's frozen lat/lon at matching pixel ids?
  * what is the real union-of-days land-pixel count, and how does it
    compare to the asset's constant N?

Usage::

    python scripts/verify_smap_geometry.py \\
        F:/DATA/smap/2017.07.01/SMAP_L3_SM_P_E_20170701_R19240_001.h5 \\
        --asset tools/convert/src/next_qa4raster_convert/grids/assets/m09_land_pixels.npz
"""

from __future__ import annotations

import argparse
from pathlib import Path

import h5py
import numpy as np

GROUPS = (
    "Soil_Moisture_Retrieval_Data_AM",
    "Soil_Moisture_Retrieval_Data_PM",
    "Soil_Moisture_Retrieval_Data_Polar_AM",
    "Soil_Moisture_Retrieval_Data_Polar_PM",
)
GLOBAL_SHAPE = (1624, 3856)
FILL = 65534


def check_groups(path: Path) -> None:
    print("=" * 78)
    print(f"GRID / EASE INDEX STRUCTURE  {path.name}")
    print("=" * 78)
    with h5py.File(path, "r") as fh:
        for g in GROUPS:
            if g not in fh:
                print(f"  {g}: ABSENT")
                continue
            grp = fh[g]
            # PM groups use "_pm"-suffixed layer names; AM groups do not.
            # Match case-insensitively -- the group name is uppercase "PM".
            is_pm = g.upper().endswith("_PM")
            row_key = "EASE_row_index_pm" if is_pm else "EASE_row_index"
            col_key = "EASE_column_index_pm" if is_pm else "EASE_column_index"
            if row_key not in grp or col_key not in grp:
                print(f"  {g}: no EASE index layers (keys: {sorted(grp)[:6]}...)")
                continue
            r = grp[row_key][...]
            c = grp[col_key][...]
            sm_key = "soil_moisture_pm" if is_pm else "soil_moisture"
            sm = grp[sm_key]
            fill = sm.attrs["_FillValue"]
            valid = sm[...] != fill
            # EASE index layers are 65534-filled outside the grid edge,
            # so only compare where a retrieval actually landed.
            seen = valid & (r != FILL) & (c != FILL)
            n = int(seen.sum())
            expect_r = np.arange(r.shape[0], dtype=np.uint16)[:, None]
            expect_c = np.arange(c.shape[1], dtype=np.uint16)[None, :]
            r_ok = bool(np.all(r[seen] == np.broadcast_to(expect_r, r.shape)[seen]))
            c_ok = bool(np.all(c[seen] == np.broadcast_to(expect_c, c.shape)[seen]))
            r_rng = (int(r[seen].min()), int(r[seen].max())) if n else None
            c_rng = (int(c[seen].min()), int(c[seen].max())) if n else None
            print(
                f"  {g}")
            print(
                f"      grid          {str(tuple(sm.shape))}"
                f"   valid px {int(valid.sum()):,}")
            print(
                f"      EASE rows     range={r_rng}  matches arange(rows)? {r_ok}")
            print(
                f"      EASE cols     range={c_rng}  matches arange(cols)? {c_ok}")
            if not (r_ok and c_ok) and n:
                bad = int((r[seen] != np.broadcast_to(expect_r, r.shape)[seen]).sum())
                print(f"      !! {bad:,} row-index mismatches "
                      f"(EASE indices may be remapped, not positional)")

        # Coordinate layers: naming is asymmetric between AM and PM.
        print()
        print("  coordinate layers (note the AM/PM naming asymmetry):")
        for g in GROUPS:
            if g not in fh:
                continue
            grp = fh[g]
            coords = sorted(
                k for k in grp
                if k.startswith(("latitude", "longitude"))
            )
            print(f"      {g}: {coords}")


def check_asset(path: Path, asset: Path | None) -> None:
    print()
    print("=" * 78)
    print("FROZEN M09 LAND ASSET CROSS-CHECK")
    print("=" * 78)
    if asset is None or not asset.exists():
        print(f"  asset not found: {asset}")
        return
    z = np.load(asset)
    print(f"  asset keys      : {sorted(z.files)}")
    for k in z.files:
        arr = z[k]
        print(f"    {k:<12} {str(arr.dtype):<8} shape={arr.shape} "
              f"min={arr.min() if arr.size else None} max={arr.max() if arr.size else None}")
    if "ids" not in z.files:
        return
    ids = z["ids"]
    print(f"  asset N         : {len(ids):,}")
    print(f"  id range        : {ids.min()} .. {ids.max()}")
    print(f"  implied grid    : {GLOBAL_SHAPE[0]} x {GLOBAL_SHAPE[1]} "
          f"= {GLOBAL_SHAPE[0] * GLOBAL_SHAPE[1]:,} cells")
    if ids.max() >= GLOBAL_SHAPE[0] * GLOBAL_SHAPE[1]:
        print("  !! asset ids exceed the 1624x3856 global grid — key formula differs")

    with h5py.File(path, "r") as fh:
        g = fh["Soil_Moisture_Retrieval_Data_AM"]
        r = g["EASE_row_index"][...]
        c = g["EASE_column_index"][...]
        sm = g["soil_moisture"]
        valid = sm[...] != sm.attrs["_FillValue"]
        full_id = r.astype("int64") * GLOBAL_SHAPE[1] + c.astype("int64")
        granule_land = np.unique(full_id[valid & (r != FILL) & (c != FILL)])
        print(f"  granule land px : {granule_land.size:,} "
              f"(valid SM retrievals on 2017-07-01 AM)")
        inter = np.intersect1d(ids, granule_land)
        print(f"  asset ∩ granule : {inter.size:,}")
        pct_granule = 100.0 * inter.size / max(granule_land.size, 1)
        print(f"  asset ∩ granule / granule  = {pct_granule:.2f}%")
        print(f"  asset coverage of granule land set: "
              f"{100.0 * inter.size / max(ids.size, 1):.2f}%")
        missing = np.setdiff1d(granule_land, ids)
        print(f"  granule land px NOT in asset: {missing.size:,}")
        if missing.size:
            print(f"      first few ids: {missing[:10].tolist()}")
            print(f"      -> rows {missing // GLOBAL_SHAPE[1]} "
                  f"cols {missing % GLOBAL_SHAPE[1]}")

        # Coordinate agreement at shared ids.
        if {"lat", "lon", "ids"} <= set(z.files):
            lat_ds = g["latitude"][...]
            lon_ds = g["longitude"][...]
            rows = (ids // GLOBAL_SHAPE[1]).clip(0, lat_ds.shape[0] - 1)
            cols = (ids % GLOBAL_SHAPE[1]).clip(0, lat_ds.shape[1] - 1)
            ok = (r[rows, cols] != FILL)
            dlat = np.abs(lat_ds[rows, cols][ok].astype("float64")
                          - z["lat"][ok].astype("float64"))
            dlon = np.abs(lon_ds[rows, cols][ok].astype("float64")
                          - z["lon"][ok].astype("float64"))
            dlat = np.minimum(dlat, 360 - dlat)
            dlon = np.minimum(dlon, 360 - dlon)
            print(f"  lat/lon agreement at {int(ok.sum()):,} shared asset ids:")
            print(f"      |dlat| median={np.median(dlat):.6g} max={dlat.max():.6g}")
            print(f"      |dlon| median={np.median(dlon):.6g} max={dlon.max():.6g}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", type=Path)
    ap.add_argument("--asset", type=Path, default=Path(
        "tools/convert/src/next_qa4raster_convert/grids/assets/m09_land_pixels.npz"))
    args = ap.parse_args()
    check_groups(args.path)
    check_asset(args.path, args.asset)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
