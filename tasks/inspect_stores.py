"""What did the two Checkpoint C stores actually contain?"""

import zarr

BASE = r"D:\1_Sources\next_qa4raster\tasks\_checkpoint_c"
for name in ("smap_qa.zarr", "smap_static.zarr"):
    p = f"{BASE}\\{name}"
    print(f"\n=== {name} ===")
    root = zarr.open_group(p, mode="r")
    try:
        print(f"  attrs: {dict(root.attrs)}")
        for k in sorted(root.array_keys()):
            a = root[k]
            print(f"    {k:22s} {str(a.shape):18s} {a.dtype}  chunks={a.chunks}")
    finally:
        root.store.close()
