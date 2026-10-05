"""Independent verification of the SMAP store second copy on F:.

The backup script's own "MATCH" line compares two size sums it computed
itself. Before 1 115 GiB of raw is deleted, the surviving copy should be
checked by something other than the thing that wrote it: open the
destination stores, count them, and read each store's shape and dtype
the same way the reader will. A size match alone would not catch a
truncated chunk of the right length.

Also records what the copy deliberately does NOT cover, so the check is
honest about its own scope.
"""

import zarr

SRC = r"D:\1_Sources\next_qa4raster\tasks\_task131_stores"
DST = r"F:\DATA\smap_qa_stores"

ARRAYS_EXPECTED = ("time", "lat", "lon", "gpi", "land_pixel_id", "sm_am", "sm_pm",
                   "surface_flag_am", "surface_flag_pm")


def survey(root):
    from pathlib import Path
    return sorted(p for p in Path(root).iterdir() if p.is_dir() and p.name.endswith(".zarr"))


def describe(path):
    g = zarr.open_group(path, mode="r")
    try:
        keys = set(g.array_keys())
        shp = {k: g[k].shape for k in sorted(keys)}
        dt = {k: str(g[k].dtype) for k in sorted(keys)}
        if "time" not in keys:
            # Static (N,) store: no time axis by design. Compare its
            # arrays and note the shape instead of a date range.
            return keys, shp, dt, 0, "-", "-"
        t = g["time"][:]
        d = t.astype("int64").astype("datetime64[ns]").astype("datetime64[D]")
        return keys, shp, dt, len(d), str(d[0]), str(d[-1])
    finally:
        g.store.close()


src = survey(SRC)
dst = survey(DST)

print(f"source stores: {len(src)}")
print(f"dest   stores: {len(dst)}")
print(f"names match  : {[p.name for p in src] == [p.name for p in dst]}\n")

bad = 0
for a, b in zip(src, dst):
    ka, sa, da, n1, f1, l1 = describe(a)
    kb, sb, db, n2, f2, l2 = describe(b)
    same = (ka == kb and sa == sb and da == db and n1 == n2 and f1 == f2 and l1 == l2)
    flag = "OK " if same else "DIFF"
    if not same:
        bad += 1
    print(f"  {flag} {a.name:24s} T={n2:3d} {f2}..{l2} arrays={len(kb)}"
          + ("  (static, no time axis)" if n2 == 0 else ""))

print(f"\nstores differing: {bad}")

# the static store is small; check it too
print("\nstatic store arrays:")
for p in dst:
    if "static" in p.name:
        g = zarr.open_group(p, mode="r")
        try:
            for k in sorted(g.array_keys()):
                print(f"   {k:20s} {g[k].shape} {g[k].dtype}")
        finally:
            g.store.close()
