"""Which SMAP layers actually change between days?

A `convert` output variable is a dense (N_pixels, N_timesteps) array.
That is the right shape for a layer that moves, and 1793x of wasted
bytes for a layer that does not. Of the 46 canonical layers, several
are time-invariant soil/terrain properties that SMAP recomputes and
stores every granule but that never move.

This measures it instead of assuming: hash each layer on a spread of
granules and report which are bit-identical across days.

Memory: one layer at a time, row-chunked. Peak stays near 25 MB.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import h5py
import numpy as np

GROUP = "Soil_Moisture_Retrieval_Data_AM"
ROW_CHUNK = 256


def hash_layer(ds: h5py.Dataset) -> str:
    """Content hash of a whole plane, read in row chunks."""
    h = hashlib.sha256()
    for r0 in range(0, ds.shape[0], ROW_CHUNK):
        block = ds[r0:r0 + ROW_CHUNK]
        h.update(np.ascontiguousarray(block).tobytes())
    return h.hexdigest()[:16]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("granules", nargs="+", type=Path)
    ap.add_argument("--group", default=GROUP)
    args = ap.parse_args()

    digests: dict[str, list[str]] = {}
    for path in args.granules:
        with h5py.File(path, "r") as fh:
            g = fh[args.group]
            for name in g:
                digests.setdefault(name, []).append(hash_layer(g[name]))
        print(f"  hashed {path.name}")

    n = len(args.granules)
    static = [k for k, v in digests.items() if len(set(v)) == 1]
    dynamic = [k for k, v in digests.items() if len(set(v)) > 1]

    print()
    print("=" * 78)
    print(f"STATIC across {n} granules ({len(static)} of {len(digests)} layers)")
    print("=" * 78)
    for k in sorted(static):
        print(f"  {k}")
    print()
    print("=" * 78)
    print(f"VARIES BETWEEN DAYS ({len(dynamic)} layers)")
    print("=" * 78)
    for k in sorted(dynamic):
        print(f"  {k}")

    print()
    print(f"A dense (N, T) array costs T x a static layer's worth of bytes "
          f"for nothing.")
    print(f"Static share of the layer set: {100.0 * len(static) / len(digests):.0f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
