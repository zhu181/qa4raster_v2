"""Which SMAP layers are constant on the land pixels `convert` keeps?

The first variance check hashed each layer's whole 1624x3856 plane,
fill pattern included. That answers the wrong question. A layer can
differ on the 4.6M ocean/empty cells every day while being
bit-identical on all 1 608 531 land pixels that actually reach the
QA store -- and only the land pixels cost bytes.

So: restrict the comparison to the frozen M09 land set and ask
whether the values there move. Two readings per layer:

  * all land pixels   -- is the land value itself constant?
  * shared valid ones -- among pixels carrying a value on every
                         granule, is that value the same every day?

A layer constant on the land set costs one (N,) vector, not one
(N, T) array. That is the difference between ~206 GB and ~40 GB.

Self-check: `soil_moisture` is asserted to VARY. If it ever reports
static, the gather is broken and the whole table is worthless.

Memory: all granules stay open, but only one layer's land vectors are
held at a time -- one 25 MB plane plus 4 x 6.4 MB vectors.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import h5py
import numpy as np

GROUP = "Soil_Moisture_Retrieval_Data_AM"
COLS = 3856
ASSET = Path("tools/convert/src/next_qa4raster_convert/grids/assets/"
             "m09_land_pixels.npz")

#: A layer that must never be reported static. If it is, the gather or
#: the comparison is wrong, not the data.
MUST_VARY = ("soil_moisture", "surface_temperature",
             "vegetation_water_content", "tb_h_corrected")


def is_valid(a: np.ndarray) -> np.ndarray:
    """A per-layer "carries a value" mask, sentinel-aware."""
    if a.dtype.kind in "SU":
        return np.char.strip(a.astype("S")) != b""
    return (a != -9999.0) & (a != 65534)


def as_float(a: np.ndarray) -> np.ndarray | None:
    return a.astype("float64") if a.dtype.kind in "iufb" else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("granules", nargs="+", type=Path)
    ap.add_argument("--group", default=GROUP)
    ap.add_argument("--asset", type=Path, default=ASSET)
    args = ap.parse_args()

    ids = np.load(args.asset)["ids"].astype(np.int64)
    rows, cols = ids // COLS, ids % COLS
    print(f"land pixels: {ids.size:,}   granules: {len(args.granules)}")

    handles = [h5py.File(p, "r") for p in args.granules]
    try:
        groups = [fh[args.group] for fh in handles]
        names = sorted(groups[0].keys())

        static_all, static_valid, dynamic = [], [], []
        for name in names:
            v = [g[name][...][rows, cols] for g in groups]
            ref = v[0]

            same_all = all(np.array_equal(ref, x) for x in v[1:])

            common = is_valid(ref).copy()
            for x in v[1:]:
                common &= is_valid(x)
            same_valid = True
            if common.any():
                first = ref[common]
                same_valid = all(np.array_equal(first, x[common]) for x in v[1:])
            n_common = int(common.sum())

            if same_all:
                static_all.append(name)
            elif same_valid:
                static_valid.append((name, n_common))
            else:
                rn = as_float(ref)
                spread = float("nan")
                if rn is not None and n_common:
                    spread = max(
                        float(np.max(np.abs(x[common].astype("float64")
                                             - rn[common])))
                        for x in v[1:]
                    )
                dynamic.append((name, n_common, spread))
            del v

        print()
        print("=" * 78)
        print("STATIC ON THE LAND SET (values never move)")
        print("=" * 78)
        for n in static_all:
            print(f"  {n}")
        for n, c in static_valid:
            print(f"  {n}   (fill pattern moves; the {c:,} shared "
                  f"valid values do not)")
        print()
        print("=" * 78)
        print(f"VARIES ON THE LAND SET ({len(dynamic)} layers)")
        print("=" * 78)
        for n, c, s in dynamic:
            print(f"  {n:<40} shared-valid={c:>9,}  max |diff|={s:.6g}")
    finally:
        for fh in handles:
            fh.close()

    frozen = set(static_all) | {n for n, _ in static_valid}
    total = len(names)
    print()
    print(f"static on land: {len(frozen)} of {total} layers "
          f"({100.0 * len(frozen) / total:.0f}%)")

    bad = [n for n in MUST_VARY if n in frozen]
    if bad:
        print()
        print(f"SELF-CHECK FAILED: {bad} reported static. "
              f"Soil moisture cannot be time-invariant -- the gather "
              f"or comparison is broken; do not trust this table.")
        return 1
    print("self-check OK: soil_moisture and friends reported as varying.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
