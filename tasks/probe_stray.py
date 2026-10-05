"""Show exactly what is in the stray store before it is deleted.

Deleting a 1-day zarr is cheap and reversible-ish (it can be rebuilt
from a preset), but only if I know what it *is* first — a 1-day FY-3D
store could be a deliberate smoke fixture someone still points at.
"""

import sys
import zarr

P = r"F:\DATA\zarr\fy3d_mwri_20180101.zarr"

g = zarr.open_group(P, mode="r")
try:
    for k in sorted(g.array_keys()):
        a = g[k]
        print(f"   {k:18s} {str(a.shape):18s} {a.dtype}")
    print(f"   attrs: {dict(g.attrs)}")
    t = g["time"][:]
    d = t.astype("int64").astype("datetime64[ns]").astype("datetime64[D]")
    print(f"   dates: {d}")
finally:
    g.store.close()
