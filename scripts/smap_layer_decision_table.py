"""Per-layer drop-decision table for the SMAP convert output.

The scope questions -- which half-orbit views, which layers, static vs
varying array kind -- are decided; what is left is "which layers earn
their bytes". That needs a number per layer, not a role label.

For each of the 46 canonical layers this reports:

  * class        science / quality / brightness_temp / ancillary /
                 coordinate / index
  * dtype        as stored in the source granule
  * variance     measured on the frozen 1 608 531 land pixels across a
                 spread of granules: does the value ever move?
  * 5-year cost  per pass, at the source precision, for a dense (T, N)
                 array or a static (N,) vector

Costs use the *source* dtype deliberately. The existing stores hold
`sm` and `qual` as float64 while the granule ships float32 and
uint16, so quoting float64 costs would quote the accidental cost.

Memory: all granules stay open; one layer's land vectors are held at a
time. Peak ~60 MB.

Self-check: `soil_moisture` must come out varying, or the variance
measurement is broken and the costs below are meaningless.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import h5py
import numpy as np

COLS = 3856
N_PIX = 1_608_531
ASSET = Path("tools/convert/src/next_qa4raster_convert/grids/assets/m09_land_pixels.npz")
PASSES = ("AM", "PM")

# 5-year (T, N) cost measured from the existing stores: smap_spl3smpe
# 2017..2021 total 4.575 GB across 2 float64 arrays, i.e. ~2.29 GB per
# float64 (T, N) array. Scale that by the ratio of source to float64.
FLOAT64_5YR_BYTES = 2.29e9
TIMESTEPS_5YR = 1793 - 33  # 33-day 2019 gap
N_SAMPLES = 4


def is_valid(a: np.ndarray) -> np.ndarray:
    if a.dtype.kind in "SU":
        return np.char.strip(a.astype("S")) != b""
    return (a != -9999.0) & (a != 65534)


def classify(name: str) -> str:
    n = name[:-3] if name.endswith("_pm") else name
    if n.startswith("EASE_"):
        return "index"
    if n.startswith(("latitude", "longitude")):
        return "coordinate"
    if "flag" in n or n == "grid_surface_status":
        return "quality"
    if n.startswith("tb_"):
        return "brightness_temp"
    if n.startswith("soil_moisture"):
        return "science"
    return "ancillary"


def canonical_of(names: list[str]) -> str:
    """Prefer the plain spelling over the `_dca` alias (SMAP's default)."""
    return sorted(names, key=lambda n: ("_dca" in n, n))[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("granules", nargs="+", type=Path)
    ap.add_argument("--asset", type=Path, default=ASSET)
    args = ap.parse_args()

    ids = np.load(args.asset)["ids"].astype(np.int64)
    rows, cols = ids // COLS, ids % COLS

    handles = [h5py.File(p, "r") for p in args.granules]
    try:
        am = handles[0]["Soil_Moisture_Retrieval_Data_AM"]
        by_object: dict[int, list[str]] = {}
        for name in am:
            by_object.setdefault(hash(am[name].id), []).append(name)

        records = []
        for names in by_object.values():
            canon = canonical_of(sorted(names))
            ds = am[canon]
            v = [h["Soil_Moisture_Retrieval_Data_AM"][canon][...][rows, cols] for h in handles]

            same = all(np.array_equal(v[0], x) for x in v[1:])
            common = is_valid(v[0]).copy()
            for x in v[1:]:
                common &= is_valid(x)
            static = same
            if not static and common.any():
                static = all(np.array_equal(v[0][common], x[common]) for x in v[1:])

            itemsize = ds.dtype.itemsize
            dense = FLOAT64_5YR_BYTES * (itemsize / 8.0)
            cost = (N_PIX * itemsize) if static else dense
            records.append(
                {
                    "name": canon,
                    "aliases": sorted(n for n in names if n != canon),
                    "class": classify(canon),
                    "dtype": str(ds.dtype),
                    "static": static,
                    "bytes_5yr_per_pass": cost,
                    "bytes_5yr_all_passes": cost * len(PASSES),
                    "shared_valid": int(common.sum()),
                }
            )
            del v
    finally:
        for h in handles:
            h.close()

    order = {
        "science": 0,
        "quality": 1,
        "brightness_temp": 2,
        "ancillary": 3,
        "coordinate": 4,
        "index": 5,
    }
    records.sort(key=lambda r: (order[r["class"]], not r["static"], r["name"]))

    tot = sum(r["bytes_5yr_all_passes"] for r in records)
    stat = sum(r["bytes_5yr_all_passes"] for r in records if r["static"])
    vary = sum(r["bytes_5yr_all_passes"] for r in records if not r["static"])

    print("=" * 96)
    print("SMAP L3 DROP-DECISION TABLE  (AM+PM, 2017-2021, source precision)")
    print("=" * 96)
    print(f"{'layer':<34}{'class':<15}{'dtype':<9}{'kind':<8}{'GB/5yr':>9}{'share':>8}  note")
    print("-" * 96)
    cur = None
    for r in records:
        if r["class"] != cur:
            cur = r["class"]
            print(f"  -- {cur} " + "-" * (80 - len(cur)))
        kind = "STATIC" if r["static"] else "dense"
        gb = r["bytes_5yr_all_passes"] / 1e9
        share = 100.0 * r["bytes_5yr_all_passes"] / tot
        alias = f"  = {','.join(r['aliases'])}" if r["aliases"] else ""
        print(
            f"  {r['name']:<32}{r['class']:<15}{r['dtype']:<9}{kind:<8}"
            f"{gb:>9.3f}{share:>7.1f}%{alias}"
        )
    print("-" * 96)
    print(f"  {'TOTAL (all 46 layers, AM+PM)':<64}{tot / 1e9:>9.2f} GB")
    print(
        f"  {'  of which static (N,) vectors':<64}{stat / 1e9:>9.3f} GB ({100.0 * stat / tot:.1f}%)"
    )
    print(
        f"  {'  of which dense (T, N) arrays':<64}{vary / 1e9:>9.2f} GB ({100.0 * vary / tot:.1f}%)"
    )
    print()
    print("Today the store holds 2 of these (sm + qual, AM only, float64):")
    today = 2 * FLOAT64_5YR_BYTES
    print(
        f"  {today / 1e9:.2f} GB -> the full set is "
        f"{tot / today:.0f}x that, and at source precision the two "
        f"already-shipped layers alone would cost "
        f"{2 * FLOAT64_5YR_BYTES * (4 / 8 + 2 / 8) / 1e9:.2f} GB."
    )

    if any(r["name"] == "soil_moisture" and r["static"] for r in records):
        print("\nSELF-CHECK FAILED: soil_moisture reported static.")
        return 1
    print("\nself-check OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
