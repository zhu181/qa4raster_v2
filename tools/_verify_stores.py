"""Final verification of the six from_F_DATA stores against the frozen asset."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import zarr

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "convert" / "src"))
from next_qa4raster_convert.grids.smap_grid import land_pixel_ids, land_pixel_lat_lon

ids = land_pixel_ids
la, lo = land_pixel_lat_lon()
NAMES = [
    "smap_spl3smpe_2017_w01",
    "fy3b_mwri_2017_w01",
    "fy3c_mwri_2017_w01",
    "fy3d_mwri_20180101",
    "nsmc_2017_w01",
    "ismn_cosmos",
]

print(f"asset: N={ids.size} ids={ids.min()}..{ids.max()} lat={la.min():.3f}..{la.max():.3f}")
print()
hdr = (
    f"{'store':24s} {'T':>2s} {'N':>8s} {'finite':>10s} "
    f"{'gpi==lp':>8s} {'lp==asset':>10s} {'coord==asset':>13s} {'lm.n':>9s}"
)
print(hdr)
for name in NAMES:
    root = Path("F:/DATA/zarr") / f"{name}.zarr"
    if not root.exists():
        print(f"{name:24s} {'--':>2s} {'MISSING':>8s}")
        continue
    try:
        r = zarr.open_group(str(root), mode="r")
        sm = np.asarray(r["sm"][:], dtype=np.float64)
        lat = np.asarray(r["lat"][:])
        lon = np.asarray(r["lon"][:])
        gpi = np.asarray(r["gpi"][:])
        keys = set(r.array_keys())
        lp = np.asarray(r["land_pixel_id"][:]) if "land_pixel_id" in keys else None
        lm_path = root / ".q4r" / "land_mask.json"
        lm = json.loads(lm_path.read_text(encoding="utf-8")) if lm_path.exists() else {}
        same_coords = np.array_equal(lat, la.astype(lat.dtype)) and np.array_equal(
            lon, lo.astype(lon.dtype)
        )
        # ISMN is a point store: its own station coords / gpi, snapped pixels
        # drawn from the asset rather than equal to it.
        lp_vs_asset = (
            "--"
            if lp is None
            else str(bool(np.array_equal(lp, ids)) or bool(np.isin(lp, ids).all()))
        )
        print(
            f"{name:24s} {sm.shape[0]:2d} {sm.shape[1]:8d} {int(np.isfinite(sm).sum()):10d} "
            f"{str(bool(np.array_equal(gpi, lp)) if lp is not None else False):>8s} "
            f"{lp_vs_asset:>10s} "
            f"{str(bool(same_coords)):>13s} {lm.get('n_land_pixels', -1):9d}"
        )
    except Exception as err:  # noqa: BLE001 - a store may be mid-rewrite
        print(f"{name:24s} ERROR {type(err).__name__}: {err}")
